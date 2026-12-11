"""Resultados de un par persona × grupo (060 D10).

La clave es repo, PR, hash del diff del grupo, persona, huella del prompt y
modelo. Un par cuya clave está no vuelve a llamar al modelo.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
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


@dataclass(frozen=True)
class StoredGroup:
    """Hallazgos de un par y lo que ese par dejó sin leer.

    Un acierto no es «el grupo está revisado» si `skipped` no está vacío: el
    push siguiente restaura esos saltos en la cobertura.
    """

    findings: list[dict[str, Any]]
    skipped: dict[str, str] = field(default_factory=dict)
    budget_exhausted: bool = False


class GroupReviewStore(Protocol):
    def get(self, key: GroupKey) -> StoredGroup | None: ...

    def put(
        self,
        key: GroupKey,
        findings: list[dict[str, Any]],
        *,
        skipped: dict[str, str] | None = None,
        budget_exhausted: bool = False,
    ) -> None: ...


class MemoryGroupReviewStore:
    def __init__(self) -> None:
        self._rows: dict[GroupKey, StoredGroup] = {}

    def get(self, key: GroupKey) -> StoredGroup | None:
        found = self._rows.get(key)
        if found is None:
            return None
        return StoredGroup(
            findings=[dict(item) for item in found.findings],
            skipped=dict(found.skipped),
            budget_exhausted=found.budget_exhausted,
        )

    def put(
        self,
        key: GroupKey,
        findings: list[dict[str, Any]],
        *,
        skipped: dict[str, str] | None = None,
        budget_exhausted: bool = False,
    ) -> None:
        self._rows[key] = StoredGroup(
            findings=[dict(item) for item in findings],
            skipped=dict(skipped or {}),
            budget_exhausted=budget_exhausted,
        )


class PostgresGroupReviewStore:
    """Tabla `group_reviews` (migración 21). Un fallo de lectura no tumba la review."""

    def __init__(self, database_url: str) -> None:
        self._url = database_url

    def get(self, key: GroupKey) -> StoredGroup | None:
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
            try:
                raw = json.loads(raw)
            except json.JSONDecodeError:
                return None
        return _stored_from_json(raw)

    def put(
        self,
        key: GroupKey,
        findings: list[dict[str, Any]],
        *,
        skipped: dict[str, str] | None = None,
        budget_exhausted: bool = False,
    ) -> None:
        payload = json.dumps(
            {
                "findings": findings,
                "skipped": skipped or {},
                "budget_exhausted": budget_exhausted,
            }
        )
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

        return psycopg.connect(
            self._url,
            autocommit=True,
            row_factory=dict_row,
            connect_timeout=10,
            options="-c statement_timeout=10000",
        )


def _stored_from_json(raw: object) -> StoredGroup | None:
    """Una fila antigua es una lista de hallazgos. Una nueva, el documento."""
    if isinstance(raw, list):
        return StoredGroup(findings=[item for item in raw if isinstance(item, dict)])
    if not isinstance(raw, dict):
        return None
    findings = raw.get("findings")
    if not isinstance(findings, list):
        return None
    skipped_raw = raw.get("skipped")
    skipped = (
        {str(path): str(reason) for path, reason in skipped_raw.items()}
        if isinstance(skipped_raw, dict)
        else {}
    )
    return StoredGroup(
        findings=[item for item in findings if isinstance(item, dict)],
        skipped=skipped,
        budget_exhausted=bool(raw.get("budget_exhausted")),
    )
