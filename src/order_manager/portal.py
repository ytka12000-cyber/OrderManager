"""Вход и переключение между рабочими пространствами ролей."""

import logging
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

from .access import ROLES, AuthService, RoleService
from .domain import ValidationError
from .gui import Application
from .views.editors import RequestEditor
from .views.requests import RequestsView
from .views.widgets import Form, setup_style
from .views.workspace import AdminTabs, add_analytics_tab, add_customer_tabs


class Portal:
    def __init__(self, root, core, data_dir: Path, demo=False):
        self.root = root
        self.data_dir = data_dir
        self.auth = AuthService(core.db)
        self.token = None
        self.app = None
        self.admin_view = None
        self.demo = demo
        if demo:
            self.auth.seed_demo()
        setup_style(root)
        root.geometry("1280x820")
        root.minsize(1060, 680)
        root.report_callback_exception = self.error
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.login_screen()

    def error(self, exception, value, traceback):
        logging.error("Ошибка интерфейса", exc_info=(exception, value, traceback))
        text = (str(value) if isinstance(value, ValidationError)
                else "Не удалось выполнить действие. Проверьте данные и повторите попытку.")
        messagebox.showerror("Действие не выполнено", text, parent=self.root)

    def clear(self):
        for child in self.root.winfo_children():
            child.destroy()
        self.root.unbind("<Return>")
        self.app = None
        self.admin_view = None

    def login_screen(self):
        self.clear()
        self.root.title("Ведение заказов · Вход")
        box = ttk.Frame(self.root, padding=35)
        box.place(relx=.5, rely=.45, anchor="center")
        setup = self.auth.needs_setup()
        ttk.Label(box, text="Первый запуск" if setup else "Ведение заказов",
                  style="Title.TLabel").pack(anchor="w")
        hint = "Создайте учётную запись администратора." if setup else "Войдите в свою учётную запись."
        ttk.Label(box, text=hint, style="Muted.TLabel").pack(anchor="w", pady=(8, 25))
        self.login_vars = {}
        fields = [("login", "Логин"), ("password", "Пароль")]
        if setup:
            fields.append(("full_name", "Имя администратора"))
        for key, label in fields:
            ttk.Label(box, text=label).pack(anchor="w")
            variable = tk.StringVar(box)
            self.login_vars[key] = variable
            field = ttk.Entry(box, textvariable=variable, width=48, show="•" if key == "password" else "")
            field.pack(fill="x", pady=(4, 12))
            if key == "login":
                field.focus_set()
        self.login_error = ttk.Label(box, text="", foreground="#a12424", wraplength=430)
        self.login_error.pack(anchor="w", pady=6)
        self.login_submit = lambda: self._submit_login(setup)
        ttk.Button(box, text="Создать администратора" if setup else "Войти", style="Accent.TButton",
                   command=self.login_submit).pack(fill="x")
        if not setup:
            ttk.Button(box, text="Регистрация заказчика", command=self.registration).pack(fill="x", pady=10)
        if self.demo:
            ttk.Label(box, text="Демонстрация: admin / manager / catalog / customer / analyst\n"
                                "Пароль для всех: Demo2026!",
                      style="Muted.TLabel").pack(anchor="w", pady=(18, 0))
        self.root.bind("<Return>", lambda event: self.login_submit())

    def _submit_login(self, setup):
        values = {key: variable.get() for key, variable in self.login_vars.items()}
        try:
            if setup:
                self.auth.bootstrap(**values)
            self.token = self.auth.login(values["login"], values["password"])
            self.workspace()
        except ValidationError as error:
            self.login_error.configure(text=str(error))

    def registration(self):
        fields = [
            ("login", "Логин *", "text"), ("password", "Пароль (от 8 символов) *", "password"),
            ("repeat", "Повторите пароль *", "password"), ("name", "Организация *", "text"),
            ("address", "Адрес *", "text"), ("phone", "Телефон *", "text"),
            ("contact", "Контактное лицо *", "text"),
        ]

        def save(data):
            if data.pop("repeat") != data["password"]:
                raise ValidationError("Пароли не совпадают.")
            self.auth.register(**data)
            self.login_vars["login"].set(data["login"])
            messagebox.showinfo("Регистрация завершена", "Войдите с указанными логином и паролем.",
                                parent=self.root)

        return Form(self.root, "Регистрация заказчика", fields, {}, save)

    def logout(self):
        if self.token:
            self.auth.logout(self.token)
        self._return_to_login()

    def _return_to_login(self):
        self.token = None
        self.login_screen()

    def close(self):
        if self.token:
            self.auth.logout(self.token)
        self.root.destroy()

    def workspace(self):
        user = self.auth.user(self.token)
        role = user["role"]
        self.clear()
        self.service = RoleService(self.auth, self.token)
        bar = ttk.Frame(self.root, padding=(25, 10))
        bar.pack(fill="x")
        ttk.Label(bar, text=f"{user['full_name']}  ·  {ROLES[role]}",
                  font=("Segoe UI", 11, "bold")).pack(side="left")
        ttk.Button(bar, text="Выйти", command=self.logout).pack(side="right")
        if role == "analyst":
            notebook = ttk.Notebook(self.root)
            notebook.pack(fill="both", expand=True, padx=24, pady=15)
            add_analytics_tab(notebook)
            self.root.title("Ведение заказов · Аналитик")
            return

        self.app = Application(self.root, self.service, self.data_dir, role=role)
        self.root.report_callback_exception = self.error
        if role in ("customer", "manager"):
            self.app.requests_view = RequestsView(self.app)
        if role == "customer":
            add_customer_tabs(self.app, user["customer_id"], self.workspace)
        if role == "admin":
            self.admin_view = AdminTabs(self.app, self.auth, self.token, self._return_to_login)
            add_analytics_tab(self.app.notebook)

    # Entry points also used by the GUI verification script.
    @property
    def request_tree(self):
        return self.app.requests_view.tree

    def agree(self):
        return self.app.requests_view.agree()

    def request_details(self, *, for_confirmation=False):
        return self.app.requests_view.show_details(for_confirmation=for_confirmation)

    def confirm(self):
        return self.app.requests_view.confirm()

    @property
    def users_tree(self):
        return self.admin_view.users_tree

    def create_staff(self):
        return self.admin_view.create_staff()

    def edit_access(self):
        return self.admin_view.edit_access()
