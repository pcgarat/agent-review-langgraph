"""Grabaciones candidatas del gold set (083 D4).

Una grabación hecha desde el escritorio no escribe en el repositorio: queda en
Postgres hasta que una persona la hace oficial. El escritorio escribe el
fichero y commitea; `make eval-promover` solo escribe en
`tests/eval/gold/<caso>/`. Mientras tanto sirve para un *replay*. La
memoria es la de los tests.
"""

from __future__ import annotations

import json
import secrets
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Protocol, runtime_checkable

# Candidatas sin promover que se guardan por caso. Una grabación ocupa unos 20 KB.
CANDIDATE_CAP = 20


class RecordingUnavailable(Exception):
    """La base no responde. Una grabación no se pierde en silencio."""


@dataclass
class Candidate:
    id: str
    case_name: str
    recording_name: str
    case_fingerprint: str
    created_at: datetime
    config: dict[str, Any] = field(default_factory=dict)
    model: str = ""
    run_id: str = ""
    content: dict[str, Any] = field(default_factory=dict)
    promoted_at: datetime | None = None

    def summary(self) -> dict[str, object]:
        return {
            "id": self.id,
            "case": self.case_name,
            "recording": self.recording_name,
            "case_fingerprint": self.case_fingerprint,
            "created_at": _stamp(self.created_at),
            "model": self.model,
            "run_id": self.run_id,
            "config": self.config,
            "calls": len(self.content.get("order") or self.content.get("calls") or ()),
            "promoted_at": _stamp(self.promoted_at),
        }

    def dump(self) -> str:
        """Los bytes que se escriben en el caso: los de `Recording.dump()`."""
        return json.dumps(self.content, sort_keys=True, ensure_ascii=False, indent=2) + "\n"


def _stamp(moment: datetime | None) -> str | None:
    if moment is None:
        return None
    return moment.astimezone(UTC).isoformat()


@runtime_checkable
class RecordingStore(Protocol):
    def add(
        self,
        *,
        case_name: str,
        recording_name: str,
        case_fingerprint: str,
        config: Mapping[str, Any],
        model: str,
        content: Mapping[str, Any],
    ) -> str: ...

    def get(self, candidate_id: str) -> Candidate | None: ...

    def list(self, case_name: str | None = None) -> list[Candidate]: ...

    def attach_run(self, candidate_id: str, run_id: str) -> None: ...

    def mark_promoted(self, candidate_id: str) -> None: ...


def _new_id() -> str:
    return "gr-" + secrets.token_hex(4)


class MemoryRecordingStore:
    def __init__(self) -> None:
        self._items: dict[str, Candidate] = {}
        # Dos altas en el mismo microsegundo no se desordenan.
        self._order: dict[str, int] = {}

    def add(
        self,
        *,
        case_name: str,
        recording_name: str,
        case_fingerprint: str,
        config: Mapping[str, Any],
        model: str,
        content: Mapping[str, Any],
    ) -> str:
        candidate = Candidate(
            id=_new_id(),
            case_name=case_name,
            recording_name=recording_name,
            case_fingerprint=case_fingerprint,
            created_at=datetime.now(UTC),
            config=dict(config),
            model=model,
            content=json.loads(json.dumps(dict(content))),
        )
        self._items[candidate.id] = candidate
        self._order[candidate.id] = len(self._order)
        self._prune(case_name)
        return candidate.id

    def get(self, candidate_id: str) -> Candidate | None:
        return self._items.get(candidate_id)

    def list(self, case_name: str | None = None) -> list[Candidate]:
        found = [
            item
            for item in self._items.values()
            if case_name is None or item.case_name == case_name
        ]
        return sorted(found, key=lambda item: (item.created_at, self._order[item.id]), reverse=True)

    def attach_run(self, candidate_id: str, run_id: str) -> None:
        item = self._items.get(candidate_id)
        if item is not None:
            item.run_id = run_id

    def mark_promoted(self, candidate_id: str) -> None:
        item = self._items.get(candidate_id)
        if item is not None and item.promoted_at is None:
            item.promoted_at = datetime.now(UTC)

    def _prune(self, case_name: str) -> None:
        pending = [item for item in self.list(case_name) if item.promoted_at is None]
        for item in pending[CANDIDATE_CAP:]:
            del self._items[item.id]


class PostgresRecordingStore:
    """Tabla `eval_recordings` (migración 27)."""

    def __init__(self, database_url: str, *, timeout: int = 2) -> None:
        self._url = database_url
        self._timeout = timeout

    def ping(self) -> None:
        with self._connect() as conn:
            conn.execute("SELECT 1 FROM eval_recordings LIMIT 1")

    def add(
        self,
        *,
        case_name: str,
        recording_name: str,
        case_fingerprint: str,
        config: Mapping[str, Any],
        model: str,
        content: Mapping[str, Any],
    ) -> str:
        candidate_id = _new_id()
        try:
            with self._connect() as conn, conn.transaction():
                conn.execute(
                    "INSERT INTO eval_recordings "
                    "(id, case_name, recording_name, case_fingerprint, config, model, content) "
                    "VALUES (%s, %s, %s, %s, %s::jsonb, %s, %s::jsonb)",
                    (
                        candidate_id,
                        case_name,
                        recording_name,
                        case_fingerprint,
                        _dump(dict(config)),
                        model,
                        _dump(dict(content)),
                    ),
                )
                conn.execute(
                    "DELETE FROM eval_recordings WHERE id IN ("
                    "SELECT id FROM eval_recordings "
                    "WHERE case_name = %s AND promoted_at IS NULL "
                    "ORDER BY created_at DESC OFFSET %s)",
                    (case_name, CANDIDATE_CAP),
                )
        except RecordingUnavailable:
            raise
        except Exception as exc:
            raise RecordingUnavailable(str(exc)) from exc
        return candidate_id

    def get(self, candidate_id: str) -> Candidate | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM eval_recordings WHERE id = %s", (candidate_id,)
            ).fetchone()
        return _from_row(row) if row is not None else None

    def list(self, case_name: str | None = None) -> list[Candidate]:
        with self._connect() as conn:
            if case_name is None:
                rows = conn.execute(
                    "SELECT * FROM eval_recordings ORDER BY created_at DESC"
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM eval_recordings WHERE case_name = %s ORDER BY created_at DESC",
                    (case_name,),
                ).fetchall()
        return [_from_row(row) for row in rows]

    def attach_run(self, candidate_id: str, run_id: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE eval_recordings SET run_id = %s WHERE id = %s",
                (run_id, candidate_id),
            )

    def mark_promoted(self, candidate_id: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE eval_recordings SET promoted_at = now() "
                "WHERE id = %s AND promoted_at IS NULL",
                (candidate_id,),
            )

    def _connect(self) -> Any:
        import psycopg
        from psycopg.rows import dict_row

        try:
            return psycopg.connect(
                self._url,
                autocommit=True,
                row_factory=dict_row,
                connect_timeout=self._timeout,
                options="-c statement_timeout=10000",
            )
        except Exception as exc:
            raise RecordingUnavailable(str(exc)) from exc


def try_recordings(database_url: str, *, timeout: int = 1) -> PostgresRecordingStore | None:
    """El almacén si la base responde y la tabla existe. Si no, None."""
    url = database_url.strip()
    if not url:
        return None
    store = PostgresRecordingStore(url, timeout=timeout)
    try:
        store.ping()
    except Exception:
        return None
    return store


def _dump(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


def _load_json(value: object) -> object:
    if isinstance(value, str):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return None
    return value


def _from_row(row: Mapping[str, Any]) -> Candidate:
    config = _load_json(row["config"])
    content = _load_json(row["content"])
    return Candidate(
        id=str(row["id"]),
        case_name=str(row["case_name"]),
        recording_name=str(row["recording_name"]),
        case_fingerprint=str(row["case_fingerprint"]),
        created_at=row["created_at"],
        config=config if isinstance(config, dict) else {},
        model=str(row["model"] or ""),
        run_id=str(row["run_id"] or ""),
        content=content if isinstance(content, dict) else {},
        promoted_at=row["promoted_at"],
    )
