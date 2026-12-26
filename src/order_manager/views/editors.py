"""Редакторы позиций заказа и заявки."""

import json
import tkinter as tk
from dataclasses import dataclass
from datetime import date
from tkinter import messagebox, ttk

from ..domain import LineRequest, ValidationError, money_input, rub
from .widgets import order_line_values, table


@dataclass(frozen=True)
class EditorText:
    title: str
    heading: str
    hint: str
    action: str
    footer: str


ORDER_TEXT = EditorText(
    "Новый заказ", "Новый заказ",
    "Соберите заказ, проверьте доставку и подтвердите условия сделки.",
    "Проверить и подтвердить",
    "Заказ фиксируется после подтверждения. Цены и реквизиты сохраняются в истории.",
)
REQUEST_FOOTER = "После согласования заказчик отдельно подтверждает окончательные условия."
REQUEST_TEXT = EditorText(
    "Новая заявка", "Новая заявка",
    "Выберите товары и доставку. Менеджер проверит и согласует условия.",
    "Отправить заявку", REQUEST_FOOTER,
)
AGREEMENT_TEXT = EditorText(
    "Согласование заявки", "Условия заявки",
    "Проверьте состав и доставку, затем предложите условия заказчику.",
    "Предложить условия", REQUEST_FOOTER,
)


class OrderEditor(tk.Toplevel):
    def __init__(self, app, *, text: EditorText = ORDER_TEXT):
        super().__init__(app.root)
        self.app, self.service = app, app.service
        self.lines: list[LineRequest] = []
        self.title(text.title)
        self.geometry("1120x760")
        self.minsize(1050, 740)
        self.transient(app.root)
        self.protocol("WM_DELETE_WINDOW", self.cancel)
        self.customer_map = {f"{row['name']} · #{row['id']}": row["id"]
                             for row in self.service.rows("customers", True)}
        self.products = {f"{row['name']} · #{row['id']}": row
                         for row in self.service.rows("products", True)}
        self.delivery_map = {}
        self.customer = tk.StringVar(self)
        self.day = tk.StringVar(self, value=date.today().isoformat())
        self.product = tk.StringVar(self)
        self.count = tk.StringVar(self, value="1")
        self.method = tk.StringVar(self, value="Без доставки")
        self.delivery_cost = tk.StringVar(self, value="0.00")
        body = ttk.Frame(self, padding=22)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text=text.heading, style="Title.TLabel").pack(anchor="w")
        ttk.Label(body, text=text.hint,
                  style="Muted.TLabel").pack(anchor="w", pady=(2, 18))
        self._build_header(body)
        self._build_line_input(body)
        self.tree = table(body, [
            ("product", "Товар", 200), ("quantity", "Количество", 100), ("price", "Цена", 110),
            ("amount", "Товары", 120), ("delivery", "Доставка / срок", 210), ("cost", "Доставка, ₽", 120),
        ], height=7)
        self.tree.bind("<<TreeviewSelect>>", self.load_line)
        self._build_footer(body, text)
        self.bind("<Escape>", lambda event: self.cancel())
        self.grab_set()
        self.method_changed()

    def _build_header(self, body):
        header = ttk.Frame(body)
        header.pack(fill="x", pady=(0, 14))
        ttk.Label(header, text="Заказчик").grid(row=0, column=0, sticky="w")
        ttk.Combobox(header, textvariable=self.customer, values=list(self.customer_map),
                     state="readonly", width=58).grid(row=1, column=0, sticky="ew", padx=(0, 20))
        ttk.Label(header, text="Дата покупки · ГГГГ-ММ-ДД").grid(row=0, column=1, sticky="w")
        ttk.Entry(header, textvariable=self.day, width=24).grid(row=1, column=1, sticky="w")
        header.columnconfigure(0, weight=1)

    def _build_line_input(self, body):
        panel = ttk.LabelFrame(body, text="Товарная позиция", padding=14)
        panel.pack(fill="x", pady=(0, 14))
        for col, text in enumerate(["Товар", "Количество", "Способ доставки", "Доставка, ₽ / позицию"]):
            ttk.Label(panel, text=text).grid(row=0, column=col, sticky="w", padx=(0, 10))
        combo = ttk.Combobox(panel, textvariable=self.product, values=list(self.products),
                             state="readonly", width=32)
        combo.grid(row=1, column=0, sticky="ew", padx=(0, 10))
        combo.bind("<<ComboboxSelected>>", self.product_changed)
        ttk.Entry(panel, textvariable=self.count, width=12).grid(row=1, column=1, padx=(0, 10))
        self.method_combo = ttk.Combobox(panel, textvariable=self.method, state="readonly", width=30)
        self.method_combo.grid(row=1, column=2, sticky="ew", padx=(0, 10))
        self.method_combo.bind("<<ComboboxSelected>>", self.method_changed)
        self.cost_entry = ttk.Entry(panel, textvariable=self.delivery_cost, width=17)
        self.cost_entry.grid(row=1, column=3, sticky="ew")
        self.product_info = ttk.Label(panel, text="Выберите товар из каталога.",
                                      style="Muted.TLabel", wraplength=940)
        self.product_info.grid(row=2, column=0, columnspan=4, sticky="w", pady=(10, 8))
        buttons = ttk.Frame(panel)
        buttons.grid(row=3, column=0, columnspan=4, sticky="w")
        ttk.Button(buttons, text="+ Добавить позицию", command=self.add_line).pack(side="left")
        ttk.Button(buttons, text="Заменить выбранную", command=lambda: self.add_line(True)).pack(side="left", padx=8)
        ttk.Button(buttons, text="Убрать выбранную", command=self.remove_line).pack(side="left")
        panel.columnconfigure(0, weight=1)
        panel.columnconfigure(2, weight=1)

    def _build_footer(self, body, text):
        footer = ttk.Frame(body)
        footer.pack(fill="x", pady=(16, 0))
        self.total = ttk.Label(footer, text="Итого: 0,00 ₽", style="Total.TLabel")
        self.total.pack(side="left")
        self.footer = footer
        ttk.Button(footer, text="Отмена", command=self.cancel).pack(side="right", padx=(8, 0))
        ttk.Button(footer, text=text.action, style="Accent.TButton", command=self.confirm).pack(side="right")
        ttk.Label(body, text=text.footer,
                  style="Muted.TLabel").pack(anchor="w", pady=(12, 0))

    def product_changed(self, event=None):
        product = self.products.get(self.product.get())
        if product is None:
            return
        self.delivery_map = {
            f"{row['name']} · {row['days']} дн. · {rub(row['tariff_cents'])}": row
            for row in self.service.available_delivery(product["id"])
        }
        self.method_combo.configure(values=["Без доставки", *self.delivery_map])
        self.method.set("Без доставки")
        self.method_changed()
        fractional = "дробное количество допустимо" if product["fractional"] else "только целое количество"
        info = f"{rub(product['price_cents'])} / {product['unit']} · {fractional}"
        if not product["delivery_allowed"]:
            info += " · доставка недоступна"
        elif not self.delivery_map:
            info += " · способы доставки пока не настроены"
        if product["description"]:
            info += f"\n{product['description']}"
        self.product_info.configure(text=info)

    def method_changed(self, event=None):
        method = self.delivery_map.get(self.method.get())
        self.delivery_cost.set(money_input(method["tariff_cents"]) if method else "0.00")
        self.cost_entry.configure(state="normal" if method else "disabled")

    def add_line(self, replace=False):
        try:
            product = self.products.get(self.product.get())
            if product is None:
                raise ValidationError("Выберите товар.")
            method = self.delivery_map.get(self.method.get())
            request = LineRequest(product["id"], self.count.get(),
                                  method["id"] if method else None, self.delivery_cost.get())
            self.service.preview_line(request)
            if replace:
                selected = self.tree.selection()
                if not selected:
                    raise ValidationError("Выберите позицию, которую нужно заменить.")
                self.lines[int(selected[0])] = request
            else:
                self.lines.append(request)
            self.refresh_lines()
        except ValidationError as error:
            messagebox.showwarning("Проверьте позицию", str(error), parent=self)

    def remove_line(self):
        selected = self.tree.selection()
        if selected:
            self.lines.pop(int(selected[0]))
            self.refresh_lines()

    def load_line(self, event=None):
        selected = self.tree.selection()
        if not selected:
            return
        line = self.lines[int(selected[0])]
        self.product.set(next(key for key, row in self.products.items() if row["id"] == line.product_id))
        self.product_changed()
        self.count.set(line.quantity)
        self.method.set(next((key for key, row in self.delivery_map.items()
                              if row["id"] == line.method_id), "Без доставки"))
        self.method_changed()
        self.delivery_cost.set(line.delivery_cost)

    def refresh_lines(self):
        self.tree.delete(*self.tree.get_children())
        total = 0
        for index, request in enumerate(self.lines):
            line = self.service.preview_line(request)
            self.tree.insert("", "end", iid=str(index), values=order_line_values(line))
            total += line["amount_cents"] + line["delivery_cents"]
        self.total.configure(text=f"Итого: {rub(total)}")

    def confirm(self):
        try:
            customer_id = self.customer_map.get(self.customer.get())
            if customer_id is None:
                raise ValidationError("Выберите заказчика.")
            quote = self.service.quote(customer_id, self.day.get(), self.lines)
            text = (f"Заказчик: {quote['customer']['name']}\nДата покупки: {quote['purchase_date']}\n"
                    f"Позиций: {len(self.lines)}\n\nТовары: {rub(quote['goods_cents'])}\n"
                    f"Доставка: {rub(quote['delivery_cents'])}\nИтого: {rub(quote['total_cents'])}\n\n"
                    "Согласие заказчика получено? Подтвердить заказ и зафиксировать условия?")
            if not messagebox.askyesno("Подтверждение сделки", text, parent=self):
                return
            order_id = self.service.create_order(customer_id, self.day.get(), self.lines, quote)
        except ValidationError as error:
            messagebox.showwarning("Проверьте заказ", str(error), parent=self)
            return
        self.destroy()
        self.app.refresh()
        self.app.show_order(order_id)

    def cancel(self):
        if self.lines and not messagebox.askyesno("Закрыть заказ", "Отменить несохранённый заказ?", parent=self):
            return
        self.destroy()


class RequestEditor(OrderEditor):
    """Uses the order line editor for submitting and agreeing a request."""

    def __init__(self, app, rid=None):
        self.rid = rid
        super().__init__(app, text=AGREEMENT_TEXT if rid else REQUEST_TEXT)
        if rid:
            request = self.service.request(rid)
            self.customer.set(next(label for label, customer_id in self.customer_map.items()
                                   if customer_id == request["customer_id"]))
            self.day.set(request["day"])
            self.lines = [LineRequest(**line) for line in json.loads(request["lines_json"])]
            self.refresh_lines()
        elif self.customer_map:
            self.customer.set(next(iter(self.customer_map)))

    def confirm(self):
        try:
            if self.rid:
                request = self.service.request(self.rid)
                customer_id = self.customer_map.get(self.customer.get())
                if customer_id != request["customer_id"] or self.day.get() != request["day"]:
                    raise ValidationError("Заказчик и дата заявки сохраняются. Изменяйте её товарные позиции.")
                self.service.agree_request(self.rid, self.lines)
            else:
                self.service.submit_request(self.day.get(), self.lines)
        except ValidationError as error:
            messagebox.showwarning("Проверьте заявку", str(error), parent=self)
            return
        self.destroy()
        self.app.refresh_requests()
