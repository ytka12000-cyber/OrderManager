"""Проверки и денежные расчёты без зависимости от интерфейса и базы."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import re


_MAX_TEXT_LENGTH = 2_000
_CENTS_PER_RUBLE = 100
_QUANTITY_SCALE = 1_000
MAX_MONEY_CENTS = 99_999_999_999
_MAX_MONEY = Decimal(f"{MAX_MONEY_CENTS}e-2")
_MAX_QUANTITY = Decimal("1000000")
_PURCHASE_DATE_PATTERN = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_PURCHASE_DATE_ERROR = "Дата покупки должна иметь формат ГГГГ-ММ-ДД."


class ValidationError(ValueError):
    """Данные пользователя нарушают правила предметной области."""


def required(value: str, label: str) -> str:
    value = str(value).strip()
    if not value:
        raise ValidationError(f"Заполните поле «{label}».")
    if len(value) > _MAX_TEXT_LENGTH:
        raise ValidationError(f"Поле «{label}» не должно превышать {_MAX_TEXT_LENGTH} символов.")
    return value


def decimal_value(value: str, label: str) -> Decimal:
    try:
        result = Decimal(str(value).strip().replace(",", "."))
    except InvalidOperation:
        raise ValidationError(f"«{label}»: введите число.") from None
    if not result.is_finite():
        raise ValidationError(f"«{label}»: введите конечное число.")
    return result


def _scaled_integer(number: Decimal, scale: int, error: str) -> Decimal:
    """Convert to integral scaled units, rejecting excess fractional places."""
    scaled = number * scale
    if scaled != scaled.to_integral_value():
        raise ValidationError(error)
    return scaled


def money(value: str, label: str = "Сумма") -> int:
    """Преобразует рубли в целые копейки, не округляя ошибочный ввод."""
    number = decimal_value(value, label)
    if number < 0 or number > _MAX_MONEY:
        raise ValidationError(f"«{label}»: допустима сумма от 0 до 999 999 999,99.")
    cents = _scaled_integer(
        number, _CENTS_PER_RUBLE, f"«{label}»: укажите не более двух знаков после запятой."
    )
    return int(cents)


def quantity(value: str, fractional: bool) -> Decimal:
    number = decimal_value(value, "Количество")
    if number <= 0 or number > _MAX_QUANTITY:
        raise ValidationError("Количество должно быть больше 0 и не больше 1 000 000.")
    _scaled_integer(number, _QUANTITY_SCALE, "Количество: допустимо не более трёх знаков после запятой.")
    if not fractional and number != number.to_integral_value():
        raise ValidationError("Для этого товара требуется целое количество.")
    return number


def purchase_date(value: str) -> str:
    value = value.strip()
    if not _PURCHASE_DATE_PATTERN.fullmatch(value):
        raise ValidationError(_PURCHASE_DATE_ERROR)
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        raise ValidationError(_PURCHASE_DATE_ERROR) from None
    return parsed.isoformat()


def amount(price_cents: int, count: Decimal) -> int:
    return int((price_cents * count).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def rub(cents: int) -> str:
    return f"{Decimal(cents) / _CENTS_PER_RUBLE:,.2f}".replace(",", " ").replace(".", ",") + " ₽"


def money_input(cents: int) -> str:
    return format(Decimal(cents) / _CENTS_PER_RUBLE, ".2f")


@dataclass(frozen=True)
class LineRequest:
    product_id: int
    quantity: str
    method_id: int | None = None
    delivery_cost: str = "0"
