"""Проверяет формы и оформление заказа через реальные виджеты Tkinter."""

import sys
import tkinter as tk
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from order_manager.database import connect
from order_manager.gui import Application, Form, OrderEditor
from order_manager.service import OrderService


def main():
    db = connect(":memory:")
    service = OrderService(db)
    service.seed_demo()
    root = tk.Tk()
    errors = []
    try:
        app = Application(root, service, Path("data"))
        root.report_callback_exception = lambda *error: errors.append(error)
        root.update()
        assert len(app.orders.get_children()) == 1
        root.geometry("1060x680")
        root.update()
        assert app.status.winfo_ismapped(), "Строка состояния скрыта"
        assert app.status.winfo_y() + app.status.winfo_height() <= root.winfo_height()
        root.geometry("1280x820")
        for tab in app.catalogs:
            app.notebook.select(tab)
            root.update()
            assert tab.tree.get_children()
            tab.show_inactive.set(True)
            tab.refresh()
            form = app.edit_record(tab.kind)
            root.update()
            assert isinstance(form, Form)
            form.destroy()
            first_id = service.rows(tab.kind)[0]["id"]
            form = app.edit_record(tab.kind, first_id)
            root.update()
            form.save()
            root.update()
            assert not form.winfo_exists()

        app.notebook.select(app.order_tab)
        editor = OrderEditor(app)
        root.update()
        editor.geometry("1050x740")
        root.update()
        assert editor.footer.winfo_ismapped(), "Кнопки подтверждения скрыты"
        assert editor.footer.winfo_y() + editor.footer.winfo_height() <= editor.winfo_height()
        editor.customer.set(next(iter(editor.customer_map)))
        product_key = next(key for key, row in editor.products.items() if row["name"] == "Бумага А4")
        editor.product.set(product_key)
        editor.product_changed()
        editor.method.set(next(iter(editor.delivery_map)))
        editor.method_changed()
        editor.count.set("3")
        editor.add_line()
        root.update()
        assert len(editor.lines) == 1
        editor.tree.selection_set("0")
        root.update()
        editor.count.set("4")
        editor.add_line(True)
        root.update()
        assert editor.lines[0].quantity == "4"
        with patch("order_manager.gui.messagebox.askyesno", return_value=True):
            editor.confirm()
        root.update()
        assert len(service.search_orders()) == 2
        newest = service.order(2)
        assert newest["goods_cents"] == 140000
        assert newest["delivery_cents"] == 40000
        app.search.set("сЕвЕр")
        app.refresh_orders()
        root.update()
        assert app.orders.get_children()
        app.reset_search()
        assert not errors, errors
        print("GUI smoke OK: 5 tabs, 8 forms, line add/edit, confirmation, history and search")
    finally:
        root.destroy()
        db.close()


if __name__ == "__main__":
    main()
