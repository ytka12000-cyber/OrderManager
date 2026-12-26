"""Create a separate SQLite dataset of synthetic wholesale orders."""

import argparse
from contextlib import closing
from datetime import date, timedelta
import json
import os
from pathlib import Path
from random import Random
import sqlite3
import sys
from tempfile import TemporaryDirectory

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "src"))

from order_manager.access import AuthService
from order_manager.database import connect
from order_manager.domain import LineRequest, money_input
from order_manager.service import OrderService


GROUPS = (
    ("Бумага", "упак.", False, 35000),
    ("Картон", "лист", False, 8500),
    ("Коробка", "шт.", False, 7500),
    ("Кабель", "м", True, 12550),
    ("Плёнка", "м", True, 5800),
    ("Лента", "рулон", False, 32000),
)


def populate(db, order_count, seed):
    rng = Random(seed)
    service = OrderService(db)
    AuthService(db)
    customers = [
        service.save_customer(
            f"Учебная компания №{i:02d}", f"Учебный проезд, {i}",
            f"000 000 {i:04d}", f"Контакт №{i:02d}",
        )
        for i in range(1, 61)
    ]
    methods = [
        service.save_method(name, description, days)
        for name, description, days in (
            ("Курьер", "Доставка по городу", "1"),
            ("Экспресс", "Ускоренная доставка", "2"),
            ("Транспортная компания", "Междугородняя доставка", "5"),
        )
    ]
    products = []
    for group, unit, fractional, base in GROUPS:
        for variant in range(1, 5):
            pid = service.save_product(
                f"{group}, тип {variant}", "Синтетические данные для анализа",
                unit, fractional, money_input(base * variant), variant != 4,
            )
            offers = []
            if variant != 4:
                for index, method in enumerate(methods, 1):
                    if variant == 1 and index == 3:
                        continue
                    tariff = 22000 + 5000 * variant + 7000 * index
                    service.save_tariff(pid, method, money_input(tariff))
                    offers.append((method, tariff))
            products.append((pid, fractional, offers))

    start = date(2025, 1, 1)
    # The first orders cover all months. The remainder vary by date and customer.
    months = [date(2025, month, 1) for month in range(1, 13)]
    for i in range(order_count):
        day = months[i] if i < len(months) else start + timedelta(days=rng.randrange(365))
        lines = []
        for product, fractional, offers in rng.sample(products, rng.randint(1, 4)):
            units = rng.randint(1, 80)
            count = f"{units}.{rng.choice((25, 50, 75))}" if fractional else str(units)
            method, cost = None, 0
            if offers and rng.randrange(5) != 0:
                method, tariff = rng.choice(offers)
                cost = tariff + rng.choice((-2500, 0, 0, 2500))
            lines.append(LineRequest(product, count, method, money_input(cost)))
        customer = customers[i] if i < len(customers) else rng.choice(customers)
        service.create_order(customer, day.isoformat(), lines)


def check_integrity(db, order_count):
    physical = [row[0] for row in db.execute("PRAGMA integrity_check")]
    foreign_errors = len(db.execute("PRAGMA foreign_key_check").fetchall())
    invalid_orders = db.execute("""
        SELECT COUNT(*) FROM (
            SELECT o.id FROM orders o
            LEFT JOIN order_lines l ON l.order_id=o.id
            GROUP BY o.id
            HAVING COUNT(l.id)=0
                OR o.goods_cents<>SUM(l.amount_cents)
                OR o.delivery_cents<>SUM(l.delivery_cents)
                OR o.total_cents<>SUM(l.amount_cents + l.delivery_cents)
        )
    """).fetchone()[0]
    invalid_delivery = db.execute("""
        SELECT COUNT(*) FROM order_lines l
        WHERE l.method_id IS NOT NULL AND NOT EXISTS (
            SELECT 1 FROM product_delivery t WHERE t.product_id=l.product_id AND t.method_id=l.method_id
        )
    """).fetchone()[0]
    counts = {
        table: db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        for table in ("customers", "products", "delivery_methods", "product_delivery", "orders", "order_lines")
    }
    if (physical != ["ok"] or foreign_errors or invalid_orders or invalid_delivery
            or counts["orders"] != order_count):
        raise RuntimeError("База не прошла проверку целостности.")
    if not db.execute("PRAGMA foreign_keys").fetchone()[0]:
        raise RuntimeError("Проверка внешних ключей выключена.")
    return {
        "counts": counts, "integrity_check": physical[0], "foreign_key_errors": foreign_errors,
        "invalid_orders": invalid_orders, "invalid_delivery": invalid_delivery,
        "months": db.execute("SELECT COUNT(DISTINCT substr(purchase_date,1,7)) FROM orders").fetchone()[0],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=PROJECT / "data" / "analytics" / "orders.sqlite3")
    parser.add_argument("--orders", type=int, default=1200)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    if args.orders < 1000:
        parser.error("--orders должно быть не меньше 1000")
    output = args.output.resolve()
    if output == (PROJECT / "data" / "orders.sqlite3").resolve():
        parser.error("Укажите отдельный файл для аналитической базы.")
    if any(path.exists() for path in (output, Path(f"{output}-wal"), Path(f"{output}-shm"))):
        parser.error(f"Файл назначения уже существует: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="analytics-", dir=output.parent) as directory:
        temporary = Path(directory) / "orders.sqlite3"
        with closing(connect(temporary)) as db:
            db.execute("PRAGMA synchronous = NORMAL")
            populate(db, args.orders, args.seed)
            summary = check_integrity(db, args.orders)
            db.execute("PRAGMA journal_mode = DELETE")
        # Publish the complete database without replacing an existing file.
        if os.name == "nt":
            temporary.rename(output)
        else:
            os.link(temporary, output)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(output)


if __name__ == "__main__":
    main()
