"""Оформление и общие элементы окон Tkinter."""

import tkinter as tk
from tkinter import messagebox, ttk

from ..domain import ValidationError, rub


BG = "#f2f5fa"
INK = "#192a44"
BLUE = "#2855c7"


def setup_style(root: tk.Tk) -> None:
    root.configure(background=BG)
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure(".", font=("Segoe UI", 10), background=BG, foreground=INK)
    style.configure("Title.TLabel", font=("Segoe UI", 23, "bold"))
    style.configure("Muted.TLabel", foreground="#5c6d84")
    style.configure("Total.TLabel", font=("Segoe UI", 15, "bold"), foreground=BLUE)
    style.configure("TButton", padding=(13, 8))
    style.configure("Accent.TButton", background=BLUE, foreground="white")
    style.map("Accent.TButton", background=[("active", "#2044a5"), ("disabled", "#8192b7")])
    style.configure("TNotebook", borderwidth=0)
    style.configure("TNotebook.Tab", padding=(17, 10))
    style.map("TNotebook.Tab", background=[("selected", "white")], foreground=[("selected", BLUE)])
    style.configure("Treeview", background="white", fieldbackground="white", rowheight=34, borderwidth=0)
    style.configure("Treeview.Heading", background="#e3eaf4", padding=(7, 10),
                    font=("Segoe UI", 10, "bold"))
    style.map("Treeview", background=[("selected", "#dbe7ff")], foreground=[("selected", INK)])
    style.configure("TEntry", padding=6)
    style.configure("TCombobox", padding=5)


def table(parent, columns: list[tuple[str, str, int]], height: int = 13) -> ttk.Treeview:
    frame = ttk.Frame(parent)
    frame.pack(fill="both", expand=True)
    tree = ttk.Treeview(frame, columns=[col[0] for col in columns], show="headings",
                        selectmode="browse", height=height)
    for key, title, width in columns:
        tree.heading(key, text=title)
        tree.column(key, width=width, minwidth=65, anchor="w")
    vertical = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
    horizontal = ttk.Scrollbar(frame, orient="horizontal", command=tree.xview)
    tree.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
    tree.grid(row=0, column=0, sticky="nsew")
    vertical.grid(row=0, column=1, sticky="ns")
    horizontal.grid(row=1, column=0, sticky="ew")
    frame.rowconfigure(0, weight=1)
    frame.columnconfigure(0, weight=1)
    return tree


def delivery_caption(line):
    days = line["delivery_days"]
    return f"{line['method_name']} · {days} дн." if days else line["method_name"]


def order_line_values(line):
    """Values shared by the draft editor and the completed order card."""
    return (
        line["product_name"], f"{line['quantity']} {line['unit']}",
        rub(line["price_cents"]), rub(line["amount_cents"]),
        delivery_caption(line), rub(line["delivery_cents"]),
    )


class Form(tk.Toplevel):
    """Форма справочника. Сохранение происходит только по явному действию."""

    def __init__(self, parent, title: str, fields: list[tuple], values: dict, on_save):
        super().__init__(parent)
        self.title(title)
        self.resizable(False, False)
        self.transient(parent)
        self.variables = {}
        self.on_save = on_save
        body = ttk.Frame(self, padding=24)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text=title, font=("Segoe UI", 16, "bold")).grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 18))
        first = None
        for index, field in enumerate(fields, 1):
            key, label, kind, *options = field
            ttk.Label(body, text=label).grid(row=index, column=0, sticky="w", padx=(0, 20), pady=7)
            if kind == "bool":
                variable = tk.BooleanVar(self, value=bool(values.get(key, False)))
                widget = ttk.Checkbutton(body, variable=variable)
            else:
                variable = tk.StringVar(self, value=str(values.get(key, "")))
                if kind == "choice":
                    widget = ttk.Combobox(body, textvariable=variable, values=options[0],
                                          state="readonly", width=43)
                else:
                    widget = ttk.Entry(body, textvariable=variable, width=46,
                                       show='•' if kind == 'password' else '')
            widget.grid(row=index, column=1, sticky="ew", pady=7)
            first = first or widget
            self.variables[key] = variable
        bar = ttk.Frame(body)
        bar.grid(row=len(fields) + 1, column=0, columnspan=2, sticky="e", pady=(20, 0))
        ttk.Button(bar, text="Отмена", command=self.destroy).pack(side="left", padx=8)
        ttk.Button(bar, text="Сохранить", style="Accent.TButton", command=self.save).pack(side="left")
        self.bind("<Escape>", lambda event: self.destroy())
        self.bind("<Control-Return>", lambda event: self.save())
        self.grab_set()
        if first:
            first.focus_set()

    def save(self):
        try:
            self.on_save({key: variable.get() for key, variable in self.variables.items()})
        except ValidationError as error:
            messagebox.showwarning("Проверьте данные", str(error), parent=self)
            return
        if self.winfo_exists():
            self.destroy()
