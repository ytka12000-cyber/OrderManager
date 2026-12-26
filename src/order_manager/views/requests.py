"""List, review and submit requests from the customer or manager workspace."""

import json
import tkinter as tk
from tkinter import messagebox, ttk

from ..domain import ValidationError, rub
from .editors import RequestEditor
from .widgets import delivery_caption, table


class RequestsView:
    def __init__(self, app):
        self.app = app
        self.service = app.service
        self.root = app.root
        self.frame = ttk.Frame(app.notebook, padding=18)
        app.notebook.add(self.frame, text="Заявки")

        actions = ttk.Frame(self.frame)
        actions.pack(fill="x", pady=(0, 12))
        customer = app.role == "customer"
        if customer:
            ttk.Button(actions, text="+ Новая заявка", style="Accent.TButton",
                       command=self.new_request).pack(side="left")
        else:
            ttk.Button(actions, text="Согласовать условия", style="Accent.TButton",
                       command=self.agree).pack(side="left")
            ttk.Button(actions, text="Отклонить", command=self.reject).pack(side="left", padx=8)
        ttk.Button(actions, text="Просмотреть условия", command=self.show_details).pack(side="left", padx=8)
        confirm_text = "Подтвердить условия" if customer else "Подтвердить с согласия клиента"
        ttk.Button(actions, text=confirm_text, command=self.confirm).pack(side="left")
        ttk.Button(actions, text="Обновить", command=self.refresh).pack(side="right")
        ttk.Label(self.frame, text="Новая → Согласована → Завершена. Заказ создаётся только после подтверждения.",
                  style="Muted.TLabel").pack(anchor="w", pady=(0, 14))
        self.tree = table(self.frame, [
            ("id", "№ заявки", 90), ("name", "Заказчик", 270), ("day", "Дата", 120),
            ("status", "Состояние", 150), ("total", "Сумма", 140), ("order", "№ заказа", 110),
        ])
        self.tree.bind("<Double-1>", lambda event: self.show_details())
        self.refresh()

    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        for request in self.service.requests():
            total = json.loads(request["quote_json"])["total_cents"]
            self.tree.insert("", "end", iid=str(request["id"]), values=(
                request["id"], request["name"], request["day"], request["status"],
                rub(total), request["order_id"] or "—",
            ))
        self.app.refresh()

    def selected_request(self):
        selected = self.tree.selection()
        if not selected:
            raise ValidationError("Выберите заявку в таблице.")
        return int(selected[0])

    def new_request(self):
        return RequestEditor(self.app)

    def agree(self):
        return RequestEditor(self.app, self.selected_request())

    def reject(self):
        rid = self.selected_request()
        if messagebox.askyesno("Отклонить заявку", "Отклонить выбранную заявку?", parent=self.root):
            self.service.reject_request(rid)
            self.refresh()

    def confirm(self):
        return self.show_details(for_confirmation=True)

    def show_details(self, *, for_confirmation=False):
        rid = self.selected_request()
        request = self.service.request(rid)
        quote = json.loads(request["quote_json"])
        if for_confirmation and request["status"] != "Согласована":
            raise ValidationError("Можно подтвердить только согласованную заявку.")

        window = tk.Toplevel(self.root)
        window.title(f"Условия заявки №{rid}")
        window.geometry("1080x540")
        body = ttk.Frame(window, padding=24)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text=f"Заявка №{rid} · {request['status']}", style="Title.TLabel").pack(anchor="w")
        ttk.Label(body, text=f"{quote['customer']['name']} · {request['day']}").pack(anchor="w", pady=14)
        tree = table(body, [
            ("product", "Товар", 210), ("quantity", "Количество", 130), ("price", "Цена", 110),
            ("method", "Доставка", 190), ("cost", "Стоимость доставки", 145),
        ], height=5)
        for line in quote["lines"]:
            tree.insert("", "end", values=(
                line["product_name"], f"{line['quantity']} {line['unit']}", rub(line["price_cents"]),
                delivery_caption(line), rub(line["delivery_cents"]),
            ))
        total = (f"Товары: {rub(quote['goods_cents'])} · Доставка: {rub(quote['delivery_cents'])} · "
                 f"Итого: {rub(quote['total_cents'])}")
        ttk.Label(body, text=total, style="Total.TLabel").pack(anchor="w", pady=14)
        if for_confirmation:
            self._add_confirmation(window, body, rid, quote)
        return window

    def _add_confirmation(self, window, body, rid, shown_quote):
        manager = self.service.user()["role"] == "manager"

        def accept():
            try:
                order_id = self.service.confirm_request(rid, shown_quote)
            except ValidationError as error:
                messagebox.showerror("Заказ не оформлен", str(error), parent=window)
                window.destroy()
                self.refresh()
                return
            window.destroy()
            self.refresh()
            self.app.show_order(order_id)

        window.transient(self.root)
        window.grab_set()
        label = "Подтвердить с согласия клиента" if manager else "Подтвердить эти условия"
        ttk.Button(body, text=label, command=accept).pack(side="right")
        ttk.Button(body, text="Отмена", command=window.destroy).pack(side="right", padx=8)
