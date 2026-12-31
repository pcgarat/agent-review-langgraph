"""Sesiones del analista en Postgres (090 AN5). Son la verdad de cada sesión.

Solo hay una abierta a la vez (D12). Lo garantiza un índice único parcial de la tabla,
no una consulta previa: dos personas pueden pulsar el botón en el mismo instante.
"""

from __future__ import annotations

import copy
import json
import logging
import threading
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any

from agent_review.analyst.model import (
    CHECKING,
    CLOSED_STATES,
    FAILED,
    JUDGING,
    OPEN_STATES,
    PREPARING,
    PUBLISHING,
    QUEUED,
    WORKING,
    AnalystBusy,
    AnalystError,
    AnalystSession,
    SessionRequest,
    Usage,
    new_session_id,
)

logger = logging.getLogger(__name__)

# Empezadas: un reinicio las deja a medias. `en cola` no ha gastado nada y sigue.
STARTED_STATES = (PREPARING, WORKING, CHECKING, JUDGING, PUBLISHING)
_STATES = OPEN_STATES + CLOSED_STATES
_ONE_OPEN_INDEX = "analyst_sessions_una_abierta"
_BUSY = "ya hay una sesión del analista abierta: espera a que acabe o cancélala"


def _check_state(session: AnalystSession) -> None:
    if session.state not in _STATES:
        raise AnalystError(f"estado de sesión desconocido: {session.state!r}")


def _check_closed(state: str) -> None:
    if state not in CLOSED_STATES:
        raise AnalystError(f"{state!r} no es un estado cerrado")


class InMemoryAnalystStore:
    """`AnalystStore` para tests. Devuelve copias: solo `save` cambia lo guardado."""

    def __init__(self) -> None:
        self._items: dict[str, AnalystSession] = {}
        self._lock = threading.Lock()

    def create(self, request: SessionRequest, *, actor: str) -> AnalystSession:
        with self._lock:
            if any(not item.closed for item in self._items.values()):
                raise AnalystBusy(_BUSY)
            session = AnalystSession(id=new_session_id(), request=request, actor=actor)
            self._items[session.id] = session
            return copy.deepcopy(session)

    def get(self, session_id: str) -> AnalystSession | None:
        with self._lock:
            return copy.deepcopy(self._items.get(session_id))

    def list_sessions(self, *, limit: int = 50) -> list[AnalystSession]:
        with self._lock:
            # El orden de alta desempata dos sesiones del mismo microsegundo.
            newest = sorted(
                reversed(self._items.values()), key=lambda item: item.created_at, reverse=True
            )
            return copy.deepcopy(newest[: max(limit, 0)])

    def active(self) -> AnalystSession | None:
        with self._lock:
            found = next((item for item in self._items.values() if not item.closed), None)
            return copy.deepcopy(found)

    def save(self, session: AnalystSession) -> None:
        _check_state(session)
        with self._lock:
            current = self._items.get(session.id)
            if current is None:
                raise AnalystError(f"no existe la sesión {session.id}")
            if not session.closed and any(
                not item.closed for item in self._items.values() if item.id != session.id
            ):
                raise AnalystBusy(_BUSY)
            changed = copy.deepcopy(session)
            changed.request = current.request
            changed.actor = current.actor
            changed.created_at = current.created_at
            changed.judge_calls = current.judge_calls
            self._items[session.id] = changed

    def claim(self, session_id: str) -> AnalystSession | None:
        with self._lock:
            found = self._items.get(session_id)
            if found is None or found.state != QUEUED:
                return None
            found.state = PREPARING
            found.started_at = datetime.now(UTC)
            return copy.deepcopy(found)

    def close_queued(self, session_id: str, *, state: str, error: str) -> AnalystSession | None:
        _check_closed(state)
        with self._lock:
            found = self._items.get(session_id)
            if found is None or found.state != QUEUED:
                return None
            found.state = state
            found.error = error
            found.finished_at = datetime.now(UTC)
            return copy.deepcopy(found)

    def calls_since(self, moment: datetime) -> int:
        with self._lock:
            return sum(
                item.usage.calls + item.judge_calls
                for item in self._items.values()
                if item.created_at >= moment
            )

    def close_open(self, *, reason: str) -> list[str]:
        with self._lock:
            found = [item for item in self._items.values() if item.state in STARTED_STATES]
            for item in found:
                item.state = FAILED
                item.error = reason
                item.finished_at = datetime.now(UTC)
            return [item.id for item in found]


class PostgresAnalystStore:
    """Tabla `analyst_sessions` (migraciones 31, 32 y 40)."""

    def __init__(self, database_url: str, *, timeout: int = 2) -> None:
        self._url = database_url
        self._timeout = timeout

    def ping(self) -> None:
        with self._connect() as conn:
            conn.execute("SELECT 1 FROM analyst_sessions LIMIT 1")

    def create(self, request: SessionRequest, *, actor: str) -> AnalystSession:
        with self._connect() as conn:
            row = conn.execute(
                "INSERT INTO analyst_sessions (id, actor, request) "
                "VALUES (%s, %s, %s::jsonb) RETURNING *",
                (new_session_id(), _clean(actor), _dump(request.to_dict())),
            ).fetchone()
        return _from_row(row)

    def get(self, session_id: str) -> AnalystSession | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM analyst_sessions WHERE id = %s", (session_id,)
            ).fetchone()
        return _from_row(row) if row is not None else None

    def list_sessions(self, *, limit: int = 50) -> list[AnalystSession]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM analyst_sessions ORDER BY created_at DESC LIMIT %s",
                (max(limit, 0),),
            ).fetchall()
        return [_from_row(row) for row in rows]

    def active(self) -> AnalystSession | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM analyst_sessions WHERE state = ANY(%s) LIMIT 1",
                (list(OPEN_STATES),),
            ).fetchone()
        return _from_row(row) if row is not None else None

    def save(self, session: AnalystSession) -> None:
        _check_state(session)
        with self._connect() as conn:
            updated = conn.execute(
                "UPDATE analyst_sessions SET state = %s, started_at = %s, finished_at = %s, "
                "base_sha = %s, head_sha = %s, branch = %s, calls = %s, prompt_tokens = %s, "
                "completion_tokens = %s, title = %s, summary = %s, report = %s, "
                "tried = %s::jsonb, pr_url = %s, protected = %s::jsonb, verdict = %s::jsonb, "
                "applied = %s::jsonb, error = %s "
                "WHERE id = %s",
                (
                    session.state,
                    session.started_at,
                    session.finished_at,
                    _clean(session.base_sha),
                    _clean(session.head_sha),
                    _clean(session.branch),
                    session.usage.calls,
                    session.usage.prompt_tokens,
                    session.usage.completion_tokens,
                    _clean(session.title),
                    _clean(session.summary),
                    _clean(session.report),
                    _dump(session.tried),
                    _clean(session.pr_url),
                    _dump(session.protected),
                    _dump(session.verdict),
                    _dump(session.applied),
                    _clean(session.error),
                    session.id,
                ),
            )
            if updated.rowcount == 0:
                raise AnalystError(f"no existe la sesión {session.id}")

    def claim(self, session_id: str) -> AnalystSession | None:
        with self._connect() as conn:
            row = conn.execute(
                "UPDATE analyst_sessions SET state = %s, started_at = now() "
                "WHERE id = %s AND state = %s RETURNING *",
                (PREPARING, session_id, QUEUED),
            ).fetchone()
        return _from_row(row) if row is not None else None

    def close_queued(self, session_id: str, *, state: str, error: str) -> AnalystSession | None:
        _check_closed(state)
        with self._connect() as conn:
            row = conn.execute(
                "UPDATE analyst_sessions SET state = %s, error = %s, finished_at = now() "
                "WHERE id = %s AND state = %s RETURNING *",
                (state, _clean(error), session_id, QUEUED),
            ).fetchone()
        return _from_row(row) if row is not None else None

    def calls_since(self, moment: datetime) -> int:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT coalesce(sum(calls + judge_calls), 0) AS n FROM analyst_sessions "
                "WHERE created_at >= %s",
                (moment,),
            ).fetchone()
        return int(row["n"])

    def close_open(self, *, reason: str) -> list[str]:
        with self._connect() as conn:
            rows = conn.execute(
                "UPDATE analyst_sessions SET state = %s, error = %s, finished_at = now() "
                "WHERE state = ANY(%s) RETURNING id",
                (FAILED, _clean(reason), list(STARTED_STATES)),
            ).fetchall()
        return [str(row["id"]) for row in rows]

    @contextmanager
    def _connect(self) -> Iterator[Any]:
        """Una conexión por operación. Todo fallo de la base sale como `AnalystError`.

        El motivo no copia el texto de psycopg, que lleva el host y el usuario: esto se
        enseña en la sesión. El detalle va al log.
        """
        import psycopg
        from psycopg.rows import dict_row

        try:
            with psycopg.connect(
                self._url,
                autocommit=True,
                row_factory=dict_row,
                connect_timeout=self._timeout,
                options="-c statement_timeout=10000",
            ) as conn:
                yield conn
        except psycopg.errors.UniqueViolation as exc:
            if exc.diag.constraint_name == _ONE_OPEN_INDEX:
                raise AnalystBusy(_BUSY) from exc
            raise AnalystError("la sesión ya existe: vuelve a lanzarla") from exc
        except psycopg.errors.UndefinedTable as exc:
            raise AnalystError("falta la tabla de sesiones: la base no está migrada") from exc
        except psycopg.OperationalError as exc:
            logger.warning("La base de las sesiones no responde: %s", exc)
            raise AnalystError("la base de datos no responde: la sesión no se guardó") from exc
        except psycopg.Error as exc:
            logger.error("La base rechazó una sesión: %s", exc)
            raise AnalystError("la base de datos rechazó la operación") from exc


def try_analyst_store(database_url: str, *, timeout: int = 1) -> PostgresAnalystStore | None:
    """El almacén si la base responde y la tabla existe. Si no, None."""
    url = database_url.strip()
    if not url:
        return None
    store = PostgresAnalystStore(url, timeout=timeout)
    try:
        store.ping()
    except AnalystError:
        return None
    return store


def _clean(text: str) -> str:
    """Texto que Postgres admite: sin NUL ni sustitutos sueltos.

    Parte lo escribe Claude, y un carácter raro no puede perder la sesión entera.
    """
    return text.replace("\0", "").encode("utf-8", errors="replace").decode("utf-8")


def _scrub(value: Any) -> Any:
    if isinstance(value, str):
        return _clean(value)
    if isinstance(value, Mapping):
        return {_clean(str(key)): _scrub(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_scrub(item) for item in value]
    return value


def _dump(value: object) -> str:
    return json.dumps(_scrub(value), ensure_ascii=False, default=str)


def _from_row(row: Mapping[str, Any]) -> AnalystSession:
    return AnalystSession(
        id=str(row["id"]),
        request=SessionRequest.from_dict(row["request"]),
        actor=str(row["actor"]),
        state=str(row["state"]),
        created_at=row["created_at"],
        started_at=row["started_at"],
        finished_at=row["finished_at"],
        base_sha=str(row["base_sha"]),
        head_sha=str(row["head_sha"]),
        branch=str(row["branch"]),
        usage=Usage(
            calls=int(row["calls"]),
            prompt_tokens=int(row["prompt_tokens"]),
            completion_tokens=int(row["completion_tokens"]),
        ),
        title=str(row["title"]),
        summary=str(row["summary"]),
        report=str(row["report"]),
        tried=[dict(item) for item in row["tried"]],
        pr_url=str(row["pr_url"]),
        protected=[str(item) for item in row["protected"]],
        verdict=dict(row["verdict"]),
        judge_calls=int(row["judge_calls"]),
        applied=dict(row["applied"]),
        error=str(row["error"]),
    )
