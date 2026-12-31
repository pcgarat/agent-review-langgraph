"""Migraciones del almacén de diales (039 D2, D3).

Los casos con Postgres se saltan sin `PANEL_CONFIG_TEST_DATABASE_URL`, como los de
`test_config_store_postgres.py`. Cada uno borra las tablas antes de empezar: la
base de pruebas no debe ser la de desarrollo.
"""

from __future__ import annotations

import json
import logging
import os
import threading
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

from agent_review.migrations import (
    AUTONOMY_POLICY_SEED,
    MAX_AUTONOMY_ACTOR,
    MIGRATIONS,
    MODELS_REGISTRY_SEED,
    NODE_PROMPTS_SEED,
    OPERATION_ACTOR,
    OPERATION_VALUES,
    OUTPUT_CAPS,
    PARAMETER_VALUES,
    REPO_PROFILE_SEED,
    ROLE_MODELS_0033,
    RUNTIME_VALUES,
    SEED_ACTOR,
    SEED_VALUES,
    apply_migrations,
    bindings_to_dials,
    cheap_models_document,
    comments_guide_document,
    effective_max_autonomy,
    grouper_document,
    groups_document,
    guide_document,
    impact_document,
    instructions_without_cap,
    langsmith_document,
    lens_document,
    max_autonomy_document,
    model_defaults_document,
    operation_document,
    orchestrator_document,
    orchestrator_guides_document,
    output_caps_document,
    parameters_document,
    persona_briefs_document,
    registry_with_role_models,
    reviewer_roles_document,
    runtime_document,
    seed_copy,
    seeded_document,
    site_verdict_document,
    trigger_document,
    verified_gate_document,
    verifier_budget_document,
    verifier_concurrent_document,
    whole_change_document,
    with_document,
)
from agent_review.models_config import (
    ROLES,
    ModelsConfigError,
    load_models_config,
    resolve_roles,
    role_dials,
)
from agent_review.models_registry import ModelRegistry
from agent_review.output_budgets import VERIFIER_MAX_TOKENS
from agent_review.panel_config import (
    apply_document,
    catalog,
    document_dials,
    document_for,
    factory_values,
)
from agent_review.reviewer_prompts import PERSONA_ROLES
from agent_review.settings import Settings

_URL = os.environ.get("PANEL_CONFIG_TEST_DATABASE_URL", "").strip()
_pg = pytest.mark.skipif(not _URL, reason="sin PANEL_CONFIG_TEST_DATABASE_URL")


# --- Sin base de datos -------------------------------------------------------------


_VERSIONS = [migration.version for migration in MIGRATIONS]
# Migraciones que solo tocan el esquema: no escriben revisión de los diales. Una nueva
# que cree o cambie una tabla se añade aquí.
_SOLO_ESQUEMA = frozenset({1, 10, 14, 21, 23, 27, 29, 30, 31, 32, 40, 41})
_SIEMBRAN = [version for version in _VERSIONS if version not in _SOLO_ESQUEMA]
# Revisiones que deja una base nueva.
_SEEDS = len(_SIEMBRAN)
# Diales documento y la migración que los siembra (040 D7).
_DOCUMENTS = {
    "autonomy_policy": (5, AUTONOMY_POLICY_SEED),
    "models_registry": (6, MODELS_REGISTRY_SEED),
    "repo_profile": (7, REPO_PROFILE_SEED),
    "node_prompts": (8, NODE_PROMPTS_SEED),
}


def test_las_semillas_no_pisan_lo_publicado() -> None:
    """Una clave ya guardada gana a la semilla, y una clave desconocida se queda."""
    published = {"review_engine": "claude", "log_level": "DEBUG", "nota": "no se borra"}
    for builder in (seeded_document, parameters_document, runtime_document, operation_document):
        document = builder(published)
        assert document["review_engine"] == "claude"
        assert document["log_level"] == "DEBUG"
        assert document["nota"] == "no se borra"


def test_0020_deja_el_orquestador_vacio_sin_pisar_uno_publicado() -> None:
    assert orchestrator_document({})["llm_model_orchestrator"] == ""
    assert (
        orchestrator_document({"llm_model_orchestrator": "gemma4"})["llm_model_orchestrator"]
        == "gemma4"
    )


def test_la_siembra_cubre_el_catalogo_y_es_valida() -> None:
    names = {item.name for item in catalog()}
    migrated = operation_document(max_autonomy_document(seeded_document(None)))
    for name, (_version, seed) in _DOCUMENTS.items():
        migrated = with_document(name, seed)(migrated)
    migrated = instructions_without_cap(
        lens_document(
            runtime_document(
                parameters_document(persona_briefs_document(reviewer_roles_document(migrated)))
            )
        )
    )
    migrated = groups_document(orchestrator_document(output_caps_document(migrated)))
    migrated = langsmith_document(verifier_budget_document(migrated))
    migrated = orchestrator_guides_document(verifier_concurrent_document(migrated))
    migrated = grouper_document(migrated)
    # Si falta en el documento publicado, `initial_values` usa el default del código
    # (039 D4). No hace falta sembrarlo. `0016` solo rellena claves del registro.
    # Los del analista (090 AN12) tampoco: sus valores de fábrica son provisionales, y
    # sembrados se quedarían en la base cuando AN3 los corrija.
    sin_sembrar = {item.name for item in catalog() if item.section == "Analista"}
    assert set(migrated) == names - sin_sembrar - {"llm_context_safety_margin"}
    # `0002` siembra los escalares; cada dial documento, su propia migración.
    assert document_dials() == set(_DOCUMENTS)
    # Cada valor pasa la validación de su campo.
    Settings(_env_file=None, **migrated)


def test_operacion_trae_los_valores_del_entorno_de_desarrollo() -> None:
    """`0004` deja lo que `secrets/dev.env` decía el 2026-12-05 (040 D9)."""
    assert dict(OPERATION_VALUES) == {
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
    # El perfil del repo también es de «Operación», pero lo siembra `0007`, y la
    # ventana del corrector, `0015`.
    names = {item.name for item in catalog() if item.section == "Operación"}
    assert set(OPERATION_VALUES) == names - set(_DOCUMENTS) - {"fixer_window_lines"}
    effective = apply_document(Settings(_env_file=None), operation_document(dict(SEED_VALUES)))
    assert effective.llm_reviewer_enabled is True
    assert effective.review_engine == "claude"


def test_los_parametros_traen_el_entorno_de_desarrollo_y_conservan_lo_publicado() -> None:
    sections = {"Entorno", "Repositorio", "Panel", "Teams", "Runner", "Sandbox", "Ingesta"}
    names = {item.name for item in catalog() if item.section in sections}
    assert set(PARAMETER_VALUES) | set(RUNTIME_VALUES) == names
    document = parameters_document({"bitbucket_workspace": "otro", "review_engine": "llm"})
    assert document["bitbucket_workspace"] == "otro"
    assert document["review_engine"] == "llm"
    assert document["progress_enabled"] is True
    Settings(_env_file=None, **parameters_document(None))


def test_operacion_conserva_lo_publicado() -> None:
    document = operation_document({"review_engine": "llm", "max_review_attempts": 7})
    assert document["review_engine"] == "llm"
    assert document["max_review_attempts"] == 7
    assert document["llm_reviewer_enabled"] is True


def test_las_migraciones_de_los_documentos_son_las_5_a_8() -> None:
    names = {migration.version: migration.name for migration in MIGRATIONS}
    assert names[5] == "politica_de_autonomia"
    assert names[6] == "registro_de_modelos"
    assert names[7] == "perfil_del_repo"
    assert names[8] == "instrucciones_por_nodo"
    assert names[9] == "personas_de_ce_code_review"
    assert names[10] == "conservar_claves_ausentes"
    assert names[11] == "persona_en_la_ficha"


def test_0008_no_lee_el_texto_vivo() -> None:
    import inspect

    from agent_review import migrations

    source = inspect.getsource(migrations)
    assert "factory_document(" not in source


def test_0009_sustituye_el_texto_compartido_y_conserva_una_edicion() -> None:
    from agent_review.migrations import _SHARED_REVIEWER_INSTRUCTIONS, _SHARED_REVIEWER_SYSTEM

    shared = {"system": _SHARED_REVIEWER_SYSTEM, "instructions": _SHARED_REVIEWER_INSTRUCTIONS}
    custom = {
        "system": "mira solo la seguridad",
        "instructions": 'Devuelve {"findings": []} como máximo {max_findings}.',
    }
    document = reviewer_roles_document(
        {"node_prompts": {"correctness": shared, "security": custom, "arch": shared}}
    )
    prompts = document["node_prompts"]
    assert isinstance(prompts, dict)
    # 0009 escribe la semilla congelada; la lente sale de `instructions` en 0015.
    seed = NODE_PROMPTS_SEED
    assert prompts["correctness"]["system"] == seed["correctness"]["system"]
    assert prompts["correctness"]["instructions"] == seed["correctness"]["instructions"]
    assert "persona" not in prompts["correctness"]
    assert prompts["arch"]["system"] == seed["arch"]["system"]
    assert prompts["security"] == custom
    assert prompts["testing"]["instructions"] == seed["testing"]["instructions"]
    assert prompts["verifier"]["system"] == seed["verifier"]["system"]
    assert "persona" not in prompts["verifier"]
    assert document["llm_model_testing"] == ""
    assert "llm_model_correctness" not in document


def test_cada_documento_sembrado_pasa_su_validacion_de_publicar() -> None:
    """El contenido escrito en la migración se publicaría tal cual (040 D7)."""
    from agent_review.migrations import models_registry_factory
    from agent_review.node_prompts import factory_document

    settings = Settings(_env_file=None)
    published = {name: seed for name, (_, seed) in _DOCUMENTS.items()}
    # `0008` no conoce `persona`. Lo que hoy se puede publicar es la fábrica.
    published["node_prompts"] = factory_document()
    # La siembra de `0006` conserva `bindings`; publicarla da 400 desde la 055.
    published["models_registry"] = models_registry_factory()
    form = {**{item.name: getattr(settings, item.name) for item in catalog()}, **published}
    document = document_for(settings, form, published=published)
    for name, (_, seed) in _DOCUMENTS.items():
        if name == "node_prompts":
            assert document[name] == factory_document()
            continue
        bare = json.loads(json.dumps(seed))
        if name == "models_registry":
            assert "bindings" in bare
            assert document[name] == models_registry_factory()
            assert "max_output_tokens" not in bare["models"]["gemma4"]
            assert "output_budget_param" not in bare["models"]["gemma4"]
            continue
        assert document[name] == bare
    # El de fábrica de cada dial es lo que siembra su migración. `node_prompts`
    # suma la persona, que se lee del fichero y no está en la semilla de `0008`.
    # `models_registry` suma la tabla de `0016` y los modelos de `0033`: la semilla de
    # `0006` no los trae.
    for name, (_, seed) in _DOCUMENTS.items():
        if name == "node_prompts":
            assert getattr(settings, name) == factory_document()
            continue
        if name == "models_registry":
            bare = json.loads(json.dumps(seed))
            factory = output_caps_document({"models_registry": bare})["models_registry"]
            factory = registry_with_role_models(factory)
            factory.pop("bindings", None)
            assert getattr(settings, name) == factory
            assert factory != bare
            continue
        if name == "autonomy_policy":
            # 073 D4 y ADR-0088: el valor de fábrica es la semilla con
            # `degrade_to: step`, P0–P2 y `hold`; la migración conserva la semilla
            # (es historia).
            # Y `default_action: escalate`, la del despliegue de referencia.
            factory = seed_copy(seed)
            factory["default_action"] = "escalate"
            factory["severity_gate"] = {
                **factory["severity_gate"],
                "require_verified_for": ["P0", "P1", "P2", "P3"],
                "on_unverified": "hold",
                "degrade_to": "step",
            }
            assert getattr(settings, name) == factory
            assert getattr(settings, name) != seed
            continue
        assert getattr(settings, name) == seed
    assert "max_autonomy" not in AUTONOMY_POLICY_SEED


def test_una_migracion_de_documento_conserva_lo_publicado() -> None:
    build = with_document("repo_profile", REPO_PROFILE_SEED)
    published = {"llm_max_findings": 3}
    document = build(published)
    assert document["llm_max_findings"] == 3
    assert document["repo_profile"] == REPO_PROFILE_SEED
    # La semilla se copia: quien reciba el documento puede modificarlo.
    assert document["repo_profile"] is not REPO_PROFILE_SEED
    # Si el dial ya estaba publicado, gana lo publicado.
    own = {"repo": "acme/app"}
    assert build({"repo_profile": own})["repo_profile"] == own
    assert build(None) == {"repo_profile": dict(REPO_PROFILE_SEED)}


def test_la_siembra_trae_lo_que_el_env_cambiaba() -> None:
    effective = apply_document(Settings(_env_file=None), SEED_VALUES)
    assert effective.review_engine == "claude"
    assert effective.review_tools_roles == "correctness"
    assert effective.claude_model == "claude"


def test_lo_publicado_gana_a_la_siembra() -> None:
    document = seeded_document({"review_engine": "llm", "claude_max_turns": 2000})
    assert document["review_engine"] == "llm"
    assert document["claude_max_turns"] == 2000
    assert document["review_tools_roles"] == "correctness"
    assert set(document) == set(SEED_VALUES)


def test_sin_nada_publicado_es_la_siembra() -> None:
    assert seeded_document(None) == dict(SEED_VALUES)


def test_0003_sin_override_publicado_siembra_report() -> None:
    assert effective_max_autonomy(None) == "report"
    assert effective_max_autonomy({"max_autonomy_override": ""}) == "report"
    document = max_autonomy_document(seeded_document(None))
    assert document["max_autonomy"] == "report"
    assert "max_autonomy_override" not in document


@pytest.mark.parametrize("override", ["report", "fix_with_approval", "fix_auto", "escalate", "x"])
def test_0003_un_override_no_sube_el_techo_del_yaml(override: str) -> None:
    # El YAML de entonces decía `report`: ningún override lo subía.
    document = max_autonomy_document({"max_autonomy_override": override, "llm_max_findings": 3})
    assert document == {"max_autonomy": "report", "llm_max_findings": 3}


def test_0003_sin_la_clave_vieja_solo_anade_el_dial() -> None:
    assert max_autonomy_document({"review_engine": "llm"}) == {
        "review_engine": "llm",
        "max_autonomy": "report",
    }


def test_las_versiones_son_unicas_y_crecientes() -> None:
    versions = [migration.version for migration in MIGRATIONS]
    assert versions == sorted(set(versions))
    assert versions[0] == 1


# Números de la tabla de 049 D5. La migración los escribe; el test no los lee de ella
# para comprobar que son estos y no otros.
_TABLA_DE_SALIDA = {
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


def test_0006_no_escribe_los_techos_de_salida() -> None:
    import inspect

    from agent_review.migrations import _seed_models_registry

    for spec in MODELS_REGISTRY_SEED["models"].values():
        assert "max_output_tokens" not in spec
        assert "output_budget_param" not in spec
    source = inspect.getsource(_seed_models_registry)
    assert "MODELS_REGISTRY_SEED" in source
    assert "OUTPUT_CAPS" not in source
    assert "max_output_tokens" not in source
    assert "output_budget_param" not in source
    names = {migration.version: migration.name for migration in MIGRATIONS}
    assert names[16] == "techo_de_salida"
    assert names[17] == "un_solo_sitio_por_modelo"
    assert names[18] == "instrucciones_sin_tope"
    assert OUTPUT_CAPS == _TABLA_DE_SALIDA


def test_0016_rellena_la_tabla_sin_pisar_ni_tocar_lo_ajeno() -> None:
    published = {"models_registry": seed_copy(MODELS_REGISTRY_SEED), "review_engine": "claude"}
    once = output_caps_document(published)
    assert output_caps_document(once) == once
    assert published["review_engine"] == "claude"
    assert "max_output_tokens" not in published["models_registry"]["models"]["gemma4"]
    assert "max_output_tokens" not in MODELS_REGISTRY_SEED["models"]["gemma4"]
    registry = once["models_registry"]
    assert isinstance(registry, dict)
    models = registry["models"]
    assert isinstance(models, dict)
    for key, spec in models.items():
        assert isinstance(spec, dict)
        lookup = spec.get("api_model") or key
        caps = _TABLA_DE_SALIDA[lookup]
        assert spec["max_output_tokens"] == caps["max_output_tokens"]
        assert spec["output_budget_param"] == caps["output_budget_param"]
    revisor = models["deepseek-v4-flash-revisor"]
    assert revisor["output_budget_param"] == "max_tokens"
    assert revisor["max_output_tokens"] == 393216
    assert models["qwen3.8-flash"]["output_budget_param"] == "max_completion_tokens"
    assert models["qwen3.8-flash"]["max_output_tokens"] == 131072
    assert models["gemma4"]["max_output_tokens"] == 32768
    assert models["gemma4"]["output_budget_param"] == "max_tokens"
    assert once["review_engine"] == "claude"

    edited = seed_copy(MODELS_REGISTRY_SEED)
    edited["models"]["gemma4"]["max_output_tokens"] = 111
    edited["models"]["qwen3.6"]["output_budget_param"] = "max_completion_tokens"
    edited["models"]["custom"] = {"provider": "nan", "kind": "chat", "api_model": "otro"}
    result = output_caps_document({"models_registry": edited, "nota": "queda"})
    registry = result["models_registry"]
    assert isinstance(registry, dict)
    result_models = registry["models"]
    assert isinstance(result_models, dict)
    gemma = result_models["gemma4"]
    assert gemma["max_output_tokens"] == 111
    assert gemma["output_budget_param"] == "max_tokens"
    qwen = result_models["qwen3.6"]
    assert qwen["output_budget_param"] == "max_completion_tokens"
    assert qwen["max_output_tokens"] == 65536
    assert "max_output_tokens" not in result_models["custom"]
    assert "output_budget_param" not in result_models["custom"]
    assert result["nota"] == "queda"
    assert output_caps_document(result) == result

    # La clave del registro no gana si `api_model` apunta fuera de la tabla.
    declared = seed_copy(MODELS_REGISTRY_SEED)
    declared["models"]["gemma4"]["api_model"] = "otro"
    declared_doc = output_caps_document({"models_registry": declared})
    declared_registry = declared_doc["models_registry"]
    assert isinstance(declared_registry, dict)
    declared_models = declared_registry["models"]
    assert isinstance(declared_models, dict)
    assert "max_output_tokens" not in declared_models["gemma4"]
    assert "output_budget_param" not in declared_models["gemma4"]

    assert output_caps_document({"review_engine": "llm"}) == {"review_engine": "llm"}
    assert output_caps_document(None) == {}
    untouched = {"models_registry": {"version": 1, "models": ["no-es-un-mapa"]}}
    assert output_caps_document(untouched) == untouched


def test_0016_deja_como_estaba_un_modelo_que_dejaria_de_cargar(
    caplog: pytest.LogCaptureFixture,
) -> None:
    published = seed_copy(MODELS_REGISTRY_SEED)
    published["models"]["alias-qwen"] = {
        "provider": "nan",
        "kind": "chat",
        "api_model": "qwen3.8-flash",
        "params": {"reasoning_effort": "medium"},
    }
    published["models"]["gemma4"]["reasoning_min_max_tokens"] = 40000
    published["models"]["gemma4"]["output_budget_param"] = "max_tokens"
    published["providers"]["otro"] = {
        "protocol": "openai",
        "base_url": "https://example.test/v1",
        "defaults": {"reasoning_effort": "low"},
    }
    published["models"]["qwen-por-defecto"] = {
        "provider": "otro",
        "kind": "chat",
        "api_model": "qwen3.8-flash",
    }
    forzado = seed_copy(published)
    forzado.pop("bindings", None)
    forzado["models"]["alias-qwen"]["max_output_tokens"] = 131072
    forzado["models"]["alias-qwen"]["output_budget_param"] = "max_completion_tokens"
    with pytest.raises(ModelsConfigError, match="alias-qwen"):
        load_models_config(forzado)

    with caplog.at_level(logging.WARNING):
        result = output_caps_document({"models_registry": published})
    assert output_caps_document(result) == result
    registry = result["models_registry"]
    assert isinstance(registry, dict)
    models = registry["models"]
    assert isinstance(models, dict)
    alias = models["alias-qwen"]
    assert "max_output_tokens" not in alias
    assert "output_budget_param" not in alias
    gemma = models["gemma4"]
    assert "max_output_tokens" not in gemma
    assert gemma["output_budget_param"] == "max_tokens"
    por_defecto = models["qwen-por-defecto"]
    assert "max_output_tokens" not in por_defecto
    assert "output_budget_param" not in por_defecto
    assert models["qwen3.8-flash"]["output_budget_param"] == "max_completion_tokens"
    assert models["deepseek-v4-flash"]["max_output_tokens"] == 393216
    assert "bindings" in registry
    clean = dict(registry)
    clean.pop("bindings")
    loaded = load_models_config(clean)
    assert loaded.models["alias-qwen"].max_output_tokens is None
    assert loaded.models["gemma4"].max_output_tokens is None
    for name in ("alias-qwen", "gemma4", "qwen-por-defecto"):
        assert name in caplog.text


def test_la_fabrica_del_registro_es_la_siembra_con_la_tabla() -> None:
    bare = json.loads(json.dumps(dict(MODELS_REGISTRY_SEED)))
    expected = output_caps_document({"models_registry": seed_copy(MODELS_REGISTRY_SEED)})[
        "models_registry"
    ]
    assert isinstance(expected, dict)
    expected = registry_with_role_models(expected)
    expected.pop("bindings", None)
    factory = factory_values()["models_registry"]
    assert factory == expected
    assert factory != bare
    assert isinstance(factory, dict)
    models = factory["models"]
    assert isinstance(models, dict)
    for api_model, caps in _TABLA_DE_SALIDA.items():
        spec = models[api_model]
        assert spec["max_output_tokens"] == caps["max_output_tokens"]
        assert spec["output_budget_param"] == caps["output_budget_param"]
        assert caps == OUTPUT_CAPS[api_model]
    settings = Settings(_env_file=None)
    assert settings.models_registry == factory
    default_factory = Settings.model_fields["models_registry"].default_factory
    assert default_factory is not None
    assert default_factory() == factory


def test_0017_copia_el_binding_al_dial_vacio_y_quita_la_clave() -> None:
    registry = seed_copy(MODELS_REGISTRY_SEED)
    published = {
        "models_registry": registry,
        "llm_model_correctness": "",
        "llm_model_fixer": "off",
        "review_engine": "llm",
    }
    once = bindings_to_dials(published)
    assert bindings_to_dials(once) == once
    assert once["llm_model_correctness"] == "deepseek-v4-flash-revisor"
    assert once["llm_model_fixer"] == "off"
    assert once["llm_model_verifier"] == "gemma4"
    assert once["review_engine"] == "llm"
    moved = once["models_registry"]
    assert isinstance(moved, dict)
    assert "bindings" not in moved
    assert "bindings" in registry
    assert bindings_to_dials({"review_engine": "llm"}) == {"review_engine": "llm"}
    kept = bindings_to_dials(
        {
            "models_registry": seed_copy(MODELS_REGISTRY_SEED),
            "llm_model_correctness": "ya-fijado",
        }
    )
    assert kept["llm_model_correctness"] == "ya-fijado"
    assert kept["llm_model_fixer"] == "deepseek-v4-flash"
    assert kept["llm_model_verifier"] == "gemma4"


def _base_en_la_32(**dials: object) -> dict[str, object]:
    """Lo que tiene publicado una base que ya pasó por la `0006`, la `0016` y la `0017`.

    Con los roles vacíos, como los siembran la `0002`, la `0009` y la `0020`.
    """
    empty = {f"llm_model_{role}": "" for role in ROLES}
    document = output_caps_document(
        {**empty, "models_registry": seed_copy(MODELS_REGISTRY_SEED), "review_engine": "llm"}
    )
    return {**bindings_to_dials(document), "llm_model_fixer": "off", **dials}


def _monta_la_review(document: Mapping[str, object]) -> ModelRegistry:
    """El registro de una review con ese documento, como lo monta el worker."""
    settings = Settings(_env_file=None, llm_api_key="k", **document)
    base = ModelRegistry.from_settings(settings, gated=False)
    return base.for_review(resolve_roles(role_dials(settings)))


def test_la_siembra_publicada_no_cambia_con_los_modelos_de_la_0033() -> None:
    """La `0006` y la `0016` están publicadas: los modelos nuevos solo van en la `0033`."""
    assert MODELS_REGISTRY_SEED["bindings"] == {
        "correctness": "deepseek-v4-flash-revisor",
        "fixer": "deepseek-v4-flash",
        "verifier": "gemma4",
    }
    for name in ROLE_MODELS_0033:
        assert name not in MODELS_REGISTRY_SEED["models"]
        assert name not in OUTPUT_CAPS


def test_0033_una_base_ya_desplegada_sigue_montando_la_review() -> None:
    published = _base_en_la_32()
    assert published["llm_model_correctness"] == "deepseek-v4-flash-revisor"
    assert published["llm_model_verifier"] == "gemma4"
    before = json.loads(json.dumps(published))

    migrated = model_defaults_document(published)
    assert published == before
    assert model_defaults_document(migrated) == migrated
    review = _monta_la_review(migrated)
    assert review.model_for("correctness") == "qwen4-max"
    assert review.model_for("verifier") == "glm5.4"
    # Una base ya migrada y «Restaurar valores» acaban con el mismo registro.
    assert migrated["models_registry"] == factory_values()["models_registry"]


def test_0033_sube_todos_los_roles_que_siguen_en_el_modelo_de_fabrica() -> None:
    encendidas = {f"llm_model_{role}": "deepseek-v4-flash" for role in PERSONA_ROLES}
    migrated = model_defaults_document(
        _base_en_la_32(
            **encendidas,
            llm_model_orchestrator="deepseek-v4-flash",
            llm_model_verifier="deepseek-v4-flash-revisor",
        )
    )
    assert migrated["llm_model_correctness"] == "qwen4-max"
    assert migrated["llm_model_verifier"] == "glm5.4"
    # Con todo encendido y la `0034` detrás, los diales son los de fábrica de `Settings`.
    migrated = cheap_models_document(migrated)
    settings = Settings(_env_file=None)
    for role in (*PERSONA_ROLES, "verifier", "orchestrator"):
        key = f"llm_model_{role}"
        assert migrated[key] == getattr(settings, key), key
    _monta_la_review(migrated)


def test_0033_los_modelos_que_siempre_razonan_llevan_suelo() -> None:
    models = factory_values()["models_registry"]["models"]
    for name in ("qwen4-max", "glm5.4", "glm5.3-flash"):
        floor = models[name]["reasoning_min_max_tokens"]
        assert VERIFIER_MAX_TOKENS < floor <= models[name]["max_output_tokens"]


def test_0033_no_toca_lo_que_publico_el_operador() -> None:
    kept = {
        "llm_model_correctness": "glm5.3",
        "llm_model_security": "off",
        "llm_model_arch": "",
        "llm_model_maintainability": "deepseek-v4-flash",
        "llm_model_verifier": "off",
        "llm_model_orchestrator": "",
    }
    migrated = model_defaults_document(_base_en_la_32(**kept))
    for key, model in kept.items():
        assert migrated[key] == model

    # Un modelo que el operador ya había declarado conserva su ficha.
    published = _base_en_la_32()
    registry = seed_copy(published["models_registry"])  # type: ignore[arg-type]
    own = {"provider": "nan", "kind": "chat", "context_window": 1000}
    registry["models"]["qwen4-max"] = own
    registry["models"]["glm5.3-flash"]["reasoning_min_max_tokens"] = 2048
    models = registry_with_role_models(registry)["models"]
    assert isinstance(models, dict)
    assert models["qwen4-max"] == own
    assert models["glm5.3-flash"]["reasoning_min_max_tokens"] == 2048
    assert models["glm5.3-flash"]["json_mode"] == "json_object"

    assert model_defaults_document(None) == {}
    assert model_defaults_document({}) == {}


def test_0033_no_deja_al_verificador_con_el_modelo_de_una_persona() -> None:
    # Una persona ya usa `glm5.4`: el verificador se queda donde estaba.
    migrated = model_defaults_document(_base_en_la_32(llm_model_security="glm5.4"))
    assert migrated["llm_model_verifier"] == "gemma4"
    _monta_la_review(migrated)
    # El verificador ya usa `qwen4-max`: `correctness` se queda donde estaba.
    migrated = model_defaults_document(_base_en_la_32(llm_model_verifier="qwen4-max"))
    assert migrated["llm_model_correctness"] == "deepseek-v4-flash-revisor"
    _monta_la_review(migrated)


def test_0033_sin_el_proveedor_deja_registro_y_diales_como_estaban(
    caplog: pytest.LogCaptureFixture,
) -> None:
    published = _base_en_la_32(
        models_registry={
            "version": 1,
            "providers": {"otro": {"protocol": "openai", "base_url": "https://example.test/v1"}},
            "models": {
                "deepseek-v4-flash": {"provider": "otro", "kind": "chat"},
                "gemma4": {"provider": "otro", "kind": "chat"},
            },
        },
        llm_model_correctness="deepseek-v4-flash",
    )
    with caplog.at_level(logging.WARNING):
        assert model_defaults_document(published) == published
    assert "qwen4-max" in caplog.text
    assert "glm5.4" in caplog.text


def test_0033_no_pone_un_suelo_por_encima_del_techo_del_operador() -> None:
    published = _base_en_la_32()
    registry = seed_copy(published["models_registry"])  # type: ignore[arg-type]
    registry["models"]["glm5.3-flash"]["max_output_tokens"] = 8000
    result = registry_with_role_models(registry)
    assert result["models"]["glm5.3-flash"] == registry["models"]["glm5.3-flash"]  # type: ignore[index]
    load_models_config(result)


def test_0034_baja_lo_que_subio_la_0033_y_deja_el_registro() -> None:
    subida = model_defaults_document(_base_en_la_32())
    before = json.loads(json.dumps(subida))

    migrated = cheap_models_document(subida)
    assert subida == before
    assert cheap_models_document(migrated) == migrated
    review = _monta_la_review(migrated)
    assert review.model_for("correctness") == "deepseek-v4-flash"
    assert review.model_for("verifier") == "glm5.3-flash"
    # Los modelos caros siguen declarados: una candidata puede examinarlos.
    assert migrated["models_registry"] == subida["models_registry"]
    assert set(ROLE_MODELS_0033) <= set(migrated["models_registry"]["models"])  # type: ignore[index]


def test_0034_no_toca_lo_que_no_puso_la_0033() -> None:
    kept = {
        "llm_model_correctness": "deepseek-v4-pro",
        "llm_model_security": "off",
        "llm_model_arch": "",
        # Fuera de la tabla: la `0033` no sube esta persona.
        "llm_model_maintainability": "qwen4-max",
        "llm_model_verifier": "off",
        "llm_model_orchestrator": "glm5.4",
    }
    migrated = cheap_models_document(kept)
    assert migrated == kept
    assert cheap_models_document(None) == {}


def test_0034_no_deja_al_verificador_con_el_modelo_de_una_persona(
    caplog: pytest.LogCaptureFixture,
) -> None:
    # Una persona ya usa `glm5.3-flash`: el verificador se queda donde estaba.
    subida = model_defaults_document(_base_en_la_32(llm_model_security="glm5.3-flash"))
    with caplog.at_level(logging.WARNING):
        migrated = cheap_models_document(subida)
    assert migrated["llm_model_verifier"] == "glm5.4"
    assert "migracion-0034: llm_model_verifier" in caplog.text
    _monta_la_review(migrated)
    # El verificador ya usa `deepseek-v4-flash`: `correctness` se queda donde estaba.
    subida = {**subida, "llm_model_verifier": "deepseek-v4-flash"}
    subida["llm_model_security"] = ""
    migrated = cheap_models_document(subida)
    assert migrated["llm_model_correctness"] == "qwen4-max"
    _monta_la_review(migrated)


def test_0034_sin_el_modelo_barato_declarado_deja_el_dial() -> None:
    subida = model_defaults_document(_base_en_la_32())
    registry = seed_copy(subida["models_registry"])  # type: ignore[arg-type]
    del registry["models"]["glm5.3-flash"]
    migrated = cheap_models_document({**subida, "models_registry": registry})
    assert migrated["llm_model_verifier"] == "glm5.4"
    assert migrated["llm_model_correctness"] == "deepseek-v4-flash"


def test_0035_lo_sembrado_pasa_a_verificar_p2_y_retener() -> None:
    from agent_review.policy.engine import validate_policy_document

    published = {
        "autonomy_policy": seed_copy(AUTONOMY_POLICY_SEED),
        "verifier_require_verified_for": "P0,P1",
        "verifier_max_findings": SEED_VALUES["verifier_max_findings"],
        "nota": "no se borra",
    }
    before = json.loads(json.dumps(published))
    migrated = verified_gate_document(published)
    assert published == before
    assert verified_gate_document(migrated) == migrated
    policy = migrated["autonomy_policy"]
    assert policy == {  # type: ignore[comparison-overlap]
        **AUTONOMY_POLICY_SEED,
        "severity_gate": {
            **AUTONOMY_POLICY_SEED["severity_gate"],
            "require_verified_for": ["P0", "P1", "P2"],
            "on_unverified": "hold",
        },
    }
    assert migrated["verifier_require_verified_for"] == "P0,P1,P2"
    # Con `hold`, el tope sembrado escondería lo que nadie ha mirado.
    assert published["verifier_max_findings"] == 5
    assert migrated["verifier_max_findings"] == Settings().verifier_max_findings
    assert migrated["nota"] == "no se borra"
    assert isinstance(policy, dict)
    validate_policy_document(policy)


@pytest.mark.parametrize(
    "policy",
    [
        {"rules": []},
        {"rules": [], "severity_gate": {}},
        {"severity_gate": {"require_verified_for": ["P0"], "on_unverified": "hold"}},
        {"severity_gate": {"require_verified_for": ["P0", "P1", "P2"], "on_unverified": "hold"}},
    ],
)
def test_0035_no_toca_lo_que_eligio_una_persona(policy: dict[str, object]) -> None:
    kept = {
        "autonomy_policy": policy,
        "verifier_require_verified_for": "P0",
        "verifier_max_findings": 8,
    }
    assert verified_gate_document(kept) == kept
    assert verified_gate_document(None) == {}


def test_0036_cambia_el_contrato_del_verificador_y_conserva_lo_editado() -> None:
    from agent_review.node_prompts import (
        VERIFIER_INSTRUCTIONS,
    )

    seed = json.loads(json.dumps(_DOCUMENTS["node_prompts"][1]))
    assert '"defects"' not in seed["verifier"]["instructions"]
    editado = "Mira primero los tests.\n" + seed["verifier"]["instructions"]
    migrated = site_verdict_document(
        {"node_prompts": {**seed, "verifier": {**seed["verifier"], "instructions": editado}}}
    )
    prompts = migrated["node_prompts"]
    assert isinstance(prompts, dict)
    text = prompts["verifier"]["instructions"]
    assert text.startswith("Mira primero los tests.\n")
    # El bloque nuevo es el de fábrica, y el viejo ya no está.
    ultimo = trigger_document(whole_change_document(grouper_document(impact_document(migrated))))
    final = ultimo["node_prompts"]["verifier"]["instructions"]  # type: ignore[index]
    contract = VERIFIER_INSTRUCTIONS.split("No afirmes sobre codigo", 1)[0]
    assert final.count(contract) == 1
    assert "cuando tengas veredicto" not in text
    assert "No afirmes sobre codigo" in text
    assert prompts["verifier"]["system"] == seed["verifier"]["system"]
    assert prompts["fixer"] == seed["fixer"]
    # Otra pasada no cambia nada.
    assert site_verdict_document(migrated) == migrated
    assert '"defects"' in text


def test_0037_anade_el_impacto_y_conserva_lo_editado() -> None:
    from agent_review.node_prompts import complete_node_prompts, validate_node_prompts

    seed = json.loads(json.dumps(_DOCUMENTS["node_prompts"][1]))
    seed["verifier"]["instructions"] = "Lee los tests.\n" + seed["verifier"]["instructions"]
    before = site_verdict_document({"node_prompts": seed})
    migrated = impact_document(before)
    assert impact_document(migrated) == migrated
    prompts = migrated["node_prompts"]
    assert isinstance(prompts, dict)
    text = prompts["verifier"]["instructions"]
    assert text.startswith("Lee los tests.\n")
    assert text.count('"impact"') == 1
    assert "obligatorio si confirmed: entrada" not in text
    assert validate_node_prompts(complete_node_prompts(prompts))["verifier"]["instructions"]

    # Con el bloque reescrito por una persona, va al final y no borra nada.
    propio = '{"defects": [{"ids": [], "verdict": "confirmed|refuted|unproven"}]}'
    suyo = {"node_prompts": {"verifier": {"system": "s", "instructions": propio}}}
    texto = impact_document(suyo)["node_prompts"]["verifier"]["instructions"]  # type: ignore[index]
    assert texto.startswith(propio)
    assert '"impact"' in texto and "preexisting" in texto
    assert impact_document(None) == {}


def test_0038_enciende_el_agrupador_solo_si_su_modelo_esta_declarado() -> None:
    from agent_review.node_prompts import VERIFIER_INSTRUCTIONS

    modelo = "deepseek-v4-flash-revisor"

    def dial(document: dict[str, object]) -> object:
        return grouper_document(document)["llm_model_grouper"]

    # Sin registro publicado manda el de fábrica, que lo declara.
    assert dial({}) == modelo
    assert dial({"models_registry": {"models": {modelo: {}}}}) == modelo
    assert dial({"models_registry": {"models": {"otro": {}}}}) == "off"
    assert dial({"models_registry": {}}) == "off"
    assert dial({"llm_model_grouper": ""}) == ""

    # El verificador deja de creer que todo es del mismo sitio.
    seed = json.loads(json.dumps(_DOCUMENTS["node_prompts"][1]))
    antes = impact_document(site_verdict_document({"node_prompts": seed}))
    despues = grouper_document(antes)
    texto = despues["node_prompts"]["verifier"]["instructions"]  # type: ignore[index]
    assert texto.startswith(VERIFIER_INSTRUCTIONS.split("Objeto final", 1)[0])
    assert grouper_document(despues) == despues
    propio = {"node_prompts": {"verifier": {"instructions": "lo mio"}}}
    assert grouper_document(propio)["node_prompts"] == propio["node_prompts"]


def test_0039_la_causa_puede_estar_en_otro_fichero_del_cambio() -> None:

    seed = json.loads(json.dumps(_DOCUMENTS["node_prompts"][1]))
    antes = grouper_document(impact_document(site_verdict_document({"node_prompts": seed})))
    despues = whole_change_document(antes)
    texto = despues["node_prompts"]["verifier"]["instructions"]  # type: ignore[index]
    assert "intended y preexisting no valen" in texto
    assert whole_change_document(despues) == despues
    # Sin la regla de la duda, la frase va al final y no borra nada.
    propio = {"node_prompts": {"verifier": {"system": "s", "instructions": "lo mio"}}}
    suyo = whole_change_document(propio)["node_prompts"]["verifier"]["instructions"]  # type: ignore[index]
    assert suyo.startswith("lo mio\n\nintended y preexisting no valen")
    assert whole_change_document(None) == {}


def test_0043_un_fallo_dice_quien_da_la_entrada_y_los_p3_se_verifican() -> None:
    from agent_review.node_prompts import VERIFIER_INSTRUCTIONS

    seed = json.loads(json.dumps(_DOCUMENTS["node_prompts"][1]))
    seed["verifier"]["instructions"] = "Lee los tests.\n" + seed["verifier"]["instructions"]
    antes = whole_change_document(
        grouper_document(impact_document(site_verdict_document({"node_prompts": seed})))
    )
    antes["verifier_require_verified_for"] = "P0,P1,P2"
    antes["autonomy_policy"] = {"severity_gate": {"require_verified_for": ["P0", "P1", "P2"]}}
    despues = trigger_document(antes)
    assert trigger_document(despues) == despues
    texto = despues["node_prompts"]["verifier"]["instructions"]  # type: ignore[index]
    assert texto.startswith("Lee los tests.\n")
    assert VERIFIER_INSTRUCTIONS.split("No afirmes sobre codigo", 1)[0] in texto
    assert despues["verifier_require_verified_for"] == "P0,P1,P2,P3"
    assert despues["autonomy_policy"] == {
        "severity_gate": {"require_verified_for": ["P0", "P1", "P2", "P3"]}
    }
    # Lo que eligió una persona se queda; sin el contrato de fábrica, el texto va al final.
    propio = {
        "node_prompts": {"verifier": {"system": "s", "instructions": "lo mio"}},
        "verifier_require_verified_for": "P0",
        "autonomy_policy": {"severity_gate": {"require_verified_for": ["P0"]}},
    }
    suyo = trigger_document(propio)
    assert suyo["verifier_require_verified_for"] == "P0"
    assert suyo["autonomy_policy"] == propio["autonomy_policy"]
    assert suyo["node_prompts"]["verifier"]["instructions"].startswith(  # type: ignore[index]
        'lo mio\n\nCada defecto con impact failure lleva ademas "trigger":'
    )
    assert trigger_document(None) == {}


def test_0042_la_guia_de_comentarios_deja_de_pedir_gh() -> None:
    from agent_review.persona_files import SKILL_PERSONA_FILES, persona_texts

    assert "previous_comments" not in SKILL_PERSONA_FILES
    skill = Path(
        "image/claude/skills/ce-code-review/references/personas/previous-comments-reviewer.md"
    ).read_text(encoding="utf-8")
    assert "gh api" in skill

    def guia(texto: str) -> str:
        documento = comments_guide_document(
            {"node_prompts": {"previous_comments": {"guide": texto}}}
        )
        return documento["node_prompts"]["previous_comments"]["guide"]  # type: ignore[index]

    # Lo publicado, que venía de la skill, queda igual que la fábrica nueva.
    fabrica = persona_texts()["previous_comments"]
    assert guia(skill) == fabrica
    assert guia(fabrica) == fabrica
    # Lo editado fuera de esa sección se conserva, y una guía sin ella no se toca.
    assert guia("Lo mio.\n\n" + skill).startswith("Lo mio.\n\n# Previous")
    assert guia("lo mio") == "lo mio"
    assert comments_guide_document(None) == {}


def test_0036_un_contrato_reescrito_por_una_persona_recibe_el_nuevo_al_final() -> None:
    propio = 'Responde {"verdict": "confirmed|refuted|unproven"} y nada mas.'
    document = {"node_prompts": {"verifier": {"system": "s", "instructions": propio}}}
    prompts = site_verdict_document(document)["node_prompts"]
    assert isinstance(prompts, dict)
    text = prompts["verifier"]["instructions"]
    assert text.startswith(propio)
    assert "sustituye a cualquier otro" in text
    assert '"defects"' in text
    assert site_verdict_document(None) == {}
    assert site_verdict_document({"log_level": "INFO"}) == {"log_level": "INFO"}


@_pg
def test_0041_un_veredicto_guardado_con_el_nombre_viejo_se_puede_leer(conn: Any) -> None:
    from agent_review.analyst.verdict import Verdict

    apply_migrations(conn)
    grupo = {"verdict": "mejora", "cases": 7, "factory": {"recall": 0.5}, "candidate": {}}
    viejo = {"verdict": "muestra insuficiente", "seen": grupo, "held": None}
    conn.execute("DELETE FROM schema_migrations WHERE version = 41")
    for name, verdict in (("an-00000001", viejo), ("an-00000002", {})):
        conn.execute(
            "INSERT INTO analyst_sessions (id, state, request, verdict) "
            "VALUES (%s, 'hecha', '{}', %s::jsonb)",
            (name, json.dumps(verdict)),
        )
    assert apply_migrations(conn) == [41]
    rows = conn.execute("SELECT id, verdict FROM analyst_sessions ORDER BY id").fetchall()
    leido = Verdict.from_dict(rows[0]["verdict"])
    assert leido.seen is not None and leido.held is None
    assert (leido.seen.current, leido.seen.cases) == ({"recall": 0.5}, 7)
    assert "factory" not in rows[0]["verdict"]["seen"]
    assert rows[1]["verdict"] == {}


@_pg
def test_0033_una_base_nueva_y_una_ya_desplegada_acaban_igual(conn: Any) -> None:
    apply_migrations(conn)
    fresh = conn.execute("SELECT overrides FROM panel_config WHERE id = 1").fetchone()["overrides"]
    conn.execute(
        "DROP TABLE IF EXISTS group_reviews, panel_sessions, panel_users, "
        "panel_config, panel_config_history, schema_migrations"
    )
    deployed = tuple(migration for migration in MIGRATIONS if migration.version < 33)
    apply_migrations(conn, deployed)
    before = conn.execute("SELECT overrides FROM panel_config WHERE id = 1").fetchone()["overrides"]
    assert "qwen4-max" not in before["models_registry"]["models"]
    assert apply_migrations(conn) == list(range(33, 44))
    late = conn.execute("SELECT overrides FROM panel_config WHERE id = 1").fetchone()["overrides"]
    assert late == fresh
    review = _monta_la_review(late)
    assert review.model_for("correctness") == "deepseek-v4-flash"
    assert review.model_for("verifier") == "glm5.3-flash"


@_pg
def test_0017_una_base_nueva_y_una_tardia_dejan_los_mismos_diales(conn: Any) -> None:
    apply_migrations(conn)
    fresh = conn.execute("SELECT overrides FROM panel_config WHERE id = 1").fetchone()["overrides"]
    assert "bindings" not in fresh["models_registry"]

    conn.execute(
        "DROP TABLE IF EXISTS group_reviews, panel_sessions, panel_users, "
        "panel_config, panel_config_history, schema_migrations"
    )
    # Sin las de `0033` en adelante: cambian diales ya sembrados y van después.
    late_ones = {17, 33, 34, 35, 36, 37, 38, 39, 42}
    without = tuple(migration for migration in MIGRATIONS if migration.version not in late_ones)
    assert apply_migrations(conn, without) == [
        version for version in _VERSIONS if version not in late_ones
    ]
    mid = conn.execute("SELECT overrides FROM panel_config WHERE id = 1").fetchone()["overrides"]
    assert "bindings" in mid["models_registry"]
    assert apply_migrations(conn) == [17, 33, 34, 35, 36, 37, 38, 39, 42]
    late = conn.execute("SELECT overrides FROM panel_config WHERE id = 1").fetchone()["overrides"]
    assert "bindings" not in late["models_registry"]
    for role in ("correctness", "fixer", "verifier"):
        key = f"llm_model_{role}"
        assert late[key] == fresh[key]
        assert late[key]


def _techos(overrides: Mapping[str, Any]) -> dict[str, dict[str, object]]:
    registry = overrides["models_registry"]
    assert isinstance(registry, dict)
    models = registry["models"]
    assert isinstance(models, dict)
    found: dict[str, dict[str, object]] = {}
    for key, spec in models.items():
        assert isinstance(spec, dict)
        declared = spec.get("api_model")
        lookup = declared if isinstance(declared, str) and declared else key
        if lookup not in OUTPUT_CAPS:
            continue
        found[key] = {
            "max_output_tokens": spec["max_output_tokens"],
            "output_budget_param": spec["output_budget_param"],
        }
    return found


# --- Con Postgres --------------------------------------------------------------------


def _connect() -> Any:
    import psycopg
    from psycopg.rows import dict_row

    return psycopg.connect(_URL, autocommit=True, row_factory=dict_row, prepare_threshold=0)


@pytest.fixture
def conn() -> Any:
    if not _URL:
        pytest.skip("define PANEL_CONFIG_TEST_DATABASE_URL para probar las migraciones")
    connection = _connect()
    connection.execute(
        "DROP TABLE IF EXISTS group_reviews, panel_sessions, panel_users, "
        "panel_config, panel_config_history, schema_migrations"
    )
    try:
        yield connection
    finally:
        connection.close()


def _upto(version: int) -> tuple[Any, ...]:
    return tuple(migration for migration in MIGRATIONS if migration.version <= version)


@_pg
def test_una_base_vacia_queda_sembrada_en_la_revision_uno(conn: Any) -> None:
    assert apply_migrations(conn, _upto(2)) == [1, 2]
    row = conn.execute("SELECT revision, overrides, actor FROM panel_config").fetchone()
    assert row["revision"] == 1
    assert row["actor"] == SEED_ACTOR
    assert row["overrides"] == json.loads(json.dumps(dict(SEED_VALUES)))
    history = conn.execute("SELECT revision, actor FROM panel_config_history").fetchall()
    assert [(item["revision"], item["actor"]) for item in history] == [(1, SEED_ACTOR)]


@_pg
def test_0003_sin_override_deja_report_en_una_revision_nueva(conn: Any) -> None:
    assert apply_migrations(conn, _upto(2)) == [1, 2]
    assert apply_migrations(conn, _upto(3)) == [3]
    row = conn.execute("SELECT revision, overrides, actor FROM panel_config").fetchone()
    assert row["revision"] == 2
    assert row["actor"] == MAX_AUTONOMY_ACTOR
    assert row["overrides"]["max_autonomy"] == "report"
    assert "max_autonomy_override" not in row["overrides"]
    assert row["overrides"]["review_engine"] == "claude"
    history = conn.execute(
        "SELECT revision, actor FROM panel_config_history ORDER BY revision"
    ).fetchall()
    assert [(item["revision"], item["actor"]) for item in history] == [
        (1, SEED_ACTOR),
        (2, MAX_AUTONOMY_ACTOR),
    ]
    effective = apply_document(Settings(_env_file=None), row["overrides"])
    assert effective.max_autonomy == "report"


@_pg
def test_0003_con_override_report_publicado_deja_report(conn: Any) -> None:
    assert apply_migrations(conn, _upto(2)) == [1, 2]
    conn.execute(
        "UPDATE panel_config SET revision = 2, overrides = overrides || %s::jsonb, "
        "actor = 'panel' WHERE id = 1",
        (json.dumps({"max_autonomy_override": "report", "llm_max_findings": 4}),),
    )
    assert apply_migrations(conn, _upto(3)) == [3]
    row = conn.execute("SELECT revision, overrides FROM panel_config").fetchone()
    assert row["revision"] == 3
    assert row["overrides"]["max_autonomy"] == "report"
    assert row["overrides"]["llm_max_findings"] == 4
    assert "max_autonomy_override" not in row["overrides"]
    # Idempotente: `schema_migrations` ya la tiene y no escribe otra revisión.
    assert apply_migrations(conn, _upto(3)) == []
    assert conn.execute("SELECT revision FROM panel_config").fetchone()["revision"] == 3


@_pg
def test_operacion_escribe_una_revision_con_los_diales_nuevos(conn: Any) -> None:
    apply_migrations(conn, _upto(3))
    conn.execute(
        "UPDATE panel_config SET revision = 5, overrides = overrides || %s::jsonb",
        (json.dumps({"llm_max_findings": 3, "decision_ttl_s": 3600.0}),),
    )
    assert apply_migrations(conn, _upto(4)) == [4]
    row = conn.execute("SELECT revision, overrides, actor FROM panel_config").fetchone()
    assert row["revision"] == 6
    assert row["actor"] == OPERATION_ACTOR
    assert row["overrides"]["llm_max_findings"] == 3
    assert row["overrides"]["decision_ttl_s"] == 3600.0
    assert row["overrides"]["llm_reviewer_enabled"] is True
    assert row["overrides"]["max_fix_lines"] == 30
    expected = operation_document(max_autonomy_document(seeded_document(None)))
    assert set(row["overrides"]) == set(expected)
    history = conn.execute(
        "SELECT revision, actor FROM panel_config_history ORDER BY revision DESC LIMIT 1"
    ).fetchone()
    assert (history["revision"], history["actor"]) == (6, OPERATION_ACTOR)
    # Idempotente: otra vuelta no escribe otra revisión.
    assert apply_migrations(conn, _upto(4)) == []
    assert conn.execute("SELECT revision FROM panel_config").fetchone()["revision"] == 6


@_pg
def test_los_documentos_se_siembran_cada_uno_en_su_revision(conn: Any) -> None:
    assert apply_migrations(conn) == _VERSIONS
    row = conn.execute("SELECT revision, overrides, actor FROM panel_config").fetchone()
    assert row["revision"] == _SEEDS
    assert row["actor"] == f"migracion-{_SIEMBRAN[-1]:04d}"
    for name, (_, seed) in _DOCUMENTS.items():
        if name == "node_prompts":
            document: dict[str, object] = {"node_prompts": json.loads(json.dumps(seed))}
            # Todas las que reescriben los textos de los nodos, en su orden.
            for build in (
                reviewer_roles_document,  # 9
                persona_briefs_document,  # 11
                lens_document,  # 15
                instructions_without_cap,  # 18
                guide_document,  # 19
                orchestrator_guides_document,  # 28
                site_verdict_document,  # 36
                impact_document,  # 37
                grouper_document,  # 38
                whole_change_document,  # 39
                comments_guide_document,  # 42
                trigger_document,  # 43
            ):
                document = build(document)
            assert row["overrides"][name] == document["node_prompts"]
            continue
        bare = json.loads(json.dumps(seed))
        if name == "models_registry":
            expected = output_caps_document({"models_registry": bare})["models_registry"]
            assert isinstance(expected, dict)
            expected = registry_with_role_models(expected)
            expected.pop("bindings", None)
            assert row["overrides"][name] == expected
            assert expected != bare
            continue
        if name == "autonomy_policy":
            expected = trigger_document(verified_gate_document({name: bare}))[name]  # 35 y 43
            assert row["overrides"][name] == expected
            assert expected != bare
            continue
        assert row["overrides"][name] == bare
    actors = [
        item["actor"]
        for item in conn.execute("SELECT actor FROM panel_config_history ORDER BY revision")
    ]
    for version, _seed in _DOCUMENTS.values():
        assert f"migracion-{version:04d}" in actors


@_pg
def test_lo_ya_publicado_se_conserva_en_una_revision_nueva(conn: Any) -> None:
    first = tuple(migration for migration in MIGRATIONS if migration.version == 1)
    assert apply_migrations(conn, first) == [1]
    conn.execute(
        "INSERT INTO panel_config (id, revision, overrides, actor, updated_at) "
        "VALUES (1, 2, %s::jsonb, 'panel', now())",
        (json.dumps({"review_engine": "llm", "claude_timeout_s": 21600.0}),),
    )
    assert apply_migrations(conn) == _VERSIONS[1:]
    row = conn.execute("SELECT revision, overrides, actor FROM panel_config").fetchone()
    assert row["revision"] == 2 + _SEEDS
    assert row["overrides"]["review_engine"] == "llm"
    assert row["overrides"]["claude_timeout_s"] == 21600.0
    assert row["overrides"]["review_tools_roles"] == "correctness"


@_pg
def test_una_migracion_no_se_aplica_dos_veces(conn: Any) -> None:
    assert apply_migrations(conn) == _VERSIONS
    conn.execute(
        "UPDATE panel_config SET overrides = overrides || %s::jsonb WHERE id = 1",
        (json.dumps({"review_engine": "llm", "nota": "del operador"}),),
    )
    conn.execute(
        "INSERT INTO panel_users (username, password_hash, role, created_at) "
        "VALUES ('ana', 'hash', 'operador', now())"
    )
    antes = conn.execute("SELECT revision, overrides FROM panel_config WHERE id = 1").fetchone()
    assert apply_migrations(conn) == []
    despues = conn.execute("SELECT revision, overrides FROM panel_config WHERE id = 1").fetchone()
    assert despues["revision"] == antes["revision"] == _SEEDS
    assert despues["overrides"]["review_engine"] == "llm"
    assert despues["overrides"]["nota"] == "del operador"
    assert conn.execute("SELECT count(*) AS n FROM panel_users").fetchone()["n"] == 1


@_pg
def test_dos_procesos_a_la_vez_migran_una_sola_vez(conn: Any) -> None:
    del conn  # solo deja las tablas borradas
    results: list[list[int]] = []
    errors: list[BaseException] = []

    def migrate() -> None:
        try:
            with _connect() as own:
                results.append(apply_migrations(own))
        except BaseException as exc:  # noqa: BLE001 - el test quiere ver cualquier fallo
            errors.append(exc)

    threads = [threading.Thread(target=migrate) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == []
    assert sorted(results, key=len) == [[], _VERSIONS]
    with _connect() as check:
        revision = check.execute("SELECT revision FROM panel_config").fetchone()["revision"]
        assert revision == _SEEDS


@_pg
def test_el_almacen_migra_al_arrancar(conn: Any) -> None:
    from agent_review.config_store import PostgresConfigStore

    del conn
    store = PostgresConfigStore(_URL)
    try:
        store.ensure_schema()
        publication = store.read()
    finally:
        store.close()
    assert publication.revision == _SEEDS
    assert publication.overrides["review_engine"] == "claude"
    assert publication.overrides["llm_model_correctness"] == "deepseek-v4-flash"
    assert publication.overrides["llm_model_verifier"] == "glm5.3-flash"
    assert "bindings" not in publication.overrides["models_registry"]
    assert publication.overrides["max_autonomy"] == "report"
    assert publication.overrides["llm_reviewer_enabled"] is True


@_pg
def test_0016_una_base_nueva_y_una_ya_migrada_dejan_el_mismo_techo(conn: Any) -> None:
    apply_migrations(conn)
    fresh = conn.execute("SELECT overrides FROM panel_config WHERE id = 1").fetchone()
    fresh_caps = _techos(fresh["overrides"])

    conn.execute(
        "DROP TABLE IF EXISTS group_reviews, panel_sessions, panel_users, "
        "panel_config, panel_config_history, schema_migrations"
    )
    without = tuple(migration for migration in MIGRATIONS if migration.version != 16)
    assert apply_migrations(conn, without) == [version for version in _VERSIONS if version != 16]
    assert apply_migrations(conn) == [16]
    late = conn.execute("SELECT overrides FROM panel_config WHERE id = 1").fetchone()
    late_caps = _techos(late["overrides"])

    assert fresh_caps == late_caps
    assert set(fresh_caps) == {
        "deepseek-v4-flash",
        "deepseek-v4-flash-revisor",
        "glm5.3",
        "glm5.3-flash",
        "qwen3.8-flash",
        "mimo-v2.6-flash",
        "qwen3.6",
        "gemma4",
    }
    assert fresh_caps["deepseek-v4-flash-revisor"] == {
        "max_output_tokens": 393216,
        "output_budget_param": "max_tokens",
    }
    assert fresh_caps["qwen3.8-flash"]["output_budget_param"] == "max_completion_tokens"
    for key, caps in fresh_caps.items():
        declared = key
        if key == "deepseek-v4-flash-revisor":
            declared = "deepseek-v4-flash"
        assert caps == dict(OUTPUT_CAPS[declared])


def test_0018_sustituye_solo_el_contrato_de_fabrica_y_siembra_los_diales() -> None:
    from agent_review.migrations import (
        _INSTRUCTIONS_AFTER_0018,
        _INSTRUCTIONS_BEFORE_0018,
        instructions_without_cap,
    )
    from agent_review.node_prompts import (
        REVIEWER_INSTRUCTIONS,
        REVIEWER_INSTRUCTIONS_BEFORE_0018,
    )

    assert _INSTRUCTIONS_AFTER_0018 == REVIEWER_INSTRUCTIONS
    assert _INSTRUCTIONS_BEFORE_0018 == REVIEWER_INSTRUCTIONS_BEFORE_0018
    assert "{max_findings}" not in _INSTRUCTIONS_AFTER_0018
    published = {
        "node_prompts": {
            "correctness": {
                "system": "s",
                "lens": "l",
                "instructions": _INSTRUCTIONS_BEFORE_0018,
            },
            "security": {
                "system": "s",
                "lens": "l",
                "instructions": "Caza solo inyección.\n" + _INSTRUCTIONS_BEFORE_0018,
            },
        },
        "review_tools_notebook_chars": 12,
    }
    migrated = instructions_without_cap(published)
    prompts = migrated["node_prompts"]
    assert isinstance(prompts, dict)
    assert prompts["correctness"]["instructions"] == REVIEWER_INSTRUCTIONS
    assert prompts["security"]["instructions"].startswith("Caza solo inyección.")
    assert migrated["review_tools_notebook_chars"] == 12
    assert migrated["review_tools_diff_page_chars"] == 8000
    assert migrated["review_tools_diff_pages_per_batch"] == 1
    assert migrated["review_tools_diff_pages_per_review"] == 4
    fresh = instructions_without_cap(lens_document({"node_prompts": NODE_PROMPTS_SEED}))
    fresh_prompts = fresh["node_prompts"]
    assert isinstance(fresh_prompts, dict)
    from agent_review.node_prompts import _LENS_FACTORY

    factory_instructions = _LENS_FACTORY["correctness"]["instructions"]
    assert fresh_prompts["correctness"]["instructions"] == factory_instructions
    assert fresh_prompts["correctness"]["lens"] == _LENS_FACTORY["correctness"]["lens"]


def test_0015_saca_la_lente_de_las_instrucciones_y_quita_la_persona() -> None:
    from agent_review.node_prompts import REVIEWER_INSTRUCTIONS

    base = persona_briefs_document(reviewer_roles_document({"node_prompts": NODE_PROMPTS_SEED}))
    prompts = base["node_prompts"]
    assert isinstance(prompts, dict)
    edited = dict(prompts["security"])
    edited["instructions"] = f"Caza solo inyección.\n{REVIEWER_INSTRUCTIONS}"
    loose = dict(prompts["testing"])
    loose["instructions"] = 'Devuelve {"findings": []} como máximo {max_findings}.'
    prompts = {**prompts, "security": edited, "testing": loose}
    migrated = lens_document({"node_prompts": prompts, "llm_max_findings": 7})
    from agent_review.node_prompts import _LENS_FACTORY

    result = migrated["node_prompts"]
    assert isinstance(result, dict)
    # Fábrica de 0009: lente nueva, sin la salida anticipada.
    assert result["correctness"]["lens"] == _LENS_FACTORY["correctness"]["lens"]
    assert result["correctness"]["instructions"] == REVIEWER_INSTRUCTIONS
    assert result["data_migration"]["lens"] == _LENS_FACTORY["data_migration"]["lens"]
    # Editada y con el contrato: el prefijo es la lente.
    assert result["security"]["lens"] == "Caza solo inyección."
    assert result["security"]["instructions"] == REVIEWER_INSTRUCTIONS
    # Sin el contrato: se conserva y la lente es la de fábrica.
    assert result["testing"]["instructions"] == loose["instructions"]
    assert result["testing"]["lens"] == _LENS_FACTORY["testing"]["lens"]
    for role in ("correctness", "security", "testing", "arch"):
        assert "persona" not in result[role]
    assert result["fixer"] == prompts["fixer"]
    assert migrated["llm_max_findings"] == 7
    assert migrated["fixer_window_lines"] == 400
    Settings(_env_file=None, node_prompts=result)


def test_0019_una_persona_de_fabrica_queda_en_la_guia_del_fichero() -> None:
    from agent_review.migrations import guide_document
    from agent_review.node_prompts import _LENS_FACTORY
    from agent_review.persona_files import persona_texts

    factory = dict(_LENS_FACTORY["correctness"])
    verifier = {"system": "Comprueba.", "instructions": "Di el veredicto.", "persona": "vieja"}
    fixer = {"system": "Arregla.", "instructions": "Propón el parche.", "persona": "vieja"}
    cli = {"instructions": "Revisa {base_sha}.", "persona": "vieja"}
    migrated = guide_document(
        {
            "node_prompts": {
                "correctness": factory,
                "verifier": verifier,
                "fixer": fixer,
                "cli": cli,
            },
            "llm_max_findings": 7,
        }
    )
    prompts = migrated["node_prompts"]
    assert isinstance(prompts, dict)
    assert prompts["correctness"] == {"guide": persona_texts()["correctness"]}
    assert prompts["verifier"] == {"system": "Comprueba.", "instructions": "Di el veredicto."}
    assert prompts["fixer"] == {"system": "Arregla.", "instructions": "Propón el parche."}
    assert prompts["cli"] == {"instructions": "Revisa {base_sha}."}
    assert migrated["llm_max_findings"] == 7


def test_0019_avisa_el_campo_que_deja_de_viajar(caplog: pytest.LogCaptureFixture) -> None:
    from agent_review.migrations import guide_document
    from agent_review.node_prompts import _LENS_FACTORY
    from agent_review.persona_files import persona_texts

    body = dict(_LENS_FACTORY["security"])
    body["lens"] = "Caza solo inyección."
    body["system"] = "Otro sistema."
    with caplog.at_level(logging.WARNING, logger="agent_review.migrations"):
        migrated = guide_document({"node_prompts": {"security": body}})
    prompts = migrated["node_prompts"]
    assert isinstance(prompts, dict)
    assert prompts["security"] == {"guide": persona_texts()["security"]}
    messages = [record.getMessage() for record in caplog.records]
    assert any("security" in message and "lens" in message for message in messages)
    assert any("security" in message and "system" in message for message in messages)
    assert not any("instructions" in message for message in messages)


def test_0028_completa_los_pasos_del_orquestador_sin_pisar_lo_publicado() -> None:
    from agent_review.node_prompts import factory_document, validate_node_prompts
    from agent_review.persona_files import orchestrator_guides

    seed = factory_document()
    before = {
        role: body for role, body in seed.items() if role not in ("depth", "intent", "select")
    }
    before["select"] = {"guide": "Elige solo correctness."}
    before["depth"] = {"guide": "  "}
    migrated = orchestrator_guides_document({"node_prompts": before, "llm_max_findings": 7})
    prompts = migrated["node_prompts"]
    assert isinstance(prompts, dict)
    guides = orchestrator_guides()
    assert prompts["depth"] == {"guide": guides["depth"]}
    assert prompts["intent"] == {"guide": guides["intent"]}
    assert prompts["select"] == {"guide": "Elige solo correctness."}
    assert prompts["correctness"] == seed["correctness"]
    assert prompts["verifier"] == seed["verifier"]
    assert migrated["llm_max_findings"] == 7
    validate_node_prompts(prompts)
    # El fichero es la fábrica: lo que el grafo enviaba antes de la 088.
    assert guides == {role: seed[role]["guide"] for role in ("depth", "intent", "select")}


def test_0028_sin_node_prompts_publicado_no_escribe_nada() -> None:
    assert orchestrator_guides_document(None) == {}
    assert orchestrator_guides_document({"log_level": "INFO"}) == {"log_level": "INFO"}


def test_0026_siembra_el_paralelo_del_verificador_sin_pisar() -> None:
    assert verifier_concurrent_document(None)["verifier_max_concurrent"] == 3
    kept = verifier_concurrent_document({"verifier_max_concurrent": 1})
    assert kept["verifier_max_concurrent"] == 1
