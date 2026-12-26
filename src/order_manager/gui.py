"""Рабочее окно заказов и совместимые импорты общих форм и редактора."""

import logging
import sqlite3
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from .documents import export_order
from .domain import ValidationError, rub
from .service import OrderService
from .views.catalog import CatalogTab, ProductExchange, build_catalog_tabs, edit_record
from .views.editors import OrderEditor
from .views.widgets import BG, BLUE, INK, Form, order_line_values, setup_style, table


class Application:
    def __init__(self, root: tk.Tk, service: OrderService, data_dir: Path, role=None):
        self.root, self.service, self.data_dir = root, service, data_dir
        self.role = role
        self.requests_view = None
        root.title("Ведение заказов · Оптовые продажи")
        root.geometry("1280x820")
        root.minsize(1060, 680)
        root.report_callback_exception = self.callback_error
        setup_style(root)
        header = ttk.Frame(root, padding=(24, 20, 24, 16))
        header.pack(fill="x")
        ttk.Label(header, text="Ведение заказов", style="Title.TLabel").pack(side="left")
        if role in (None, 'manager'):
            ttk.Button(header, text="+ Новый заказ", style="Accent.TButton", command=self.new_order).pack(side="right")
        if role == 'catalog':
            self.product_exchange = ProductExchange(root, service, self.refresh)
            ttk.Button(header, text="Экспорт товаров…", command=self.export_products).pack(side="right")
            ttk.Button(header, text="Импорт товаров…", command=self.import_products).pack(side="right", padx=8)
            ttk.Button(header, text="Импорт с конвертацией…",
                       command=self.preview_product_import).pack(side="right")
        ttk.Label(root, text="Оптовые продажи  /  Заказчики, товары и доставка",
                  style="Muted.TLabel", padding=(25, 0, 0, 14)).pack(anchor="w")
        self.notebook = ttk.Notebook(root)
        self.status = ttk.Label(root, padding=(25, 12), style="Muted.TLabel")
        self.status.pack(side="bottom", fill="x")
        self.notebook.pack(fill="both", expand=True, padx=24)
        if role != "catalog":
            self.order_tab = ttk.Frame(self.notebook, padding=18)
            self.notebook.add(self.order_tab, text="Заказы")
            self.build_orders()
        self.catalogs = build_catalog_tabs(self)
        self.refresh()

    def export_products(self):
        return self.product_exchange.export_products()

    def import_products(self):
        return self.product_exchange.import_products()

    def preview_product_import(self):
        return self.product_exchange.preview_product_import()

    def callback_error(self, exception, value, traceback):
        logging.error("Ошибка интерфейса", exc_info=(exception, value, traceback))
        if isinstance(value, ValidationError):
            text = str(value)
        elif isinstance(value, (sqlite3.Error, OSError)):
            text = "Не удалось прочитать или сохранить данные. Проверьте доступ к папке и свободное место."
        else:
            text = "Не удалось выполнить действие. Подробности сохранены в журнале приложения."
        messagebox.showerror("Действие не выполнено", text, parent=self.root)

    def build_orders(self):
        toolbar = ttk.Frame(self.order_tab)
        toolbar.pack(fill="x", pady=(0, 14))
        self.search = tk.StringVar(self.order_tab)
        self.start = tk.StringVar(self.order_tab)
        self.end = tk.StringVar(self.order_tab)
        ttk.Label(toolbar, text="Номер / заказчик").grid(row=0, column=0, sticky="w")
        search_entry = ttk.Entry(toolbar, textvariable=self.search, width=30)
        search_entry.grid(row=1, column=0, padx=(0, 12))
        search_entry.bind("<Return>", lambda event: self.refresh_orders())
        for col, label, var in [(1, "С даты · ГГГГ-ММ-ДД", self.start), (2, "По дату", self.end)]:
            ttk.Label(toolbar, text=label).grid(row=0, column=col, sticky="w")
            entry = ttk.Entry(toolbar, textvariable=var, width=19)
            entry.grid(row=1, column=col, padx=(0, 12))
            entry.bind("<Return>", lambda event: self.refresh_orders())
        ttk.Button(toolbar, text="Найти", command=self.refresh_orders).grid(row=1, column=3, padx=(0, 8))
        ttk.Button(toolbar, text="Сбросить", command=self.reset_search).grid(row=1, column=4)
        actions = ttk.Frame(self.order_tab)
        actions.pack(fill="x", pady=(0, 12))
        ttk.Button(actions, text="Открыть заказ", command=self.open_selected).pack(side="left")
        ttk.Button(actions, text="Сохранить документ…", command=self.export_selected).pack(side="left", padx=8)
        ttk.Label(actions, text="Подтверждённые условия хранятся без изменений.",
                  style="Muted.TLabel").pack(side="right")
        self.orders = table(self.order_tab, [
            ("id", "Заказ №", 100), ("date", "Дата покупки", 140), ("customer", "Заказчик", 290),
            ("goods", "Товары", 145), ("delivery", "Доставка", 135), ("total", "Итого", 150),
        ])
        self.orders.bind("<Double-1>", lambda event: self.open_selected())

    def reset_search(self):
        for var in (self.search, self.start, self.end):
            var.set("")
        self.refresh_orders()

    def refresh_orders(self):
        if self.role == 'catalog':
            return 0
        try:
            rows = self.service.search_orders(self.search.get(), self.start.get(), self.end.get())
        except ValidationError as error:
            messagebox.showwarning("Период поиска", str(error), parent=self.root)
            return
        self.orders.delete(*self.orders.get_children())
        for row in rows:
            self.orders.insert("", "end", iid=str(row["id"]), values=(
                f"{row['id']:06d}", row["purchase_date"], row["customer_name"],
                rub(row["goods_cents"]), rub(row["delivery_cents"]), rub(row["total_cents"]),
            ))
        self.status.configure(text=f"Заказов в выборке: {len(rows)}")
        return len(rows)

    def refresh(self):
        self.refresh_orders()
        for catalog in self.catalogs:
            catalog.refresh()

    def refresh_requests(self):
        if self.requests_view is not None:
            self.requests_view.refresh()

    def selected_order(self) -> int | None:
        selected = self.orders.selection()
        if not selected:
            messagebox.showinfo("Выбор заказа", "Выберите заказ в таблице.", parent=self.root)
            return None
        return int(selected[0])

    def open_selected(self):
        order_id = self.selected_order()
        if order_id is not None:
            self.show_order(order_id)

    def export_selected(self):
        order_id = self.selected_order()
        if order_id is not None:
            self.export(order_id)

    def export(self, order_id: int, parent=None):
        path = filedialog.asksaveasfilename(parent=parent or self.root, title="Сохранить документ заказа",
                                          initialfile=f"order-{order_id:06d}.html",
                                          defaultextension=".html", filetypes=[("Документ HTML", "*.html")])
        if not path:
            return
        target = export_order(self.service.order(order_id), path)
        if messagebox.askyesno("Документ сохранён", "Открыть документ в браузере для просмотра или печати?",
                               parent=parent or self.root):
            webbrowser.open(target.resolve().as_uri())

    def show_order(self, order_id: int):
        order = self.service.order(order_id)
        window = tk.Toplevel(self.root)
        window.title(f"Заказ №{order_id:06d}")
        window.geometry("1100x650")
        window.minsize(950, 600)
        window.transient(self.root)
        body = ttk.Frame(window, padding=24)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text=f"Заказ №{order_id:06d}", style="Title.TLabel").pack(anchor="w")
        ttk.Label(body, text=f"Дата покупки: {order['purchase_date']}  ·  Условия зафиксированы",
                  style="Muted.TLabel").pack(anchor="w", pady=(0, 16))
        info = (f"{order['customer_name']}\n{order['customer_address']}\n"
                f"{order['customer_phone']}  ·  {order['customer_contact']}")
        ttk.Label(body, text=info, wraplength=950).pack(anchor="w", pady=(0, 18))
        tree = table(body, [("name", "Товар", 220), ("qty", "Кол-во", 100), ("price", "Цена", 110),
                            ("amount", "Товары", 120), ("method", "Доставка / срок", 220),
                            ("cost", "Доставка, ₽", 120)], height=7)
        for line in order["lines"]:
            tree.insert("", "end", values=order_line_values(line))
        footer = ttk.Frame(body)
        footer.pack(fill="x", pady=(18, 0))
        ttk.Label(footer, text=f"Товары: {rub(order['goods_cents'])}  ·  Доставка: {rub(order['delivery_cents'])}",
                  style="Muted.TLabel").pack(anchor="w")
        ttk.Label(footer, text=f"Итого: {rub(order['total_cents'])}", style="Total.TLabel").pack(side="left")
        ttk.Button(footer, text="Сохранить документ…", style="Accent.TButton",
                   command=lambda: self.export(order_id, window)).pack(side="right")
        window.bind("<Escape>", lambda event: window.destroy())
        return window

    def new_order(self):
        if not self.service.rows("customers", True) or not self.service.rows("products", True):
            messagebox.showinfo("Подготовка заказа", "Сначала добавьте хотя бы одного активного заказчика и товар.",
                                parent=self.root)
            return
        OrderEditor(self)

    def edit_record(self, kind: str, record_id: int | None = None):
        return edit_record(self, kind, record_id)
