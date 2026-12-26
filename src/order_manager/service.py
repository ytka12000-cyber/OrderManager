"""Правила расчёта, ведение справочников и транзакции оформления."""

import sqlite3
from collections.abc import Sequence

from .database import write_transaction
from .demo_data import populate_example
from .domain import (
    LineRequest, ValidationError, amount, money, purchase_date, quantity, required,
)
from .repositories import CatalogRepository, OrderRepository

PRODUCT_IDENTITY_FIELDS = (
    "name", "description", "unit", "fractional", "price_cents", "delivery_allowed", "active",
)


def _product_identity(row: dict) -> tuple:
    return tuple(row[field] for field in PRODUCT_IDENTITY_FIELDS)


def product_values(name: str, description: str, unit: str, fractional: bool,
                   price: str, delivery_allowed: bool, active: bool) -> dict:
    return dict(name=required(name, "Наименование"), description=description.strip(),
                unit=required(unit, "Единица измерения"), fractional=int(fractional),
                price_cents=money(price, "Цена товара"),
                delivery_allowed=int(delivery_allowed), active=int(active))


class OrderService:
    def __init__(self, connection: sqlite3.Connection):
        self.db = connection
        self._catalog = CatalogRepository(connection)
        self._orders = OrderRepository(connection)

    def rows(self, table: str, active_only: bool = False) -> list[dict]:
        return self._catalog.rows(table, active_only)

    def get(self, table: str, record_id: int, active: bool = False) -> dict:
        return self._catalog.get(table, record_id, active)

    def save_customer(self, name: str, address: str, phone: str, contact: str,
                      active: bool = True, record_id: int | None = None) -> int:
        values = {key: required(value, label) for key, value, label in (
            ("name", name, "Наименование"), ("address", address, "Адрес"),
            ("phone", phone, "Телефон"), ("contact", contact, "Контактное лицо"),
        )}
        digits = "".join(char for char in values["phone"] if char.isdigit())
        if not 5 <= len(digits) <= 20 or any(
            char not in "+()- .0123456789" for char in values["phone"]
        ):
            raise ValidationError("Телефон должен содержать от 5 до 20 цифр; допустимы +, скобки и дефисы.")
        values["active"] = int(active)
        with self.db:
            return self._catalog.save("customers", values, record_id)

    def save_product(self, name: str, description: str, unit: str, fractional: bool,
                     price: str, delivery_allowed: bool, active: bool = True,
                     record_id: int | None = None) -> int:
        values = product_values(name, description, unit, fractional, price, delivery_allowed, active)
        with self.db:
            return self._catalog.save("products", values, record_id)

    def add_missing_products(self, products: Sequence[dict]) -> tuple[int, int]:
        """Insert validated product rows without modifying existing records."""
        added = 0
        with write_transaction(self.db):
            existing = {_product_identity(row) for row in self.rows("products")}
            for product in products:
                identity = _product_identity(product)
                if identity not in existing:
                    self._catalog.save("products", product)
                    existing.add(identity)
                    added += 1
        return added, len(products) - added

    def save_method(self, name: str, description: str, days: str,
                    active: bool = True, record_id: int | None = None) -> int:
        try:
            duration = int(str(days))
        except ValueError:
            raise ValidationError("Срок доставки: введите целое число дней.") from None
        if not 1 <= duration <= 365:
            raise ValidationError("Срок доставки должен быть от 1 до 365 дней.")
        values = dict(name=required(name, "Название способа"), description=description.strip(),
                      days=duration, active=int(active))
        with self.db:
            return self._catalog.save("delivery_methods", values, record_id)

    def save_tariff(self, product_id: int, method_id: int, tariff: str,
                    active: bool = True, record_id: int | None = None) -> int:
        values = dict(product_id=product_id, method_id=method_id,
                      tariff_cents=money(tariff, "Тариф"), active=int(active))
        with self.db:
            product = self.get("products", product_id, active=active)
            self.get("delivery_methods", method_id, active=active)
            if active and not product["delivery_allowed"]:
                raise ValidationError("Для выбранного товара доставка запрещена.")
            try:
                return self._catalog.save("product_delivery", values, record_id)
            except sqlite3.IntegrityError:
                raise ValidationError("Для этой пары товара и способа уже есть тариф. Измените его.") from None

    def available_delivery(self, product_id: int) -> list[dict]:
        return self._catalog.available_delivery(product_id)

    def preview_line(self, request: LineRequest) -> dict:
        product = self.get("products", request.product_id, active=True)
        count = quantity(request.quantity, bool(product["fractional"]))
        delivery_cents = money(request.delivery_cost, "Стоимость доставки")
        method = None
        if request.method_id is not None:
            method = next((item for item in self.available_delivery(product["id"])
                           if item["id"] == request.method_id), None)
            if method is None:
                raise ValidationError(f"Выбранная доставка недоступна для товара «{product['name']}».")
        elif delivery_cents != 0:
            raise ValidationError("Без доставки её стоимость должна быть равна нулю.")
        return dict(
            product_id=product["id"], product_name=product["name"],
            product_description=product["description"], unit=product["unit"],
            quantity=format(count, "f"), price_cents=product["price_cents"],
            amount_cents=amount(product["price_cents"], count),
            method_id=method["id"] if method else None,
            method_name=method["name"] if method else "Без доставки",
            delivery_days=method["days"] if method else None,
            delivery_cents=delivery_cents,
        )

    def quote(self, customer_id: int, day: str, lines: list[LineRequest]) -> dict:
        customer = self.get("customers", customer_id, active=True)
        day = purchase_date(day)
        if not lines:
            raise ValidationError("Добавьте хотя бы один товар в заказ.")
        prepared = [self.preview_line(line) for line in lines]
        goods = sum(line["amount_cents"] for line in prepared)
        delivery = sum(line["delivery_cents"] for line in prepared)
        return dict(customer=customer, purchase_date=day, lines=prepared,
                    goods_cents=goods, delivery_cents=delivery, total_cents=goods + delivery)

    def create_order(self, customer_id: int, day: str, lines: list[LineRequest],
                     expected_quote: dict | None = None) -> int:
        """Проверяет справочники и записывает всю сделку в одной транзакции."""
        with write_transaction(self.db):
            quote = self.quote(customer_id, day, lines)
            if expected_quote is not None and quote != expected_quote:
                raise ValidationError("Данные изменились после расчёта. Проверьте заказ ещё раз.")
            return self._write_order(quote)

    def _write_order(self, quote: dict) -> int:
        """Записывает заказ внутри транзакции вызывающего сервиса."""
        return self._orders.save_snapshot(quote)

    def order(self, order_id: int) -> dict:
        return self._orders.get(order_id)

    def search_orders(self, text: str = "", start: str = "", end: str = "") -> list[dict]:
        if start:
            start = purchase_date(start)
        if end:
            end = purchase_date(end)
        if start and end and start > end:
            raise ValidationError("Начало периода не может быть позже его окончания.")
        return self._orders.search(text, start, end)

    def seed_demo(self) -> bool:
        """Добавляет пример только в полностью пустую базу."""
        if self._catalog.has_data() or self._orders.has_data():
            return False
        populate_example(self)
        return True
