"""Exchange the product directory as a versioned UTF-8 JSON document."""

import json
import re
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile

from .domain import MAX_MONEY_CENTS, ValidationError, money, money_input
from .service import OrderService, product_values


FORMAT = "order-manager-products"
VERSION = 1
MAX_BYTES = 8 * 1024 * 1024
TEXT_FIELDS = ("name", "description", "unit")
FLAGS = ("fractional", "delivery_allowed", "active")
FIELDS = {*TEXT_FIELDS, *FLAGS, "price_cents"}
_TEXT_FLAGS = {"да": True, "нет": False, "true": True, "false": False}
_RUBLES_TEXT = re.compile(r"[0-9]{1,9}(?:[.,][0-9]{1,2})?")


def export_products(service: OrderService, path: Path | str) -> int:
    """Write a complete product file, replacing the destination after a successful write."""
    path = Path(path)
    if path.suffix.lower() != ".json":
        raise ValidationError("Для выгрузки выберите файл с расширением .json.")
    rows = service.rows("products")
    products = [
        {**{field: row[field] for field in (*TEXT_FIELDS, "price_cents")},
         **{field: bool(row[field]) for field in FLAGS}}
        for row in reversed(rows)
    ]
    payload = {"format": FORMAT, "version": VERSION, "products": products}
    data = (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    if len(data) > MAX_BYTES:
        raise ValidationError("Справочник превышает допустимый размер файла 8 МиБ.")
    temporary = None
    try:
        with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(data)
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return len(products)


def _unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValidationError(f"Ключ «{key}» повторяется в JSON.")
        result[key] = value
    return result


def _validate_product(raw: object) -> dict:
    if not isinstance(raw, dict) or raw.keys() != FIELDS:
        raise ValidationError("Неверный набор полей товара.")
    for field in TEXT_FIELDS:
        if not isinstance(raw[field], str):
            raise ValidationError(f"Поле «{field}» должно быть строкой.")
        try:
            raw[field].encode("utf-8")
        except UnicodeError:
            raise ValidationError(f"Поле «{field}» содержит некорректный символ.") from None
    for field in FLAGS:
        if type(raw[field]) is not bool:
            raise ValidationError(f"Поле «{field}» должно быть true или false.")
    cents = raw["price_cents"]
    if type(cents) is not int or not 0 <= cents <= MAX_MONEY_CENTS:
        raise ValidationError("Цена должна быть целым числом от 0 до 99 999 999 999 копеек.")
    return product_values(raw["name"], raw["description"], raw["unit"], raw["fractional"],
                          money_input(cents), raw["delivery_allowed"], raw["active"])


def _read_products(path: Path | str) -> list:
    with Path(path).open("rb") as stream:
        data = stream.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValidationError("Файл превышает допустимый размер 8 МиБ.")
    try:
        payload = json.loads(data.decode("utf-8-sig"), object_pairs_hook=_unique_keys)
    except ValidationError:
        raise
    except (ValueError, RecursionError):
        raise ValidationError("Файл должен содержать корректный JSON в кодировке UTF-8.") from None
    if (
        not isinstance(payload, dict)
        or payload.keys() != {"format", "version", "products"}
        or payload["format"] != FORMAT
        or type(payload["version"]) is not int
        or payload["version"] != VERSION
        or not isinstance(payload["products"], list)
    ):
        raise ValidationError("Формат или версия файла справочника не поддерживается.")
    return payload["products"]


@dataclass(frozen=True)
class ProductImportPreview:
    products: tuple[dict, ...]
    changes: tuple[str, ...]


def _normalize_product(raw: object, changes: list[str], number: int) -> dict:
    if not isinstance(raw, dict):
        raise ValidationError("Ожидается запись товара.")

    row = raw.copy()
    for field in TEXT_FIELDS:
        value = row.get(field)
        if isinstance(value, str) and value != value.strip():
            row[field] = value.strip()
            changes.append(f"Товар №{number}, {field}: удалены крайние пробелы.")

    for field in FLAGS:
        value = row.get(field)
        if not isinstance(value, str):
            continue
        flag = _TEXT_FLAGS.get(value.strip().casefold())
        if flag is not None:
            row[field] = flag
            changes.append(f"Товар №{number}, {field}: {value!r} → {str(flag).lower()}.")

    if "price_rubles" in row and "price_cents" not in row:
        value = row.pop("price_rubles")
        if not isinstance(value, str) or not _RUBLES_TEXT.fullmatch(value.strip()):
            raise ValidationError("Укажите цену в рублях однозначно, например «125,50».")
        cents = money(value, "Цена товара")
        row["price_cents"] = cents
        changes.append(f"Товар №{number}, цена: {value!r} руб. → {cents} коп.")
    return row


def _prepare_import(path: Path | str, *, normalize: bool) -> tuple[list[dict], list[str]]:
    """Read, optionally convert, and validate rows before any database write."""
    products = []
    changes = []
    for number, raw in enumerate(_read_products(path), 1):
        try:
            row = _normalize_product(raw, changes, number) if normalize else raw
            products.append(_validate_product(row))
        except ValidationError as error:
            raise ValidationError(f"Товар №{number}: {error}") from None
    return products, changes


def import_products(service: OrderService, path: Path | str) -> tuple[int, int]:
    """Validate the whole file, then add only products absent from the directory."""
    products, _ = _prepare_import(path, normalize=False)
    return service.add_missing_products(products)


def prepare_product_import(path: Path | str) -> ProductImportPreview:
    """Normalize unambiguous representations; do not write to the database."""
    products, changes = _prepare_import(path, normalize=True)
    return ProductImportPreview(tuple(products), tuple(changes))
