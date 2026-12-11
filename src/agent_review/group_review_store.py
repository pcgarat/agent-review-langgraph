"""Resultados de un par persona × grupo (060 D10).

La clave es repo, PR, hash del diff del grupo, persona, huella del prompt y
modelo. Un par cuya clave está no vuelve a llamar al modelo.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Any, Protocol

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class GroupKey:
    repo: str
    pr_id: int
    diff_hash: str
    persona: str
    prompt_fingerprint: str
    model: str


class GroupReviewStore(Protocol):
    def get(self, key: GroupKey) -> list[dict[str, Any]] | None: ...

    def put(self, key: GroupKey, findings: list[dict[str, Any]]) -> None: ...


class MemoryGroupReviewStore:
    def __init__(self) -> None:
        self._rows: dict[GroupKey, list[dict[str, Any]]] = {}

    def get(self, key: GroupKey) -> list[dict[str, Any]] | None:
        found = self._rows.get(key)
        return None if found is None else [dict(item) for item in found]

    def put(self, key: GroupKey, findings: list[dict[str, Any]]) -> None:
        self._rows[key] = [dict(item) for item in findings]


class PostgresGroupReviewStore:
    """Tabla `group_reviews` (migración 21). Un fallo de lectura no tumba la review."""

    def __init__(self, database_url: str) -> None:
        self._url = database_url

    def get(self, key: GroupKey) -> list[dict[str, Any]] | None:
        try:
            with self._connect() as conn:
                row = conn.execute(
                    "SELECT findings FROM group_reviews WHERE repo = %s AND pr_id = %s "
                    "AND diff_hash = %s AND persona = %s AND prompt_fingerprint = %s "
                    "AND model = %s",
                    (
                        key.repo,
                        key.pr_id,
                        key.diff_hash,
                        key.persona,
                        key.prompt_fingerprint,
                        key.model,
                    ),
                ).fetchone()
        except Exception:
            logger.exception("No se pudo leer el resultado guardado de %s", key.persona)
            return None
        if row is None:
            return None
        raw = row["findings"]
        if isinstance(raw, str):
            raw = json.loads(raw)
        if not isinstance(raw, list):
            return None
        return [item for item in raw if isinstance(item, dict)]

    def put(self, key: GroupKey, findings: list[dict[str, Any]]) -> None:
        payload = json.dumps(findings)
        try:
            with self._connect() as conn:
                conn.execute(
                    "INSERT INTO group_reviews "
                    "(repo, pr_id, diff_hash, persona, prompt_fingerprint, model, findings) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb) "
                    "ON CONFLICT (repo, pr_id, diff_hash, persona, prompt_fingerprint, model) "
                    "DO UPDATE SET findings = EXCLUDED.findings",
                    (
                        key.repo,
                        key.pr_id,
                        key.diff_hash,
                        key.persona,
                        key.prompt_fingerprint,
                        key.model,
                        payload,
                    ),
                )
        except Exception:
            logger.exception("No se pudo guardar el resultado de %s", key.persona)

    def _connect(self) -> Any:
        import psycopg
        from psycopg.rows import dict_row

        return psycopg.connect(self._url, autocommit=True, row_factory=dict_row)
