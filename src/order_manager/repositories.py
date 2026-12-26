"""SQLite queries for catalogs and persisted order snapshots."""

import sqlite3
from datetime import datetime

from .domain import ValidationError

CATALOG_TABLES = frozenset({"customers", "products", "delivery_methods", "product_delivery"})
_MISSING_RECORD = "Запись отсутствует или больше не используется. Обновите выбор."


class CatalogRepository:
    def __init__(self, connection: sqlite3.Connection):
        self._db = connection

    @staticmethod
    def _checked_table(table: str) -> str:
        if table not in CATALOG_TABLES:
            raise ValueError("Неизвестный справочник")
        return table

    def rows(self, table: str, active_only: bool = False) -> list[dict]:
        table = self._checked_table(table)
        condition = " WHERE active = 1" if active_only else ""
        return [dict(row) for row in self._db.execute(
            f"SELECT * FROM {table}{condition} ORDER BY id DESC"
        )]

    def get(self, table: str, record_id: int, active: bool = False) -> dict:
        table = self._checked_table(table)
        row = self._db.execute(f"SELECT * FROM {table} WHERE id=?", (record_id,)).fetchone()
        if row is None or (active and not row["active"]):
            raise ValidationError(_MISSING_RECORD)
        return dict(row)

    def save(self, table: str, data: dict, record_id: int | None = None) -> int:
        """Write validated fields in the calling service's transaction."""
        table = self._checked_table(table)
        if record_id is None:
            names = ",".join(data)
            placeholders = ",".join("?" for _ in data)
            return self._db.execute(
                f"INSERT INTO {table} ({names}) VALUES ({placeholders})", tuple(data.values())
            ).lastrowid
        self.get(table, record_id)
        assignments = ",".join(f"{key}=?" for key in data)
        self._db.execute(f"UPDATE {table} SET {assignments} WHERE id=?", (*data.values(), record_id))
        return record_id

    def available_delivery(self, product_id: int) -> list[dict]:
        return [dict(row) for row in self._db.execute("""
            SELECT m.id, m.name, m.days, t.tariff_cents
            FROM product_delivery t
            JOIN delivery_methods m ON m.id=t.method_id
            JOIN products p ON p.id=t.product_id
            WHERE p.id=? AND p.active=1 AND p.delivery_allowed=1
              AND t.active=1 AND m.active=1 ORDER BY m.days,m.name
        """, (product_id,))]

    def has_data(self) -> bool:
        return any(self._db.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone()
                   for table in CATALOG_TABLES)


class OrderRepository:
    def __init__(self, connection: sqlite3.Connection):
        self._db = connection

    def save_snapshot(self, quote: dict) -> int:
        """Save the calculated terms inside the caller's transaction."""
        customer = quote["customer"]
        order_id = self._db.execute("""
            INSERT INTO orders (customer_id,purchase_date,created_at,customer_name,
              customer_address,customer_phone,customer_contact,goods_cents,delivery_cents,total_cents)
            VALUES (?,?,?,?,?,?,?,?,?,?)
        """, (customer["id"], quote["purchase_date"], datetime.now().isoformat(timespec="seconds"),
              customer["name"], customer["address"], customer["phone"], customer["contact"],
              quote["goods_cents"], quote["delivery_cents"], quote["total_cents"])).lastrowid
        self._db.executemany("""
            INSERT INTO order_lines (order_id, product_id, product_name, product_description,
              unit, quantity, price_cents, amount_cents, method_id, method_name,
              delivery_days, delivery_cents)
            VALUES (:order_id, :product_id, :product_name, :product_description,
              :unit, :quantity, :price_cents, :amount_cents, :method_id, :method_name,
              :delivery_days, :delivery_cents)
        """, ({**line, "order_id": order_id} for line in quote["lines"]))
        return order_id

    def get(self, order_id: int) -> dict:
        row = self._db.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
        if row is None:
            raise ValidationError("Заказ не найден.")
        return {**dict(row), "lines": [dict(line) for line in self._db.execute(
            "SELECT * FROM order_lines WHERE order_id=? ORDER BY id", (order_id,)
        )]}

    def search(self, text: str, start: str, end: str) -> list[dict]:
        text = text.strip()
        return [dict(row) for row in self._db.execute("""
            SELECT * FROM orders
            WHERE (instr(CAST(id AS TEXT),?)>0 OR instr(casefold(customer_name),?)>0)
              AND (?='' OR purchase_date>=?) AND (?='' OR purchase_date<=?)
            ORDER BY purchase_date DESC,id DESC
        """, (text, text.casefold(), start, start, end, end))]

    def has_data(self) -> bool:
        return self._db.execute("SELECT 1 FROM orders LIMIT 1").fetchone() is not None
