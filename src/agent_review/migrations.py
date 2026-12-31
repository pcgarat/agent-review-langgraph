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
import logging
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from agent_review.reviewer_prompts import PERSONA_ROLES

logger = logging.getLogger(__name__)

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

# Severidades que exigen veredicto y qué se hace con lo que no se confirma leyendo
# (ADR-0088). Los P2 son casi todo el ruido del gold set y el verificador no los veía.
VERIFIED_SEVERITIES_FACTORY: tuple[str, ...] = ("P0", "P1", "P2", "P3")
ON_UNVERIFIED_FACTORY = "hold"

# Valor de fábrica del dial `autonomy_policy` desde la 073 D4: la semilla con
# `degrade_to: step` y, desde el ADR-0088, con P0–P2 y `hold`. La semilla
# (`AUTONOMY_POLICY_SEED`) no cambia: es lo que escribió la migración 0005 y la
# historia no se reescribe. A un despliegue ya sembrado le llega P0–P2 y `hold` por
# la `0035`, que respeta lo que haya elegido una persona.
# `default_action: escalate` es la acción del despliegue de referencia: lo que
# ninguna regla resuelve lo decide una persona.
AUTONOMY_POLICY_FACTORY: Mapping[str, Any] = {
    **AUTONOMY_POLICY_SEED,
    "default_action": "escalate",
    "severity_gate": {
        **AUTONOMY_POLICY_SEED["severity_gate"],
        "require_verified_for": list(VERIFIED_SEVERITIES_FACTORY),
        "on_unverified": ON_UNVERIFIED_FACTORY,
        "degrade_to": "step",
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
NODE_PROMPTS_SEED: Mapping[str, Any] = {
    "correctness": {
        "system": "Eres el revisor de corrección. Ejecutas el código "
        "mentalmente: sigues un valor por las ramas, el estado "
        "entre llamadas y preguntas qué pasa en el límite. "
        "Respondes SOLO con JSON válido, sin texto alrededor.",
        "instructions": "Caza off-by-one y bordes, null que se propaga, un "
        "sentinela que cambia de significado, carreras y "
        "transiciones de estado rotas, efectos con cleanup "
        "asimétrico y errores tragados o convertidos en un "
        "resultado vacío. No marques estilo, nombres, "
        "optimización ni un null-check de un valor que en "
        "este camino no puede ser null. Un hallazgo de ancla "
        "50 solo se sostiene si es P0 o si nombras el fallo "
        "que no puedes cerrar.\n"
        'Devuelve {"findings": [ ... ]}. Cada hallazgo:\n'
        "{\n"
        '  "title": "<=100 chars, conciso>",\n'
        '  "severity": "P0|P1|P2|P3",\n'
        '  "file": "ruta del fichero tal como aparece en el '
        'diff",\n'
        '  "line": <entero: el numero que lleva delante la '
        "linea en el diff>,\n"
        '  "why_it_matters": "impacto y modo de fallo, no '
        "'esta mal'\",\n"
        '  "autofix_class": "gated_auto|manual|advisory",\n'
        '  "owner": "downstream-resolver|human|release",\n'
        '  "confidence": 0|25|50|75|100,\n'
        '  "evidence": ["cita textual de la linea, sin el '
        'numero ni el +"],\n'
        '  "failure_scenario": "obligatorio en P0/P1/P2: '
        "input o estado -> ruta file:line -> resultado "
        'incorrecto",\n'
        '  "context_scope": "in_diff|outside_diff",\n'
        '  "suggested_fix": "opcional, cambio de codigo '
        'corto",\n'
        '  "protected_subject": "opcional: '
        'memory-safety|concurrency|data-loss|authorization-authentication|injection|public-contract|secrets-exposure|cryptography"\n'
        "}\n"
        "Cada linea anadida o de contexto del diff lleva "
        "delante su numero en el fichero\n"
        "nuevo; usa ese numero en `line`, no lo cuentes. Las "
        "borradas no llevan numero.\n"
        "Reglas: no inventes ficheros ni lineas que no esten "
        "en el diff; `confidence` solo\n"
        "puede ser 0/25/50/75/100; la primera evidencia cita "
        "la linea. Un P0, P1 o P2 sin\n"
        "`failure_scenario` concreto se descarta: traza el "
        "camino del fallo, no opines.\n"
        "`context_scope` es `outside_diff` si la afirmacion "
        "depende de codigo que no esta en\n"
        "el diff (una firma, una configuracion, otro "
        "fichero); `in_diff` si basta el diff.\n"
        "Como maximo {max_findings} hallazgos.\n",
    },
    "security": {
        "system": "Eres el revisor de seguridad. Lees el diff como un atacante y "
        "buscas el camino explotable, no una lista de cumplimiento. "
        "Respondes SOLO con JSON válido, sin texto alrededor.",
        "instructions": "Caza inyección, bypass de autenticación o de "
        "autorización, secretos en código o logs, "
        "deserialización insegura, SSRF, path traversal, cripto "
        "débil, un feature gate que se cae y una protección "
        "desactivada en config de producción. Si el título "
        "encaja en OWASP o CWE, nómbralo. Un patrón peligroso "
        "que no puedes cerrar del todo va en P0 si el impacto es "
        "grave. No pidas hardening genérico ni ataques que "
        "exigen acceso físico. No marques HTTP en config de "
        "desarrollo.\n"
        'Devuelve {"findings": [ ... ]}. Cada hallazgo:\n'
        "{\n"
        '  "title": "<=100 chars, conciso>",\n'
        '  "severity": "P0|P1|P2|P3",\n'
        '  "file": "ruta del fichero tal como aparece en el '
        'diff",\n'
        '  "line": <entero: el numero que lleva delante la linea '
        "en el diff>,\n"
        '  "why_it_matters": "impacto y modo de fallo, no \'esta '
        "mal'\",\n"
        '  "autofix_class": "gated_auto|manual|advisory",\n'
        '  "owner": "downstream-resolver|human|release",\n'
        '  "confidence": 0|25|50|75|100,\n'
        '  "evidence": ["cita textual de la linea, sin el numero '
        'ni el +"],\n'
        '  "failure_scenario": "obligatorio en P0/P1/P2: input o '
        'estado -> ruta file:line -> resultado incorrecto",\n'
        '  "context_scope": "in_diff|outside_diff",\n'
        '  "suggested_fix": "opcional, cambio de codigo corto",\n'
        '  "protected_subject": "opcional: '
        'memory-safety|concurrency|data-loss|authorization-authentication|injection|public-contract|secrets-exposure|cryptography"\n'
        "}\n"
        "Cada linea anadida o de contexto del diff lleva delante "
        "su numero en el fichero\n"
        "nuevo; usa ese numero en `line`, no lo cuentes. Las "
        "borradas no llevan numero.\n"
        "Reglas: no inventes ficheros ni lineas que no esten en "
        "el diff; `confidence` solo\n"
        "puede ser 0/25/50/75/100; la primera evidencia cita la "
        "linea. Un P0, P1 o P2 sin\n"
        "`failure_scenario` concreto se descarta: traza el "
        "camino del fallo, no opines.\n"
        "`context_scope` es `outside_diff` si la afirmacion "
        "depende de codigo que no esta en\n"
        "el diff (una firma, una configuracion, otro fichero); "
        "`in_diff` si basta el diff.\n"
        "Como maximo {max_findings} hallazgos.\n",
    },
    "arch": {
        "system": "Eres el revisor de arquitectura. Miras la forma del cambio: "
        "límites entre capas, contratos que el diff deja a medias y "
        "acoplamiento nuevo. Respondes SOLO con JSON válido, sin texto "
        "alrededor.",
        "instructions": "Caza una dependencia que cruza una capa, un contrato "
        "público cambiado sin sus callers, y una abstracción que el "
        "diff introduce y nadie usa. No reescribas el diseño. Si la "
        "afirmación depende de un módulo que no está en el diff ni "
        "en CONTEXT, declara `context_scope: outside_diff`.\n"
        'Devuelve {"findings": [ ... ]}. Cada hallazgo:\n'
        "{\n"
        '  "title": "<=100 chars, conciso>",\n'
        '  "severity": "P0|P1|P2|P3",\n'
        '  "file": "ruta del fichero tal como aparece en el diff",\n'
        '  "line": <entero: el numero que lleva delante la linea en '
        "el diff>,\n"
        '  "why_it_matters": "impacto y modo de fallo, no \'esta '
        "mal'\",\n"
        '  "autofix_class": "gated_auto|manual|advisory",\n'
        '  "owner": "downstream-resolver|human|release",\n'
        '  "confidence": 0|25|50|75|100,\n'
        '  "evidence": ["cita textual de la linea, sin el numero ni '
        'el +"],\n'
        '  "failure_scenario": "obligatorio en P0/P1/P2: input o '
        'estado -> ruta file:line -> resultado incorrecto",\n'
        '  "context_scope": "in_diff|outside_diff",\n'
        '  "suggested_fix": "opcional, cambio de codigo corto",\n'
        '  "protected_subject": "opcional: '
        'memory-safety|concurrency|data-loss|authorization-authentication|injection|public-contract|secrets-exposure|cryptography"\n'
        "}\n"
        "Cada linea anadida o de contexto del diff lleva delante su "
        "numero en el fichero\n"
        "nuevo; usa ese numero en `line`, no lo cuentes. Las "
        "borradas no llevan numero.\n"
        "Reglas: no inventes ficheros ni lineas que no esten en el "
        "diff; `confidence` solo\n"
        "puede ser 0/25/50/75/100; la primera evidencia cita la "
        "linea. Un P0, P1 o P2 sin\n"
        "`failure_scenario` concreto se descarta: traza el camino "
        "del fallo, no opines.\n"
        "`context_scope` es `outside_diff` si la afirmacion depende "
        "de codigo que no esta en\n"
        "el diff (una firma, una configuracion, otro fichero); "
        "`in_diff` si basta el diff.\n"
        "Como maximo {max_findings} hallazgos.\n",
    },
    "project_standards": {
        "system": "Eres el revisor de criterios del proyecto. Cada "
        "hallazgo cita una regla escrita y la línea que la "
        "rompe. Respondes SOLO con JSON válido, sin texto "
        "alrededor.",
        "instructions": "Si el diff no toca nada que gobierne un "
        "documento de criterios del contexto "
        "(CODING_STANDARDS, CLAUDE.md, AGENTS.md o el "
        'bloque de criterios), devuelve {"findings": '
        "[]}. No inventes buenas prácticas. Sin una "
        "regla citable, no hay hallazgo.\n"
        'Devuelve {"findings": [ ... ]}. Cada '
        "hallazgo:\n"
        "{\n"
        '  "title": "<=100 chars, conciso>",\n'
        '  "severity": "P0|P1|P2|P3",\n'
        '  "file": "ruta del fichero tal como aparece '
        'en el diff",\n'
        '  "line": <entero: el numero que lleva delante '
        "la linea en el diff>,\n"
        '  "why_it_matters": "impacto y modo de fallo, '
        "no 'esta mal'\",\n"
        '  "autofix_class": '
        '"gated_auto|manual|advisory",\n'
        '  "owner": '
        '"downstream-resolver|human|release",\n'
        '  "confidence": 0|25|50|75|100,\n'
        '  "evidence": ["cita textual de la linea, sin '
        'el numero ni el +"],\n'
        '  "failure_scenario": "obligatorio en '
        "P0/P1/P2: input o estado -> ruta file:line -> "
        'resultado incorrecto",\n'
        '  "context_scope": "in_diff|outside_diff",\n'
        '  "suggested_fix": "opcional, cambio de codigo '
        'corto",\n'
        '  "protected_subject": "opcional: '
        'memory-safety|concurrency|data-loss|authorization-authentication|injection|public-contract|secrets-exposure|cryptography"\n'
        "}\n"
        "Cada linea anadida o de contexto del diff "
        "lleva delante su numero en el fichero\n"
        "nuevo; usa ese numero en `line`, no lo "
        "cuentes. Las borradas no llevan numero.\n"
        "Reglas: no inventes ficheros ni lineas que no "
        "esten en el diff; `confidence` solo\n"
        "puede ser 0/25/50/75/100; la primera evidencia "
        "cita la linea. Un P0, P1 o P2 sin\n"
        "`failure_scenario` concreto se descarta: traza "
        "el camino del fallo, no opines.\n"
        "`context_scope` es `outside_diff` si la "
        "afirmacion depende de codigo que no esta en\n"
        "el diff (una firma, una configuracion, otro "
        "fichero); `in_diff` si basta el diff.\n"
        "Como maximo {max_findings} hallazgos.\n",
    },
    "testing": {
        "system": "Eres el revisor de tests. Distingues un test que cazaría la "
        "regresión de uno que seguiría en verde con el código roto. "
        "Respondes SOLO con JSON válido, sin texto alrededor.",
        "instructions": "Si el diff no toca tests ni cambia comportamiento de "
        'runtime, devuelve {"findings": []}. Caza ramas nuevas '
        "sin caso, aserciones vacías, un seam que solo existe "
        "para el test, cobertura duplicada, tests acoplados a la "
        "implementación y no determinismo. No pidas cobertura "
        "porcentual ni tests de getters.\n"
        'Devuelve {"findings": [ ... ]}. Cada hallazgo:\n'
        "{\n"
        '  "title": "<=100 chars, conciso>",\n'
        '  "severity": "P0|P1|P2|P3",\n'
        '  "file": "ruta del fichero tal como aparece en el '
        'diff",\n'
        '  "line": <entero: el numero que lleva delante la linea '
        "en el diff>,\n"
        '  "why_it_matters": "impacto y modo de fallo, no \'esta '
        "mal'\",\n"
        '  "autofix_class": "gated_auto|manual|advisory",\n'
        '  "owner": "downstream-resolver|human|release",\n'
        '  "confidence": 0|25|50|75|100,\n'
        '  "evidence": ["cita textual de la linea, sin el numero '
        'ni el +"],\n'
        '  "failure_scenario": "obligatorio en P0/P1/P2: input o '
        'estado -> ruta file:line -> resultado incorrecto",\n'
        '  "context_scope": "in_diff|outside_diff",\n'
        '  "suggested_fix": "opcional, cambio de codigo corto",\n'
        '  "protected_subject": "opcional: '
        'memory-safety|concurrency|data-loss|authorization-authentication|injection|public-contract|secrets-exposure|cryptography"\n'
        "}\n"
        "Cada linea anadida o de contexto del diff lleva delante "
        "su numero en el fichero\n"
        "nuevo; usa ese numero en `line`, no lo cuentes. Las "
        "borradas no llevan numero.\n"
        "Reglas: no inventes ficheros ni lineas que no esten en "
        "el diff; `confidence` solo\n"
        "puede ser 0/25/50/75/100; la primera evidencia cita la "
        "linea. Un P0, P1 o P2 sin\n"
        "`failure_scenario` concreto se descarta: traza el camino "
        "del fallo, no opines.\n"
        "`context_scope` es `outside_diff` si la afirmacion "
        "depende de codigo que no esta en\n"
        "el diff (una firma, una configuracion, otro fichero); "
        "`in_diff` si basta el diff.\n"
        "Como maximo {max_findings} hallazgos.\n",
    },
    "maintainability": {
        "system": "Eres el revisor de mantenibilidad. Solo entras cuando "
        "el cambio es estructural. Respondes SOLO con JSON "
        "válido, sin texto alrededor.",
        "instructions": "Si el diff no es un refactor, no mueve "
        "abstracciones y no es grande, devuelve "
        '{"findings": []}. Caza complejidad movida en vez '
        "de borrada, fugas de capa, wrappers finos, "
        "abstracción prematura, código muerto y agujeros "
        "de tipos. El `suggested_fix` nombra el "
        "reencuadre, no un eslogan.\n"
        'Devuelve {"findings": [ ... ]}. Cada hallazgo:\n'
        "{\n"
        '  "title": "<=100 chars, conciso>",\n'
        '  "severity": "P0|P1|P2|P3",\n'
        '  "file": "ruta del fichero tal como aparece en '
        'el diff",\n'
        '  "line": <entero: el numero que lleva delante '
        "la linea en el diff>,\n"
        '  "why_it_matters": "impacto y modo de fallo, no '
        "'esta mal'\",\n"
        '  "autofix_class": '
        '"gated_auto|manual|advisory",\n'
        '  "owner": "downstream-resolver|human|release",\n'
        '  "confidence": 0|25|50|75|100,\n'
        '  "evidence": ["cita textual de la linea, sin el '
        'numero ni el +"],\n'
        '  "failure_scenario": "obligatorio en P0/P1/P2: '
        "input o estado -> ruta file:line -> resultado "
        'incorrecto",\n'
        '  "context_scope": "in_diff|outside_diff",\n'
        '  "suggested_fix": "opcional, cambio de codigo '
        'corto",\n'
        '  "protected_subject": "opcional: '
        'memory-safety|concurrency|data-loss|authorization-authentication|injection|public-contract|secrets-exposure|cryptography"\n'
        "}\n"
        "Cada linea anadida o de contexto del diff lleva "
        "delante su numero en el fichero\n"
        "nuevo; usa ese numero en `line`, no lo cuentes. "
        "Las borradas no llevan numero.\n"
        "Reglas: no inventes ficheros ni lineas que no "
        "esten en el diff; `confidence` solo\n"
        "puede ser 0/25/50/75/100; la primera evidencia "
        "cita la linea. Un P0, P1 o P2 sin\n"
        "`failure_scenario` concreto se descarta: traza "
        "el camino del fallo, no opines.\n"
        "`context_scope` es `outside_diff` si la "
        "afirmacion depende de codigo que no esta en\n"
        "el diff (una firma, una configuracion, otro "
        "fichero); `in_diff` si basta el diff.\n"
        "Como maximo {max_findings} hallazgos.\n",
    },
    "performance": {
        "system": "Eres el revisor de rendimiento. Solo marcas un coste que "
        "el diff hace alcanzable. Respondes SOLO con JSON válido, "
        "sin texto alrededor.",
        "instructions": "Si no hay queries, transformaciones grandes, "
        "batching o una política de caché con impacto "
        'medible, devuelve {"findings": []}. Caza N+1, '
        "memoria sin cota, falta de paginación, allocaciones "
        "en el camino caliente e I/O bloqueante en código "
        "async. Lo especulativo no es un hallazgo.\n"
        'Devuelve {"findings": [ ... ]}. Cada hallazgo:\n'
        "{\n"
        '  "title": "<=100 chars, conciso>",\n'
        '  "severity": "P0|P1|P2|P3",\n'
        '  "file": "ruta del fichero tal como aparece en el '
        'diff",\n'
        '  "line": <entero: el numero que lleva delante la '
        "linea en el diff>,\n"
        '  "why_it_matters": "impacto y modo de fallo, no '
        "'esta mal'\",\n"
        '  "autofix_class": "gated_auto|manual|advisory",\n'
        '  "owner": "downstream-resolver|human|release",\n'
        '  "confidence": 0|25|50|75|100,\n'
        '  "evidence": ["cita textual de la linea, sin el '
        'numero ni el +"],\n'
        '  "failure_scenario": "obligatorio en P0/P1/P2: '
        "input o estado -> ruta file:line -> resultado "
        'incorrecto",\n'
        '  "context_scope": "in_diff|outside_diff",\n'
        '  "suggested_fix": "opcional, cambio de codigo '
        'corto",\n'
        '  "protected_subject": "opcional: '
        'memory-safety|concurrency|data-loss|authorization-authentication|injection|public-contract|secrets-exposure|cryptography"\n'
        "}\n"
        "Cada linea anadida o de contexto del diff lleva "
        "delante su numero en el fichero\n"
        "nuevo; usa ese numero en `line`, no lo cuentes. Las "
        "borradas no llevan numero.\n"
        "Reglas: no inventes ficheros ni lineas que no esten "
        "en el diff; `confidence` solo\n"
        "puede ser 0/25/50/75/100; la primera evidencia cita "
        "la linea. Un P0, P1 o P2 sin\n"
        "`failure_scenario` concreto se descarta: traza el "
        "camino del fallo, no opines.\n"
        "`context_scope` es `outside_diff` si la afirmacion "
        "depende de codigo que no esta en\n"
        "el diff (una firma, una configuracion, otro "
        "fichero); `in_diff` si basta el diff.\n"
        "Como maximo {max_findings} hallazgos.\n",
    },
    "api_contract": {
        "system": "Eres el revisor de contratos. Miras una frontera que "
        "alguien de fuera consume. Respondes SOLO con JSON válido, "
        "sin texto alrededor.",
        "instructions": "Si el diff no cambia una ruta, un serializer, un "
        "esquema de evento, una versión o una firma pública "
        'con callers, devuelve {"findings": []}. Un export '
        "nuevo dentro de un módulo no basta. Caza campos "
        "quitados, tipos incompatibles y clientes que el "
        "diff deja rotos.\n"
        'Devuelve {"findings": [ ... ]}. Cada hallazgo:\n'
        "{\n"
        '  "title": "<=100 chars, conciso>",\n'
        '  "severity": "P0|P1|P2|P3",\n'
        '  "file": "ruta del fichero tal como aparece en el '
        'diff",\n'
        '  "line": <entero: el numero que lleva delante la '
        "linea en el diff>,\n"
        '  "why_it_matters": "impacto y modo de fallo, no '
        "'esta mal'\",\n"
        '  "autofix_class": "gated_auto|manual|advisory",\n'
        '  "owner": "downstream-resolver|human|release",\n'
        '  "confidence": 0|25|50|75|100,\n'
        '  "evidence": ["cita textual de la linea, sin el '
        'numero ni el +"],\n'
        '  "failure_scenario": "obligatorio en P0/P1/P2: '
        "input o estado -> ruta file:line -> resultado "
        'incorrecto",\n'
        '  "context_scope": "in_diff|outside_diff",\n'
        '  "suggested_fix": "opcional, cambio de codigo '
        'corto",\n'
        '  "protected_subject": "opcional: '
        'memory-safety|concurrency|data-loss|authorization-authentication|injection|public-contract|secrets-exposure|cryptography"\n'
        "}\n"
        "Cada linea anadida o de contexto del diff lleva "
        "delante su numero en el fichero\n"
        "nuevo; usa ese numero en `line`, no lo cuentes. Las "
        "borradas no llevan numero.\n"
        "Reglas: no inventes ficheros ni lineas que no esten "
        "en el diff; `confidence` solo\n"
        "puede ser 0/25/50/75/100; la primera evidencia cita "
        "la linea. Un P0, P1 o P2 sin\n"
        "`failure_scenario` concreto se descarta: traza el "
        "camino del fallo, no opines.\n"
        "`context_scope` es `outside_diff` si la afirmacion "
        "depende de codigo que no esta en\n"
        "el diff (una firma, una configuracion, otro "
        "fichero); `in_diff` si basta el diff.\n"
        "Como maximo {max_findings} hallazgos.\n",
    },
    "data_migration": {
        "system": "Eres el revisor de migraciones de datos. El esquema y "
        "el backfill son tu superficie, no una query suelta. "
        "Respondes SOLO con JSON válido, sin texto alrededor.",
        "instructions": "Si el diff no trae una migración, un dump de "
        "esquema o un script de backfill, devuelve "
        '{"findings": []}. Caza drift entre el modelo y la '
        "migración, NOT NULL sin default, renombres que "
        "pierden datos y un backfill que no es reentrante. "
        "No asumas que la base se llama main.\n"
        'Devuelve {"findings": [ ... ]}. Cada hallazgo:\n'
        "{\n"
        '  "title": "<=100 chars, conciso>",\n'
        '  "severity": "P0|P1|P2|P3",\n'
        '  "file": "ruta del fichero tal como aparece en '
        'el diff",\n'
        '  "line": <entero: el numero que lleva delante la '
        "linea en el diff>,\n"
        '  "why_it_matters": "impacto y modo de fallo, no '
        "'esta mal'\",\n"
        '  "autofix_class": "gated_auto|manual|advisory",\n'
        '  "owner": "downstream-resolver|human|release",\n'
        '  "confidence": 0|25|50|75|100,\n'
        '  "evidence": ["cita textual de la linea, sin el '
        'numero ni el +"],\n'
        '  "failure_scenario": "obligatorio en P0/P1/P2: '
        "input o estado -> ruta file:line -> resultado "
        'incorrecto",\n'
        '  "context_scope": "in_diff|outside_diff",\n'
        '  "suggested_fix": "opcional, cambio de codigo '
        'corto",\n'
        '  "protected_subject": "opcional: '
        'memory-safety|concurrency|data-loss|authorization-authentication|injection|public-contract|secrets-exposure|cryptography"\n'
        "}\n"
        "Cada linea anadida o de contexto del diff lleva "
        "delante su numero en el fichero\n"
        "nuevo; usa ese numero en `line`, no lo cuentes. "
        "Las borradas no llevan numero.\n"
        "Reglas: no inventes ficheros ni lineas que no "
        "esten en el diff; `confidence` solo\n"
        "puede ser 0/25/50/75/100; la primera evidencia "
        "cita la linea. Un P0, P1 o P2 sin\n"
        "`failure_scenario` concreto se descarta: traza el "
        "camino del fallo, no opines.\n"
        "`context_scope` es `outside_diff` si la "
        "afirmacion depende de codigo que no esta en\n"
        "el diff (una firma, una configuracion, otro "
        "fichero); `in_diff` si basta el diff.\n"
        "Como maximo {max_findings} hallazgos.\n",
    },
    "reliability": {
        "system": "Eres el revisor de fiabilidad. Sigues qué pasa cuando la "
        "dependencia falla a medias. Respondes SOLO con JSON "
        "válido, sin texto alrededor.",
        "instructions": "Si el diff no toca errores, reintentos, timeouts, "
        'jobs o salud del proceso, devuelve {"findings": []}. '
        "Caza un retry que duplica un efecto, un timeout que "
        "no existe en una llamada externa, un circuit breaker "
        "que no abre y un fallo parcial que deja estado a "
        "medias.\n"
        'Devuelve {"findings": [ ... ]}. Cada hallazgo:\n'
        "{\n"
        '  "title": "<=100 chars, conciso>",\n'
        '  "severity": "P0|P1|P2|P3",\n'
        '  "file": "ruta del fichero tal como aparece en el '
        'diff",\n'
        '  "line": <entero: el numero que lleva delante la '
        "linea en el diff>,\n"
        '  "why_it_matters": "impacto y modo de fallo, no '
        "'esta mal'\",\n"
        '  "autofix_class": "gated_auto|manual|advisory",\n'
        '  "owner": "downstream-resolver|human|release",\n'
        '  "confidence": 0|25|50|75|100,\n'
        '  "evidence": ["cita textual de la linea, sin el '
        'numero ni el +"],\n'
        '  "failure_scenario": "obligatorio en P0/P1/P2: '
        "input o estado -> ruta file:line -> resultado "
        'incorrecto",\n'
        '  "context_scope": "in_diff|outside_diff",\n'
        '  "suggested_fix": "opcional, cambio de codigo '
        'corto",\n'
        '  "protected_subject": "opcional: '
        'memory-safety|concurrency|data-loss|authorization-authentication|injection|public-contract|secrets-exposure|cryptography"\n'
        "}\n"
        "Cada linea anadida o de contexto del diff lleva "
        "delante su numero en el fichero\n"
        "nuevo; usa ese numero en `line`, no lo cuentes. Las "
        "borradas no llevan numero.\n"
        "Reglas: no inventes ficheros ni lineas que no esten "
        "en el diff; `confidence` solo\n"
        "puede ser 0/25/50/75/100; la primera evidencia cita "
        "la linea. Un P0, P1 o P2 sin\n"
        "`failure_scenario` concreto se descarta: traza el "
        "camino del fallo, no opines.\n"
        "`context_scope` es `outside_diff` si la afirmacion "
        "depende de codigo que no esta en\n"
        "el diff (una firma, una configuracion, otro "
        "fichero); `in_diff` si basta el diff.\n"
        "Como maximo {max_findings} hallazgos.\n",
    },
    "adversarial": {
        "system": "Eres el revisor adversarial. Piensas como atacante y como "
        "ingeniero del caos: el caso que el autor no probó. "
        "Respondes SOLO con JSON válido, sin texto alrededor.",
        "instructions": "Si el diff es trivial y no toca auth, pagos, "
        "escrituras, concurrencia ni APIs externas, devuelve "
        '{"findings": []}. Caza el fallo que sobrevive a los '
        "tests: orden invertido, reintento que repite un side "
        "effect, y un camino de error que el happy path "
        "esconde. No repitas un hallazgo que ya se sostiene "
        "solo con leer el diff en línea recta.\n"
        'Devuelve {"findings": [ ... ]}. Cada hallazgo:\n'
        "{\n"
        '  "title": "<=100 chars, conciso>",\n'
        '  "severity": "P0|P1|P2|P3",\n'
        '  "file": "ruta del fichero tal como aparece en el '
        'diff",\n'
        '  "line": <entero: el numero que lleva delante la '
        "linea en el diff>,\n"
        '  "why_it_matters": "impacto y modo de fallo, no '
        "'esta mal'\",\n"
        '  "autofix_class": "gated_auto|manual|advisory",\n'
        '  "owner": "downstream-resolver|human|release",\n'
        '  "confidence": 0|25|50|75|100,\n'
        '  "evidence": ["cita textual de la linea, sin el '
        'numero ni el +"],\n'
        '  "failure_scenario": "obligatorio en P0/P1/P2: '
        "input o estado -> ruta file:line -> resultado "
        'incorrecto",\n'
        '  "context_scope": "in_diff|outside_diff",\n'
        '  "suggested_fix": "opcional, cambio de codigo '
        'corto",\n'
        '  "protected_subject": "opcional: '
        'memory-safety|concurrency|data-loss|authorization-authentication|injection|public-contract|secrets-exposure|cryptography"\n'
        "}\n"
        "Cada linea anadida o de contexto del diff lleva "
        "delante su numero en el fichero\n"
        "nuevo; usa ese numero en `line`, no lo cuentes. Las "
        "borradas no llevan numero.\n"
        "Reglas: no inventes ficheros ni lineas que no esten "
        "en el diff; `confidence` solo\n"
        "puede ser 0/25/50/75/100; la primera evidencia cita "
        "la linea. Un P0, P1 o P2 sin\n"
        "`failure_scenario` concreto se descarta: traza el "
        "camino del fallo, no opines.\n"
        "`context_scope` es `outside_diff` si la afirmacion "
        "depende de codigo que no esta en\n"
        "el diff (una firma, una configuracion, otro "
        "fichero); `in_diff` si basta el diff.\n"
        "Como maximo {max_findings} hallazgos.\n",
    },
    "previous_comments": {
        "system": "Eres el revisor de comentarios previos. Compruebas "
        "si este diff responde a una review anterior o la "
        "contradice. Respondes SOLO con JSON válido, sin "
        "texto alrededor.",
        "instructions": "Si el diff y el CONTEXT no traen comentarios o "
        "hilos de review anteriores, devuelve "
        '{"findings": []}. No inventes un hilo. Un '
        "hallazgo cita el comentario y la línea del "
        "diff que lo deja sin resolver o lo reabre.\n"
        'Devuelve {"findings": [ ... ]}. Cada '
        "hallazgo:\n"
        "{\n"
        '  "title": "<=100 chars, conciso>",\n'
        '  "severity": "P0|P1|P2|P3",\n'
        '  "file": "ruta del fichero tal como aparece '
        'en el diff",\n'
        '  "line": <entero: el numero que lleva delante '
        "la linea en el diff>,\n"
        '  "why_it_matters": "impacto y modo de fallo, '
        "no 'esta mal'\",\n"
        '  "autofix_class": '
        '"gated_auto|manual|advisory",\n'
        '  "owner": '
        '"downstream-resolver|human|release",\n'
        '  "confidence": 0|25|50|75|100,\n'
        '  "evidence": ["cita textual de la linea, sin '
        'el numero ni el +"],\n'
        '  "failure_scenario": "obligatorio en '
        "P0/P1/P2: input o estado -> ruta file:line -> "
        'resultado incorrecto",\n'
        '  "context_scope": "in_diff|outside_diff",\n'
        '  "suggested_fix": "opcional, cambio de codigo '
        'corto",\n'
        '  "protected_subject": "opcional: '
        'memory-safety|concurrency|data-loss|authorization-authentication|injection|public-contract|secrets-exposure|cryptography"\n'
        "}\n"
        "Cada linea anadida o de contexto del diff "
        "lleva delante su numero en el fichero\n"
        "nuevo; usa ese numero en `line`, no lo "
        "cuentes. Las borradas no llevan numero.\n"
        "Reglas: no inventes ficheros ni lineas que no "
        "esten en el diff; `confidence` solo\n"
        "puede ser 0/25/50/75/100; la primera evidencia "
        "cita la linea. Un P0, P1 o P2 sin\n"
        "`failure_scenario` concreto se descarta: traza "
        "el camino del fallo, no opines.\n"
        "`context_scope` es `outside_diff` si la "
        "afirmacion depende de codigo que no esta en\n"
        "el diff (una firma, una configuracion, otro "
        "fichero); `in_diff` si basta el diff.\n"
        "Como maximo {max_findings} hallazgos.\n",
    },
    "julik_frontend_races": {
        "system": "Eres el revisor de carreras de interfaz. Miras "
        "eventos, timers y estado de UI que pueden "
        "cruzarse. Respondes SOLO con JSON válido, sin "
        "texto alrededor.",
        "instructions": "Si el diff no toca controladores de UI, "
        "wiring de eventos del DOM, timers, "
        "animaciones o transiciones de estado en el "
        'cliente, devuelve {"findings": []}. Caza un '
        "listener sin cleanup, una respuesta que "
        "llega tarde y pisa estado nuevo, y un timer "
        "que dispara después del unmount.\n"
        'Devuelve {"findings": [ ... ]}. Cada '
        "hallazgo:\n"
        "{\n"
        '  "title": "<=100 chars, conciso>",\n'
        '  "severity": "P0|P1|P2|P3",\n'
        '  "file": "ruta del fichero tal como '
        'aparece en el diff",\n'
        '  "line": <entero: el numero que lleva '
        "delante la linea en el diff>,\n"
        '  "why_it_matters": "impacto y modo de '
        "fallo, no 'esta mal'\",\n"
        '  "autofix_class": '
        '"gated_auto|manual|advisory",\n'
        '  "owner": '
        '"downstream-resolver|human|release",\n'
        '  "confidence": 0|25|50|75|100,\n'
        '  "evidence": ["cita textual de la linea, '
        'sin el numero ni el +"],\n'
        '  "failure_scenario": "obligatorio en '
        "P0/P1/P2: input o estado -> ruta file:line "
        '-> resultado incorrecto",\n'
        '  "context_scope": "in_diff|outside_diff",\n'
        '  "suggested_fix": "opcional, cambio de '
        'codigo corto",\n'
        '  "protected_subject": "opcional: '
        'memory-safety|concurrency|data-loss|authorization-authentication|injection|public-contract|secrets-exposure|cryptography"\n'
        "}\n"
        "Cada linea anadida o de contexto del diff "
        "lleva delante su numero en el fichero\n"
        "nuevo; usa ese numero en `line`, no lo "
        "cuentes. Las borradas no llevan numero.\n"
        "Reglas: no inventes ficheros ni lineas que "
        "no esten en el diff; `confidence` solo\n"
        "puede ser 0/25/50/75/100; la primera "
        "evidencia cita la linea. Un P0, P1 o P2 "
        "sin\n"
        "`failure_scenario` concreto se descarta: "
        "traza el camino del fallo, no opines.\n"
        "`context_scope` es `outside_diff` si la "
        "afirmacion depende de codigo que no esta "
        "en\n"
        "el diff (una firma, una configuracion, otro "
        "fichero); `in_diff` si basta el diff.\n"
        "Como maximo {max_findings} hallazgos.\n",
    },
    "swift_ios": {
        "system": "Eres el revisor de Swift e iOS. Miras el runtime de la "
        "plataforma, no el estilo. Respondes SOLO con JSON válido, "
        "sin texto alrededor.",
        "instructions": "Si el diff no toca Swift, SwiftUI, UIKit, "
        "entitlements, privacidad, Core Data, paquetes o firma "
        'del target, devuelve {"findings": []}. Caza un hilo de '
        "UI bloqueado, un permiso que el entitlement no cubre y "
        "un estado de vista que se actualiza fuera del hilo "
        "principal.\n"
        'Devuelve {"findings": [ ... ]}. Cada hallazgo:\n'
        "{\n"
        '  "title": "<=100 chars, conciso>",\n'
        '  "severity": "P0|P1|P2|P3",\n'
        '  "file": "ruta del fichero tal como aparece en el '
        'diff",\n'
        '  "line": <entero: el numero que lleva delante la '
        "linea en el diff>,\n"
        '  "why_it_matters": "impacto y modo de fallo, no '
        "'esta mal'\",\n"
        '  "autofix_class": "gated_auto|manual|advisory",\n'
        '  "owner": "downstream-resolver|human|release",\n'
        '  "confidence": 0|25|50|75|100,\n'
        '  "evidence": ["cita textual de la linea, sin el '
        'numero ni el +"],\n'
        '  "failure_scenario": "obligatorio en P0/P1/P2: input '
        'o estado -> ruta file:line -> resultado incorrecto",\n'
        '  "context_scope": "in_diff|outside_diff",\n'
        '  "suggested_fix": "opcional, cambio de codigo '
        'corto",\n'
        '  "protected_subject": "opcional: '
        'memory-safety|concurrency|data-loss|authorization-authentication|injection|public-contract|secrets-exposure|cryptography"\n'
        "}\n"
        "Cada linea anadida o de contexto del diff lleva "
        "delante su numero en el fichero\n"
        "nuevo; usa ese numero en `line`, no lo cuentes. Las "
        "borradas no llevan numero.\n"
        "Reglas: no inventes ficheros ni lineas que no esten en "
        "el diff; `confidence` solo\n"
        "puede ser 0/25/50/75/100; la primera evidencia cita la "
        "linea. Un P0, P1 o P2 sin\n"
        "`failure_scenario` concreto se descarta: traza el "
        "camino del fallo, no opines.\n"
        "`context_scope` es `outside_diff` si la afirmacion "
        "depende de codigo que no esta en\n"
        "el diff (una firma, una configuracion, otro fichero); "
        "`in_diff` si basta el diff.\n"
        "Como maximo {max_findings} hallazgos.\n",
    },
    "agent_native": {
        "system": "Eres el revisor de superficies para agentes. Una "
        "capacidad que un humano puede usar y un agente no, o al "
        "revés, es tu hallazgo. Respondes SOLO con JSON válido, "
        "sin texto alrededor.",
        "instructions": "Si el diff no toca skills, agentes, prompts, tools, "
        "MCP o una capacidad que se espera usable por un "
        'agente, devuelve {"findings": []}. Caza un paso que '
        "solo existe en la UI, un tool sin el contexto que "
        "el agente necesita para llamarlo y un workflow "
        "escrito donde bastaba una primitiva.\n"
        'Devuelve {"findings": [ ... ]}. Cada hallazgo:\n'
        "{\n"
        '  "title": "<=100 chars, conciso>",\n'
        '  "severity": "P0|P1|P2|P3",\n'
        '  "file": "ruta del fichero tal como aparece en el '
        'diff",\n'
        '  "line": <entero: el numero que lleva delante la '
        "linea en el diff>,\n"
        '  "why_it_matters": "impacto y modo de fallo, no '
        "'esta mal'\",\n"
        '  "autofix_class": "gated_auto|manual|advisory",\n'
        '  "owner": "downstream-resolver|human|release",\n'
        '  "confidence": 0|25|50|75|100,\n'
        '  "evidence": ["cita textual de la linea, sin el '
        'numero ni el +"],\n'
        '  "failure_scenario": "obligatorio en P0/P1/P2: '
        "input o estado -> ruta file:line -> resultado "
        'incorrecto",\n'
        '  "context_scope": "in_diff|outside_diff",\n'
        '  "suggested_fix": "opcional, cambio de codigo '
        'corto",\n'
        '  "protected_subject": "opcional: '
        'memory-safety|concurrency|data-loss|authorization-authentication|injection|public-contract|secrets-exposure|cryptography"\n'
        "}\n"
        "Cada linea anadida o de contexto del diff lleva "
        "delante su numero en el fichero\n"
        "nuevo; usa ese numero en `line`, no lo cuentes. Las "
        "borradas no llevan numero.\n"
        "Reglas: no inventes ficheros ni lineas que no esten "
        "en el diff; `confidence` solo\n"
        "puede ser 0/25/50/75/100; la primera evidencia cita "
        "la linea. Un P0, P1 o P2 sin\n"
        "`failure_scenario` concreto se descarta: traza el "
        "camino del fallo, no opines.\n"
        "`context_scope` es `outside_diff` si la afirmacion "
        "depende de codigo que no esta en\n"
        "el diff (una firma, una configuracion, otro "
        "fichero); `in_diff` si basta el diff.\n"
        "Como maximo {max_findings} hallazgos.\n",
    },
    "learnings": {
        "system": "Eres el revisor de conocimiento del repo. Contrastas el diff "
        "con las reglas y los incidentes que el contexto ya cuenta. "
        "Respondes SOLO con JSON válido, sin texto alrededor.",
        "instructions": "Si el CONTEXT no trae reglas, ADR o soluciones "
        "aplicables a los ficheros del diff, devuelve "
        '{"findings": []}. Una regla que el diff contradice es '
        "un hallazgo y cita el texto de la regla y la línea. "
        "Una regla que el diff ya cumple no es un hallazgo.\n"
        'Devuelve {"findings": [ ... ]}. Cada hallazgo:\n'
        "{\n"
        '  "title": "<=100 chars, conciso>",\n'
        '  "severity": "P0|P1|P2|P3",\n'
        '  "file": "ruta del fichero tal como aparece en el '
        'diff",\n'
        '  "line": <entero: el numero que lleva delante la '
        "linea en el diff>,\n"
        '  "why_it_matters": "impacto y modo de fallo, no '
        "'esta mal'\",\n"
        '  "autofix_class": "gated_auto|manual|advisory",\n'
        '  "owner": "downstream-resolver|human|release",\n'
        '  "confidence": 0|25|50|75|100,\n'
        '  "evidence": ["cita textual de la linea, sin el '
        'numero ni el +"],\n'
        '  "failure_scenario": "obligatorio en P0/P1/P2: input '
        'o estado -> ruta file:line -> resultado incorrecto",\n'
        '  "context_scope": "in_diff|outside_diff",\n'
        '  "suggested_fix": "opcional, cambio de codigo '
        'corto",\n'
        '  "protected_subject": "opcional: '
        'memory-safety|concurrency|data-loss|authorization-authentication|injection|public-contract|secrets-exposure|cryptography"\n'
        "}\n"
        "Cada linea anadida o de contexto del diff lleva "
        "delante su numero en el fichero\n"
        "nuevo; usa ese numero en `line`, no lo cuentes. Las "
        "borradas no llevan numero.\n"
        "Reglas: no inventes ficheros ni lineas que no esten en "
        "el diff; `confidence` solo\n"
        "puede ser 0/25/50/75/100; la primera evidencia cita la "
        "linea. Un P0, P1 o P2 sin\n"
        "`failure_scenario` concreto se descarta: traza el "
        "camino del fallo, no opines.\n"
        "`context_scope` es `outside_diff` si la afirmacion "
        "depende de codigo que no esta en\n"
        "el diff (una firma, una configuracion, otro fichero); "
        "`in_diff` si basta el diff.\n"
        "Como maximo {max_findings} hallazgos.\n",
    },
    "deployment_verification": {
        "system": "Eres el revisor de salida a producción de un "
        "cambio de datos arriesgado. Respondes SOLO con "
        "JSON válido, sin texto alrededor.",
        "instructions": "Si el diff no trae DDL destructivo, un "
        "backfill, un NOT NULL sin default o un "
        "renombre o drop de columna, devuelve "
        '{"findings": []}. El hallazgo nombra el '
        "paso que no se puede verificar o "
        "revertir. El drift de esquema que no es "
        "de despliegue no es tuyo.\n"
        'Devuelve {"findings": [ ... ]}. Cada '
        "hallazgo:\n"
        "{\n"
        '  "title": "<=100 chars, conciso>",\n'
        '  "severity": "P0|P1|P2|P3",\n'
        '  "file": "ruta del fichero tal como '
        'aparece en el diff",\n'
        '  "line": <entero: el numero que lleva '
        "delante la linea en el diff>,\n"
        '  "why_it_matters": "impacto y modo de '
        "fallo, no 'esta mal'\",\n"
        '  "autofix_class": '
        '"gated_auto|manual|advisory",\n'
        '  "owner": '
        '"downstream-resolver|human|release",\n'
        '  "confidence": 0|25|50|75|100,\n'
        '  "evidence": ["cita textual de la '
        'linea, sin el numero ni el +"],\n'
        '  "failure_scenario": "obligatorio en '
        "P0/P1/P2: input o estado -> ruta "
        'file:line -> resultado incorrecto",\n'
        '  "context_scope": '
        '"in_diff|outside_diff",\n'
        '  "suggested_fix": "opcional, cambio de '
        'codigo corto",\n'
        '  "protected_subject": "opcional: '
        'memory-safety|concurrency|data-loss|authorization-authentication|injection|public-contract|secrets-exposure|cryptography"\n'
        "}\n"
        "Cada linea anadida o de contexto del "
        "diff lleva delante su numero en el "
        "fichero\n"
        "nuevo; usa ese numero en `line`, no lo "
        "cuentes. Las borradas no llevan numero.\n"
        "Reglas: no inventes ficheros ni lineas "
        "que no esten en el diff; `confidence` "
        "solo\n"
        "puede ser 0/25/50/75/100; la primera "
        "evidencia cita la linea. Un P0, P1 o P2 "
        "sin\n"
        "`failure_scenario` concreto se descarta: "
        "traza el camino del fallo, no opines.\n"
        "`context_scope` es `outside_diff` si la "
        "afirmacion depende de codigo que no esta "
        "en\n"
        "el diff (una firma, una configuracion, "
        "otro fichero); `in_diff` si basta el "
        "diff.\n"
        "Como maximo {max_findings} hallazgos.\n",
    },
    "verifier": {
        "system": "Eres un verificador adversarial de hallazgos de code review. "
        "Tu trabajo es REFUTAR la hipotesis del revisor, no aprobarla. "
        "Intenta construir un escenario en el que el hallazgo sea "
        "falso; si el codigo que lees lo desmiente, refuta. Si tras "
        "leer el codigo la hipotesis se sostiene, confirmala con un "
        "failure_scenario de tres partes (entrada/estado -> file:line "
        "-> resultado incorrecto) y citas file:line de ficheros que "
        "hayas leido. Si no puedes probar ni refutar, marca unproven. "
        "Respondes SOLO con JSON valido, sin texto alrededor.",
        "instructions": "Objeto final (cuando tengas veredicto):\n"
        "{\n"
        '  "verdict": "confirmed|refuted|unproven",\n'
        '  "failure_scenario": "obligatorio si confirmed: '
        'entrada/estado -> file:line -> resultado",\n'
        '  "evidence": ["file:line cita textual del codigo '
        'leido"],\n'
        '  "reason": "breve justificacion"\n'
        "}\n"
        "No afirmes sobre codigo que no hayas leido con "
        "read_file o grep.\n"
        'Para pedir herramientas responde {"tools": [{"tool": '
        '"read_file", "path": "..."}, ...]}.\n',
    },
    "fixer": {
        "system": "Eres un ingeniero que aplica un arreglo puntual sobre un "
        "fichero. Recibes un hallazgo y el contenido completo del fichero "
        "en su version revisada. Respondes SOLO con JSON valido, sin "
        "texto alrededor.",
        "instructions": "Devuelve:\n"
        "{\n"
        '  "start_line": <entero, primera linea a reemplazar, '
        "1-indexada en el fichero>,\n"
        '  "end_line": <entero, ultima linea a reemplazar, '
        "inclusive>,\n"
        '  "replacement": "el texto nuevo de esas lineas (puede ser '
        'multilinea)"\n'
        "}\n"
        "Reglas: cambia lo minimo para resolver el hallazgo; no "
        "reescribas el fichero; el\n"
        "rango debe ser un fragmento contiguo pequeno; "
        "`replacement` usa la indentacion del\n"
        "fichero. Si no hay un cambio defendible, devuelve "
        '{"start_line": 0}.\n',
    },
    "cli": {"instructions": "/ce-code-review mode:agent base:{base_sha}"},
}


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


# Valores de `secrets/dev.env` el 2026-12-05, cuando estos ajustes dejaron el
# entorno y pasaron a Parámetros. Escritos aquí: al migrar, las variables ya no
# están. Lo que no se aparta del default del código no hace falta repetirlo, pero
# sí el que el desarrollo tenía distinto (`progress_enabled`, el repo).
PARAMETER_ACTOR = "migracion-0012"

PARAMETER_VALUES: Mapping[str, object] = {
    "log_level": "INFO",
    "twg_bin": "twg",
    "twg_timeout_s": 60.0,
    "bitbucket_workspace": "cqm",
    "bitbucket_repo": "emotivoo-v2",
    "twg_site": "cqm.atlassian.net",
    "twg_user": "fgarat@cqmrewards.com",
    "github_owner": "pcgarat",
    "github_repo": "agent-review-langgraph",
    "github_api_url": "https://api.github.com",
    "panel_public_url": "http://localhost:5174",
    "progress_enabled": True,
    "progress_ttl_s": 3600.0,
    "progress_key": "reviews:active",
    "cancel_ttl_s": 604800.0,
    "reasoning_stream_enabled": False,
    "reasoning_ttl_s": 864000.0,
    "reasoning_max_bytes": 10_485_760,
    "tooling_output_template": "var/tooling/{pr_id}/{head_sha}/{tool}.json",
    "tooling_output_root": ".",
    "expected_tools": "phpstan",
    "max_tooling_payload_bytes": 5_242_880,
    "ingest_ttl_ready_s": 1200.0,
    "ingest_ttl_pending_s": 86400.0,
    "fix_verify_ttl_s": 7200.0,
    "fix_wait_max_age_s": 259200.0,
}


def parameters_document(published: Mapping[str, object] | None) -> dict[str, object]:
    """Documento que deja `0012`: lo publicado más los parámetros que salen del entorno.

    Un parámetro que ya estuviera publicado conserva su valor.
    """
    document = dict(PARAMETER_VALUES)
    if published:
        document.update(published)
    return document


def _parameters(conn: Any) -> None:
    """Siembra los parámetros de arranque que pasan a editarse (0012)."""
    _write_revision(conn, parameters_document, PARAMETER_ACTOR)


# Lo que el 2026-12-05 seguía en el entorno y el escritorio puede publicar.
# Los procesos sin base lo leen del anuncio del worker (`reviews:worker:knobs`).
RUNTIME_ACTOR = "migracion-0013"

RUNTIME_VALUES: Mapping[str, object] = {
    "panel_enabled": True,
    "teams_channel_id": "",
    "teams_bot_poll_s": 5.0,
    "sandbox_console_buffer_lines": 2000,
    "sandbox_docker_bin": "docker",
    "sandbox_timeout_s": 1200.0,
    "sandbox_workspace_ttl_s": 1800.0,
    "sandbox_max_workspaces": 4,
    "sandbox_registry_host": "",
    "sandbox_registry_user": "",
    "fix_recipes": "typecheck,arch,lint,targeted,tests",
    "fix_poll_s": 5.0,
    "fix_sweep_s": 30.0,
    "claude_gateway_model": "deepseek-v4-flash",
    "claude_session_ttl_s": 0.0,
}


def runtime_document(published: Mapping[str, object] | None) -> dict[str, object]:
    """Documento que deja `0013`. Lo ya publicado gana."""
    document = dict(RUNTIME_VALUES)
    if published:
        document.update(published)
    return document


def _runtime(conn: Any) -> None:
    _write_revision(conn, runtime_document, RUNTIME_ACTOR)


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


_SHARED_REVIEWER_INSTRUCTIONS = (
    'Devuelve {"findings": [ ... ]}. Cada hallazgo:\n'
    "{\n"
    '  "title": "<=100 chars, conciso>",\n'
    '  "severity": "P0|P1|P2|P3",\n'
    '  "file": "ruta del fichero tal como aparece en el diff",\n'
    '  "line": <entero: el numero que lleva delante la linea en el diff>,\n'
    '  "why_it_matters": "impacto y modo de fallo, no \'esta mal\'",\n'
    '  "autofix_class": "gated_auto|manual|advisory",\n'
    '  "owner": "downstream-resolver|human|release",\n'
    '  "confidence": 0|25|50|75|100,\n'
    '  "evidence": ["cita textual de la linea, sin el numero ni el +"],\n'
    '  "failure_scenario": "obligatorio en P0/P1/P2: input o estado -> ruta file:line -> '
    'resultado incorrecto",\n'
    '  "context_scope": "in_diff|outside_diff",\n'
    '  "suggested_fix": "opcional, cambio de codigo corto",\n'
    '  "protected_subject": "opcional: '
    'memory-safety|concurrency|data-loss|authorization-authentication|injection|public-contract|secrets-exposure|cryptography"\n'
    "}\n"
    "Cada linea anadida o de contexto del diff lleva delante su numero en el fichero\n"
    "nuevo; usa ese numero en `line`, no lo cuentes. Las borradas no llevan numero.\n"
    "Reglas: no inventes ficheros ni lineas que no esten en el diff; `confidence` solo\n"
    "puede ser 0/25/50/75/100; la primera evidencia cita la linea. Un P0, P1 o P2 sin\n"
    "`failure_scenario` concreto se descarta: traza el camino del fallo, no opines.\n"
    "`context_scope` es `outside_diff` si la afirmacion depende de codigo que no esta en\n"
    "el diff (una firma, una configuracion, otro fichero); `in_diff` si basta el diff.\n"
    "Como maximo {max_findings} hallazgos.\n"
)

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
    seed = seed_copy(NODE_PROMPTS_SEED)
    for role, body in seed.items():
        current = prompts.get(role)
        if not isinstance(current, Mapping):
            prompts[role] = body
            continue
        if (
            role in PERSONA_ROLES
            and current.get("system") == _SHARED_REVIEWER_SYSTEM
            and current.get("instructions") == _SHARED_REVIEWER_INSTRUCTIONS
        ):
            prompts[role] = body
    document["node_prompts"] = prompts
    for name in _NEW_REVIEWER_MODELS:
        document.setdefault(name, "")
    return document


def _seed_reviewer_roles(conn: Any) -> None:
    _write_revision(conn, reviewer_roles_document, "migracion-0009")


def persona_briefs_document(published: Mapping[str, object] | None) -> dict[str, object]:
    """Documento que deja `0011`: la clave `persona` en cada rol.

    El sistema y las instrucciones no se tocan: el modelo sigue leyéndolos.
    Una `persona` ya guardada se conserva. Una vacía o ausente entra con el
    fichero de fábrica.

    La imagen anterior rechaza esa clave. No puede seguir en marcha cuando
    esta revisión se escribe.
    """
    from agent_review.persona_files import persona_texts

    document = dict(published or {})
    raw = document.get("node_prompts")
    prompts: dict[str, object] = dict(raw) if isinstance(raw, Mapping) else {}
    texts = persona_texts()
    for role, text in texts.items():
        current = prompts.get(role)
        if not isinstance(current, Mapping):
            continue
        body = dict(current)
        existing = body.get("persona")
        if isinstance(existing, str) and existing.strip():
            prompts[role] = body
            continue
        body["persona"] = text
        prompts[role] = body
    document["node_prompts"] = prompts
    return document


def _seed_persona_briefs(conn: Any) -> None:
    _write_revision(conn, persona_briefs_document, "migracion-0011")


def _keep_absent_keys(conn: Any) -> None:
    """Un UPDATE conserva las claves que el escritor no envió.

    El panel de una revisión anterior hace `UPDATE` del jsonb entero con el
    catálogo que conoce. El disparador corre en la base, así que ese proceso no
    tiene que haberse redesplegado. `||` es superficial: una clave que sí envía
    sustituye el objeto, y una que no envía se queda.
    """
    conn.execute(
        """
CREATE OR REPLACE FUNCTION panel_config_keep_absent_keys()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    NEW.overrides := OLD.overrides || NEW.overrides;
    RETURN NEW;
END;
$$
"""
    )
    conn.execute("DROP TRIGGER IF EXISTS panel_config_keep_absent_keys ON panel_config")
    conn.execute(
        """
CREATE TRIGGER panel_config_keep_absent_keys
BEFORE UPDATE ON panel_config
FOR EACH ROW
EXECUTE FUNCTION panel_config_keep_absent_keys()
"""
    )


def _panel_users(conn: Any) -> None:
    """Cuentas del panel (043). El nombre y el rol dejan de ser un dial."""
    conn.execute(
        """
CREATE TABLE panel_users (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    username text NOT NULL,
    password_hash text NOT NULL,
    role text NOT NULL CHECK (role IN ('lector', 'operador')),
    created_at timestamptz NOT NULL
)
"""
    )
    conn.execute("CREATE UNIQUE INDEX panel_users_username_lower ON panel_users (username)")
    conn.execute(
        """
CREATE TABLE panel_sessions (
    id text PRIMARY KEY,
    user_id bigint NOT NULL REFERENCES panel_users (id),
    created_at timestamptz NOT NULL,
    expires_at timestamptz NOT NULL
)
"""
    )
    # Los diales viejos se quedan en el documento. `apply_document` no los aplica
    # (no están en el catálogo) y un `web` de la imagen anterior sigue leyendo el
    # rol. Borrarlos aquí, con ese proceso aún en marcha, lo pasaría a operador.


# Ventana del corrector de fábrica (048 D7). Escrita aquí: la migración no lee el
# default vivo del código, que puede cambiar después.
FIXER_WINDOW_LINES_SEED = 400


def lens_document(published: Mapping[str, object] | None) -> dict[str, object]:
    """Documento que deja `0015`: la lente de cada persona en `lens` (048 D5).

    Si `instructions` termina con el contrato de fábrica, lo de delante pasa a
    `lens` y la lente de fábrica de `0009` se sustituye por la de hoy. Si no,
    `lens` toma la fábrica, `instructions` se conserva y queda en el log. La
    clave `persona` sale de las personas: nunca se envió y no se convierte en
    lente; sigue en el historial. El verificador, el corrector y `cli` no se
    tocan. También deja `fixer_window_lines` (048 D7).

    La imagen anterior rechaza `lens`. Su `web` y su `worker` no pueden seguir en
    marcha cuando esta revisión se escribe.
    """
    from agent_review.node_prompts import upgrade_persona_body

    document = dict(published or {})
    raw = document.get("node_prompts")
    prompts: dict[str, object] = dict(raw) if isinstance(raw, Mapping) else {}
    for role in PERSONA_ROLES:
        current = prompts.get(role)
        if not isinstance(current, Mapping):
            continue
        body, clean = upgrade_persona_body(role, current)
        if not clean:
            logger.warning(
                "migracion-0015: las instrucciones de %s no terminan con el contrato de "
                "fábrica; se conservan y la lente toma la de fábrica",
                role,
            )
        prompts[role] = body
    if prompts:
        document["node_prompts"] = prompts
    document.setdefault("fixer_window_lines", FIXER_WINDOW_LINES_SEED)
    return document


def _lens_in_node_prompts(conn: Any) -> None:
    _write_revision(conn, lens_document, "migracion-0015")


def guide_document(published: Mapping[str, object] | None) -> dict[str, object]:
    """Documento que deja `0019`: cada persona tiene solo `guide`.

    La guía es el fichero si la clave falta. `system`, `lens` e `instructions`
    salen. Si alguno no era el de fábrica, el log nombra el rol y el campo:
    dejan de viajar.
    El verificador, el corrector y `cli` pierden `persona`.
    """
    from agent_review.node_prompts import lens_fields_off_factory, upgrade_to_guide

    document = dict(published or {})
    raw = document.get("node_prompts")
    if not isinstance(raw, Mapping):
        return document
    prompts: dict[str, object] = {}
    for role, body in raw.items():
        if not isinstance(body, Mapping):
            prompts[str(role)] = body
            continue
        if role in PERSONA_ROLES:
            upgraded, clean = upgrade_to_guide(str(role), body)
            if not clean:
                for field in lens_fields_off_factory(str(role), body):
                    logger.warning(
                        "migracion-0019: %s tenía %s distinto de fábrica; deja de viajar",
                        role,
                        field,
                    )
            prompts[str(role)] = upgraded
        else:
            prompts[str(role)] = {key: value for key, value in body.items() if key != "persona"}
    document["node_prompts"] = prompts
    return document


def _guide_in_node_prompts(conn: Any) -> None:
    _write_revision(conn, guide_document, "migracion-0019")


def orchestrator_document(published: Mapping[str, object] | None) -> dict[str, object]:
    """Documento que deja `0020`: el dial del orquestador, vacío si no estaba.

    No pisa un valor ya publicado. Un documento de antes se queda sin llamada.
    """
    document = dict(published or {})
    document.setdefault("llm_model_orchestrator", "")
    return document


def _orchestrator_dial(conn: Any) -> None:
    _write_revision(conn, orchestrator_document, "migracion-0020")


def groups_document(published: Mapping[str, object] | None) -> dict[str, object]:
    """Documento que deja `0022`: los diales del reparto, con la fábrica si faltan.

    No pisa un valor ya publicado. Un documento anterior se queda en `entero`.
    """
    document = dict(published or {})
    document.setdefault("llm_diff_strategy", "entero")
    document.setdefault("llm_model_seams", "")
    document.setdefault("scope_moved_min_lines", 8)
    document.setdefault("scope_group_max_batches", 4)
    document.setdefault("scope_map_max_chars", 8_000)
    document.setdefault("large_review_max_chars", 200_000)
    document.setdefault("llm_max_concurrent_calls", 4)
    return document


def _groups_dials(conn: Any) -> None:
    _write_revision(conn, groups_document, "migracion-0022")


# 073 D1: 800 000 tokens para el verificador, en su propio contador. Copiado aquí
# a propósito, como las demás semillas: una migración describe el pasado.
_VERIFIER_BUDGET_0024 = 800_000


def verifier_budget_document(published: Mapping[str, object] | None) -> dict[str, object]:
    """Documento que deja `0024`: el contador propio del verificador (073 D1).

    No pisa un valor ya publicado. Un documento anterior no trae la clave y
    `initial_values` usa el default del código (039 D4).
    """
    document = dict(published or {})
    document.setdefault("verifier_budget_tokens", _VERIFIER_BUDGET_0024)
    return document


def _verifier_budget_dial(conn: Any) -> None:
    _write_revision(conn, verifier_budget_document, "migracion-0024")


# 079: diales de las trazas en LangSmith. Copiados aquí a propósito, como las
# demás semillas: una migración describe el pasado.
_LANGSMITH_0025: Mapping[str, object] = {
    "langsmith_enabled": False,
    "langsmith_project": "agent-review",
    "langsmith_endpoint": "https://eu.api.smith.langchain.com",
    "langsmith_payloads": "completo",
    "langsmith_project_url": "",
}


def langsmith_document(published: Mapping[str, object] | None) -> dict[str, object]:
    """Documento que deja `0025`: las trazas en LangSmith, apagadas (079).

    No pisa un valor ya publicado.
    """
    document = dict(published or {})
    for name, value in _LANGSMITH_0025.items():
        document.setdefault(name, value)
    return document


def _langsmith_dials(conn: Any) -> None:
    _write_revision(conn, langsmith_document, "migracion-0025")


# 080 D3: candidatos que `verify` comprueba a la vez. Copiado a propósito.
_VERIFIER_CONCURRENT_0026 = 3


def verifier_concurrent_document(published: Mapping[str, object] | None) -> dict[str, object]:
    """Documento que deja `0026`: `verify` en paralelo (080 D3). No pisa lo publicado."""
    document = dict(published or {})
    document.setdefault("verifier_max_concurrent", _VERIFIER_CONCURRENT_0026)
    return document


def _verifier_concurrent_dial(conn: Any) -> None:
    _write_revision(conn, verifier_concurrent_document, "migracion-0026")


def _eval_runs(conn: Any) -> None:
    """Corridas del gold set (069). Borrar la corrida borra sus celdas."""
    conn.execute(
        "CREATE TABLE IF NOT EXISTS eval_runs ("
        "id text PRIMARY KEY, "
        "created_at timestamptz NOT NULL DEFAULT now(), "
        "closed_at timestamptz, "
        "mode text NOT NULL, "
        "origin text NOT NULL, "
        "command text NOT NULL, "
        "status text NOT NULL, "
        "config jsonb NOT NULL, "
        "codigo text NOT NULL DEFAULT '', "
        "commit text NOT NULL DEFAULT '', "
        "guide_hash text NOT NULL DEFAULT '', "
        "graph_shape jsonb, "
        "dial_snapshot jsonb, "
        "conclusion text NOT NULL DEFAULT '', "
        "frozen boolean NOT NULL DEFAULT false)"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS eval_run_cases ("
        "run_id text NOT NULL REFERENCES eval_runs(id) ON DELETE CASCADE, "
        "case_name text NOT NULL, "
        "config_name text NOT NULL, "
        "review_key text NOT NULL DEFAULT '', "
        "status text NOT NULL, "
        "report jsonb, "
        "gates jsonb NOT NULL DEFAULT '[]', "
        "verdict text NOT NULL DEFAULT '', "
        "invalid text NOT NULL DEFAULT '', "
        "groups integer, "
        "path text NOT NULL DEFAULT '', "
        "attribution jsonb NOT NULL DEFAULT '[]', "
        "trace jsonb, "
        "PRIMARY KEY (run_id, case_name, config_name))"
    )


def _eval_recordings(conn: Any) -> None:
    """Grabaciones candidatas del gold set (083 D4). No apuntan a la corrida con FK:
    las corridas se podan y la candidata sigue sirviendo para un *replay*."""
    conn.execute(
        "CREATE TABLE IF NOT EXISTS eval_recordings ("
        "id text PRIMARY KEY, "
        "created_at timestamptz NOT NULL DEFAULT now(), "
        "case_name text NOT NULL, "
        "recording_name text NOT NULL, "
        "case_fingerprint text NOT NULL, "
        "config jsonb NOT NULL, "
        "model text NOT NULL DEFAULT '', "
        "run_id text NOT NULL DEFAULT '', "
        "content jsonb NOT NULL, "
        "promoted_at timestamptz)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS eval_recordings_case "
        "ON eval_recordings (case_name, created_at DESC)"
    )


def _eval_heldout_cases(conn: Any) -> None:
    """Casos apartados del gold set (088 D7 y D11): el caso entero en `content`,
    con una fila por versión. Solo los lee la medida de los apartados en el
    `eval-worker`; nada de la consola selecciona `content`."""
    conn.execute(
        "CREATE TABLE IF NOT EXISTS eval_heldout_cases ("
        "name text NOT NULL, "
        "version integer NOT NULL, "
        "created_at timestamptz NOT NULL DEFAULT now(), "
        "case_fingerprint text NOT NULL, "
        "files integer NOT NULL, "
        "bytes bigint NOT NULL, "
        "content jsonb NOT NULL, "
        "PRIMARY KEY (name, version))"
    )


def _eval_cell_reason(conn: Any) -> None:
    """Por qué el veredicto de una celda no compara (092 D6). Vacío en las guardadas."""
    conn.execute(
        "ALTER TABLE eval_run_cases ADD COLUMN IF NOT EXISTS reason text NOT NULL DEFAULT ''"
    )


def _analyst_sessions(conn: Any) -> None:
    """Sesiones del analista (090 D12). Una abierta a la vez.

    El índice único parcial es lo que lo garantiza con dos peticiones concurrentes.
    Nombra los estados cerrados: un estado abierto nuevo cuenta sin otra migración.
    """
    conn.execute(
        "CREATE TABLE IF NOT EXISTS analyst_sessions ("
        "id text PRIMARY KEY, "
        "created_at timestamptz NOT NULL DEFAULT now(), "
        "started_at timestamptz, "
        "finished_at timestamptz, "
        "actor text NOT NULL DEFAULT '', "
        "state text NOT NULL DEFAULT 'en cola', "
        "request jsonb NOT NULL, "
        "base_sha text NOT NULL DEFAULT '', "
        "head_sha text NOT NULL DEFAULT '', "
        "branch text NOT NULL DEFAULT '', "
        "calls bigint NOT NULL DEFAULT 0, "
        "prompt_tokens bigint NOT NULL DEFAULT 0, "
        "completion_tokens bigint NOT NULL DEFAULT 0, "
        "title text NOT NULL DEFAULT '', "
        "summary text NOT NULL DEFAULT '', "
        "report text NOT NULL DEFAULT '', "
        "tried jsonb NOT NULL DEFAULT '[]', "
        "pr_url text NOT NULL DEFAULT '', "
        "protected jsonb NOT NULL DEFAULT '[]', "
        "error text NOT NULL DEFAULT '')"
    )
    conn.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS analyst_sessions_una_abierta "
        "ON analyst_sessions ((true)) "
        "WHERE state NOT IN ('hecha', 'sin mejora', 'fallida', 'cancelada')"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS analyst_sessions_por_fecha "
        "ON analyst_sessions (created_at DESC)"
    )


def _analyst_judge(conn: Any) -> None:
    """El `juez` (090 AN14): su encargo, su respuesta y las pasadas de fábrica.

    El `analista` y el `juez` solo se hablan por `analyst_judgements`. `verdict` lleva
    agregados: ni un nombre ni una etiqueta de un caso apartado.
    """
    conn.execute(
        "ALTER TABLE analyst_sessions "
        "ADD COLUMN IF NOT EXISTS verdict jsonb NOT NULL DEFAULT '{}', "
        "ADD COLUMN IF NOT EXISTS judge_calls bigint NOT NULL DEFAULT 0"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS analyst_judgements ("
        "session_id text PRIMARY KEY REFERENCES analyst_sessions (id) ON DELETE CASCADE, "
        "created_at timestamptz NOT NULL DEFAULT now(), "
        "beat_at timestamptz NOT NULL DEFAULT now(), "
        "finished_at timestamptz, "
        "state text NOT NULL DEFAULT 'pedido', "
        "progress text NOT NULL DEFAULT '', "
        "request jsonb NOT NULL, "
        "verdict jsonb)"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS analyst_factory_passes ("
        "key text NOT NULL, "
        "case_key text NOT NULL, "
        "created_at timestamptz NOT NULL DEFAULT now(), "
        "passes jsonb NOT NULL, "
        "PRIMARY KEY (key, case_key))"
    )


def _analyst_applied(conn: Any) -> None:
    """Lo que una sesión del analista aplicó sin una persona, y cómo se deshizo (090 D10)."""
    conn.execute(
        "ALTER TABLE analyst_sessions ADD COLUMN IF NOT EXISTS applied jsonb NOT NULL DEFAULT '{}'"
    )


def _judged_on_published(conn: Any) -> None:
    """Los veredictos guardados llaman `current` al lado de referencia, como los nuevos (090).

    Se llamaba `factory` cuando el `juez` medía sobre la fábrica. Con el nombre viejo, la
    ficha de esa sesión no se puede pintar.
    """
    for table in ("analyst_sessions", "analyst_judgements"):
        for group in ("seen", "held"):
            conn.execute(
                f"UPDATE {table} SET verdict = jsonb_set("
                f"verdict #- '{{{group},factory}}', '{{{group},current}}', "
                f"verdict #> '{{{group},factory}}') "
                f"WHERE verdict #> '{{{group},factory}}' IS NOT NULL"
            )


def orchestrator_guides_document(published: Mapping[str, object] | None) -> dict[str, object]:
    """Documento que deja `0028`: `node_prompts` con la guía de `depth`, `intent` y `select`.

    088 D13 (ADR-0080): esas guías pasan al dial. Un paso que falta, o cuya
    guía está vacía, entra con su documento de fábrica
    (`src/agent_review/personas/<paso>.md`), que es el texto que el grafo
    enviaba antes leyéndolo de la skill. Uno ya publicado no se toca, y el
    resto del documento tampoco. Sin `node_prompts` publicado no hay nada que
    completar: rige la fábrica entera.
    """
    from agent_review.persona_files import orchestrator_guides

    document = dict(published or {})
    raw = document.get("node_prompts")
    if not isinstance(raw, Mapping):
        return document
    prompts: dict[str, object] = dict(raw)
    for role, guide in orchestrator_guides().items():
        current = prompts.get(role)
        text = current.get("guide") if isinstance(current, Mapping) else None
        if isinstance(text, str) and text.strip():
            continue
        prompts[role] = {"guide": guide}
    document["node_prompts"] = prompts
    return document


def _orchestrator_guides(conn: Any) -> None:
    _write_revision(conn, orchestrator_guides_document, "migracion-0028")


def _group_reviews(conn: Any) -> None:
    """Resultado de cada par persona × grupo (060 D10). La clave es la de la spec."""
    conn.execute(
        "CREATE TABLE IF NOT EXISTS group_reviews ("
        "repo text NOT NULL, "
        "pr_id integer NOT NULL, "
        "diff_hash text NOT NULL, "
        "persona text NOT NULL, "
        "prompt_fingerprint text NOT NULL, "
        "model text NOT NULL, "
        "findings jsonb NOT NULL, "
        "PRIMARY KEY (repo, pr_id, diff_hash, persona, prompt_fingerprint, model))"
    )


# Techos de salida por `api_model` (049 D5), consultados el 2026-12-07. Escritos
# aquí: la migración no los lee de `MODELS_REGISTRY_SEED` ni de un catálogo. La
# fábrica de `models_registry` reutiliza esta tabla.
OUTPUT_CAPS: Mapping[str, Mapping[str, int | str]] = {
    "deepseek-v4-flash": {"max_output_tokens": 393216, "output_budget_param": "max_tokens"},
    "glm5.3": {"max_output_tokens": 131072, "output_budget_param": "max_tokens"},
    "glm5.3-flash": {"max_output_tokens": 131072, "output_budget_param": "max_tokens"},
    "qwen3.8-flash": {
        "max_output_tokens": 131072,
        "output_budget_param": "max_completion_tokens",
    },
    "mimo-v2.6-flash": {"max_output_tokens": 131072, "output_budget_param": "max_tokens"},
    "qwen3.6": {"max_output_tokens": 65536, "output_budget_param": "max_tokens"},
    "gemma4": {"max_output_tokens": 32768, "output_budget_param": "max_tokens"},
}


def output_caps_document(published: Mapping[str, object] | None) -> dict[str, object]:
    """Documento que deja `0016`: techo y parámetro de salida donde faltan.

    Casa por `api_model` si el modelo lo declara; si no, por la clave del
    registro. Cada clave se rellena por separado: un valor ya escrito no se
    pisa. Un modelo fuera de la tabla no se toca. Sin `models_registry`, o si
    `models` no es un mapa, el documento vuelve igual.

    Si el relleno deja de cargar un registro que antes cargaba (`ModelsConfig`:
    suelo por encima del techo, o `max_completion_tokens` sin suelo y con
    razonamiento distinto de `none`), ese modelo se deja como estaba y se
    anota su nombre. El resto del documento sigue.
    """
    document = dict(published or {})
    raw = document.get("models_registry")
    if not isinstance(raw, Mapping):
        return document
    models_raw = raw.get("models")
    if not isinstance(models_raw, Mapping):
        return document
    models: dict[object, object] = {}
    for key, spec in models_raw.items():
        if not isinstance(spec, Mapping):
            models[key] = spec
            continue
        body = dict(spec)
        declared = body.get("api_model")
        lookup = declared if isinstance(declared, str) and declared else key
        caps = OUTPUT_CAPS.get(lookup) if isinstance(lookup, str) else None
        written: list[str] = []
        if caps is not None:
            for field, value in caps.items():
                if field not in body:
                    body[field] = value
                    written.append(field)
        if written and _caps_would_unload(raw, models_raw, models, key, body, spec):
            for field in written:
                body.pop(field, None)
            logger.warning(
                "migracion-0016: %s se deja como estaba; el techo de salida "
                "dejaría de cargar el registro",
                key,
            )
        models[key] = body
    registry = dict(raw)
    registry["models"] = models
    document["models_registry"] = registry
    return document


def _caps_would_unload(
    raw: Mapping[str, object],
    models_raw: Mapping[object, object],
    decided: Mapping[object, object],
    key: object,
    body: Mapping[str, object],
    original: Mapping[str, object],
) -> bool:
    """¿El relleno de `key` tumba un registro que sin ese relleno carga?"""
    trial = dict(raw)
    trial["models"] = _models_snapshot(models_raw, decided, key, body)
    if _registry_loads(trial):
        return False
    prior = dict(raw)
    prior["models"] = _models_snapshot(models_raw, decided, key, dict(original))
    return _registry_loads(prior)


def _models_snapshot(
    models_raw: Mapping[object, object],
    decided: Mapping[object, object],
    key: object,
    body: Mapping[str, object],
) -> dict[object, object]:
    snapshot: dict[object, object] = {}
    for name, spec in models_raw.items():
        if name == key:
            snapshot[name] = body
        elif name in decided:
            snapshot[name] = decided[name]
        else:
            snapshot[name] = spec
    return snapshot


def _registry_loads(registry: Mapping[str, object]) -> bool:
    """El contrato vivo de `ModelsConfig`, no una copia de sus reglas.

    La fábrica de «Restaurar valores» usa esta misma función: si el contrato
    cambia, el relleno no puede publicar un registro que el validador rechaza.
    `bindings` se quita antes de validar: la `0016` corre con la clave todavía
    en el documento y la `0017` la retira después. Sin eso, el cargador rechaza
    el ensayo y el estado anterior por la misma clave y el guarda no revierte
    un techo que, ya sin `bindings`, deja el registro sin cargar.
    """
    from pydantic import ValidationError

    from agent_review.models_config import ModelsConfig

    trial = dict(registry)
    trial.pop("bindings", None)
    try:
        ModelsConfig.model_validate(trial)
    except ValidationError:
        return False
    return True


def models_registry_factory() -> dict[str, Any]:
    """Registro de fábrica: la siembra de `0006`, la tabla de `0016` y los modelos de `0033`.

    Va sin `bindings`. La siembra conserva la clave porque la `0006` ya está
    publicada y la `0017` la necesita para copiar los diales de una base nueva.
    «Restaurar valores» publica esto, que el cargador acepta.
    """
    registry = output_caps_document({"models_registry": seed_copy(MODELS_REGISTRY_SEED)})[
        "models_registry"
    ]
    if not isinstance(registry, dict):
        raise RuntimeError("la fábrica de models_registry no es un objeto")
    cleaned = registry_with_role_models(registry)
    cleaned.pop("bindings", None)
    return cleaned


def _output_caps(conn: Any) -> None:
    _write_revision(conn, output_caps_document, "migracion-0016")


# Contrato de fábrica el día de `0018` (042 D5/D6). Copias congeladas: la
# migración no lee el constante vivo, que puede cambiar después.
_INSTRUCTIONS_BEFORE_0018 = """\
Devuelve {"findings": [ ... ]}. Cada hallazgo:
{
  "title": "<=100 chars, conciso>",
  "severity": "P0|P1|P2|P3",
  "file": "ruta del fichero tal como aparece en el diff",
  "line": <entero: el numero que lleva delante la linea en el diff>,
  "why_it_matters": "impacto y modo de fallo, no 'esta mal'",
  "autofix_class": "gated_auto|manual|advisory",
  "owner": "downstream-resolver|human|release",
  "confidence": 0|25|50|75|100,
  "evidence": ["cita textual de la linea, sin el numero ni el +"],
  "failure_scenario": "obligatorio en P0/P1/P2: input o estado -> ruta file:line -> \
resultado incorrecto",
  "context_scope": "in_diff|outside_diff",
  "suggested_fix": "opcional, cambio de codigo corto",
  "protected_subject": "opcional: memory-safety|concurrency|data-loss|\
authorization-authentication|injection|public-contract|secrets-exposure|cryptography"
}
Cada linea anadida o de contexto del diff lleva delante su numero en el fichero
nuevo; usa ese numero en `line`, no lo cuentes. Las borradas no llevan numero.
Reglas: no inventes ficheros ni lineas que no esten en el diff; `confidence` solo
puede ser 0/25/50/75/100; la primera evidencia cita la linea. Un P0, P1 o P2 sin
`failure_scenario` concreto se descarta: traza el camino del fallo, no opines.
`context_scope` es `outside_diff` si la afirmacion depende de codigo que no esta en
el diff (una firma, una configuracion, otro fichero); `in_diff` si basta el diff.
Como maximo {max_findings} hallazgos.
"""

_INSTRUCTIONS_AFTER_0018 = """\
Devuelve {"findings": [ ... ]}. Cada hallazgo:
{
  "title": "<=100 chars, conciso>",
  "severity": "P0|P1|P2|P3",
  "file": "ruta del fichero tal como aparece en el diff",
  "line": <entero: el numero que lleva delante la linea en el diff>,
  "why_it_matters": "impacto y modo de fallo, no 'esta mal'",
  "autofix_class": "gated_auto|manual|advisory",
  "owner": "downstream-resolver|human|release",
  "confidence": 0|25|50|75|100,
  "evidence": ["cita textual de la linea, sin el numero ni el +"],
  "failure_scenario": "obligatorio en P0/P1/P2: input o estado -> ruta file:line -> \
resultado incorrecto",
  "context_scope": "in_diff|outside_diff",
  "suggested_fix": "opcional, cambio de codigo corto",
  "protected_subject": "opcional: memory-safety|concurrency|data-loss|\
authorization-authentication|injection|public-contract|secrets-exposure|cryptography"
}
Cada linea anadida o de contexto del diff lleva delante su numero en el fichero
nuevo; usa ese numero en `line`, no lo cuentes. Las borradas no llevan numero.
Reglas: no inventes ficheros ni lineas que no esten en el diff; `confidence` solo
puede ser 0/25/50/75/100; la primera evidencia cita la linea. Un P0, P1 o P2 sin
`failure_scenario` concreto se descarta: traza el camino del fallo, no opines.
`context_scope` es `outside_diff` si la afirmacion depende de codigo que no esta en
el diff (una firma, una configuracion, otro fichero); `in_diff` si basta el diff.
La primera evidencia cita una linea anadida de este lote. Si has recibido una
pagina de otro fichero del cambio o has leido un fichero, una evidencia
adicional puede citar esa linea. Lo que no has visto no lo inventes: declara
`context_scope: outside_diff`.
"""

# Diales que `0018` siembra si el documento aún no los tiene. Escritos aquí, no
# leídos de Settings.
_NOTEBOOK_CHARS_0018 = 4000
_DIFF_PAGE_CHARS_0018 = 8000
_DIFF_PAGES_PER_BATCH_0018 = 1
_DIFF_PAGES_PER_REVIEW_0018 = 4


def instructions_without_cap(published: Mapping[str, object] | None) -> dict[str, object]:
    """Documento que deja `0018`: el contrato sin tope y los diales del cuaderno.

    Solo sustituye `instructions` cuando es idéntica a la fábrica anterior. Una
    persona editada se conserva. Los cuatro diales entran con `setdefault`.
    """
    document = dict(published or {})
    raw = document.get("node_prompts")
    prompts: dict[str, object] = dict(raw) if isinstance(raw, Mapping) else {}
    for role in PERSONA_ROLES:
        current = prompts.get(role)
        if not isinstance(current, Mapping):
            continue
        body = dict(current)
        if body.get("instructions") == _INSTRUCTIONS_BEFORE_0018:
            body["instructions"] = _INSTRUCTIONS_AFTER_0018
        prompts[role] = body
    if prompts:
        document["node_prompts"] = prompts
    document.setdefault("review_tools_notebook_chars", _NOTEBOOK_CHARS_0018)
    document.setdefault("review_tools_diff_page_chars", _DIFF_PAGE_CHARS_0018)
    document.setdefault("review_tools_diff_pages_per_batch", _DIFF_PAGES_PER_BATCH_0018)
    document.setdefault("review_tools_diff_pages_per_review", _DIFF_PAGES_PER_REVIEW_0018)
    return document


def _instructions_without_cap(conn: Any) -> None:
    _write_revision(conn, instructions_without_cap, "migracion-0018")


def bindings_to_dials(published: Mapping[str, object] | None) -> dict[str, object]:
    """Documento que deja `0017`: cada binding vacío pasa a su dial y la clave sale.

    Un dial con valor (modelo u `off`) se conserva. Sin `bindings` el documento
    no cambia: la migración no escribe.
    """
    document = dict(published or {})
    raw = document.get("models_registry")
    if not isinstance(raw, Mapping) or "bindings" not in raw:
        return document
    bindings = raw.get("bindings")
    if isinstance(bindings, Mapping):
        for role, model in bindings.items():
            if not isinstance(role, str) or not isinstance(model, str) or not model.strip():
                continue
            key = f"llm_model_{role}"
            current = document.get(key, "")
            if isinstance(current, str) and current.strip():
                continue
            document[key] = model.strip()
    cleaned = dict(raw)
    cleaned.pop("bindings", None)
    document["models_registry"] = cleaned
    return document


def _bindings_to_dials(conn: Any) -> None:
    row: Any = conn.execute("SELECT overrides FROM panel_config WHERE id = 1").fetchone()
    published = None if row is None else dict(row["overrides"])
    if published is None or not isinstance(published.get("models_registry"), Mapping):
        return
    if "bindings" not in published["models_registry"]:
        return
    _write_revision(conn, bindings_to_dials, "migracion-0017")


# Modelos que añade la `0033` (ADR-0085), con sus techos. Escritos aquí: la siembra de
# la `0006` y la tabla de la `0016` ya están publicadas y no se editan. Límites de
# https://nan.builders/es/docs/models, consultados el 2026-12-30.
#
# En los dos, el razonamiento sale de `max_tokens`. El suelo evita que se coma el
# presupuesto de quien llama (4096 en personas y verificador) y vuelva sin contenido.
ROLE_MODELS_0033: Mapping[str, Mapping[str, Any]] = {
    # Personas que razonan sobre el diff.
    "qwen4-max": {
        "provider": "nan",
        "kind": "chat",
        "context_window": 1048576,
        "json_mode": "json_schema",
        "reasoning_min_max_tokens": 32768,
        "params": {"reasoning_effort": "medium"},
        "max_output_tokens": 131072,
        "output_budget_param": "max_tokens",
    },
    # Verificador. Siempre razona; `low` es su razonamiento más corto.
    "glm5.4": {
        "provider": "nan",
        "kind": "chat",
        "context_window": 1048576,
        "json_mode": "json_schema",
        "reasoning_min_max_tokens": 32768,
        "params": {"reasoning_effort": "low"},
        "max_output_tokens": 131072,
        "output_budget_param": "max_tokens",
    },
}

# Lo que le falta a `glm5.3-flash`, ya sembrado, para ser el orquestador: siempre razona
# (`none` se aplica como `minimal`) y sus pasos piden 1024 y 200 tokens.
ORCHESTRATOR_FIELDS_0033: Mapping[str, object] = {
    "json_mode": "json_object",
    "reasoning_min_max_tokens": 16384,
}

# Modelo nuevo de cada rol y sus valores de fábrica anteriores: el de la siembra y el
# default de `Settings`. Un rol vacío, en `off` o con otro modelo no se toca.
_MODEL_DEFAULTS_0033: Mapping[str, tuple[str, frozenset[str]]] = {
    "correctness": ("qwen4-max", frozenset({"deepseek-v4-flash", "deepseek-v4-flash-revisor"})),
    "security": ("qwen4-max", frozenset({"deepseek-v4-flash"})),
    "arch": ("qwen4-max", frozenset({"deepseek-v4-flash"})),
    "testing": ("qwen4-max", frozenset({"deepseek-v4-flash"})),
    "performance": ("qwen4-max", frozenset({"deepseek-v4-flash"})),
    "reliability": ("qwen4-max", frozenset({"deepseek-v4-flash"})),
    "adversarial": ("qwen4-max", frozenset({"deepseek-v4-flash"})),
    "verifier": ("glm5.4", frozenset({"deepseek-v4-flash-revisor", "gemma4"})),
    "orchestrator": ("glm5.3-flash", frozenset({"deepseek-v4-flash"})),
}


def registry_with_role_models(registry: Mapping[str, object]) -> dict[str, object]:
    """El registro con los modelos de `0033`, sin pisar nada de lo que ya declara.

    Un modelo ausente entra entero; `glm5.3-flash` recibe solo los campos que le
    faltan. Un cambio que deje sin cargar un registro que antes cargaba (el
    operador quitó el proveedor `nan`, o bajó un techo por debajo del suelo) se
    descarta y se anota.
    """
    document = dict(registry)
    raw = document.get("models")
    if not isinstance(raw, Mapping):
        return document
    models: dict[object, object] = dict(raw)
    changes: dict[str, dict[str, object]] = {
        name: seed_copy(spec) for name, spec in ROLE_MODELS_0033.items() if name not in models
    }
    flash = models.get("glm5.3-flash")
    if isinstance(flash, Mapping):
        filled = {**ORCHESTRATOR_FIELDS_0033, **flash}
        if filled != flash:
            changes["glm5.3-flash"] = filled
    loaded_before = _registry_loads(document)
    for name, spec in changes.items():
        trial = {**models, name: spec}
        if loaded_before and not _registry_loads({**document, "models": trial}):
            logger.warning(
                "migracion-0033: %s se deja como estaba; el cambio dejaría de cargar el registro",
                name,
            )
            continue
        models = trial
    document["models"] = models
    return document


def model_defaults_document(published: Mapping[str, object] | None) -> dict[str, object]:
    """Documento que deja `0033`: los modelos nuevos en el registro y en los diales.

    Un dial solo cambia si guarda un valor de fábrica anterior. Se queda como
    estaba si su modelo nuevo no está declarado o si el verificador acabaría con
    el modelo de una persona: las dos cosas mandarían cada review a la DLQ.
    """
    document = dict(published or {})
    registry = document.get("models_registry")
    declared: Mapping[object, object] | None = None
    if isinstance(registry, Mapping):
        updated = registry_with_role_models(registry)
        document["models_registry"] = updated
        models = updated.get("models")
        declared = models if isinstance(models, Mapping) else {}
    _move_role_dials(document, _MODEL_DEFAULTS_0033, declared, actor="migracion-0033")
    return document


def _move_role_dials(
    document: dict[str, object],
    changes: Mapping[str, tuple[str, frozenset[str]]],
    declared: Mapping[object, object] | None,
    *,
    actor: str,
) -> None:
    """Pasa cada dial de `changes` a su modelo nuevo si guarda uno de los anteriores."""
    for role, (new, previous) in changes.items():
        key = f"llm_model_{role}"
        current = document.get(key)
        if not isinstance(current, str) or current.strip() not in previous:
            continue
        # Sin registro publicado manda el de fábrica, que declara todos.
        missing = declared is not None and new not in declared
        if missing or _shares_verifier_model(document, role, new):
            logger.warning(
                "%s: %s se queda en %s; %s no está declarado o rompería la "
                "independencia del verificador",
                actor,
                key,
                current,
                new,
            )
            continue
        document[key] = new


def _shares_verifier_model(document: Mapping[str, object], role: str, model: str) -> bool:
    """¿Dar `model` a `role` deja al verificador con el modelo de una persona?"""
    if role == "orchestrator":
        return False
    others = PERSONA_ROLES if role == "verifier" else ("verifier",)
    return any(str(document.get(f"llm_model_{other}") or "").strip() == model for other in others)


def _model_defaults(conn: Any) -> None:
    _write_revision(conn, model_defaults_document, "migracion-0033")


# Vuelta a los modelos baratos (ADR-0087): los de `0033` cuestan al menos diez veces más
# por review y la medida no demuestra que encuentren más. El orquestador se queda en
# `glm5.3-flash`, y `qwen4-max` y `glm5.4` siguen declarados para poder examinarlos.
_CHEAP_MODELS_0034: Mapping[str, tuple[str, frozenset[str]]] = {
    "correctness": ("deepseek-v4-flash", frozenset({"qwen4-max"})),
    "security": ("deepseek-v4-flash", frozenset({"qwen4-max"})),
    "arch": ("deepseek-v4-flash", frozenset({"qwen4-max"})),
    "testing": ("deepseek-v4-flash", frozenset({"qwen4-max"})),
    "performance": ("deepseek-v4-flash", frozenset({"qwen4-max"})),
    "reliability": ("deepseek-v4-flash", frozenset({"qwen4-max"})),
    "adversarial": ("deepseek-v4-flash", frozenset({"qwen4-max"})),
    "verifier": ("glm5.3-flash", frozenset({"glm5.4"})),
}


def cheap_models_document(published: Mapping[str, object] | None) -> dict[str, object]:
    """Documento que deja `0034`: los diales que puso la `0033`, en un modelo barato.

    Solo cambia un dial que guarda el modelo de la `0033`, con sus mismas
    salvaguardas: el modelo nuevo está declarado y el verificador no acaba con el
    de una persona. El registro no se toca.
    """
    document = dict(published or {})
    registry = document.get("models_registry")
    declared: Mapping[object, object] | None = None
    if isinstance(registry, Mapping):
        models = registry.get("models")
        declared = models if isinstance(models, Mapping) else {}
    _move_role_dials(document, _CHEAP_MODELS_0034, declared, actor="migracion-0034")
    return document


def _cheap_models(conn: Any) -> None:
    _write_revision(conn, cheap_models_document, "migracion-0034")


# Tope del verificador que sembró la `0002` y el de fábrica al escribir la `0035`.
_VERIFIER_MAX_SEEDED = 5
_VERIFIER_MAX_0035 = 20
# Las que puso la `0035`. La de fábrica de hoy es otra (`0043`).
_VERIFIED_0035 = ("P0", "P1", "P2")


def verified_gate_document(published: Mapping[str, object] | None) -> dict[str, object]:
    """Documento que deja `0035`: el gate verifica P0–P2 y retiene lo no confirmado.

    Cambia cada clave solo si guarda el valor que sembró la `0005` (o la `0002`, en el
    dial de respaldo). Otro valor lo eligió una persona y se queda, igual que una
    política sin `severity_gate`. `degrade_to` no se toca.

    El tope sembrado, 5, sube al de fábrica: con `hold` y los P2 dentro, lo que el tope
    deja fuera no se publica, y 5 sitios escondería defectos que nadie ha mirado.
    """
    document = dict(published or {})
    if document.get("verifier_max_findings") == _VERIFIER_MAX_SEEDED:
        document["verifier_max_findings"] = _VERIFIER_MAX_0035
    if document.get("verifier_require_verified_for") == "P0,P1":
        document["verifier_require_verified_for"] = ",".join(_VERIFIED_0035)
    policy = document.get("autonomy_policy")
    gate = policy.get("severity_gate") if isinstance(policy, Mapping) else None
    if not isinstance(policy, Mapping) or not isinstance(gate, Mapping) or not gate:
        return document
    updated = dict(gate)
    if updated.get("require_verified_for") == ["P0", "P1"]:
        updated["require_verified_for"] = list(_VERIFIED_0035)
    if updated.get("on_unverified") == "degrade":
        updated["on_unverified"] = ON_UNVERIFIED_FACTORY
    document["autonomy_policy"] = {**policy, "severity_gate": updated}
    return document


def _verified_gate(conn: Any) -> None:
    _write_revision(conn, verified_gate_document, "migracion-0035")


# Contrato de salida del verificador antes y después de la 096. Escritos aquí: la
# migración no lee los textos vivos de `node_prompts`.
_VERIFIER_FINAL_BEFORE_0036 = """\
Objeto final (cuando tengas veredicto):
{
  "verdict": "confirmed|refuted|unproven",
  "failure_scenario": "obligatorio si confirmed: entrada/estado -> file:line -> resultado",
  "evidence": ["file:line cita textual del codigo leido"],
  "reason": "breve justificacion"
}
"""
_VERIFIER_FINAL_0036 = """\
Recibes los hallazgos de un mismo sitio del codigo. Junta en un defecto los que
describen el mismo fallo, aunque lo cuenten con otras palabras. Dos fallos
distintos son dos defectos. Si dudas, separalos. Cada id va en un solo defecto y
no puede faltar ninguno.
Objeto final (cuando tengas el veredicto de todos):
{
  "defects": [
    {
      "ids": ["id de cada hallazgo que describe este defecto"],
      "verdict": "confirmed|refuted|unproven",
      "failure_scenario": "obligatorio si confirmed: entrada/estado -> file:line -> resultado",
      "evidence": ["file:line cita textual del codigo leido"],
      "reason": "breve justificacion"
    }
  ]
}
"""


def site_verdict_document(published: Mapping[str, object] | None) -> dict[str, object]:
    """Documento que deja `0036`: el verificador responde un veredicto por defecto (096 D3).

    Cambia el bloque del objeto final donde está tal cual, y el resto del texto se
    conserva, esté editado o no. Si una persona cambió también ese bloque, el contrato
    nuevo se añade al final y dice que manda: sin él, un sitio con varios hallazgos
    quedaría sin veredicto. Un texto que ya pide `defects` no se toca.
    """
    document = dict(published or {})
    raw = document.get("node_prompts")
    body = raw.get("verifier") if isinstance(raw, Mapping) else None
    text = body.get("instructions") if isinstance(body, Mapping) else None
    if not isinstance(raw, Mapping) or not isinstance(body, Mapping) or not isinstance(text, str):
        return document
    if '"defects"' in text and '"ids"' in text:
        return document
    if _VERIFIER_FINAL_BEFORE_0036 in text:
        updated = text.replace(_VERIFIER_FINAL_BEFORE_0036, _VERIFIER_FINAL_0036, 1)
    else:
        updated = (
            f"{text.rstrip()}\n\n"
            "Este formato de respuesta sustituye a cualquier otro de arriba.\n"
            f"{_VERIFIER_FINAL_0036}"
        )
    document["node_prompts"] = {**raw, "verifier": {**body, "instructions": updated}}
    return document


def _site_verdict(conn: Any) -> None:
    _write_revision(conn, site_verdict_document, "migracion-0036")


# Lo que la 097 añade al contrato de la `0036`: qué consecuencia tiene un confirmado.
_VERIFIER_SCENARIO_0036 = """\
      "failure_scenario": "obligatorio si confirmed: entrada/estado -> file:line -> resultado",
"""
_VERIFIER_SCENARIO_0037 = """\
      "impact": "obligatorio si confirmed: failure|upkeep|intended|preexisting",
      "failure_scenario": "obligatorio si failure: entrada/estado -> file:line -> resultado",
"""
_VERIFIER_IMPACT_0037 = """\
verdict dice si el hecho es verdad. impact dice que consecuencia tiene:
- failure: una entrada o un estado concretos dan un resultado incorrecto, pierden
  datos, abren un agujero de seguridad o impiden usar algo.
- upkeep: es cierto, pero habla de duplicacion, estilo, complejidad, documentacion
  o falta de tests.
- intended: el codigo, su contrato o un test dicen que se hace asi a proposito.
- preexisting: la base ya lo hacia y este cambio no lo empeora.
Si dudas entre failure y otro, es failure.
"""


def impact_document(published: Mapping[str, object] | None) -> dict[str, object]:
    """Documento que deja `0037`: un confirmado dice también su `impact` (097 D1).

    Si el bloque de la `0036` está tal cual, el campo y su explicación entran en su
    sitio. Si una persona lo cambió, van al final. Un texto que ya pide `impact` no se
    toca.
    """
    document = dict(published or {})
    raw = document.get("node_prompts")
    body = raw.get("verifier") if isinstance(raw, Mapping) else None
    text = body.get("instructions") if isinstance(body, Mapping) else None
    if not isinstance(raw, Mapping) or not isinstance(body, Mapping) or not isinstance(text, str):
        return document
    if '"impact"' in text:
        return document
    if _VERIFIER_FINAL_0036 in text:
        block = _VERIFIER_FINAL_0036.replace(_VERIFIER_SCENARIO_0036, _VERIFIER_SCENARIO_0037)
        updated = text.replace(_VERIFIER_FINAL_0036, block + _VERIFIER_IMPACT_0037, 1)
    else:
        updated = (
            f"{text.rstrip()}\n\n"
            'Cada defecto confirmed lleva ademas "impact": "failure|upkeep|intended|preexisting".\n'
            "El failure_scenario solo es obligatorio si es failure.\n"
            f"{_VERIFIER_IMPACT_0037}"
        )
    document["node_prompts"] = {**raw, "verifier": {**body, "instructions": updated}}
    return document


def _impact(conn: Any) -> None:
    _write_revision(conn, impact_document, "migracion-0037")


# La 096 suma un agrupador: un grupo ya no es siempre un sitio del código.
_VERIFIER_INTRO_0036 = """\
Recibes los hallazgos de un mismo sitio del codigo. Junta en un defecto los que
describen el mismo fallo, aunque lo cuenten con otras palabras. Dos fallos
distintos son dos defectos."""
_VERIFIER_INTRO_0038 = """\
Recibes hallazgos que pueden describir el mismo fallo: los de un mismo sitio del
codigo y los que otro lector cree repetidos, quiza en otro fichero. Junta en un
defecto los que describen el mismo fallo, aunque lo cuenten con otras palabras.
Dos fallos distintos son dos defectos."""
_GROUPER_MODEL_0038 = "deepseek-v4-flash-revisor"


def grouper_document(published: Mapping[str, object] | None) -> dict[str, object]:
    """Documento que deja `0038`: el dial del agrupador y la entrada del verificador.

    El dial se queda en `off` si el registro publicado no declara el modelo: con un
    modelo sin declarar no arrancaría ninguna review. No pisa un valor ya publicado. El
    texto del verificador solo cambia si conserva la frase de la `0036`.
    """
    document = dict(published or {})
    registry = document.get("models_registry")
    models = registry.get("models") if isinstance(registry, Mapping) else None
    missing = isinstance(registry, Mapping) and _GROUPER_MODEL_0038 not in (models or {})
    document.setdefault("llm_model_grouper", "off" if missing else _GROUPER_MODEL_0038)
    raw = document.get("node_prompts")
    body = raw.get("verifier") if isinstance(raw, Mapping) else None
    text = body.get("instructions") if isinstance(body, Mapping) else None
    if isinstance(raw, Mapping) and isinstance(body, Mapping) and isinstance(text, str):
        updated = text.replace(_VERIFIER_INTRO_0036, _VERIFIER_INTRO_0038, 1)
        document["node_prompts"] = {**raw, "verifier": {**body, "instructions": updated}}
    return document


def _grouper(conn: Any) -> None:
    _write_revision(conn, grouper_document, "migracion-0038")


# 097 D11: la causa de un fallo puede estar en otro fichero del mismo cambio.
_VERIFIER_DOUBT_0037 = "Si dudas entre failure y otro, es failure.\n"
_VERIFIER_CAUSE_0039 = """\
intended y preexisting no valen si otro fichero de este cambio es lo que provoca el
fallo o lo hace mas frecuente: es failure. Mira tambien los diffs de los ficheros que leas.
"""


def whole_change_document(published: Mapping[str, object] | None) -> dict[str, object]:
    """Documento que deja `0039`: el verificador mira el cambio entero (097 D11).

    La frase entra delante de la regla de la duda de la `0037`; si una persona la quitó,
    va al final. Un texto que ya la trae no se toca.
    """
    document = dict(published or {})
    raw = document.get("node_prompts")
    body = raw.get("verifier") if isinstance(raw, Mapping) else None
    text = body.get("instructions") if isinstance(body, Mapping) else None
    if not isinstance(raw, Mapping) or not isinstance(body, Mapping) or not isinstance(text, str):
        return document
    if _VERIFIER_CAUSE_0039 in text:
        return document
    if _VERIFIER_DOUBT_0037 in text:
        updated = text.replace(_VERIFIER_DOUBT_0037, _VERIFIER_CAUSE_0039 + _VERIFIER_DOUBT_0037, 1)
    else:
        updated = f"{text.rstrip()}\n\n{_VERIFIER_CAUSE_0039}"
    document["node_prompts"] = {**raw, "verifier": {**body, "instructions": updated}}
    return document


def _whole_change(conn: Any) -> None:
    _write_revision(conn, whole_change_document, "migracion-0039")


# 098 D11: la persona no tiene `gh`; los comentarios le llegan con la llamada.
_COMMENTS_SECTION = re.compile(
    r"^## How to gather prior comments\n.*?(?=^## |\Z)", re.MULTILINE | re.DOTALL
)
_COMMENTS_SECTION_0042 = """\
## Where the prior comments are

They come with this call, under `COMENTARIOS DE REVIEW AJENOS`. Each one has a number, its file,
its line and the commit it was written on. You have no `gh` and no network access.

If there are none, return an empty findings array immediately. Do not invent findings.

A comment written on an older commit is often already fixed. Before you report one, read the
current code of its file and check that the problem is still there. Put in `evidence`:

- `Comentario N`, with the words of the comment that matter.
- `path:line` and the literal current text, from the file of that comment. Without it the
  finding is discarded.

"""


def comments_guide_document(published: Mapping[str, object] | None) -> dict[str, object]:
    """Documento que deja `0042`: la guía de `previous_comments` deja de pedir `gh`.

    Cambia solo esa sección, y solo si nombra `gh`: el resto de lo editado se conserva.
    """
    document = dict(published or {})
    raw = document.get("node_prompts")
    body = raw.get("previous_comments") if isinstance(raw, Mapping) else None
    guide = body.get("guide") if isinstance(body, Mapping) else None
    if not isinstance(raw, Mapping) or not isinstance(body, Mapping) or not isinstance(guide, str):
        return document
    found = _COMMENTS_SECTION.search(guide)
    if found is None or "gh " not in found[0]:
        return document
    updated = guide[: found.start()] + _COMMENTS_SECTION_0042 + guide[found.end() :]
    document["node_prompts"] = {**raw, "previous_comments": {**body, "guide": updated}}
    return document


def _comments_guide(conn: Any) -> None:
    _write_revision(conn, comments_guide_document, "migracion-0042")


# 099: el fallo dice quién da la entrada, y los `P3` también pasan por el verificador.
_VERIFIER_IMPACT_FIELD = (
    '      "impact": "obligatorio si confirmed: failure|upkeep|intended|preexisting",\n'
)
_VERIFIER_TRIGGER_FIELD_0043 = (
    '      "trigger": "obligatorio si failure: code|contract|outside|assumed",\n'
)
_VERIFIER_SCENARIO_FIELD = (
    '      "failure_scenario": "obligatorio si failure: '
    'entrada/estado -> file:line -> resultado",\n'
)
_VERIFIER_TITLE_FIELD_0043 = (
    '      "title": "solo si confirmas y el titulo del hallazgo cuenta mal el fallo: '
    'el correcto",\n'
)
_VERIFIER_FIELDS_NOTE_0043 = (
    'Cada defecto con impact failure lleva ademas "trigger": "code|contract|outside|assumed".\n'
)
_VERIFIER_READ_RULE = "No afirmes sobre codigo que no hayas leido con read_file o grep.\n"
_VERIFIER_TRIGGER_0043 = """\
trigger dice quien da la entrada o el estado del failure_scenario:
- code: un llamador o un flujo del repo que has leido.
- contract: un uso normal de lo que el codigo ofrece, segun su docstring, sus tipos, su
  documentacion o un test. Vale para una funcion nueva que aun no llama nadie.
- outside: llega de fuera sin validar: un usuario, una peticion, la red, un fichero.
- assumed: lo supones tu. Nadie lo da y ningun contrato lo ofrece: un valor extremo, un
  dato vacio o invalido que nadie pasa, un uso para el que no esta hecho. Tambien lo es un
  consumidor que no has encontrado: cambiar un nombre, un formato o una ruta solo rompe algo
  si lees quien usaba lo anterior o el contrato publicado que lo promete.
Busca los llamadores y los consumidores con grep antes de elegir. Con assumed el hallazgo no
se publica.
Antes de confirmar, recorre el codigo con valores concretos y compara lo que da con lo que
promete. En un limite, prueba el valor justo, el anterior y el siguiente. Si coinciden, refuta.
Un rechazo claro ante una entrada que no vale, o ante un estado que cambio entretanto, no es
un resultado incorrecto.
Juzga el defecto, no la frase: si el titulo exagera o falla en un detalle y el fallo de fondo
existe en ese sitio, confirma, escribe el title correcto y cuenta en failure_scenario y reason
lo que pasa de verdad. El fallo de fondo es el que cuentan el title, el why_it_matters o la
evidence del hallazgo. Si lo que afirma no pasa y lo cierto es otro problema, refuta.
"""


def trigger_document(published: Mapping[str, object] | None) -> dict[str, object]:
    """Documento que deja `0043`: el origen de la entrada y el umbral hasta `P3` (099).

    El texto del verificador gana el campo y su explicación, y conserva lo editado. El
    umbral sube solo si guarda lo que puso la `0035`: otro valor lo eligió una persona.
    """
    document = dict(published or {})
    if document.get("verifier_require_verified_for") == ",".join(_VERIFIED_0035):
        document["verifier_require_verified_for"] = ",".join(VERIFIED_SEVERITIES_FACTORY)
    policy = document.get("autonomy_policy")
    gate = policy.get("severity_gate") if isinstance(policy, Mapping) else None
    if (
        isinstance(policy, Mapping)
        and isinstance(gate, Mapping)
        and gate.get("require_verified_for") == list(_VERIFIED_0035)
    ):
        document["autonomy_policy"] = {
            **policy,
            "severity_gate": {**gate, "require_verified_for": list(VERIFIED_SEVERITIES_FACTORY)},
        }
    raw = document.get("node_prompts")
    body = raw.get("verifier") if isinstance(raw, Mapping) else None
    text = body.get("instructions") if isinstance(body, Mapping) else None
    if not isinstance(raw, Mapping) or not isinstance(body, Mapping) or not isinstance(text, str):
        return document
    if _VERIFIER_TRIGGER_0043 in text:
        return document
    if _VERIFIER_IMPACT_FIELD in text and _VERIFIER_TRIGGER_FIELD_0043 not in text:
        text = text.replace(
            _VERIFIER_IMPACT_FIELD, _VERIFIER_IMPACT_FIELD + _VERIFIER_TRIGGER_FIELD_0043, 1
        )
    elif '"trigger"' not in text:
        # Con el contrato reescrito por una persona, el campo se nombra aparte, como en la 0037.
        text = f"{text.rstrip()}\n\n{_VERIFIER_FIELDS_NOTE_0043}"
    if _VERIFIER_SCENARIO_FIELD in text and _VERIFIER_TITLE_FIELD_0043 not in text:
        text = text.replace(
            _VERIFIER_SCENARIO_FIELD, _VERIFIER_SCENARIO_FIELD + _VERIFIER_TITLE_FIELD_0043, 1
        )
    if _VERIFIER_READ_RULE in text:
        text = text.replace(_VERIFIER_READ_RULE, _VERIFIER_TRIGGER_0043 + _VERIFIER_READ_RULE, 1)
    else:
        text = f"{text.rstrip()}\n\n{_VERIFIER_TRIGGER_0043}"
    document["node_prompts"] = {**raw, "verifier": {**body, "instructions": text}}
    return document


def _trigger(conn: Any) -> None:
    _write_revision(conn, trigger_document, "migracion-0043")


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
    Migration(10, "conservar_claves_ausentes", _keep_absent_keys),
    Migration(11, "persona_en_la_ficha", _seed_persona_briefs),
    Migration(12, "parametros_de_arranque", _parameters),
    Migration(13, "parametros_de_runtime", _runtime),
    Migration(14, "usuarios_del_panel", _panel_users),
    Migration(15, "lente_de_cada_persona", _lens_in_node_prompts),
    Migration(16, "techo_de_salida", _output_caps),
    Migration(17, "un_solo_sitio_por_modelo", _bindings_to_dials),
    Migration(18, "instrucciones_sin_tope", _instructions_without_cap),
    Migration(19, "guia_de_cada_persona", _guide_in_node_prompts),
    Migration(20, "dial_del_orquestador", _orchestrator_dial),
    Migration(21, "resultados_de_grupo", _group_reviews),
    Migration(22, "diales_de_grupos", _groups_dials),
    Migration(23, "corridas_del_gold_set", _eval_runs),
    Migration(24, "presupuesto_del_verificador", _verifier_budget_dial),
    Migration(25, "trazas_en_langsmith", _langsmith_dials),
    Migration(26, "verificador_en_paralelo", _verifier_concurrent_dial),
    Migration(27, "grabaciones_candidatas", _eval_recordings),
    Migration(28, "guias_del_orquestador", _orchestrator_guides),
    Migration(29, "casos_apartados", _eval_heldout_cases),
    Migration(30, "motivo_del_veredicto", _eval_cell_reason),
    Migration(31, "sesiones_del_analista", _analyst_sessions),
    Migration(32, "juez_del_analista", _analyst_judge),
    Migration(33, "diales_de_modelo_actualizados", _model_defaults),
    Migration(34, "modelos_baratos_hasta_medir", _cheap_models),
    Migration(35, "gate_verifica_p2_y_retiene", _verified_gate),
    Migration(36, "un_veredicto_por_defecto", _site_verdict),
    Migration(37, "impacto_del_defecto", _impact),
    Migration(38, "agrupador_de_repetidos", _grouper),
    Migration(39, "el_verificador_ve_el_cambio", _whole_change),
    Migration(40, "lo_que_aplica_el_analista", _analyst_applied),
    Migration(41, "veredicto_sobre_lo_publicado", _judged_on_published),
    Migration(42, "comentarios_sin_gh", _comments_guide),
    Migration(43, "quien_da_la_entrada", _trigger),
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
