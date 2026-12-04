"""Motor y modelos elegidos en el panel y fijados por review (036, bloque A)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from agent_review.config_store import MemoryConfigStore
from agent_review.domain.models import ReviewRequest
from agent_review.engines import CLI_ROLE, pinned_choice
from agent_review.models_config import (
    ROLES,
    ModelsConfig,
    ModelsConfigError,
    resolve_bindings,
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


def _settings(**overrides: object) -> Settings:
    return Settings(_env_file=None, **overrides)


def _registry(bindings: dict[str, str] | None = None) -> ModelRegistry:
    config = ModelsConfig(
        providers=_PROVIDERS, models=_MODELS, bindings=_YAML if bindings is None else bindings
    )
    return ModelRegistry(config, env={})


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
    assert names == {"review_engine", "claude_model"} | {f"llm_model_{role}" for role in ROLES}


def test_el_motor_va_primero_en_la_pagina() -> None:
    from agent_review.panel_config import SECTIONS

    assert SECTIONS[0] == "Motor"


@pytest.mark.parametrize(
    ("upstream", "expected"),
    [("anthropic", "claude"), ("gateway", "glm5.3-flash")],
)
def test_el_modelo_del_cli_arranca_del_destino_de_entorno(upstream: str, expected: str) -> None:
    settings = _settings(claude_upstream=upstream, claude_gateway_model="glm5.3-flash")
    assert settings.claude_model == expected


def test_el_modelo_del_cli_del_entorno_manda_sobre_el_destino() -> None:
    assert _settings(claude_model="deepseek-v4-flash").claude_model == "deepseek-v4-flash"


def test_un_modelo_del_cli_desconocido_no_arranca() -> None:
    with pytest.raises(ValidationError, match="CLAUDE_MODEL"):
        _settings(claude_model="gpt")


def test_el_motor_se_publica_como_cualquier_dial() -> None:
    settings = _settings()
    form = initial_values(settings)
    form.update(review_engine="claude", llm_model_correctness="modelo-c")
    document = document_for(settings, form, autonomy_ceiling="report")
    assert document == {"review_engine": "claude", "llm_model_correctness": "modelo-c"}


def test_un_motor_desconocido_no_se_publica() -> None:
    settings = _settings()
    form = initial_values(settings)
    form["review_engine"] = "otro"
    with pytest.raises(ConfigError) as error:
        document_for(settings, form, autonomy_ceiling="report")
    assert error.value.field == "review_engine"


def test_el_candado_bloquea_el_motor_y_el_modelo_del_cli() -> None:
    settings = _settings(panel_config_lock="review_engine,claude_model")
    for name, value in (("review_engine", "claude"), ("claude_model", "deepseek-v4-flash")):
        form = initial_values(settings)
        form[name] = value
        with pytest.raises(ConfigError) as error:
            document_for(settings, form, autonomy_ceiling="report")
        assert error.value.field == name


# --- Modelos por rol ------------------------------------------------------


def test_un_dial_vacio_deja_el_del_yaml_off_lo_apaga_y_otro_lo_sustituye() -> None:
    resolved = resolve_bindings(_YAML, {"correctness": "", "fixer": "off", "security": "modelo-c"})
    assert resolved == {
        "correctness": "modelo-a",
        "security": "modelo-c",
        "arch": None,
        "fixer": None,
        "verifier": "modelo-b",
    }


def test_apagar_todas_las_personas_del_yaml_es_un_error() -> None:
    with pytest.raises(ModelsConfigError, match="personas"):
        resolve_bindings(_YAML, {"correctness": "off"})


def test_sin_personas_en_el_yaml_no_hay_nada_que_apagar() -> None:
    assert resolve_bindings({}, {"correctness": "off"})["correctness"] is None


def test_el_registro_de_la_review_usa_sus_modelos_y_comparte_puertos() -> None:
    registry = _registry()
    base_port = registry.port_for("correctness")
    review = registry.with_bindings({"correctness": "modelo-a", "security": "modelo-c"})
    assert review.model_for("security") == "modelo-c"
    assert review.port_for("correctness") is base_port
    assert registry.model_for("security") is None


def test_el_registro_de_la_review_rechaza_el_verificador_de_una_persona() -> None:
    with pytest.raises(ModelsConfigError, match="sello de goma"):
        _registry().with_bindings({"correctness": "modelo-b", "verifier": "modelo-b"})


def test_el_registro_de_la_review_rechaza_un_modelo_no_declarado() -> None:
    with pytest.raises(ModelsConfigError, match="no esta declarado"):
        _registry().with_bindings({"correctness": "fantasma"})


# --- Fijación -------------------------------------------------------------


def test_un_hilo_nuevo_toma_lo_publicado() -> None:
    effective = _settings(review_engine="llm", llm_model_security="modelo-c")
    engine, models = pinned_choice(
        checkpoint=None,
        request_engine="",
        request_models={},
        effective=effective,
        yaml_bindings=_YAML,
        legacy_engine="llm",
    )
    assert engine == "llm"
    assert models["security"] == "modelo-c"
    assert models["correctness"] == "modelo-a"


def test_un_hilo_nuevo_del_panel_toma_lo_que_se_fijo_al_encolar() -> None:
    engine, models = pinned_choice(
        checkpoint=None,
        request_engine="claude",
        request_models={CLI_ROLE: "glm5.3-flash"},
        effective=_settings(review_engine="llm"),
        yaml_bindings=_YAML,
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
        request_models={},
        effective=_settings(review_engine="llm"),
        yaml_bindings=_YAML,
        legacy_engine="llm",
    )
    assert (engine, models) == ("claude", {CLI_ROLE: "deepseek-v4-flash"})


def test_un_hilo_anterior_a_036_corre_con_el_motor_del_entorno_y_el_yaml() -> None:
    engine, models = pinned_choice(
        checkpoint={"dial_snapshot": {"revision": 1, "overrides": {}}},
        request_engine="",
        request_models={},
        effective=_settings(review_engine="claude", llm_model_correctness="modelo-c"),
        yaml_bindings=_YAML,
        legacy_engine="llm",
    )
    assert engine == "llm"
    assert models["correctness"] == "modelo-a"


def test_prepare_review_fija_el_motor_del_hilo_aunque_el_reintento_relea_los_diales() -> None:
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
    request = ReviewRequest(repo="r", pr_id=1, head_sha="a", repin_dials=True)
    effective, snapshot = prepare_review(
        _settings(review_engine="claude"), store, saver, request, registry=_registry()
    )
    assert effective.llm_max_findings == 2
    assert effective.review_engine == "claude"
    assert snapshot["engine"] == "claude"
    assert snapshot["models"] == {CLI_ROLE: "claude"}


def test_prepare_review_resuelve_los_modelos_de_un_hilo_nuevo_contra_el_yaml() -> None:
    from agent_review.worker.main import prepare_review

    store = MemoryConfigStore()
    store.publish(expected=0, overrides={"llm_model_verifier": "modelo-c"}, actor="ana")
    request = ReviewRequest(repo="r", pr_id=1, head_sha="a")
    effective, snapshot = prepare_review(_settings(), store, None, request, registry=_registry())
    assert effective.review_engine == "llm"
    assert snapshot["models"] == {
        "correctness": "modelo-a",
        "security": None,
        "arch": None,
        "fixer": "modelo-a",
        "verifier": "modelo-c",
    }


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
