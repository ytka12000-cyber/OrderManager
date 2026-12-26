"""Panels specific to customer, administrator and analyst roles."""

from tkinter import ttk

from ..access import ROLES
from ..domain import ValidationError, rub
from .widgets import Form, table


def add_customer_tabs(app, customer_id, on_profile_saved):
    app.notebook.tab(app.order_tab, text="Мои заказы")
    frame = ttk.Frame(app.notebook, padding=18)
    app.notebook.add(frame, text="Каталог и доставка")
    ttk.Label(frame, text="Выберите товар, чтобы увидеть доступные способы доставки.",
              style="Muted.TLabel").pack(anchor="w", pady=(0, 12))
    delivery = ttk.Label(frame, text="Доставка не выбрана", wraplength=1000)
    delivery.pack(side="bottom", anchor="w", pady=18)
    products = table(frame, [
        ("name", "Товар", 250), ("description", "Описание", 300), ("price", "Цена", 140), ("unit", "Единица", 100),
    ])
    for row in app.service.rows("products", True):
        products.insert("", "end", iid=str(row["id"]), values=(
            row["name"], row["description"], rub(row["price_cents"]), row["unit"],
        ))

    def show_delivery(event=None):
        selected = products.selection()
        if not selected:
            return
        rows = app.service.available_delivery(int(selected[0]))
        captions = [f"{row['name']}: {row['days']} дн., {rub(row['tariff_cents'])} за позицию" for row in rows]
        delivery.configure(text="Самовывоз — бесплатно. " +
                           (" | ".join(captions) if captions else "Доставка для товара недоступна."))

    products.bind("<<TreeviewSelect>>", show_delivery)
    profile = ttk.Frame(app.notebook, padding=24)
    app.notebook.add(profile, text="Мои реквизиты")
    row = app.service.get("customers", customer_id)
    ttk.Label(profile, text=row["name"], style="Title.TLabel").pack(anchor="w")
    ttk.Label(profile, text=f"{row['address']}\n{row['phone']}\n{row['contact']}",
              font=("Segoe UI", 12)).pack(anchor="w", pady=20)

    def edit_profile():
        values = app.service.get("customers", customer_id)

        def save(data):
            app.service.save_customer(**data, record_id=customer_id)
            on_profile_saved()

        fields = [
            ("name", "Организация", "text"), ("address", "Адрес", "text"),
            ("phone", "Телефон", "text"), ("contact", "Контактное лицо", "text"),
        ]
        return Form(app.root, "Мои реквизиты", fields, values, save)

    ttk.Button(profile, text="Изменить реквизиты", command=edit_profile).pack(anchor="w")


class AdminTabs:
    def __init__(self, app, auth, token, on_self_access_changed):
        self.app = app
        self.auth = auth
        self.token = token
        self.on_self_access_changed = on_self_access_changed
        self.root = app.root
        self.staff_roles = {name: key for key, name in ROLES.items() if key != "customer"}

        notebook = app.notebook
        frame = ttk.Frame(notebook, padding=18)
        notebook.add(frame, text="Пользователи")
        toolbar = ttk.Frame(frame)
        toolbar.pack(fill="x", pady=(0, 15))
        ttk.Button(toolbar, text="+ Сотрудник", style="Accent.TButton",
                   command=self.create_staff).pack(side="left")
        ttk.Button(toolbar, text="Роль и доступ", command=self.edit_access).pack(side="left", padx=8)
        ttk.Button(toolbar, text="Обновить", command=self.refresh_users).pack(side="right")
        self.users_tree = table(frame, [
            ("id", "ID", 60), ("login", "Логин", 150), ("name", "Пользователь", 260),
            ("role", "Роль", 320), ("active", "Доступ", 130),
        ])
        journal = ttk.Frame(notebook, padding=18)
        notebook.add(journal, text="Журнал действий")
        ttk.Button(journal, text="Обновить журнал", command=self.refresh_users).pack(anchor="w", pady=(0, 12))
        self.audit_tree = table(journal, [
            ("time", "Дата и время", 180), ("actor", "Пользователь", 130),
            ("action", "Действие", 280), ("detail", "Сведения", 460),
        ])
        summary = ttk.Frame(notebook, padding=24)
        notebook.add(summary, text="Сводка")
        ttk.Label(summary, text="Сводка подтверждённых заказов", style="Title.TLabel").pack(anchor="w")
        self.summary_label = ttk.Label(summary, font=("Segoe UI", 16))
        self.summary_label.pack(anchor="w", pady=25)
        ttk.Button(summary, text="Обновить сводку", command=self.refresh_summary).pack(anchor="w")
        self.refresh_summary()
        self.refresh_users()

    def refresh_summary(self):
        orders = self.app.service.search_orders()
        goods = sum(row["goods_cents"] for row in orders)
        delivery = sum(row["delivery_cents"] for row in orders)
        total = sum(row["total_cents"] for row in orders)
        self.summary_label.configure(text=(
            f"Заказов: {len(orders)}\nТовары: {rub(goods)}\nДоставка: {rub(delivery)}\nОбщая сумма: {rub(total)}"
        ))

    def refresh_users(self):
        self.users_tree.delete(*self.users_tree.get_children())
        for user in self.auth.users(self.token):
            self.users_tree.insert("", "end", iid=str(user["id"]), values=(
                user["id"], user["login"], user["full_name"], ROLES[user["role"]],
                "Активен" if user["active"] else "Заблокирован",
            ))
        self.audit_tree.delete(*self.audit_tree.get_children())
        for event in self.auth.journal(self.token):
            self.audit_tree.insert("", "end", values=(
                event["created_at"], event["login"], event["action"], event["detail"],
            ))

    def create_staff(self):
        def save(data):
            self.auth.create_staff(self.token, **{**data, "role": self.staff_roles[data["role"]]})
            self.refresh_users()

        fields = [
            ("login", "Логин", "text"), ("password", "Пароль", "password"), ("full_name", "Имя", "text"),
            ("role", "Роль", "choice", list(self.staff_roles)),
        ]
        return Form(self.root, "Новый сотрудник", fields, {"role": ROLES["manager"]}, save)

    def edit_access(self):
        selected = self.users_tree.selection()
        if not selected:
            raise ValidationError("Выберите пользователя.")
        uid = int(selected[0])
        user = next(user for user in self.auth.users(self.token) if user["id"] == uid)
        role_labels = {ROLES["customer"]: "customer"} if user["role"] == "customer" else self.staff_roles
        actor_id = self.auth.user(self.token)["id"]

        def save(data):
            self.auth.update_access(self.token, uid, role_labels[data["role"]], data["active"])
            if uid == actor_id:
                self.on_self_access_changed()
            else:
                self.refresh_users()

        fields = [
            ("role", "Роль", "choice", list(role_labels)), ("active", "Доступ разрешён", "bool"),
        ]
        values = {"role": ROLES[user["role"]], "active": bool(user["active"])}
        return Form(self.root, f"Доступ: {user['login']}", fields, values, save)


def add_analytics_tab(notebook):
    frame = ttk.Frame(notebook, padding=24)
    notebook.add(frame, text="Аналитические отчёты")
    ttk.Label(frame, text="Анализ продаж и доставки", style="Title.TLabel").pack(anchor="w")
    ttk.Label(frame, text="Интерфейс подготовлен. Расчёт показателей и экспорт будут реализованы на следующем этапе.",
              style="Muted.TLabel", wraplength=1000).pack(anchor="w", pady=(10, 25))
    filters = ttk.Frame(frame)
    filters.pack(fill="x")
    for col, label in enumerate(("Начало периода", "Конец периода", "Группировка", "Показатель")):
        ttk.Label(filters, text=label).grid(row=0, column=col, sticky="w", padx=(0, 18))
    ttk.Entry(filters, width=18).grid(row=1, column=0, padx=(0, 18))
    ttk.Entry(filters, width=18).grid(row=1, column=1, padx=(0, 18))
    group = ttk.Combobox(filters, values=("По товарам", "По заказчикам", "По способам доставки"),
                         state="readonly", width=25)
    group.grid(row=1, column=2, padx=(0, 18))
    group.current(0)
    metric = ttk.Combobox(filters, values=("Стоимость товаров", "Стоимость доставки", "Общая сумма"),
                          state="readonly", width=23)
    metric.grid(row=1, column=3)
    metric.current(2)
    bar = ttk.Frame(frame)
    bar.pack(fill="x", pady=20)
    ttk.Button(bar, text="Сформировать отчёт", state="disabled").pack(side="left")
    ttk.Button(bar, text="Экспорт CSV", state="disabled").pack(side="left", padx=10)
    return table(frame, [
        ("group", "Группа", 350), ("count", "Заказов", 150), ("goods", "Товары", 170),
        ("delivery", "Доставка", 170), ("total", "Итого", 170),
    ])
