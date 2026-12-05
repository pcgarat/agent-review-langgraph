"""Migraciones numeradas del almacén de diales (039 D2, ADR-0044).

Cada migración se aplica una sola vez y en orden. `schema_migrations` guarda cuáles
ya están. `web` y `worker` arrancan a la vez y los dos llaman a `apply_migrations`,
así que todo corre en una transacción con un cerrojo consultivo: el segundo espera
y, al entrar, ve las versiones que dejó el primero.

Una migración publicada no se edita. Si hay que corregirla, se añade otra.
"""

from __future__ import annotations

import copy
import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from agent_review.node_prompts import REVIEWER_INSTRUCTIONS, factory_document
from agent_review.reviewer_prompts import PERSONA_ROLES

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


# Contenido de los tres ficheros de `config/` el 2026-12-05, cuando pasaron a ser
# diales documento (040 D7, D10). Escrito aquí, no leído: al migrar, los ficheros
# ya no existen. Es también el «valor de fábrica» de cada dial (`Settings`).

# `config/autonomy.yaml` sin `max_autonomy`, que es un dial aparte (040 D2).
AUTONOMY_POLICY_SEED: Mapping[str, Any] = {
    "version": 1,
    "default_action": "report",
    # Gate de severidad (ADR-0024 / 011). Umbral compartido con L2 (candidatos) y
    # con el motor (severidad publicada): degrade / drop se aplican en `policy`.
    "severity_gate": {
        "require_verified_for": ["P0", "P1"],
        "verified": ["verified_static", "verified_grounded", "verified_executed"],
        "on_unverified": "degrade",
        "degrade_to": "P3",
        "on_refuted": "drop",
    },
    # Se evalúan en orden; gana la primera regla que casa.
    "rules": [
        {
            "when": {"protected_subject": "*"},
            "action": "escalate",
            "reason": "Tema protegido: requiere criterio humano",
        },
        {"when": {"severity": "P0"}, "action": "escalate", "reason": "Fallo critico"},
        {
            "when": {"autofix_class": "manual"},
            "action": "escalate",
            "reason": "Decision de diseno o de negocio",
        },
        {"when": {"autofix_class": "advisory"}, "action": "report"},
        {"when": {"confidence": [0, 25, 50]}, "action": "report"},
        {
            "when": {"autofix_class": "gated_auto", "severity": ["P1", "P2"]},
            "action": "fix_with_approval",
        },
        {
            "when": {"autofix_class": "gated_auto", "severity": "P3", "confidence": [75, 100]},
            "action": "fix_auto",
        },
    ],
    "guards": {
        "max_inline_comments": 20,
        "never_auto_paths": [
            ".cursor/**",
            ".github/**",
            "infra/**",
            "migrations/**",
            "**/auth/**",
            "**/security/**",
            "docker/**",
            "bitbucket-pipelines.yml",
        ],
        "require_tests_pass": True,
        "max_fix_attempts": 2,
        "max_fixes_per_pr": 3,
        "max_fix_lines": 30,
        "dedupe_by": ["file", "title"],
    },
}

# `config/models.yaml`. `api_key` es una referencia `${VAR}` a un secreto de
# `Settings`, nunca la clave (040 D8).
MODELS_REGISTRY_SEED: Mapping[str, Any] = {
    "version": 1,
    "providers": {
        "nan": {
            "protocol": "openai",
            "base_url": "https://api.nan.builders/v1",
            "api_key": "${LLM_API_KEY}",
            "timeout_s": 60,
            # `reasoning_effort: none` evita el coste desbocado de un razonador.
            "defaults": {"temperature": 0, "reasoning_effort": "none"},
        }
    },
    "models": {
        "deepseek-v4-flash": {
            "provider": "nan",
            "kind": "chat",
            "context_window": 1048576,
            "json_mode": "json_object",
            "reasoning_min_max_tokens": 16384,
        },
        # El mismo modelo como revisor: razona con nivel medio (021 R10/R11, 014 RH11).
        "deepseek-v4-flash-revisor": {
            "provider": "nan",
            "api_model": "deepseek-v4-flash",
            "kind": "chat",
            "context_window": 1048576,
            "json_mode": "json_object",
            "reasoning_min_max_tokens": 65536,
            "params": {"reasoning_effort": "medium"},
        },
        "qwen3.6": {
            "provider": "nan",
            "kind": "chat",
            "context_window": 262144,
            "json_mode": "json_schema",
        },
        "gemma4": {
            "provider": "nan",
            "kind": "chat",
            "context_window": 262144,
            "json_mode": "json_schema",
        },
        "glm5.3-flash": {"provider": "nan", "kind": "chat", "context_window": 1048576},
        "qwen3.8-flash": {"provider": "nan", "kind": "chat", "context_window": 1048576},
        "mimo-v2.6-flash": {"provider": "nan", "kind": "chat", "context_window": 1048576},
        "glm5.3": {"provider": "nan", "kind": "chat", "context_window": 1048576},
    },
    # Qué modelo usa cada rol. El verificador, distinto de los revisores (009 V2).
    "bindings": {
        "correctness": "deepseek-v4-flash-revisor",
        "fixer": "deepseek-v4-flash",
        "verifier": "gemma4",
    },
}

# `config/repo_profile.emotivoo-v2.yaml`: el contrato que el sandbox ejecuta.
REPO_PROFILE_SEED: Mapping[str, Any] = {
    "repo": "cqm/emotivoo-v2",
    "language": "php 8.4",
    "framework": "symfony 7.4",
    "package_manager": "composer",
    "ci_image": "crg.apkg.io/cqm/emotivoo-v2/emotivoo-ci:latest",
    # Digest inmutable de `ci_image`; vacío = verificación deshabilitada (R3).
    "ci_image_digest": "",
    "source": "bitbucket-pipelines.yml",
    "env": {"EXEC_PHP": "", "APP_ENV": "test"},
    # Solo lo que descarga algo; corre antes que `setup` y con red.
    "setup_network": [
        "composer install --no-interaction --prefer-dist --optimize-autoloader "
        "--no-progress --no-scripts",
        "bin/console importmap:install -n",
    ],
    # El resto, con `--network none` como los checks.
    "setup": ["bin/console cache:clear -n", "bin/console assets:install -n"],
    "checks": {
        "lint": "make cs-check",
        "typecheck": "make stan",
        "arch": "make deptrac",
        "targeted": "bin/phpunit {targets}",
        "tests": "make test",
    },
    "verify": ["targeted", "typecheck", "arch", "lint", "tests"],
    "expected_tools": ["phpstan"],
    "extra_checks": {"rector": "make rector-check", "mutation": "make mutation-diff"},
    "caches": {
        "vendor": {"key": "composer.lock", "path": "vendor"},
        "tailwind": {"key": "config/packages/symfonycasts_tailwind.yaml", "path": "var/tailwind"},
    },
    "sandbox": {
        "base_image": "crg.apkg.io/cqm/emotivoo-v2/emotivoo-ci:latest",
        "network": "allowlist",
        "timeout_s": 1200,
    },
}


# Textos de fábrica de cada rol (041). Copiados en la migración para que un
# documento ya publicado no cambie si el código de fábrica cambia después.
NODE_PROMPTS_SEED: Mapping[str, Any] = factory_document()


def seed_copy(seed: Mapping[str, Any]) -> dict[str, Any]:
    """Copia profunda de una semilla: quien la recibe puede modificarla."""
    return copy.deepcopy(dict(seed))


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


# Actor de la revisión que convierte el techo de autonomía en dial (040 D2).
MAX_AUTONOMY_ACTOR = "migracion-0003"

# `max_autonomy` de `config/autonomy.yaml` el 2026-12-05, cuando dejó de leerse del
# fichero (040 D2). Escrito aquí a propósito: la migración no lee el YAML, que puede
# haber cambiado o desaparecido cuando se ejecute.
YAML_MAX_AUTONOMY = "report"

# Escalera del motor de política de entonces. `escalate` no es un techo: un
# override `escalate` no bajaba nada (`_lower_cap`), así que aquí no cuenta.
_AUTONOMY_RANK: Mapping[str, int] = {"report": 0, "fix_with_approval": 1, "fix_auto": 2}


def effective_max_autonomy(published: Mapping[str, object] | None) -> str:
    """Techo efectivo antes de 040: `min(YAML, override publicado no vacío)`.

    Como `_lower_cap`: el override solo podía bajar el techo. Vacío, desconocido o
    `escalate` dejaban el del YAML.
    """
    override = (published or {}).get("max_autonomy_override")
    candidate = override.strip() if isinstance(override, str) else ""
    if candidate not in _AUTONOMY_RANK:
        return YAML_MAX_AUTONOMY
    if _AUTONOMY_RANK[candidate] < _AUTONOMY_RANK[YAML_MAX_AUTONOMY]:
        return candidate
    return YAML_MAX_AUTONOMY


def max_autonomy_document(published: Mapping[str, object] | None) -> dict[str, object]:
    """Documento que escribe `0003`: lo publicado con `max_autonomy` y sin el override."""
    document = dict(published or {})
    document["max_autonomy"] = effective_max_autonomy(published)
    document.pop("max_autonomy_override", None)
    return document


def _max_autonomy_dial(conn: Any) -> None:
    """Siembra el dial `max_autonomy` con el techo efectivo de hoy (040 D2)."""
    _write_revision(conn, max_autonomy_document, MAX_AUTONOMY_ACTOR)


def with_document(
    name: str, seed: Mapping[str, Any]
) -> Callable[[Mapping[str, object] | None], dict[str, object]]:
    """Documento publicado con el dial documento `name` añadido (040 D7).

    Lo publicado se conserva entero. Si el dial ya está (otra migración o un
    guardado), gana lo publicado: es lo que usaba de verdad una review.
    """

    def build(published: Mapping[str, object] | None) -> dict[str, object]:
        document: dict[str, object] = dict(published or {})
        document.setdefault(name, seed_copy(seed))
        return document

    return build


def _seed_autonomy_policy(conn: Any) -> None:
    _write_revision(conn, with_document("autonomy_policy", AUTONOMY_POLICY_SEED), "migracion-0005")


def _seed_models_registry(conn: Any) -> None:
    _write_revision(conn, with_document("models_registry", MODELS_REGISTRY_SEED), "migracion-0006")


def _seed_repo_profile(conn: Any) -> None:
    _write_revision(conn, with_document("repo_profile", REPO_PROFILE_SEED), "migracion-0007")


def _seed_node_prompts(conn: Any) -> None:
    _write_revision(conn, with_document("node_prompts", NODE_PROMPTS_SEED), "migracion-0008")


# Sistema que compartían correctness, security y arch antes de 0009. Congelado:
# la migración no lee el texto vivo, que a partir de aquí ya es otro.
_SHARED_REVIEWER_SYSTEM = (
    "Eres un revisor de codigo senior. Analizas un diff unificado y devuelves "
    "hallazgos accionables. Respondes SOLO con JSON valido, sin texto alrededor. "
    "Cada hallazgo razona sobre el cambio, no sobre estilo que una herramienta "
    "estatica ya cubre. Si tu afirmacion depende de codigo que no ves (fuera del "
    "diff y del CONTEXT), declara `context_scope: outside_diff` y no inventes su "
    'semantica. Si no hay hallazgos, devuelve {"findings": []}.'
)

# Diales de modelo de las personas que 0002 no conocía.
_NEW_REVIEWER_MODELS = tuple(
    f"llm_model_{role}" for role in PERSONA_ROLES if role not in {"correctness", "security", "arch"}
)


def reviewer_roles_document(published: Mapping[str, object] | None) -> dict[str, object]:
    """Documento que deja `0009`: personas de ce-code-review y sus textos.

    Un rol que falta entra con el texto de fábrica. Uno que sigue siendo el
    sistema compartido de antes se sustituye. Uno ya editado en el panel se
    conserva: «Restaurar valores» sigue pudiendo volver al texto de fábrica.
    """
    document = dict(published or {})
    raw = document.get("node_prompts")
    prompts: dict[str, object] = dict(raw) if isinstance(raw, Mapping) else {}
    seed = factory_document()
    for role, body in seed.items():
        current = prompts.get(role)
        if not isinstance(current, Mapping):
            prompts[role] = body
            continue
        if (
            role in PERSONA_ROLES
            and current.get("system") == _SHARED_REVIEWER_SYSTEM
            and current.get("instructions") == REVIEWER_INSTRUCTIONS
        ):
            prompts[role] = body
    document["node_prompts"] = prompts
    for name in _NEW_REVIEWER_MODELS:
        document.setdefault(name, "")
    return document


def _seed_reviewer_roles(conn: Any) -> None:
    _write_revision(conn, reviewer_roles_document, "migracion-0009")


MIGRATIONS: tuple[Migration, ...] = (
    Migration(1, "esquema_de_diales", _schema),
    Migration(2, "diales_iniciales", _seed_dials),
    Migration(3, "max_autonomy", _max_autonomy_dial),
    Migration(4, "diales_de_operacion", _operation_dials),
    Migration(5, "politica_de_autonomia", _seed_autonomy_policy),
    Migration(6, "registro_de_modelos", _seed_models_registry),
    Migration(7, "perfil_del_repo", _seed_repo_profile),
    Migration(8, "instrucciones_por_nodo", _seed_node_prompts),
    Migration(9, "personas_de_ce_code_review", _seed_reviewer_roles),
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
