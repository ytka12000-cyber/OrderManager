"""Ролевой фасад для интерфейса и совместимые импорты учётных записей."""

from collections.abc import Collection
from pathlib import Path

from .auth import AuthService, ROLES, SCHEMA
from .catalog_io import ProductImportPreview, export_products, import_products, prepare_product_import
from .database import write_transaction
from .domain import LineRequest, ValidationError
from .requests import RequestWorkflow
from .service import OrderService

__all__ = ['AuthService', 'RoleService', 'ROLES', 'SCHEMA']

_CATALOG_READERS = frozenset({'customer', 'manager', 'catalog', 'admin'})
_ORDER_READERS = frozenset({'customer', 'manager', 'admin'})
_ORDER_PARTICIPANTS = frozenset({'customer', 'manager'})
_CATALOG_EDITORS = frozenset({'catalog'})
_MANAGERS = frozenset({'manager'})


class RoleService:
    """Единый интерфейс операций для активного сеанса пользователя."""

    def __init__(self, auth: AuthService, token: str):
        self.auth = auth
        self.token = token
        self.core = OrderService(auth.db)
        self._requests = RequestWorkflow(auth, self.core)

    def user(self, roles: Collection[str] | None = None) -> dict:
        return self.auth.user(self.token, roles)

    def rows(self, table: str, active_only: bool = False) -> list[dict]:
        user = self.user(_CATALOG_READERS)
        role = user['role']
        if table == 'customers':
            if role == 'customer':
                return [self.core.get('customers', user['customer_id'], True)]
            if role == 'catalog':
                raise ValidationError('Нет доступа к реквизитам заказчиков.')
        return self.core.rows(table, active_only or role == 'customer')

    def get(self, table: str, record_id: int, active: bool = False) -> dict:
        row = next((row for row in self.rows(table, active) if row['id'] == record_id), None)
        if row is None:
            raise ValidationError('Запись недоступна.')
        return row

    def available_delivery(self, pid: int) -> list[dict]:
        self.user(_CATALOG_READERS)
        return self.core.available_delivery(pid)

    def preview_line(self, line: LineRequest) -> dict:
        self.user(_ORDER_PARTICIPANTS)
        return self.core.preview_line(line)

    @staticmethod
    def _owns_customer_data(user: dict, customer_id: int) -> bool:
        return user['role'] != 'customer' or user['customer_id'] == customer_id

    def quote(self, cid: int, day: str, lines: list[LineRequest]) -> dict:
        user = self.user(_ORDER_PARTICIPANTS)
        if not self._owns_customer_data(user, cid):
            raise ValidationError('Доступен только собственный заказ.')
        return self.core.quote(cid, day, lines)

    def create_order(self, cid: int, day: str, lines: list[LineRequest], expected_quote: dict | None = None) -> int:
        actor = self.user(_MANAGERS)
        with write_transaction(self.auth.db):
            quote = self.core.quote(cid, day, lines)
            if expected_quote is not None and quote != expected_quote:
                raise ValidationError('Данные изменились после расчёта. Проверьте заказ ещё раз.')
            order_id = self.core._write_order(quote)
            self.auth.audit(actor['id'], 'Заказ оформлен с согласия клиента', str(order_id))
            return order_id

    def search_orders(self, text: str = '', start: str = '', end: str = '') -> list[dict]:
        user = self.user(_ORDER_READERS)
        return [
            row for row in self.core.search_orders(text, start, end)
            if self._owns_customer_data(user, row['customer_id'])
        ]

    def order(self, oid: int) -> dict:
        user = self.user(_ORDER_READERS)
        order = self.core.order(oid)
        if not self._owns_customer_data(user, order['customer_id']):
            raise ValidationError('Нет доступа к этому заказу.')
        return order

    def save_customer(self, *args, **kwargs) -> int:
        user = self.user(_ORDER_PARTICIPANTS)
        if user['role'] == 'customer':
            if kwargs.get('record_id') != user['customer_id']:
                raise ValidationError('Нельзя изменять другого заказчика.')
            kwargs['active'] = True
        return self.core.save_customer(*args, **kwargs)

    def save_product(self, *args, **kw) -> int:
        self.user(_CATALOG_EDITORS)
        return self.core.save_product(*args, **kw)

    def save_method(self, *args, **kw) -> int:
        self.user(_CATALOG_EDITORS)
        return self.core.save_method(*args, **kw)

    def save_tariff(self, *args, **kw) -> int:
        self.user(_CATALOG_EDITORS)
        return self.core.save_tariff(*args, **kw)

    def export_product_catalog(self, path: Path | str) -> int:
        self.user(_CATALOG_EDITORS)
        return export_products(self.core, path)

    def import_product_catalog(self, path: Path | str) -> tuple[int, int]:
        self.user(_CATALOG_EDITORS)
        return import_products(self.core, path)

    def preview_product_catalog(self, path: Path | str) -> ProductImportPreview:
        self.user(_CATALOG_EDITORS)
        return prepare_product_import(path)

    def apply_product_catalog(self, preview: ProductImportPreview) -> tuple[int, int]:
        self.user(_CATALOG_EDITORS)
        return self.core.add_missing_products(preview.products)

    def submit_request(self, day: str, lines: list[LineRequest]) -> int:
        return self._requests.submit(self.token, day, lines)

    def requests(self) -> list[dict]:
        return self._requests.list_visible(self.token)

    def request(self, rid: int) -> dict:
        return self._requests.get(self.token, rid)

    def agree_request(self, rid: int, lines: list[LineRequest]) -> None:
        self._requests.agree(self.token, rid, lines)

    def reject_request(self, rid: int) -> None:
        self._requests.reject(self.token, rid)

    def confirm_request(self, rid: int, shown_quote: dict) -> int:
        return self._requests.confirm(self.token, rid, shown_quote)
