"""Motor y modelos elegidos en el panel y fijados por review (036, bloque A)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from dials import sin_modelos
from pydantic import ValidationError

from agent_review.config_store import MemoryConfigStore
from agent_review.domain.models import ReviewRequest
from agent_review.engines import CLI_ROLE, legacy_bindings, pinned_choice
from agent_review.models_config import (
    ROLES,
    ModelsConfig,
    ModelsConfigError,
    resolve_roles,
)
from agent_review.models_registry import ModelRegistry
from agent_review.panel_config import ConfigError, catalog, document_for, initial_values
from agent_review.settings import Settings

_PROVIDERS = {"nan": {"base_url": "https://x/v1", "api_key": "k"}}
_MODELS = {
    "modelo-a": {"provider": "nan"},
    "modelo-b": {"provider": "nan"},
    "modelo-c": {"provider": "nan"},
}
_YAML = {"correctness": "modelo-a", "fixer": "modelo-a", "verifier": "modelo-b"}


def _models(**known: str | None) -> dict[str, str | None]:
    """Todos los roles, con `None` en los que el caso no nombra."""
    resolved: dict[str, str | None] = dict.fromkeys(ROLES)
    resolved.update(known)
    return resolved


def _settings(**overrides: object) -> Settings:
    # Las personas con modelo encendidas, como deja la migración 0004 (040 D9).
    # Ningún rol con modelo salvo los que el caso nombra: los de fábrica apuntan a
    # la siembra, que este registro no tiene.
    values = sin_modelos(**{"llm_reviewer_enabled": True, **overrides})
    return Settings(_env_file=None, **values)


def _registry() -> ModelRegistry:
    config = ModelsConfig(providers=_PROVIDERS, models=_MODELS)
    return ModelRegistry(config, env={}, roles=_YAML)


class _Saver:
    """Checkpointer de un hilo que ya existe, con la foto dada."""

    def __init__(self, snapshot: dict[str, object] | None) -> None:
        self._values = {} if snapshot is None else {"dial_snapshot": snapshot}

    def get_tuple(self, config: object) -> object:
        del config
        return SimpleNamespace(checkpoint={"channel_values": self._values})


# --- Diales ---------------------------------------------------------------


def test_hay_un_dial_de_modelo_por_cada_rol_del_registro() -> None:
    names = {item.name for item in catalog() if item.section == "Motor"}
    assert names == {"review_engine", "claude_model", "models_registry", "llm_diff_strategy"} | {
        f"llm_model_{role}" for role in ROLES
    }


def test_el_motor_va_primero_en_la_pagina() -> None:
    from agent_review.panel_config import SECTIONS

    assert SECTIONS[0] == "Motor"


def test_el_modelo_del_cli_vacio_es_anthropic() -> None:
    assert _settings(claude_model="").claude_model == "claude"


def test_el_modelo_del_cli_se_puede_fijar() -> None:
    assert _settings(claude_model="deepseek-v4-flash").claude_model == "deepseek-v4-flash"


def test_un_modelo_del_cli_desconocido_no_arranca() -> None:
    with pytest.raises(ValidationError, match="claude_model"):
        _settings(claude_model="gpt")


def test_el_motor_se_publica_como_cualquier_dial() -> None:
    settings = _settings()
    form = initial_values(settings, {})
    form.update(review_engine="claude", llm_model_correctness="modelo-c")
    document = document_for(settings, form, published={})
    assert document["review_engine"] == "claude"
    assert document["llm_model_correctness"] == "modelo-c"
    assert document["llm_model_security"] == ""


def test_un_motor_desconocido_no_se_publica() -> None:
    settings = _settings()
    form = initial_values(settings, {})
    form["review_engine"] = "otro"
    with pytest.raises(ConfigError) as error:
        document_for(settings, form, published={})
    assert error.value.field == "review_engine"


# --- Modelos por rol ------------------------------------------------------


def test_un_dial_vacio_o_off_no_da_modelo_y_otro_lo_fija() -> None:
    resolved = resolve_roles({"correctness": "", "fixer": "off", "security": "modelo-c"})
    assert resolved["correctness"] is None
    assert resolved["fixer"] is None
    assert resolved["security"] == "modelo-c"


def test_el_registro_de_la_review_usa_sus_modelos_y_comparte_puertos() -> None:
    registry = _registry()
    base_port = registry.port_for("correctness")
    review = registry.for_review({"correctness": "modelo-a", "security": "modelo-c"})
    assert review.model_for("security") == "modelo-c"
    assert review.port_for("correctness") is base_port
    assert registry.model_for("security") is None


def test_el_registro_de_la_review_rechaza_el_verificador_de_una_persona() -> None:
    with pytest.raises(ModelsConfigError, match="sello de goma"):
        _registry().for_review({"correctness": "modelo-b", "verifier": "modelo-b"})


def test_el_registro_de_la_review_rechaza_un_modelo_no_declarado() -> None:
    with pytest.raises(ModelsConfigError, match="no esta declarado"):
        _registry().for_review({"correctness": "fantasma"})


def test_el_registro_de_la_review_rechaza_un_modelo_que_no_es_chat() -> None:
    config = ModelsConfig(
        providers=_PROVIDERS,
        models={**_MODELS, "emb": {"provider": "nan", "kind": "embedding"}},
    )
    registry = ModelRegistry(config, env={})
    with pytest.raises(ModelsConfigError, match="y no 'chat'"):
        registry.for_review({"correctness": "emb"})


def test_for_review_rechaza_un_rol_desconocido() -> None:
    registry = _registry()
    with pytest.raises(ModelsConfigError, match="rol desconocido"):
        registry.for_review({"fixerr": "modelo-a"})


# --- Fijación -------------------------------------------------------------


def test_un_hilo_nuevo_toma_lo_publicado() -> None:
    effective = _settings(
        review_engine="llm",
        llm_model_correctness="modelo-a",
        llm_model_security="modelo-c",
        llm_model_fixer="",
        llm_model_verifier="",
    )
    engine, models = pinned_choice(
        checkpoint=None,
        request_engine="",
        effective=effective,
        legacy_engine="llm",
    )
    assert engine == "llm"
    assert models["security"] == "modelo-c"
    assert models["correctness"] == "modelo-a"
    assert models["fixer"] is None


def test_un_hilo_nuevo_del_panel_toma_el_motor_que_se_fijo_al_encolar() -> None:
    engine, models = pinned_choice(
        checkpoint=None,
        request_engine="claude",
        effective=_settings(review_engine="llm", claude_model="glm5.3-flash"),
        legacy_engine="llm",
    )
    assert (engine, models) == ("claude", {CLI_ROLE: "glm5.3-flash"})


def test_un_hilo_que_existe_conserva_motor_y_modelos() -> None:
    checkpoint = {
        "dial_snapshot": {
            "revision": 3,
            "overrides": {},
            "engine": "claude",
            "models": {CLI_ROLE: "deepseek-v4-flash"},
        }
    }
    engine, models = pinned_choice(
        checkpoint=checkpoint,
        request_engine="llm",
        effective=_settings(review_engine="llm"),
        legacy_engine="llm",
    )
    assert (engine, models) == ("claude", {CLI_ROLE: "deepseek-v4-flash"})


def test_un_hilo_anterior_a_036_corre_con_el_motor_del_entorno_y_los_diales() -> None:
    engine, models = pinned_choice(
        checkpoint={"dial_snapshot": {"revision": 1, "overrides": {}}},
        request_engine="",
        effective=_settings(review_engine="claude", llm_model_correctness="modelo-c"),
        legacy_engine="llm",
    )
    assert engine == "llm"
    assert models["correctness"] == "modelo-c"


def test_un_hilo_anterior_a_036_sigue_el_binding_aunque_el_dial_haya_cambiado() -> None:
    documents = [
        {"models_registry": {"bindings": {"correctness": "modelo-a", "verifier": "gemma4"}}},
        {"models_registry": {"version": 1}, "llm_model_correctness": "off"},
    ]
    assert legacy_bindings(documents) == {"correctness": "modelo-a", "verifier": "gemma4"}
    engine, models = pinned_choice(
        checkpoint={"dial_snapshot": {"revision": 1, "overrides": {}}},
        request_engine="",
        effective=_settings(
            review_engine="llm",
            llm_model_correctness="off",
            llm_model_verifier="otro-modelo",
        ),
        legacy_engine="llm",
        legacy_models=legacy_bindings(documents),
    )
    assert engine == "llm"
    assert models["correctness"] == "modelo-a"
    assert models["verifier"] == "gemma4"
    assert models["fixer"] is None


def test_prepare_review_un_hilo_anterior_a_036_lee_el_binding_del_historial() -> None:
    from agent_review.worker.main import prepare_review

    store = MemoryConfigStore()
    store.publish(
        expected=0,
        overrides={
            "review_engine": "llm",
            "models_registry": {"bindings": {"correctness": "modelo-a", "verifier": "gemma4"}},
        },
        actor="migracion-0006",
    )
    store.publish(
        expected=1,
        overrides={
            "models_registry": {"version": 1},
            "llm_model_correctness": "off",
            "llm_model_verifier": "otro-modelo",
        },
        actor="ana",
    )
    _effective, snapshot = prepare_review(
        _settings(review_engine="llm"),
        store,
        _Saver({"revision": 1, "overrides": {}}),
        ReviewRequest(repo="r", pr_id=1, head_sha="a"),
    )
    models = snapshot["models"]
    assert isinstance(models, dict)
    assert models["correctness"] == "modelo-a"
    assert models["verifier"] == "gemma4"
    assert models["fixer"] is None


def test_prepare_review_fija_el_motor_del_hilo_aunque_relea_los_diales() -> None:
    from agent_review.worker.main import prepare_review

    store = MemoryConfigStore()
    store.publish(
        expected=0,
        overrides={"review_engine": "llm", "llm_max_findings": 2},
        actor="ana",
    )
    saver = _Saver(
        {
            "revision": 0,
            "overrides": {"llm_max_findings": 9},
            "engine": "claude",
            "models": {CLI_ROLE: "claude"},
        }
    )
    request = ReviewRequest(repo="r", pr_id=1, head_sha="a")
    effective, snapshot = prepare_review(
        _settings(review_engine="claude"), store, saver, request, registry=_registry()
    )
    assert effective.llm_max_findings == 2
    assert effective.review_engine == "claude"
    assert snapshot["engine"] == "claude"
    assert snapshot["models"] == {CLI_ROLE: "claude"}


def test_prepare_review_resuelve_los_modelos_de_un_hilo_nuevo_con_los_diales() -> None:
    from agent_review.worker.main import prepare_review

    store = MemoryConfigStore()
    store.publish(
        expected=0,
        overrides={
            "llm_model_correctness": "modelo-a",
            "llm_model_fixer": "modelo-a",
            "llm_model_verifier": "modelo-c",
        },
        actor="ana",
    )
    request = ReviewRequest(repo="r", pr_id=1, head_sha="a")
    effective, snapshot = prepare_review(_settings(), store, None, request, registry=_registry())
    assert effective.review_engine == "llm"
    assert snapshot["models"] == _models(
        correctness="modelo-a",
        fixer="modelo-a",
        verifier="modelo-c",
    )


def test_la_foto_con_motor_y_modelos_pasa_por_el_serde_del_checkpointer() -> None:
    from agent_review.checkpointer import build_serde

    serde = build_serde()
    snapshot = {
        "revision": 2,
        "overrides": {"review_engine": "llm"},
        "engine": "llm",
        "models": {"correctness": "modelo-a", "security": None},
    }
    kind, data = serde.dumps_typed(snapshot)
    assert serde.loads_typed((kind, data)) == snapshot
