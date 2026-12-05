"""Migraciones numeradas del almacén de diales (039 D2, ADR-0044).

Cada migración se aplica una sola vez y en orden. `schema_migrations` guarda cuáles
ya están. `web` y `worker` arrancan a la vez y los dos llaman a `apply_migrations`,
así que todo corre en una transacción con un cerrojo consultivo: el segundo espera
y, al entrar, ve las versiones que dejó el primero.

Una migración publicada no se edita. Si hay que corregirla, se añade otra.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

# Cerrojo consultivo de las migraciones. Distinto del de publicar (`config_store`).
_MIGRATIONS_LOCK = 0x0260_0002

# Actor de la revisión que siembra los diales.
SEED_ACTOR = "migracion-0002"

# Valores de los diales en el `.env` de desarrollo del 2026-12-04, cuando dejaron
# de leerse del entorno (039 D3). Escritos aquí a propósito: al ejecutar la
# migración, las variables ya no están en el entorno. No se derivan del catálogo:
# una migración describe el pasado y no cambia si el código cambia.
SEED_VALUES: Mapping[str, object] = {
    "review_engine": "claude",
    "llm_model_correctness": "",
    "llm_model_security": "",
    "llm_model_arch": "",
    "llm_model_verifier": "",
    "llm_model_fixer": "",
    # El `.env` lo dejaba vacío y `CLAUDE_UPSTREAM=anthropic` lo resolvía a `claude`.
    "claude_model": "claude",
    "claude_timeout_s": 3600.0,
    "claude_max_turns": 0,
    "max_autonomy_override": "",
    "scope_ignore": "",
    "llm_max_findings": 10,
    "llm_budget_tokens_per_pr": 2_000_000,
    "llm_batch_max_chars": 20_000,
    "llm_batch_retries": 2,
    "llm_context_max_chars": 40_000,
    "verifier_max_findings": 5,
    "verifier_max_tool_calls": 8,
    "verifier_max_context_bytes": 60_000,
    "verifier_require_verified_for": "P0,P1",
    "review_tools_roles": "correctness",
    "review_tools_max_turns": 4,
    "review_tools_max_calls": 8,
    "review_tools_max_bytes": 60_000,
    "review_tools_grep_mode": "literal",
    "review_tools_read_outline": False,
    "review_tools_read_state": False,
    "review_tools_truncation_notice": True,
    "review_tools_strict_calls": False,
    "review_tools_calls_per_turn": 3,
    "review_tools_precache_context": True,
    "review_tools_io_cache": False,
}


# Actor de la revisión que añade los diales de «Operación» (040 D9).
OPERATION_ACTOR = "migracion-0004"

# Valores de los diales de «Operación» en el entorno de desarrollo del 2026-12-05
# (`secrets/dev.env`), cuando dejaron de leerse del entorno (040 D9). Escritos aquí
# por lo mismo que `SEED_VALUES`: al migrar, las variables ya no están. Solo
# `llm_reviewer_enabled` se aparta del default del código (`false`).
OPERATION_VALUES: Mapping[str, object] = {
    "teams_enabled": False,
    "sandbox_enabled": False,
    "fix_delivery": "diff",
    "max_fix_lines": 30,
    "decision_ttl_s": 604_800.0,
    "max_fix_attempts_job": 3,
    "checkpoint_retention_days": 30.0,
    "max_review_attempts": 3,
    "node_retry_max_attempts": 3,
    "node_retry_initial_interval_s": 0.5,
    "node_retry_backoff_factor": 2.0,
    "node_retry_max_interval_s": 8.0,
    "llm_reviewer_enabled": True,
}


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    apply: Callable[[Any], None]


def seeded_document(published: Mapping[str, object] | None) -> dict[str, object]:
    """Documento completo que siembra `0002`.

    Lo ya publicado gana: es lo que usaba de verdad una review. El resto, el valor
    del `.env` de entonces.
    """
    document = dict(SEED_VALUES)
    if published:
        document.update(published)
    return document


def operation_document(published: Mapping[str, object] | None) -> dict[str, object]:
    """Documento que deja `0004`: lo publicado más los diales de «Operación».

    Un dial de «Operación» que ya estuviera publicado conserva su valor.
    """
    document = dict(OPERATION_VALUES)
    if published:
        document.update(published)
    return document


def _schema(conn: Any) -> None:
    """El esquema de 027, igual que lo creaba `ensure_schema` antes de 039."""
    conn.execute(
        """
CREATE TABLE IF NOT EXISTS panel_config (
    id integer PRIMARY KEY,
    revision integer NOT NULL,
    overrides jsonb NOT NULL,
    actor text NOT NULL,
    updated_at timestamptz NOT NULL
)
"""
    )
    conn.execute(
        """
CREATE TABLE IF NOT EXISTS panel_config_history (
    revision integer PRIMARY KEY,
    overrides jsonb NOT NULL,
    actor text NOT NULL,
    updated_at timestamptz NOT NULL
)
"""
    )


def _seed_dials(conn: Any) -> None:
    """Escribe una revisión nueva con el documento completo (039 D3)."""
    _write_revision(conn, seeded_document, SEED_ACTOR)


def _operation_dials(conn: Any) -> None:
    """Revisión nueva con los diales de «Operación» añadidos (040 D9)."""
    _write_revision(conn, operation_document, OPERATION_ACTOR)


def _write_revision(
    conn: Any,
    build: Callable[[Mapping[str, object] | None], dict[str, object]],
    actor: str,
) -> None:
    """Escribe `build(publicado)` como revisión nueva, con su fila en el historial."""
    row: Any = conn.execute(
        "SELECT revision, overrides FROM panel_config WHERE id = 1 FOR UPDATE"
    ).fetchone()
    current = 0 if row is None else int(row["revision"])
    published = None if row is None else dict(row["overrides"])
    payload = json.dumps(build(published))
    revision = current + 1
    if row is None:
        conn.execute(
            "INSERT INTO panel_config (id, revision, overrides, actor, updated_at) "
            "VALUES (1, %s, %s::jsonb, %s, now())",
            (revision, payload, actor),
        )
    else:
        conn.execute(
            "UPDATE panel_config SET revision = %s, overrides = %s::jsonb, "
            "actor = %s, updated_at = now() WHERE id = 1",
            (revision, payload, actor),
        )
    conn.execute(
        "INSERT INTO panel_config_history (revision, overrides, actor, updated_at) "
        "SELECT revision, overrides, actor, updated_at FROM panel_config WHERE id = 1"
    )


MIGRATIONS: tuple[Migration, ...] = (
    Migration(1, "esquema_de_diales", _schema),
    Migration(2, "diales_iniciales", _seed_dials),
    Migration(4, "diales_de_operacion", _operation_dials),
)


def apply_migrations(conn: Any, migrations: tuple[Migration, ...] = MIGRATIONS) -> list[int]:
    """Aplica las pendientes y devuelve sus versiones. `conn` en autocommit."""
    applied_now: list[int] = []
    with conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(%s)", (_MIGRATIONS_LOCK,))
        conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations ("
            "version integer PRIMARY KEY, name text NOT NULL, "
            "applied_at timestamptz NOT NULL DEFAULT now())"
        )
        rows: Any = conn.execute("SELECT version FROM schema_migrations").fetchall()
        done = {int(row["version"]) for row in rows}
        for migration in sorted(migrations, key=lambda item: item.version):
            if migration.version in done:
                continue
            migration.apply(conn)
            conn.execute(
                "INSERT INTO schema_migrations (version, name) VALUES (%s, %s)",
                (migration.version, migration.name),
            )
            applied_now.append(migration.version)
    return applied_now
