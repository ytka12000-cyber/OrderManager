"""Подбор доступных заявок и атомарные переходы между их состояниями."""

import json
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import asdict
from datetime import datetime
from typing import TYPE_CHECKING

from .database import write_transaction
from .domain import LineRequest, ValidationError
from .service import OrderService

if TYPE_CHECKING:
    from .auth import AuthService

REQUESTS_SCHEMA = """CREATE TABLE IF NOT EXISTS requests (
 id INTEGER PRIMARY KEY, customer_id INTEGER NOT NULL REFERENCES customers(id),
 day TEXT NOT NULL, lines_json TEXT NOT NULL, quote_json TEXT NOT NULL,
 status TEXT NOT NULL CHECK(status IN ('Новая','Согласована','Завершена','Отклонена')),
 order_id INTEGER REFERENCES orders(id), created_at TEXT NOT NULL
);
"""

_NEW = 'Новая'
_AGREED = 'Согласована'
_COMPLETED = 'Завершена'
_REJECTED = 'Отклонена'
_EDITABLE = frozenset({_NEW, _AGREED})
_CONFIRMABLE = frozenset({_AGREED})
_MANAGERS = frozenset({'manager'})
_PARTICIPANTS = frozenset({'customer', 'manager'})
_CUSTOMERS = frozenset({'customer'})

_VISIBLE_REQUESTS = """
SELECT r.*, c.name FROM requests r JOIN customers c ON c.id=r.customer_id
WHERE (? != 'customer' OR r.customer_id=?)
"""


def _encode_lines(lines: Sequence[LineRequest]) -> str:
    return json.dumps([asdict(line) for line in lines])


class RequestWorkflow:
    """Обрабатывает заявки в рамках прав текущего сеанса."""

    def __init__(self, auth: 'AuthService', orders: OrderService):
        self.auth = auth
        self.orders = orders
        self.db = auth.db

    def submit(self, token: str, day: str, lines: list[LineRequest]) -> int:
        user = self.auth.user(token, _CUSTOMERS)
        quote = self.orders.quote(user['customer_id'], day, lines)
        with self.db:
            request_id = self.db.execute(
                'INSERT INTO requests(customer_id, day, lines_json, quote_json, status, created_at) '
                'VALUES (?, ?, ?, ?, ?, ?)',
                (user['customer_id'], quote['purchase_date'], _encode_lines(lines), json.dumps(quote),
                 _NEW, datetime.now().isoformat(timespec='seconds')),
            ).lastrowid
            self.auth.audit(user['id'], 'Отправлена заявка', str(request_id))
        return request_id

    def list_visible(self, token: str) -> list[dict]:
        user = self.auth.user(token, _PARTICIPANTS)
        rows = self.db.execute(
            _VISIBLE_REQUESTS + ' ORDER BY r.id DESC', (user['role'], user['customer_id']),
        )
        return [dict(row) for row in rows]

    def get(self, token: str, request_id: int) -> dict:
        return self._get_visible(self.auth.user(token, _PARTICIPANTS), request_id)

    def _get_visible(self, user: dict, request_id: int) -> dict:
        row = self.db.execute(
            _VISIBLE_REQUESTS + ' AND r.id=?', (user['role'], user['customer_id'], request_id),
        ).fetchone()
        if row is None or row['id'] != request_id:
            raise ValidationError('Заявка недоступна.')
        return dict(row)

    @contextmanager
    def _update(
        self,
        token: str,
        request_id: int,
        roles: frozenset[str],
        allowed_statuses: frozenset[str],
        invalid_status_message: str,
    ) -> Iterator[tuple[dict, dict]]:
        with write_transaction(self.db):
            user = self.auth.user(token, roles)
            request = self._get_visible(user, request_id)
            if request['status'] not in allowed_statuses:
                raise ValidationError(invalid_status_message)
            yield user, request

    def agree(self, token: str, request_id: int, lines: list[LineRequest]) -> None:
        with self._update(token, request_id, _MANAGERS, _EDITABLE, 'Заявка уже закрыта.') as (user, request):
            quote = self.orders.quote(request['customer_id'], request['day'], lines)
            self.db.execute(
                'UPDATE requests SET lines_json=?, quote_json=?, status=? WHERE id=?',
                (_encode_lines(lines), json.dumps(quote), _AGREED, request_id),
            )
            self.auth.audit(user['id'], 'Согласованы условия заявки', str(request_id))

    def reject(self, token: str, request_id: int) -> None:
        with self._update(token, request_id, _MANAGERS, _EDITABLE, 'Заявка уже закрыта.') as (user, _):
            self.db.execute('UPDATE requests SET status=? WHERE id=?', (_REJECTED, request_id))
            self.auth.audit(user['id'], 'Отклонена заявка', str(request_id))

    def confirm(self, token: str, request_id: int, shown_quote: dict) -> int:
        with self._update(
            token, request_id, _PARTICIPANTS, _CONFIRMABLE,
            'Можно подтвердить только согласованную заявку.',
        ) as (user, request):
            agreed_quote = json.loads(request['quote_json'])
            if shown_quote != agreed_quote:
                raise ValidationError('Менеджер изменил условия. Откройте заявку и проверьте их заново.')
            lines = [LineRequest(**line) for line in json.loads(request['lines_json'])]
            current_quote = self.orders.quote(request['customer_id'], request['day'], lines)
            if current_quote != agreed_quote:
                raise ValidationError('Данные изменились. Попросите менеджера согласовать заявку заново.')

            order_id = self.orders._write_order(current_quote)
            self.db.execute(
                'UPDATE requests SET status=?, order_id=? WHERE id=?', (_COMPLETED, order_id, request_id),
            )
            self.auth.audit(user['id'], 'Подтверждена заявка', str(request_id))
            return order_id
