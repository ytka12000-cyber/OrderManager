"""Справочники и экран обмена каталогом товаров."""

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from ..domain import ValidationError, money_input, rub
from .widgets import Form, table


class CatalogTab(ttk.Frame):
    def __init__(self, parent, app, kind: str, title: str, hint: str, columns: list[tuple]):
        super().__init__(parent, padding=18)
        self.app, self.kind, self.columns = app, kind, columns
        self.search = tk.StringVar(self)
        self.show_inactive = tk.BooleanVar(self, value=False)
        toolbar = ttk.Frame(self)
        toolbar.pack(fill="x", pady=(0, 14))
        ttk.Button(toolbar, text="+ Добавить", style="Accent.TButton",
                   command=lambda: app.edit_record(kind)).pack(side="left")
        ttk.Button(toolbar, text="Изменить", command=self.edit).pack(side="left", padx=8)
        ttk.Label(toolbar, text="Поиск:").pack(side="left", padx=(15, 6))
        ttk.Entry(toolbar, textvariable=self.search, width=28).pack(side="left")
        ttk.Checkbutton(toolbar, text="Показывать неактивные", variable=self.show_inactive,
                        command=self.refresh).pack(side="right")
        ttk.Label(self, text=hint, style="Muted.TLabel", wraplength=1000).pack(anchor="w", pady=(0, 12))
        self.tree = table(self, columns)
        self.tree.bind("<Double-1>", lambda event: self.edit())
        self.search.trace_add("write", lambda *args: self.refresh())
        self.count = ttk.Label(self, style="Muted.TLabel")
        self.count.pack(anchor="w", pady=(10, 0))
        parent.add(self, text=title)

    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        rows = self.app.service.rows(self.kind, active_only=not self.show_inactive.get())
        if self.kind == "product_delivery":
            products = {row["id"]: row["name"] for row in self.app.service.rows("products")}
            methods = {row["id"]: row["name"] for row in self.app.service.rows("delivery_methods")}
        query = self.search.get().strip().casefold()
        found = 0
        for row in rows:
            values = dict(row)
            values["active"] = "Активен" if row["active"] else "Неактивен"
            if self.kind == "products":
                values["price_cents"] = rub(row["price_cents"])
                values["delivery_allowed"] = "Доступна" if row["delivery_allowed"] else "Нет"
                values["fractional"] = "Да" if row["fractional"] else "Нет"
            if self.kind == "product_delivery":
                values["product_id"] = products[row["product_id"]]
                values["method_id"] = methods[row["method_id"]]
                values["tariff_cents"] = rub(row["tariff_cents"])
            if query not in " ".join(map(str, values.values())).casefold():
                continue
            self.tree.insert("", "end", iid=str(row["id"]), values=[values[col[0]] for col in self.columns])
            found += 1
        self.count.configure(text=f"Записей: {found}  ·  Двойной щелчок открывает редактирование")

    def edit(self):
        selected = self.tree.selection()
        if selected:
            self.app.edit_record(self.kind, int(selected[0]))
        else:
            messagebox.showinfo("Выбор записи", "Выберите строку в таблице.", parent=self)


CATALOG_VIEWS = (
    ("customers", "Заказчики", "Контактные данные клиентов. Изменения не затрагивают документы прошлых заказов.", [
        ("id", "ID", 65), ("name", "Наименование", 220), ("address", "Адрес", 260),
        ("phone", "Телефон", 170), ("contact", "Контактное лицо", 180), ("active", "Статус", 110),
    ]),
    ("products", "Товары", "Цены за единицу. Доступные способы и тарифы настраиваются на вкладке «Тарифы товаров».", [
        ("id", "ID", 60), ("name", "Товар", 220), ("unit", "Ед.", 65),
        ("price_cents", "Цена", 130), ("delivery_allowed", "Доставка", 110),
        ("fractional", "Дробное кол-во", 120), ("description", "Описание", 230), ("active", "Статус", 100),
    ]),
    ("delivery_methods", "Способы доставки", "Срок ориентировочный. Стоимость задаётся отдельно для каждого товара.", [
        ("id", "ID", 65), ("name", "Способ", 260), ("days", "Срок, дней", 110),
        ("description", "Описание", 370), ("active", "Статус", 110),
    ]),
    ("product_delivery", "Тарифы товаров", "Тариф — доставка всей позиции, независимо от количества единиц. "
     "При оформлении менеджер может указать согласованную сумму.", [
        ("id", "ID", 65), ("product_id", "Товар", 280), ("method_id", "Способ доставки", 280),
        ("tariff_cents", "Тариф / позицию", 160), ("active", "Статус", 110),
    ]),
)
ROLE_CATALOGS = {
    "manager": frozenset({"customers"}),
    "catalog": frozenset({"products", "delivery_methods", "product_delivery"}),
}


def build_catalog_tabs(app):
    allowed = ROLE_CATALOGS.get(app.role, set())
    return [
        CatalogTab(app.notebook, app, kind, title, hint, columns)
        for kind, title, hint, columns in CATALOG_VIEWS
        if app.role is None or kind in allowed
    ]


def edit_record(app, kind: str, record_id: int | None = None):
    row = app.service.get(kind, record_id) if record_id is not None else {}
    values = {**row, "active": bool(row.get("active", True))}
    active_field = ("active", "Запись используется", "bool")
    if kind == "customers":
        title = "Заказчик"
        fields = [
            ("name", "Наименование *", "text"), ("address", "Адрес *", "text"),
            ("phone", "Телефон *", "text"), ("contact", "Контактное лицо *", "text"),
        ]
        save = app.service.save_customer
    elif kind == "products":
        title = "Товар"
        values.update(price=money_input(row.get("price_cents", 0)), unit=row.get("unit", "шт."),
                      delivery_allowed=bool(row.get("delivery_allowed", True)))
        fields = [("name", "Наименование *", "text"), ("description", "Описание", "text"),
                  ("unit", "Единица измерения *", "text"), ("price", "Цена за единицу, ₽ *", "text"),
                  ("fractional", "Дробное количество", "bool"),
                  ("delivery_allowed", "Доставка доступна", "bool")]
        save = app.service.save_product
    elif kind == "delivery_methods":
        title = "Способ доставки"
        values["days"] = row.get("days", 1)
        fields = [("name", "Название *", "text"), ("description", "Описание", "text"),
                  ("days", "Срок, дней *", "text")]
        save = app.service.save_method
    else:
        title = "Тариф доставки товара"
        products = {f"{item['name']} · #{item['id']}": item["id"] for item in app.service.rows("products")}
        methods = {f"{item['name']} · #{item['id']}": item["id"] for item in app.service.rows("delivery_methods")}
        if not products or not methods:
            messagebox.showinfo("Подготовка тарифа", "Сначала добавьте товар и способ доставки.", parent=app.root)
            return
        values.update(product=next((key for key, value in products.items() if value == row.get("product_id")), ""),
                      method=next((key for key, value in methods.items() if value == row.get("method_id")), ""),
                      tariff=money_input(row.get("tariff_cents", 0)))
        fields = [("product", "Товар *", "choice", list(products)),
                  ("method", "Способ доставки *", "choice", list(methods)),
                  ("tariff", "Тариф за позицию, ₽ *", "text")]

        def save(product, method, tariff, active, record_id):
            if product not in products or method not in methods:
                raise ValidationError("Выберите товар и способ доставки.")
            app.service.save_tariff(products[product], methods[method], tariff, active, record_id)

    def saved(data):
        save(**data, record_id=record_id)
        app.refresh()

    return Form(app.root, ("Изменить: " if record_id else "Добавить: ") + title,
                [*fields, active_field], values, saved)


class ProductExchange:
    """File dialogs and the conversion preview for the catalog role."""

    def __init__(self, root, service, on_change):
        self.root = root
        self.service = service
        self.on_change = on_change

    def export_products(self):
        path = filedialog.asksaveasfilename(
            parent=self.root, title="Экспорт справочника товаров",
            defaultextension=".json", initialfile="products.json", filetypes=[("JSON", "*.json")],
        )
        if path:
            count = self.service.export_product_catalog(path)
            messagebox.showinfo("Экспорт товаров", f"Выгружено товаров: {count}.", parent=self.root)

    def _choose_file(self, title):
        return filedialog.askopenfilename(parent=self.root, title=title, filetypes=[("JSON", "*.json")])

    def _show_import_result(self, added, skipped):
        self.on_change()
        messagebox.showinfo(
            "Импорт товаров", f"Добавлено: {added}. Точных повторов пропущено: {skipped}.",
            parent=self.root,
        )

    def import_products(self):
        path = self._choose_file("Импорт справочника товаров")
        if path:
            self._show_import_result(*self.service.import_product_catalog(path))

    def preview_product_import(self):
        path = self._choose_file("Импорт товаров с конвертацией")
        if not path:
            return
        preview = self.service.preview_product_catalog(path)
        window = tk.Toplevel(self.root)
        window.title("Предпросмотр импорта товаров")
        window.geometry("760x400")
        window.transient(self.root)
        frame = ttk.Frame(window, padding=18)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text=f"Проверено товаров: {len(preview.products)}. Изменений: {len(preview.changes)}.",
                  style="Total.TLabel").pack(anchor="w", pady=(0, 8))
        ttk.Label(frame, text="Проверьте преобразования перед загрузкой.").pack(anchor="w", pady=(0, 8))
        panel = ttk.Frame(frame)
        panel.pack(fill="both", expand=True)
        details = tk.Text(panel, wrap="word", height=10, font=("Segoe UI", 10))
        scrollbar = ttk.Scrollbar(panel, orient="vertical", command=details.yview)
        details.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        details.pack(fill="both", expand=True)
        details.insert("1.0", "\n".join(preview.changes) or "Конвертация не потребовалась.")
        details.configure(state="disabled")

        def apply():
            added, skipped = self.service.apply_product_catalog(preview)
            window.destroy()
            self._show_import_result(added, skipped)

        ttk.Button(frame, text="Подтвердить импорт", command=apply).pack(side="right", pady=(12, 0))
        ttk.Button(frame, text="Отмена", command=window.destroy).pack(side="right", padx=8, pady=(12, 0))
        window.grab_set()
        return window
