"""Создание базы SQLite. Справочники и история сделок хранятся раздельно."""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS schema_version (
    version INTEGER PRIMARY KEY CHECK(version = 1)
);
INSERT OR IGNORE INTO schema_version VALUES (1);
CREATE TABLE IF NOT EXISTS customers (
    id INTEGER PRIMARY KEY, name TEXT NOT NULL, address TEXT NOT NULL,
    phone TEXT NOT NULL, contact TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1))
);
CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY, name TEXT NOT NULL, description TEXT NOT NULL DEFAULT '',
    unit TEXT NOT NULL, fractional INTEGER NOT NULL CHECK(fractional IN (0,1)),
    price_cents INTEGER NOT NULL CHECK(price_cents >= 0),
    delivery_allowed INTEGER NOT NULL CHECK(delivery_allowed IN (0,1)),
    active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1))
);
CREATE TABLE IF NOT EXISTS delivery_methods (
    id INTEGER PRIMARY KEY, name TEXT NOT NULL, description TEXT NOT NULL DEFAULT '',
    days INTEGER NOT NULL CHECK(days >= 1),
    active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1))
);
CREATE TABLE IF NOT EXISTS product_delivery (
    id INTEGER PRIMARY KEY, product_id INTEGER NOT NULL REFERENCES products(id),
    method_id INTEGER NOT NULL REFERENCES delivery_methods(id),
    tariff_cents INTEGER NOT NULL CHECK(tariff_cents >= 0),
    active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1)),
    UNIQUE(product_id, method_id)
);
CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    purchase_date TEXT NOT NULL, created_at TEXT NOT NULL,
    customer_name TEXT NOT NULL, customer_address TEXT NOT NULL,
    customer_phone TEXT NOT NULL, customer_contact TEXT NOT NULL,
    goods_cents INTEGER NOT NULL CHECK(goods_cents >= 0),
    delivery_cents INTEGER NOT NULL CHECK(delivery_cents >= 0),
    total_cents INTEGER NOT NULL CHECK(total_cents = goods_cents + delivery_cents)
);
CREATE TABLE IF NOT EXISTS order_lines (
    id INTEGER PRIMARY KEY, order_id INTEGER NOT NULL REFERENCES orders(id),
    product_id INTEGER NOT NULL REFERENCES products(id),
    product_name TEXT NOT NULL, product_description TEXT NOT NULL,
    unit TEXT NOT NULL, quantity TEXT NOT NULL,
    price_cents INTEGER NOT NULL CHECK(price_cents >= 0),
    amount_cents INTEGER NOT NULL CHECK(amount_cents >= 0),
    method_id INTEGER REFERENCES delivery_methods(id),
    method_name TEXT NOT NULL, delivery_days INTEGER,
    delivery_cents INTEGER NOT NULL CHECK(delivery_cents >= 0),
    CHECK(method_id IS NOT NULL OR delivery_cents = 0)
);
CREATE INDEX IF NOT EXISTS idx_orders_date ON orders(purchase_date);
CREATE INDEX IF NOT EXISTS idx_orders_customer ON orders(customer_id);
CREATE INDEX IF NOT EXISTS idx_lines_order ON order_lines(order_id);
"""


SCHEMA_VERSION = 1
BUSY_TIMEOUT_SECONDS = 10


def _configure(connection: sqlite3.Connection) -> None:
    connection.row_factory = sqlite3.Row
    connection.create_function("casefold", 1, lambda value: str(value).casefold(), deterministic=True)
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA journal_mode = WAL")


def _initialize(connection: sqlite3.Connection) -> None:
    existing = connection.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='schema_version'"
    ).fetchone()
    if existing:
        version = connection.execute("SELECT MAX(version) FROM schema_version").fetchone()[0]
        if version != SCHEMA_VERSION:
            raise RuntimeError("Версия базы не поддерживается этим приложением.")
    connection.executescript(SCHEMA)


def connect(path: Path | str) -> sqlite3.Connection:
    if str(path) != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(path), timeout=BUSY_TIMEOUT_SECONDS)
    try:
        _configure(connection)
        _initialize(connection)
    except BaseException:
        connection.close()
        raise
    return connection


@contextmanager
def write_transaction(connection: sqlite3.Connection) -> Iterator[None]:
    """Reserve the writer before a read/validate/write operation."""
    with connection:
        connection.execute("BEGIN IMMEDIATE")
        yield
