"""Проверки правил сделок и целостности данных на временной базе."""

import sqlite3
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from order_manager.database import connect
from order_manager.documents import export_order, order_html
from order_manager.domain import LineRequest, ValidationError, amount, money, quantity
from order_manager.service import OrderService


class OrderTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "orders.sqlite3"
        self.db = connect(self.path)
        self.service = OrderService(self.db)
        self.customer = self.service.save_customer("ООО «Север»", "Мира, 10", "+7 999 123-45-67", "Иван")
        self.product = self.service.save_product("Бумага", "А4", "упак.", False, "350.25", True)
        self.method = self.service.save_method("Курьер", "По городу", "2")
        self.tariff = self.service.save_tariff(self.product, self.method, "400")

    def tearDown(self):
        self.db.close()
        self.temp.cleanup()

    def create(self, lines=None, day="2026-10-31"):
        return self.service.create_order(self.customer, day, lines if lines is not None else [
            LineRequest(self.product, "20", self.method, "350.50")])

    def test_order_totals_and_agreed_delivery(self):
        order = self.service.order(self.create())
        self.assertEqual(order["goods_cents"], 700500)
        self.assertEqual(order["delivery_cents"], 35050)
        self.assertEqual(order["total_cents"], 735550)
        self.assertEqual(order["lines"][0]["delivery_days"], 2)

    def test_multiple_lines_with_and_without_delivery(self):
        other = self.service.save_product("Ручки", "", "кор.", False, "100", False)
        order = self.service.order(self.create([
            LineRequest(self.product, "2", self.method, "400"), LineRequest(other, "3")]))
        self.assertEqual(len(order["lines"]), 2)
        self.assertEqual(order["total_cents"], 140050)
        self.assertIsNone(order["lines"][1]["method_id"])

    def test_snapshot_survives_reference_changes(self):
        order_id = self.create()
        before = self.service.order(order_id)
        self.service.save_customer("Другое имя", "Другой адрес", "1234567", "Мария", False, self.customer)
        self.service.save_product("Новая бумага", "Иное описание", "шт.", True, "999", False, False, self.product)
        self.service.save_method("Иной способ", "", "10", False, self.method)
        self.service.save_tariff(self.product, self.method, "900", False, self.tariff)
        self.assertEqual(self.service.order(order_id), before)
        self.assertIn("ООО «Север»", order_html(before))

    def test_order_persists_after_reopening(self):
        order_id = self.create()
        self.db.close()
        self.db = connect(self.path)
        self.service = OrderService(self.db)
        self.assertEqual(self.service.order(order_id)["total_cents"], 735550)

    def test_empty_order_and_unknown_customer_rejected(self):
        for customer, lines in [(self.customer, []), (999, [LineRequest(self.product, "1")])]:
            with self.subTest(customer=customer), self.assertRaises(ValidationError):
                self.service.create_order(customer, "2026-10-31", lines)
        self.assertEqual(self.service.search_orders(), [])

    def test_invalid_quantities_and_money(self):
        for text in ["0", "-1", "1.5", "NaN", "Infinity", "1000001", ""]:
            with self.subTest(text=text), self.assertRaises(ValidationError):
                self.create([LineRequest(self.product, text)])
        for text in ["-1", "0.001", "NaN", "Infinity", "1e999999", "abc"]:
            with self.subTest(text=text), self.assertRaises(ValidationError):
                money(text)
        self.assertEqual(money("12,34"), 1234)

    def test_fractional_quantity_rounds_half_up_once_per_line(self):
        product = self.service.save_product("Кабель", "", "м", True, "0.01", False)
        order = self.service.order(self.create([LineRequest(product, "1.5")]))
        self.assertEqual(order["goods_cents"], 2)
        self.assertEqual(amount(3250, Decimal("12.5")), 40625)
        with self.assertRaises(ValidationError):
            quantity("1.0001", True)

    def test_unavailable_delivery_rejected(self):
        other = self.service.save_method("Почта", "", "4")
        with self.assertRaises(ValidationError):
            self.create([LineRequest(self.product, "1", other, "200")])
        self.service.save_product("Бумага", "А4", "упак.", False, "350.25", False, True, self.product)
        self.assertEqual(self.service.available_delivery(self.product), [])
        with self.assertRaises(ValidationError):
            self.create()

    def test_inactive_method_product_customer_and_tariff_rejected(self):
        self.service.save_tariff(self.product, self.method, "400", False, self.tariff)
        with self.assertRaises(ValidationError):
            self.create()
        self.service.save_tariff(self.product, self.method, "400", True, self.tariff)
        self.service.save_method("Курьер", "", "2", False, self.method)
        with self.assertRaises(ValidationError):
            self.create()
        self.service.save_product("Бумага", "", "упак.", False, "350.25", True, False, self.product)
        with self.assertRaises(ValidationError):
            self.create([LineRequest(self.product, "1")])
        self.service.save_customer("Север", "Мира", "1234567", "Иван", False, self.customer)
        with self.assertRaises(ValidationError):
            self.create([LineRequest(self.product, "1")])

    def test_zero_delivery_and_no_delivery_rules(self):
        order = self.service.order(self.create([LineRequest(self.product, "1", self.method, "0")]))
        self.assertEqual(order["delivery_cents"], 0)
        with self.assertRaises(ValidationError):
            self.create([LineRequest(self.product, "1", None, "1")])

    def test_invalid_second_line_does_not_leave_partial_order(self):
        with self.assertRaises(ValidationError):
            self.create([LineRequest(self.product, "1"), LineRequest(self.product, "0")])
        self.assertEqual(self.db.execute("SELECT count(*) FROM orders").fetchone()[0], 0)
        self.assertEqual(self.db.execute("SELECT count(*) FROM order_lines").fetchone()[0], 0)

    def test_storage_error_rolls_back_header_and_lines(self):
        self.db.executescript("""CREATE TRIGGER fail_line BEFORE INSERT ON order_lines
            BEGIN SELECT RAISE(ABORT, 'simulated disk failure'); END;""")
        with self.assertRaises(sqlite3.IntegrityError):
            self.create()
        self.assertEqual(self.service.search_orders(), [])
        self.assertFalse(self.db.in_transaction)

    def test_quote_change_requires_new_confirmation(self):
        lines = [LineRequest(self.product, "1")]
        quote = self.service.quote(self.customer, "2026-10-31", lines)
        self.service.save_product("Бумага", "А4", "упак.", False, "900", True, True, self.product)
        with self.assertRaises(ValidationError):
            self.service.create_order(self.customer, "2026-10-31", lines, quote)
        self.assertEqual(self.service.search_orders(), [])

    def test_search_cyrillic_dates_and_literal_sql_characters(self):
        self.create(day="2026-10-10")
        second = self.create(day="2026-10-31")
        self.assertEqual(len(self.service.search_orders("сЕвЕр")), 2)
        self.assertEqual([row["id"] for row in self.service.search_orders(start="2026-10-20")], [second])
        self.assertEqual(self.service.search_orders("%' OR 1=1 --"), [])
        for start, end in [("bad", ""), ("2026-11-01", "2026-10-01")]:
            with self.assertRaises(ValidationError):
                self.service.search_orders(start=start, end=end)

    def test_invalid_date_and_duplicate_tariff_rejected(self):
        for day in ["2026-02-30", "20261031", "2026-W44-6", "31.10.2026", ""]:
            with self.subTest(day=day), self.assertRaises(ValidationError):
                self.create(day=day)
        with self.assertRaises(ValidationError):
            self.service.save_tariff(self.product, self.method, "1")

    def test_html_export_escapes_customer_data(self):
        self.service.save_customer('<script>alert("x")</script>', "Адрес & дом", "1234567", "Иван",
                                   record_id=self.customer)
        order = self.service.order(self.create())
        path = export_order(order, Path(self.temp.name) / "заказ.html")
        html = path.read_text(encoding="utf-8")
        self.assertIn("&lt;script&gt;", html)
        self.assertNotIn('<script>alert(', html)
        self.assertIn("7 355,50", html)
        self.assertIn('lang="ru"', html)

    def test_foreign_keys_protect_history(self):
        self.create()
        with self.assertRaises(sqlite3.IntegrityError):
            with self.db:
                self.db.execute("DELETE FROM products WHERE id=?", (self.product,))


class DemoTests(unittest.TestCase):
    def test_demo_only_fills_empty_database(self):
        db = connect(":memory:")
        try:
            service = OrderService(db)
            self.assertTrue(service.seed_demo())
            self.assertFalse(service.seed_demo())
            self.assertEqual(len(service.search_orders()), 1)
            self.assertEqual(len(service.rows("products")), 3)
        finally:
            db.close()


if __name__ == "__main__":
    unittest.main()
