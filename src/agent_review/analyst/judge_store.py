"""El encargo al `juez` y su respuesta, en Postgres (090 AN14).

El `analista` pide y espera; el `juez` recoge, juzga y contesta. Son dos contenedores que
no se hablan: la fila es lo único que comparten. Por aquí no pasa ninguna clave. La
respuesta lleva solo agregados: es la frontera de los casos apartados (D7).

`analyst_factory_passes` guarda las pasadas de referencia, sin la propuesta. Mientras no cambien
el grafo de `main` ni la configuración publicada, medirlas otra vez es pagar dos veces lo mismo.
"""

from __future__ import annotations

import copy
import json
import threading
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import asdict, dataclass, replace
from typing import Any, Protocol, runtime_checkable

from agent_review.analyst.model import AnalystError
from agent_review.analyst.verdict import COUNTS, Verdict

ASKED = "pedido"
JUDGING = "juzgando"
ANSWERED = "hecho"
DROPPED = "cancelado"
_WAITING = (ASKED, JUDGING)

# El modelo del proveedor cambia por debajo: una pasada vieja ya no es «lo de hoy».
REFERENCE_DAYS = 7


@dataclass(frozen=True)
class JudgeRequest:
    session_id: str
    base_sha: str
    head_sha: str
    max_calls: int
    # Nombre de la configuración candidata, si la rama trae varias.
    candidate: str = ""
    protected: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> JudgeRequest:
        return cls(
            session_id=str(raw["session_id"]),
            base_sha=str(raw["base_sha"]),
            head_sha=str(raw["head_sha"]),
            max_calls=int(raw["max_calls"]),
            candidate=str(raw.get("candidate") or ""),
            protected=tuple(str(item) for item in raw.get("protected") or ()),
        )


@dataclass(frozen=True)
class Judgement:
    request: JudgeRequest
    state: str = ASKED
    # Lo que se ve mientras tanto. Nunca nombra un caso apartado.
    progress: str = ""
    # Segundos desde la última señal del `juez`, o desde que se pidió.
    idle_s: float = 0.0
    verdict: Verdict | None = None


@runtime_checkable
class JudgementStore(Protocol):
    def ask(self, request: JudgeRequest) -> None: ...

    def get(self, session_id: str) -> Judgement | None: ...

    def drop(self, session_id: str) -> None:
        """Quien pidió ya no espera. No toca una respuesta."""
        ...

    def drop_all(self) -> list[str]:
        """Retira todos los encargos sin contestar: quien los pidió se ha reiniciado."""
        ...

    def claim(self) -> JudgeRequest | None:
        """El encargo más antiguo, en un solo paso. `None` si no hay."""
        ...

    def beat(self, session_id: str, progress: str) -> bool:
        """Señal de vida. `False` si ya nadie espera la respuesta."""
        ...

    def answer(self, session_id: str, verdict: Verdict) -> None: ...

    def spend(self, session_id: str, calls: int) -> None:
        """Lo gastado hasta ahora en esta sesión. Cuenta aunque nadie espere el veredicto."""
        ...

    def close_started(self, verdict: Verdict) -> list[str]:
        """Contesta lo que otro arranque dejó a medias. No se juzga dos veces."""
        ...

    def reference(self, key: str, case: str) -> list[dict[str, int]]:
        """Las pasadas de referencia guardadas de un caso, si siguen valiendo."""
        ...

    def keep_reference(self, key: str, case: str, passes: Sequence[Mapping[str, int]]) -> None: ...


class InMemoryJudgementStore:
    """Para los tests. El reloj es suyo: `now` se adelanta a mano."""

    def __init__(self) -> None:
        self._items: dict[str, tuple[Judgement, float]] = {}
        self._reference: dict[tuple[str, str], list[dict[str, int]]] = {}
        self._lock = threading.Lock()
        self.now = 0.0
        self.spent: dict[str, int] = {}

    def ask(self, request: JudgeRequest) -> None:
        with self._lock:
            self._items[request.session_id] = (Judgement(request), self.now)

    def get(self, session_id: str) -> Judgement | None:
        with self._lock:
            found = self._items.get(session_id)
            return replace(found[0], idle_s=self.now - found[1]) if found else None

    def drop(self, session_id: str) -> None:
        self._move(session_id, _WAITING, state=DROPPED)

    def drop_all(self) -> list[str]:
        waiting = [key for key, (item, _) in self._items.items() if item.state in _WAITING]
        for key in waiting:
            self.drop(key)
        return waiting

    def claim(self) -> JudgeRequest | None:
        with self._lock:
            for key, (item, _beat) in self._items.items():
                if item.state == ASKED:
                    self._items[key] = (replace(item, state=JUDGING), self.now)
                    return item.request
            return None

    def beat(self, session_id: str, progress: str) -> bool:
        return self._move(session_id, (JUDGING,), progress=progress)

    def answer(self, session_id: str, verdict: Verdict) -> None:
        self._move(session_id, (JUDGING,), state=ANSWERED, verdict=verdict)

    def spend(self, session_id: str, calls: int) -> None:
        self.spent[session_id] = calls

    def close_started(self, verdict: Verdict) -> list[str]:
        started = [key for key, (item, _) in self._items.items() if item.state == JUDGING]
        for key in started:
            self.answer(key, verdict)
        return started

    def reference(self, key: str, case: str) -> list[dict[str, int]]:
        return copy.deepcopy(self._reference.get((key, case), []))

    def keep_reference(self, key: str, case: str, passes: Sequence[Mapping[str, int]]) -> None:
        self._reference[(key, case)] = [dict(item) for item in passes]

    def _move(self, session_id: str, states: tuple[str, ...], **changes: Any) -> bool:
        with self._lock:
            found = self._items.get(session_id)
            if found is None or found[0].state not in states:
                return False
            self._items[session_id] = (replace(found[0], **changes), self.now)
            return True


class PostgresJudgementStore:
    """Tablas `analyst_judgements` y `analyst_factory_passes` (migración 32)."""

    def __init__(self, database_url: str, *, timeout: int = 2) -> None:
        self._url = database_url
        self._timeout = timeout

    def ask(self, request: JudgeRequest) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO analyst_judgements (session_id, request) VALUES (%s, %s::jsonb)",
                (request.session_id, json.dumps(request.to_dict())),
            )

    def get(self, session_id: str) -> Judgement | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT *, extract(epoch FROM now() - beat_at) AS idle "
                "FROM analyst_judgements WHERE session_id = %s",
                (session_id,),
            ).fetchone()
        if row is None:
            return None
        return Judgement(
            request=JudgeRequest.from_dict(row["request"]),
            state=str(row["state"]),
            progress=str(row["progress"]),
            idle_s=float(row["idle"]),
            verdict=Verdict.from_dict(row["verdict"]) if row["verdict"] is not None else None,
        )

    def drop(self, session_id: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE analyst_judgements SET state = %s, finished_at = now() "
                "WHERE session_id = %s AND state = ANY(%s)",
                (DROPPED, session_id, list(_WAITING)),
            )

    def drop_all(self) -> list[str]:
        with self._connect() as conn:
            rows = conn.execute(
                "UPDATE analyst_judgements SET state = %s, finished_at = now() "
                "WHERE state = ANY(%s) RETURNING session_id",
                (DROPPED, list(_WAITING)),
            ).fetchall()
        return [str(row["session_id"]) for row in rows]

    def claim(self) -> JudgeRequest | None:
        with self._connect() as conn:
            row = conn.execute(
                "UPDATE analyst_judgements SET state = %s, beat_at = now() WHERE session_id = ("
                "SELECT session_id FROM analyst_judgements WHERE state = %s "
                "ORDER BY created_at LIMIT 1 FOR UPDATE SKIP LOCKED) RETURNING request",
                (JUDGING, ASKED),
            ).fetchone()
        return JudgeRequest.from_dict(row["request"]) if row is not None else None

    def beat(self, session_id: str, progress: str) -> bool:
        with self._connect() as conn:
            updated = conn.execute(
                "UPDATE analyst_judgements SET progress = %s, beat_at = now() "
                "WHERE session_id = %s AND state = %s",
                (progress, session_id, JUDGING),
            )
            return bool(updated.rowcount)

    def answer(self, session_id: str, verdict: Verdict) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE analyst_judgements SET state = %s, verdict = %s::jsonb, "
                "beat_at = now(), finished_at = now() WHERE session_id = %s AND state = %s",
                (ANSWERED, _dump(verdict), session_id, JUDGING),
            )

    def spend(self, session_id: str, calls: int) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE analyst_sessions SET judge_calls = %s WHERE id = %s",
                (calls, session_id),
            )

    def close_started(self, verdict: Verdict) -> list[str]:
        with self._connect() as conn:
            rows = conn.execute(
                "UPDATE analyst_judgements SET state = %s, verdict = %s::jsonb, "
                "beat_at = now(), finished_at = now() WHERE state = %s RETURNING session_id",
                (ANSWERED, _dump(verdict), JUDGING),
            ).fetchall()
        return [str(row["session_id"]) for row in rows]

    def reference(self, key: str, case: str) -> list[dict[str, int]]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT passes FROM analyst_factory_passes WHERE key = %s AND case_key = %s "
                "AND created_at > now() - make_interval(days => %s)",
                (key, case, REFERENCE_DAYS),
            ).fetchone()
        if row is None:
            return []
        return [{name: int(item[name]) for name in COUNTS} for item in row["passes"]]

    def keep_reference(self, key: str, case: str, passes: Sequence[Mapping[str, int]]) -> None:
        body = json.dumps([{name: int(item[name]) for name in COUNTS} for item in passes])
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO analyst_factory_passes (key, case_key, passes) "
                "VALUES (%s, %s, %s::jsonb) ON CONFLICT (key, case_key) "
                "DO UPDATE SET passes = excluded.passes, created_at = now()",
                (key, case, body),
            )
            conn.execute(
                "DELETE FROM analyst_factory_passes "
                "WHERE created_at < now() - make_interval(days => %s)",
                (REFERENCE_DAYS,),
            )

    @contextmanager
    def _connect(self) -> Iterator[Any]:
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
        except psycopg.Error as exc:
            # Sin el texto de psycopg: lleva el host y el usuario.
            raise AnalystError(
                f"la base de datos no atiende al juez ({type(exc).__name__})"
            ) from exc


def _dump(verdict: Verdict) -> str:
    return json.dumps(verdict.to_dict(), ensure_ascii=False).replace("\\u0000", "")
