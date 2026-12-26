"""Точка входа: python -m order_manager."""

import argparse
import logging
from collections.abc import Sequence
from contextlib import closing
from logging.handlers import RotatingFileHandler
from pathlib import Path

from .database import connect
from .service import OrderService


def main(argv: Sequence[str] | None = None, *, default_data_dir: Path | None = None) -> int:
    parser = argparse.ArgumentParser(description="Ведение оптовых заказов")
    parser.add_argument("--data-dir", type=Path, default=default_data_dir or Path.cwd() / "data",
                        help="Папка базы и журнала")
    parser.add_argument("--demo", action="store_true", help="Заполнить пустую базу демонстрационными данными")
    args = parser.parse_args(argv)
    try:
        args.data_dir.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(args.data_dir / "application.log", maxBytes=1_000_000,
                                      backupCount=2, encoding="utf-8")
        logging.basicConfig(level=logging.INFO, handlers=[handler],
                            format="%(asctime)s %(levelname)s %(message)s")
        import tkinter as tk
        from .portal import Portal

        with closing(connect(args.data_dir / "orders.sqlite3")) as connection:
            root = tk.Tk()
            Portal(root, OrderService(connection), args.data_dir.resolve(), demo=args.demo)
            logging.info("Приложение запущено")
            root.mainloop()
        return 0
    except Exception as error:
        logging.exception("Ошибка запуска")
        print(f"Не удалось запустить приложение: {error}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
