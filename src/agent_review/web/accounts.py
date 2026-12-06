"""Cuentas y sesiones del panel (iniciativa 043).

La contraseña no sale de este módulo: se guarda con `scrypt` y la cookie es el id
de una fila, no el secreto ni el hash. El primer alta solo funciona con la tabla
vacía. Un nombre que no existe y una clave mala tardan lo mismo.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Protocol

USERNAME_RE = re.compile(r"^[a-z0-9_-]{3,32}$")
PASSWORD_MIN = 10
PASSWORD_MAX = 128
SESSION_TTL = timedelta(days=7)
SESSION_MAX_AGE_S = int(SESSION_TTL.total_seconds())
_SCRYPT_N = 2**15
_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_DKLEN = 32
# El límite por defecto de OpenSSL (32 MiB) se queda corto con n=2**15.
_SCRYPT_MAXMEM = 64 * 1024 * 1024
_DUMMY_PASSWORD = "panel-dummy-password"


class AccountRejected(Exception):
    """El alta no se acepta. `status_code` es el HTTP que debe ver el cliente."""

    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


@dataclass(frozen=True)
class User:
    id: int
    username: str
    role: str


class Accounts(Protocol):
    def setup_required(self) -> bool: ...

    def create_first(self, username: object, password: object) -> User: ...

    def authenticate(self, username: str, password: str) -> User | None: ...

    def open_session(self, user: User) -> str: ...

    def resolve(self, session_id: str) -> User | None: ...

    def revoke(self, session_id: str) -> None: ...

    def create_user(self, username: object, password: object, role: object) -> User: ...

    def reset_password(self, username: str, password: str) -> bool: ...

    def close(self) -> None: ...


def _as_dict(row: object) -> dict[str, object] | None:
    """`dict_row` llega como dict. Un tuple no se lee por nombre."""
    if not isinstance(row, dict):
        return None
    return {str(key): value for key, value in row.items()}


def hash_password(password: str) -> str:
    """`scrypt$n$r$p$salt$hash`. Los parámetros viajan en el texto para poder subirlos."""
    salt = secrets.token_bytes(16)
    digest = _scrypt(password, salt)
    return _format_hash(salt, digest)


def _scrypt(
    password: str,
    salt: bytes,
    *,
    n: int = _SCRYPT_N,
    r: int = _SCRYPT_R,
    p: int = _SCRYPT_P,
) -> bytes:
    return hashlib.scrypt(
        password.encode(),
        salt=salt,
        n=n,
        r=r,
        p=p,
        dklen=_SCRYPT_DKLEN,
        maxmem=_SCRYPT_MAXMEM,
    )


def _format_hash(
    salt: bytes,
    digest: bytes,
    *,
    n: int = _SCRYPT_N,
    r: int = _SCRYPT_R,
    p: int = _SCRYPT_P,
) -> str:
    return f"scrypt${n}${r}${p}${salt.hex()}${digest.hex()}"


_DUMMY: list[str] = []


def _ensure_dummy() -> str:
    if _DUMMY:
        return _DUMMY[0]
    with _DUMMY_LOCK:
        if not _DUMMY:
            _DUMMY.append(hash_password(_DUMMY_PASSWORD))
    return _DUMMY[0]


_DUMMY_LOCK = threading.Lock()


def password_matches(password: str, stored: str) -> bool:
    parsed = _parse_hash(stored)
    if parsed is None:
        return False
    n, r, p, salt, expected = parsed
    # Una clave enorme no se hashea: el coste lo pagaría el proceso, no quien acierta.
    material = password if len(password) <= PASSWORD_MAX else _DUMMY_PASSWORD
    digest = _scrypt(material, salt, n=n, r=r, p=p)
    return hmac.compare_digest(digest, expected)


def _parse_hash(stored: str) -> tuple[int, int, int, bytes, bytes] | None:
    parts = stored.split("$")
    if len(parts) != 6 or parts[0] != "scrypt":
        return None
    try:
        n, r, p = (int(parts[1]), int(parts[2]), int(parts[3]))
        salt, digest = bytes.fromhex(parts[4]), bytes.fromhex(parts[5])
    except ValueError:
        return None
    if n < 2 or r < 1 or p < 1 or not salt or not digest:
        return None
    return n, r, p, salt, digest


def normalize_username(value: object) -> str:
    if not isinstance(value, str):
        raise AccountRejected(400, "Falta el usuario o la contraseña")
    username = value.strip().lower()
    if not USERNAME_RE.fullmatch(username):
        raise AccountRejected(
            400,
            "El nombre tiene que tener entre 3 y 32 caracteres: minúsculas, dígitos, _ o -",
        )
    return username


def check_password_shape(value: object) -> str:
    if not isinstance(value, str) or not value:
        raise AccountRejected(400, "Falta el usuario o la contraseña")
    if len(value) < PASSWORD_MIN or len(value) > PASSWORD_MAX:
        raise AccountRejected(
            400, f"La contraseña tiene que tener entre {PASSWORD_MIN} y {PASSWORD_MAX} caracteres"
        )
    return value


def check_role(value: object) -> str:
    if value not in {"lector", "operador"}:
        raise AccountRejected(400, "El rol tiene que ser lector u operador")
    return str(value)


def _login_material(password: object) -> str:
    """Texto que se hashea en un intento de entrada. Vacío o enorme no revela nada."""
    if not isinstance(password, str) or not password or len(password) > PASSWORD_MAX:
        return _DUMMY_PASSWORD
    return password


class MemoryAccounts:
    """Cuentas en el proceso. La usan los tests; el panel en marcha usa Postgres."""

    def __init__(self, *, now: Callable[[], datetime] | None = None) -> None:
        self._now = now or (lambda: datetime.now(UTC))
        self._lock = threading.Lock()
        self._users: dict[str, tuple[int, str, str]] = {}
        self._by_id: dict[int, str] = {}
        self._sessions: dict[str, tuple[int, datetime]] = {}
        self._next = 1

    def setup_required(self) -> bool:
        with self._lock:
            return not self._users

    def create_first(self, username: object, password: object) -> User:
        username = normalize_username(username)
        password = check_password_shape(password)
        with self._lock:
            if self._users:
                raise AccountRejected(409, "Ya hay un usuario")
            return self._insert(username, password, "operador")

    def authenticate(self, username: str, password: str) -> User | None:
        material = _login_material(password)
        key = username.strip().lower() if isinstance(username, str) else ""
        with self._lock:
            row = self._users.get(key)
        if row is None or not USERNAME_RE.fullmatch(key):
            password_matches(material, _ensure_dummy())
            return None
        if not password_matches(material, row[1]):
            return None
        if not isinstance(password, str) or not password or len(password) > PASSWORD_MAX:
            return None
        return User(id=row[0], username=key, role=row[2])

    def open_session(self, user: User) -> str:
        session_id = secrets.token_urlsafe(32)
        expires = self._now() + SESSION_TTL
        with self._lock:
            self._sessions[session_id] = (user.id, expires)
        return session_id

    def resolve(self, session_id: str) -> User | None:
        if not session_id:
            return None
        with self._lock:
            row = self._sessions.get(session_id)
            if row is None:
                return None
            user_id, expires = row
            if expires <= self._now():
                return None
            username = self._by_id.get(user_id)
            if username is None:
                return None
            _id, _stored, role = self._users[username]
        return User(id=user_id, username=username, role=role)

    def revoke(self, session_id: str) -> None:
        with self._lock:
            self._sessions.pop(session_id, None)

    def create_user(self, username: object, password: object, role: object) -> User:
        username = normalize_username(username)
        password = check_password_shape(password)
        role = check_role(role)
        with self._lock:
            if username in self._users:
                raise AccountRejected(409, "Ese nombre ya existe")
            return self._insert(username, password, role)

    def reset_password(self, username: str, password: str) -> bool:
        username = normalize_username(username)
        password = check_password_shape(password)
        stored = hash_password(password)
        with self._lock:
            row = self._users.get(username)
            if row is None:
                return False
            user_id, _old, role = row
            self._users[username] = (user_id, stored, role)
            stale = [sid for sid, (owner, _expires) in self._sessions.items() if owner == user_id]
            for sid in stale:
                del self._sessions[sid]
        return True

    def close(self) -> None:
        return None

    def get(self, username: str) -> User | None:
        with self._lock:
            row = self._users.get(username)
            if row is None:
                return None
            return User(id=row[0], username=username, role=row[2])

    def fork(self) -> MemoryAccounts:
        """Otra instancia con las mismas cuentas y ninguna sesión. No rehace el hash."""
        clone = MemoryAccounts(now=self._now)
        with self._lock:
            clone._users = dict(self._users)
            clone._by_id = dict(self._by_id)
            clone._next = self._next
        return clone

    def _insert(self, username: str, password: str, role: str) -> User:
        user_id = self._next
        self._next += 1
        self._users[username] = (user_id, hash_password(password), role)
        self._by_id[user_id] = username
        return User(id=user_id, username=username, role=role)


class PostgresAccounts:
    """Las mismas operaciones contra `panel_users` y `panel_sessions`."""

    def __init__(self, url: str) -> None:
        from psycopg.rows import dict_row
        from psycopg_pool import ConnectionPool

        self._pool = ConnectionPool(
            url,
            min_size=1,
            max_size=2,
            kwargs={
                "autocommit": True,
                "prepare_threshold": 0,
                "row_factory": dict_row,
                "connect_timeout": 5,
                "options": "-c statement_timeout=5000",
            },
            timeout=5,
            open=True,
        )

    def close(self) -> None:
        self._pool.close()

    def setup_required(self) -> bool:
        with self._pool.connection() as conn:
            row = conn.execute("SELECT 1 FROM panel_users LIMIT 1").fetchone()
        return row is None

    def create_first(self, username: object, password: object) -> User:
        username = normalize_username(username)
        password = check_password_shape(password)
        with self._pool.connection() as conn, conn.transaction():
            conn.execute("LOCK TABLE panel_users IN EXCLUSIVE MODE")
            if conn.execute("SELECT 1 FROM panel_users LIMIT 1").fetchone() is not None:
                raise AccountRejected(409, "Ya hay un usuario")
            return self._insert(conn, username, password, "operador")

    def authenticate(self, username: str, password: str) -> User | None:
        material = _login_material(password)
        key = username.strip().lower() if isinstance(username, str) else ""
        stored = _ensure_dummy()
        user: User | None = None
        if USERNAME_RE.fullmatch(key):
            with self._pool.connection() as conn:
                row = conn.execute(
                    "SELECT id, username, password_hash, role FROM panel_users WHERE username = %s",
                    (key,),
                ).fetchone()
            found = _as_dict(row)
            if found is not None:
                stored = str(found["password_hash"])
                user = User(
                    id=int(str(found["id"])),
                    username=str(found["username"]),
                    role=str(found["role"]),
                )
        if not password_matches(material, stored) or user is None:
            return None
        if not isinstance(password, str) or not password or len(password) > PASSWORD_MAX:
            return None
        return user

    def open_session(self, user: User) -> str:
        session_id = secrets.token_urlsafe(32)
        with self._pool.connection() as conn:
            conn.execute(
                "INSERT INTO panel_sessions (id, user_id, created_at, expires_at) "
                "VALUES (%s, %s, now(), now() + %s)",
                (session_id, user.id, SESSION_TTL),
            )
        return session_id

    def resolve(self, session_id: str) -> User | None:
        if not session_id:
            return None
        with self._pool.connection() as conn:
            row = conn.execute(
                "SELECT u.id, u.username, u.role FROM panel_sessions s "
                "JOIN panel_users u ON u.id = s.user_id "
                "WHERE s.id = %s AND s.expires_at > now()",
                (session_id,),
            ).fetchone()
        found = _as_dict(row)
        if found is None:
            return None
        return User(
            id=int(str(found["id"])),
            username=str(found["username"]),
            role=str(found["role"]),
        )

    def revoke(self, session_id: str) -> None:
        if not session_id:
            return
        with self._pool.connection() as conn:
            conn.execute("DELETE FROM panel_sessions WHERE id = %s", (session_id,))

    def create_user(self, username: object, password: object, role: object) -> User:
        username = normalize_username(username)
        password = check_password_shape(password)
        role = check_role(role)
        from psycopg.errors import UniqueViolation

        try:
            with self._pool.connection() as conn, conn.transaction():
                return self._insert(conn, username, password, role)
        except UniqueViolation as exc:
            raise AccountRejected(409, "Ese nombre ya existe") from exc

    def reset_password(self, username: str, password: str) -> bool:
        username = normalize_username(username)
        password = check_password_shape(password)
        with self._pool.connection() as conn, conn.transaction():
            row = conn.execute(
                "UPDATE panel_users SET password_hash = %s WHERE username = %s RETURNING id",
                (hash_password(password), username),
            ).fetchone()
            found = _as_dict(row)
            if found is None:
                return False
            conn.execute("DELETE FROM panel_sessions WHERE user_id = %s", (found["id"],))
        return True

    def _insert(self, conn: object, username: str, password: str, role: str) -> User:
        row = conn.execute(  # type: ignore[attr-defined]
            "INSERT INTO panel_users (username, password_hash, role, created_at) "
            "VALUES (%s, %s, %s, now()) RETURNING id, username, role",
            (username, hash_password(password), role),
        ).fetchone()
        return User(id=int(row["id"]), username=str(row["username"]), role=str(row["role"]))
