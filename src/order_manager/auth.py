"""Учётные записи, сеансы, роли и журнал действий."""

import hashlib
import hmac
import secrets
import sqlite3
from collections.abc import Collection
from datetime import datetime

from .database import write_transaction
from .domain import ValidationError, required
from .requests import REQUESTS_SCHEMA
from .service import OrderService

ROLES = {
    'customer': 'Заказчик',
    'manager': 'Менеджер по продажам',
    'catalog': 'Специалист по справочникам',
    'admin': 'Администратор — руководитель',
    'analyst': 'Аналитик',
}

_ACCOUNTS_SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
 id INTEGER PRIMARY KEY, login TEXT NOT NULL UNIQUE COLLATE NOCASE,
 password_hash TEXT NOT NULL, salt TEXT NOT NULL, full_name TEXT NOT NULL,
 role TEXT NOT NULL CHECK(role IN ('customer','manager','catalog','admin','analyst')),
 customer_id INTEGER UNIQUE REFERENCES customers(id), active INTEGER NOT NULL DEFAULT 1,
 CHECK((role='customer' AND customer_id IS NOT NULL) OR (role!='customer' AND customer_id IS NULL))
);
CREATE TABLE IF NOT EXISTS sessions (
 token TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id)
);
CREATE TABLE IF NOT EXISTS audit (
 id INTEGER PRIMARY KEY, created_at TEXT NOT NULL, actor_id INTEGER REFERENCES users(id),
 action TEXT NOT NULL, detail TEXT NOT NULL
);
"""

SCHEMA = _ACCOUNTS_SCHEMA + REQUESTS_SCHEMA
_PASSWORD_ITERATIONS = 260_000
_ADMIN_ROLES = frozenset({'admin'})
_DEMO_STAFF = {
    'admin': 'Ольга Романова',
    'manager': 'Елена Соколова',
    'catalog': 'Анна Кузнецова',
    'analyst': 'Дмитрий Орлов',
}


class AuthService:
    """Управляет пользователями и проверяет действительность сеанса."""

    def __init__(self, db: sqlite3.Connection):
        self.db = db
        db.executescript(SCHEMA)

    @staticmethod
    def password(password: str, salt: str) -> str:
        return hashlib.pbkdf2_hmac(
            'sha256', password.encode(), bytes.fromhex(salt), _PASSWORD_ITERATIONS,
        ).hex()

    def audit(self, actor: int | None, action: str, detail: str = '') -> None:
        self.db.execute(
            'INSERT INTO audit(created_at, actor_id, action, detail) VALUES (?, ?, ?, ?)',
            (datetime.now().isoformat(timespec='seconds'), actor, action, detail),
        )

    def _insert(
        self, login: str, password: str, full_name: str, role: str, customer_id: int | None = None,
    ) -> int:
        login = required(login, 'Логин').strip()
        if not 3 <= len(login) <= 64 or any(char.isspace() for char in login):
            raise ValidationError('Логин: от 3 до 64 символов без пробелов.')
        if not 8 <= len(password) <= 256:
            raise ValidationError('Пароль: от 8 до 256 символов.')
        if role not in ROLES:
            raise ValidationError('Неизвестная роль.')
        salt = secrets.token_hex(16)
        try:
            return self.db.execute(
                'INSERT INTO users(login, password_hash, salt, full_name, role, customer_id) '
                'VALUES (?, ?, ?, ?, ?, ?)',
                (login, self.password(password, salt), salt,
                 required(full_name, 'Имя пользователя'), role, customer_id),
            ).lastrowid
        except sqlite3.IntegrityError:
            raise ValidationError('Логин уже занят или организация уже имеет учётную запись.') from None

    def needs_setup(self) -> bool:
        return not self.db.execute('SELECT 1 FROM users LIMIT 1').fetchone()

    def bootstrap(self, login: str, password: str, full_name: str) -> None:
        with write_transaction(self.db):
            if not self.needs_setup():
                raise ValidationError('Администратор уже создан.')
            user_id = self._insert(login, password, full_name, 'admin')
            self.audit(user_id, 'Создан первый администратор')

    def register(
        self, login: str, password: str, name: str, address: str, phone: str, contact: str,
    ) -> int:
        with write_transaction(self.db):
            values = self._customer_values(name, address, phone, contact)
            customer_id = self.db.execute(
                'INSERT INTO customers(name, address, phone, contact) VALUES (?, ?, ?, ?)', values,
            ).lastrowid
            user_id = self._insert(login, password, contact, 'customer', customer_id)
            self.audit(user_id, 'Регистрация заказчика', name)
            return user_id

    @staticmethod
    def _customer_values(name: str, address: str, phone: str, contact: str) -> list[str]:
        values = [required(value, label) for value, label in (
            (name, 'Наименование'), (address, 'Адрес'),
            (phone, 'Телефон'), (contact, 'Контактное лицо'),
        )]
        digits = sum(char.isdigit() for char in phone)
        valid_characters = '+()- .0123456789'
        if not 5 <= digits <= 20 or any(char not in valid_characters for char in phone):
            raise ValidationError('Проверьте телефон: от 5 до 20 цифр.')
        return values

    def login(self, login: str, password: str) -> str:
        user = self.db.execute(
            'SELECT * FROM users WHERE login=? COLLATE NOCASE', (login.strip(),),
        ).fetchone()
        # Вычисление хеша выполняется и для отсутствующего пользователя.
        password_hash = self.password(password, user['salt'] if user else '00' * 16)
        if not user or not user['active'] or not hmac.compare_digest(password_hash, user['password_hash']):
            raise ValidationError('Неверный логин или пароль либо учётная запись заблокирована.')
        token = secrets.token_urlsafe(32)
        with self.db:
            self.db.execute('INSERT INTO sessions VALUES (?, ?)', (token, user['id']))
            self.audit(user['id'], 'Вход в систему')
        return token

    def user(self, token: str, roles: Collection[str] | None = None) -> dict:
        row = self.db.execute(
            'SELECT u.id, u.login, u.full_name, u.role, u.customer_id, u.active '
            'FROM users u JOIN sessions s ON s.user_id=u.id WHERE s.token=? AND u.active=1',
            (token,),
        ).fetchone()
        if not row:
            raise ValidationError('Сеанс завершён. Войдите в систему заново.')
        if roles and row['role'] not in roles:
            raise ValidationError('Недостаточно прав для этого действия.')
        return dict(row)

    def logout(self, token: str) -> None:
        with self.db:
            self.db.execute('DELETE FROM sessions WHERE token=?', (token,))

    def users(self, token: str) -> list[dict]:
        self.user(token, _ADMIN_ROLES)
        return [dict(row) for row in self.db.execute(
            'SELECT id, login, full_name, role, active FROM users ORDER BY id',
        )]

    def create_staff(self, token: str, login: str, password: str, full_name: str, role: str) -> int:
        actor = self.user(token, _ADMIN_ROLES)
        if role == 'customer':
            raise ValidationError('Заказчик создаёт учётную запись через регистрацию.')
        with self.db:
            user_id = self._insert(login, password, full_name, role)
            self.audit(actor['id'], 'Создан сотрудник', login)
            return user_id

    def update_access(self, token: str, uid: int, role: str, active: bool) -> None:
        actor = self.user(token, _ADMIN_ROLES)
        with write_transaction(self.db):
            target = self.db.execute('SELECT * FROM users WHERE id=?', (uid,)).fetchone()
            if not target or role not in ROLES:
                raise ValidationError('Пользователь или роль не найдены.')
            if (target['role'] == 'customer') != (role == 'customer'):
                raise ValidationError('Учётную запись заказчика нельзя превратить в сотрудника и наоборот.')
            if target['role'] == 'admin' and (role != 'admin' or not active):
                active_admins = self.db.execute(
                    "SELECT count(*) FROM users WHERE role='admin' AND active=1",
                ).fetchone()[0]
                if active_admins <= 1:
                    raise ValidationError('Нельзя отключить последнего действующего администратора.')
            self.db.execute('UPDATE users SET role=?, active=? WHERE id=?', (role, int(active), uid))
            self.db.execute('DELETE FROM sessions WHERE user_id=?', (uid,))
            self.audit(actor['id'], 'Изменён доступ', f"{target['login']}: {role}, active={bool(active)}")

    def journal(self, token: str) -> list[dict]:
        self.user(token, _ADMIN_ROLES)
        return [dict(row) for row in self.db.execute(
            'SELECT a.*, u.login FROM audit a LEFT JOIN users u '
            'ON u.id=a.actor_id ORDER BY a.id DESC LIMIT 500',
        )]

    def seed_demo(self) -> None:
        if not self.needs_setup():
            return
        OrderService(self.db).seed_demo()
        with self.db:
            for role, full_name in _DEMO_STAFF.items():
                self._insert(role, 'Demo2026!', full_name, role)
            customer_id = self.db.execute('SELECT id FROM customers ORDER BY id LIMIT 1').fetchone()[0]
            self._insert('customer', 'Demo2026!', 'Иван Петров', 'customer', customer_id)
