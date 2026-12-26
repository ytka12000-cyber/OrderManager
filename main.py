"""Запуск из исходников без установки пакета."""

import sys
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT_DIR / "src"))

from order_manager.__main__ import main


if __name__ == "__main__":
    raise SystemExit(main(default_data_dir=PROJECT_DIR / "data"))
