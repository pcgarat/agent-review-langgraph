"""Contrato de los diales del panel (027, 039)."""

from __future__ import annotations

import json
import threading
from pathlib import Path

import pytest

from agent_review.config_store import ConfigReadError, MemoryConfigStore, RememberingStore
from agent_review.panel_config import (
    ConfigError,
    apply_document,
    catalog,
    choose_document,
    document_for,
    factory_values,
    initial_values,
)
from agent_review.settings import Settings

_CATALOG = {
    "review_engine",
    "llm_diff_strategy",
    "llm_model_correctness",
    "llm_model_security",
    "llm_model_arch",
    "llm_model_project_standards",
    "llm_model_testing",
    "llm_model_maintainability",
    "llm_model_performance",
    "llm_model_api_contract",
    "llm_model_data_migration",
    "llm_model_reliability",
    "llm_model_adversarial",
    "llm_model_previous_comments",
    "llm_model_julik_frontend_races",
    "llm_model_swift_ios",
    "llm_model_agent_native",
    "llm_model_learnings",
    "llm_model_deployment_verification",
    "llm_model_verifier",
    "llm_model_grouper",
    "llm_model_fixer",
    "llm_model_orchestrator",
    "llm_model_seams",
    "claude_model",
    "claude_timeout_s",
    "claude_max_turns",
    "llm_max_findings",
    "llm_budget_tokens_per_pr",
    "llm_batch_max_chars",
    "scope_moved_min_lines",
    "scope_group_max_batches",
    "scope_map_max_chars",
    "large_review_max_chars",
    "llm_max_concurrent_calls",
    "llm_batch_retries",
    "llm_context_max_chars",
    "llm_context_safety_margin",
    "verifier_max_findings",
    "verifier_max_concurrent",
    "verifier_max_tool_calls",
    "verifier_max_context_bytes",
    "verifier_budget_tokens",
    "verifier_require_verified_for",
    "review_tools_roles",
    "review_tools_max_turns",
    "review_tools_max_calls",
    "review_tools_max_bytes",
    "review_tools_calls_per_turn",
    "review_tools_grep_mode",
    "review_tools_read_outline",
    "review_tools_read_state",
    "review_tools_truncation_notice",
    "review_tools_strict_calls",
    "review_tools_precache_context",
    "review_tools_io_cache",
    "review_tools_notebook_chars",
    "review_tools_diff_page_chars",
    "review_tools_diff_pages_per_batch",
    "review_tools_diff_pages_per_review",
    "max_autonomy",
    "scope_ignore",
    # Operación (040 D9).
    "teams_enabled",
    "sandbox_enabled",
    "llm_reviewer_enabled",
    "langsmith_enabled",
    "langsmith_project",
    "langsmith_endpoint",
    "langsmith_payloads",
    "langsmith_project_url",
    # Analista (090 AN12).
    "analyst_model",
    "analyst_max_calls",
    "analyst_judge_max_calls",
    "analyst_timeout_s",
    "analyst_daily_max_calls",
    "analyst_autonomy",
    "analyst_launch",
    "analyst_launch_hour",
    "fix_delivery",
    "max_fix_lines",
    "fixer_window_lines",
    "max_fix_attempts_job",
    "max_review_attempts",
    "decision_ttl_s",
    "checkpoint_retention_days",
    "node_retry_max_attempts",
    "node_retry_initial_interval_s",
    "node_retry_backoff_factor",
    "node_retry_max_interval_s",
    # Diales documento (040 D7).
    "autonomy_policy",
    "models_registry",
    "repo_profile",
    "node_prompts",
    # Parámetros que salieron del entorno (0012, 0013).
    "log_level",
    "twg_bin",
    "twg_timeout_s",
    "bitbucket_workspace",
    "bitbucket_repo",
    "twg_site",
    "twg_user",
    "github_owner",
    "github_repo",
    "github_api_url",
    "panel_public_url",
    "progress_enabled",
    "progress_ttl_s",
    "progress_key",
    "cancel_ttl_s",
    "reasoning_stream_enabled",
    "reasoning_ttl_s",
    "reasoning_max_bytes",
    "expected_tools",
    "tooling_output_template",
    "tooling_output_root",
    "ingest_ttl_ready_s",
    "ingest_ttl_pending_s",
    "max_tooling_payload_bytes",
    "fix_verify_ttl_s",
    "fix_poll_s",
    "fix_sweep_s",
    "fix_wait_max_age_s",
    "claude_gateway_model",
    "claude_session_ttl_s",
    "panel_enabled",
    "sandbox_console_buffer_lines",
    "sandbox_registry_user",
    "sandbox_registry_host",
    "sandbox_docker_bin",
    "sandbox_timeout_s",
    "sandbox_workspace_ttl_s",
    "sandbox_max_workspaces",
    "fix_recipes",
    "teams_channel_id",
    "teams_bot_poll_s",
}


def _settings(**overrides: object) -> Settings:
    return Settings(_env_file=None, **overrides)


def _form(
    settings: Settings, published: dict[str, object] | None = None, **changes: object
) -> dict[str, object]:
    form = initial_values(settings, published or {})
    form.update(changes)
    return form


def _doc(
    settings: Settings,
    form: dict[str, object],
    published: dict[str, object] | None = None,
    **kwargs: object,
) -> dict[str, object]:
    return document_for(settings, form, published=published or {}, **kwargs)  # type: ignore[arg-type]


def _changed(document: dict[str, object], settings: Settings) -> dict[str, object]:
    """Lo que el documento completo cambia respecto de los defaults del código."""
    base = initial_values(settings, {})
    return {name: value for name, value in document.items() if base[name] != value}


def test_el_catalogo_es_el_de_la_spec_y_no_incluye_secretos() -> None:
    names = {item.name for item in catalog()}
    assert names == _CATALOG
    for item in catalog():
        assert item.help
        assert item.section


def test_sin_documento_el_valor_efectivo_es_el_default_del_codigo() -> None:
    settings = _settings()
    assert apply_document(settings, {}) is settings
    assert initial_values(settings, {})["llm_max_findings"] == 10
    assert initial_values(settings, {}) == factory_values()


def test_el_valor_inicial_es_el_publicado() -> None:
    settings = _settings()
    initial = initial_values(settings, {"llm_max_findings": 3, "dial_retirado": 1})
    assert initial["llm_max_findings"] == 3
    assert "dial_retirado" not in initial
    assert factory_values()["llm_max_findings"] == 10


def test_el_documento_guarda_todos_los_diales() -> None:
    settings = _settings()
    document = _doc(settings, _form(settings, llm_max_findings=3))
    assert set(document) == _CATALOG
    assert _changed(document, settings) == {"llm_max_findings": 3}
    assert apply_document(settings, document).llm_max_findings == 3


def test_un_dial_que_falta_en_lo_publicado_toma_el_default_y_se_guarda() -> None:
    settings = _settings()
    published = {"llm_max_findings": 3}
    document = _doc(settings, _form(settings, published), published)
    assert document["llm_max_findings"] == 3
    assert document["review_tools_io_cache"] is True


def test_los_diales_del_entorno_se_ignoran(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_MAX_FINDINGS", "99")
    monkeypatch.setenv("REVIEW_ENGINE", "claude")
    settings = Settings(_env_file=None)
    assert settings.llm_max_findings == 10
    assert settings.review_engine == "llm"
    # Por argumentos sí entran: así montan los tests y `apply_document`.
    assert Settings(_env_file=None, llm_max_findings=4).llm_max_findings == 4


def test_claude_model_vacio_es_anthropic() -> None:
    settings = _settings()
    assert _settings(claude_model="").claude_model == "claude"
    assert _doc(settings, _form(settings, claude_model=""))["claude_model"] == "claude"


def test_rechaza_clave_ajena_entero_negativo_y_modo_de_grep() -> None:
    settings = _settings()
    with pytest.raises(ConfigError) as unknown:
        document_for(
            settings,
            {**_form(settings), "github_token": "x"},
            published={},
        )
    assert unknown.value.field == "github_token"
    with pytest.raises(ConfigError) as negative:
        _doc(settings, _form(settings, llm_batch_retries=-1))
    assert negative.value.field == "llm_batch_retries"
    with pytest.raises(ConfigError) as mode:
        _doc(settings, _form(settings, review_tools_grep_mode="glob"))
    assert mode.value.field == "review_tools_grep_mode"


def test_el_techo_de_claude_se_publica_dentro_del_rango() -> None:
    settings = _settings()
    document = _doc(settings, _form(settings, claude_max_turns=400, claude_timeout_s="7200"))
    assert _changed(document, settings) == {"claude_max_turns": 400, "claude_timeout_s": 7200.0}
    applied = apply_document(settings, document)
    assert applied.claude_max_turns == 400
    assert applied.claude_timeout_s == 7200.0
    # Desde un tope encendido: si 0 no se aceptara, esto lanzaría ConfigError.
    con_tope = {"claude_max_turns": 200}
    apagado = _doc(settings, _form(settings, con_tope, claude_max_turns=0), con_tope)
    assert apagado["claude_max_turns"] == 0
    with pytest.raises(ConfigError) as negativo:
        _doc(settings, _form(settings, con_tope, claude_max_turns=-1), con_tope)
    assert negativo.value.field == "claude_max_turns"
    assert _doc(settings, _form(settings, claude_max_turns=50))["claude_max_turns"] == 50
    with pytest.raises(ConfigError) as timeout:
        _doc(settings, _form(settings, claude_timeout_s=90000))
    assert timeout.value.field == "claude_timeout_s"
    # Lo publicado puede estar fuera del rango: no tocarlo no es un error.
    fuera = {"claude_max_turns": 5000}
    assert _doc(settings, _form(settings, fuera), fuera)["claude_max_turns"] == 5000


def test_el_techo_de_autonomia_es_un_dial_que_sube_y_baja() -> None:
    """040 D2: sin techo en el YAML, la interfaz puede subirlo y bajarlo."""
    settings = _settings()
    assert settings.max_autonomy == "report"
    up = _doc(settings, _form(settings, max_autonomy="fix_auto"))
    assert _changed(up, settings) == {"max_autonomy": "fix_auto"}
    assert apply_document(settings, up).max_autonomy == "fix_auto"
    published = {"max_autonomy": "fix_auto"}
    down = _doc(settings, _form(settings, published, max_autonomy="fix_with_approval"), published)
    assert down["max_autonomy"] == "fix_with_approval"
    for invalid in ("", "escalate", "publish"):
        with pytest.raises(ConfigError) as raised:
            _doc(settings, _form(settings, max_autonomy=invalid))
        assert raised.value.field == "max_autonomy"


def test_max_autonomy_override_en_el_entorno_se_ignora_con_aviso(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """040 D2: la variable vieja no es un campo; se ignora y deja un aviso."""
    import logging

    from agent_review import settings as settings_module

    monkeypatch.setattr(settings_module._WithoutDials, "_warned", set())
    monkeypatch.setenv("MAX_AUTONOMY_OVERRIDE", "fix_auto")
    with caplog.at_level(logging.WARNING, logger=settings_module.logger.name):
        settings = Settings(_env_file=None)
    assert not hasattr(settings, "max_autonomy_override")
    assert settings.max_autonomy == "report"
    warnings = [r for r in caplog.records if "MAX_AUTONOMY_OVERRIDE" in r.getMessage()]
    assert len(warnings) == 1
    assert "se ignora" in warnings[0].getMessage()


def test_panel_config_lock_en_el_entorno_se_ignora_con_aviso(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """040 D1: el candado se retiró. La variable no impide publicar y deja un aviso."""
    import logging

    from agent_review import settings as settings_module

    monkeypatch.setattr(settings_module._WithoutDials, "_warned", set())
    monkeypatch.setenv("PANEL_CONFIG_LOCK", "llm_max_findings")
    with caplog.at_level(logging.WARNING, logger=settings_module.logger.name):
        settings = Settings(_env_file=None)
        Settings(_env_file=None)
    assert not hasattr(settings, "panel_config_lock")
    document = _doc(settings, _form(settings, llm_max_findings=1))
    assert document["llm_max_findings"] == 1
    assert apply_document(settings, document).llm_max_findings == 1
    warnings = [r for r in caplog.records if "PANEL_CONFIG_LOCK" in r.getMessage()]
    assert len(warnings) == 1
    assert "se ignora" in warnings[0].getMessage()


def test_panel_config_lock_en_el_dotenv_se_ignora_con_aviso(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    import logging

    from agent_review import settings as settings_module

    monkeypatch.setattr(settings_module._WithoutDials, "_warned", set())
    monkeypatch.delenv("PANEL_CONFIG_LOCK", raising=False)
    env_file = tmp_path / ".env"
    env_file.write_text("PANEL_CONFIG_LOCK=llm_max_findings\n")
    with caplog.at_level(logging.WARNING, logger=settings_module.logger.name):
        Settings(_env_file=env_file)
    assert any("PANEL_CONFIG_LOCK" in r.getMessage() for r in caplog.records)


def test_prepare_review_usa_lo_publicado_tambien_al_reanudar_un_hilo() -> None:
    """040 D3: cada vez que se toma el job manda lo publicado y la foto suma un tramo."""
    from datetime import UTC, datetime
    from types import SimpleNamespace

    from agent_review.domain.models import ReviewRequest
    from agent_review.worker.main import prepare_review, process_request

    store = MemoryConfigStore()
    store.publish(expected=0, overrides={"llm_max_findings": 2}, actor="ana")
    settings = _settings()
    request = ReviewRequest(repo="r", pr_id=1, head_sha="a")
    when = datetime(2026, 12, 5, 10, 0, tzinfo=UTC)
    effective, snapshot = prepare_review(settings, store, None, request)
    assert effective.llm_max_findings == 2
    assert snapshot["revision"] == 1
    assert snapshot["overrides"] == {"llm_max_findings": 2}
    assert snapshot["engine"] == "llm"
    assert [segment["revision"] for segment in snapshot["segments"]] == [1]

    class _Saver:
        def get_tuple(self, config: object) -> object:
            del config
            return SimpleNamespace(
                checkpoint={
                    "channel_values": {
                        "dial_snapshot": {
                            "revision": 4,
                            "overrides": {"llm_max_findings": 8},
                            "segments": [{"revision": 4, "at": when.isoformat()}],
                        }
                    }
                }
            )

    resumed, again = prepare_review(settings, store, _Saver(), request)
    assert resumed.llm_max_findings == 2
    assert again["revision"] == 1
    assert again["segments"][0] == {"revision": 4, "at": when.isoformat()}
    assert [segment["revision"] for segment in again["segments"]] == [4, 1]

    class _Graph:
        def __init__(self) -> None:
            self.state: object = None

        def invoke(self, state: object, config: object = None) -> object:
            del config
            self.state = state
            raise RuntimeError("basta")

    graph = _Graph()
    with pytest.raises(RuntimeError, match="basta"):
        process_request(graph, request, dial_snapshot=again)  # type: ignore[arg-type]
    assert isinstance(graph.state, dict)
    assert graph.state["dial_snapshot"] == again


def test_choose_document_es_lo_publicado_con_motor_y_modelos_del_hilo() -> None:
    published = {"llm_max_findings": 4, "review_engine": "claude", "claude_model": "opus"}
    checkpoint = {"dial_snapshot": {"revision": 2, "overrides": {"llm_max_findings": 9}}}
    assert choose_document(published=published, checkpoint=None) == published
    assert choose_document(published=published, checkpoint=checkpoint) == published
    assert choose_document(published=published, checkpoint={}) == published
    pinned = {
        "dial_snapshot": {
            "revision": 2,
            "overrides": {"llm_max_findings": 9},
            "engine": "llm",
            "models": {
                "correctness": "qwen",
                "security": None,
                "arch": "qwen",
                "verifier": "glm",
                "fixer": None,
            },
        }
    }
    document = choose_document(published=published, checkpoint=pinned)
    assert document["llm_max_findings"] == 4
    assert document["review_engine"] == "llm"
    assert document["llm_model_correctness"] == "qwen"
    assert document["llm_model_security"] == "off"
    assert document["llm_model_verifier"] == "glm"
    cli = {"dial_snapshot": {"engine": "claude", "models": {"cli": "sonnet"}}}
    assert choose_document(published={"review_engine": "llm"}, checkpoint=cli) == {
        "review_engine": "claude",
        "claude_model": "sonnet",
    }


def test_los_tramos_de_un_hilo_antiguo_empiezan_por_su_revision_sin_fecha() -> None:
    from datetime import UTC, datetime

    from agent_review.panel_config import MAX_SEGMENTS, pinned_snapshot, snapshot_segments

    when = datetime(2026, 12, 5, 9, 30, tzinfo=UTC)
    old = {"dial_snapshot": {"revision": 3, "overrides": {}}}
    assert snapshot_segments(old) == [{"revision": 3, "at": None}]
    assert snapshot_segments({}) is None
    snapshot = pinned_snapshot(published_revision=5, published={}, checkpoint=old, now=when)
    assert snapshot["revision"] == 5
    assert snapshot["segments"] == [
        {"revision": 3, "at": None},
        {"revision": 5, "at": when.isoformat()},
    ]
    fresh = pinned_snapshot(published_revision=5, published={}, checkpoint=None, now=when)
    assert fresh["segments"] == [{"revision": 5, "at": when.isoformat()}]
    many = {"dial_snapshot": {"segments": [{"revision": n, "at": None} for n in range(80)]}}
    capped = pinned_snapshot(published_revision=99, published={}, checkpoint=many, now=when)
    assert len(capped["segments"]) == MAX_SEGMENTS
    assert capped["segments"][0]["revision"] == 0
    assert capped["segments"][-1]["revision"] == 99


def test_dos_guardados_con_la_misma_revision_solo_entra_uno() -> None:
    store = MemoryConfigStore()
    first = store.publish(expected=0, overrides={"llm_max_findings": 2}, actor="ana")
    assert first.revision == 1
    with pytest.raises(ConfigError):
        store.publish(expected=0, overrides={"llm_max_findings": 3}, actor="luis")
    assert store.read().overrides == {"llm_max_findings": 2}
    assert store.history()[0].actor == "ana"


def test_si_la_lectura_falla_se_queda_la_ultima_revision() -> None:
    class Flaky:
        def __init__(self) -> None:
            self.inner = MemoryConfigStore()
            self.fail = False

        def read(self):  # type: ignore[no-untyped-def]
            if self.fail:
                raise ConfigReadError("caido")
            return self.inner.read()

        def publish(self, **kwargs: object):  # type: ignore[no-untyped-def]
            return self.inner.publish(**kwargs)

        def history(self):  # type: ignore[no-untyped-def]
            return self.inner.history()

    flaky = Flaky()
    store = RememberingStore(flaky)  # type: ignore[arg-type]
    with pytest.raises(ConfigReadError):
        flaky.fail = True
        store.read()
    flaky.fail = False
    store.publish(expected=0, overrides={"scope_ignore": "vendor/"}, actor="ana")
    flaky.fail = True
    assert store.read().overrides == {"scope_ignore": "vendor/"}


def test_el_compare_and_swap_en_memoria_es_exclusivo() -> None:
    store = MemoryConfigStore()
    errors: list[BaseException] = []

    def publish() -> None:
        try:
            store.publish(expected=0, overrides={"llm_max_findings": 1}, actor="ana")
        except BaseException as exc:  # noqa: BLE001 - el test quiere el perdedor
            errors.append(exc)

    threads = [threading.Thread(target=publish) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert store.read().revision == 1
    assert len(errors) == 1


def test_todas_las_claves_del_catalogo_son_obligatorias_en_el_formulario() -> None:
    """Sin candado (040 D1), omitir un dial es un formulario incompleto."""
    settings = _settings()
    published = {"llm_max_findings": 4}
    form = _form(settings, published, review_tools_max_turns=6)
    del form["llm_max_findings"]
    with pytest.raises(ConfigError) as missing:
        _doc(settings, form, published)
    assert missing.value.field == "llm_max_findings"


def test_un_formulario_de_otra_version_no_publica() -> None:
    settings = _settings()
    painted = initial_values(settings, {})
    published = {"llm_max_findings": 11}
    with pytest.raises(ConfigError) as stale:
        _doc(settings, _form(settings), published, painted=painted)
    assert stale.value.field == "llm_max_findings"


def test_un_dial_nuevo_con_la_pagina_abierta_pide_recargar() -> None:
    """La página no lo pintó ni lo envía: es un 409 (recargar), no «falta» (400)."""
    from agent_review.panel_config import StaleForm

    settings = _settings()
    painted = initial_values(settings, {})
    del painted["review_tools_io_cache"]
    form = _form(settings)
    del form["review_tools_io_cache"]
    with pytest.raises(StaleForm) as stale:
        _doc(settings, form, painted=painted)
    assert stale.value.field == "review_tools_io_cache"


def test_el_valor_pintado_se_compara_por_tipo_no_por_texto() -> None:
    """El formulario manda texto: `"10"` y `10` son el mismo valor inicial."""
    settings = _settings()
    painted = {
        name: json.dumps(value) if isinstance(value, dict) else str(value)
        for name, value in initial_values(settings, {}).items()
    }
    assert _changed(_doc(settings, _form(settings), painted=painted), settings) == {}


def test_build_config_store_falla_cerrado_en_produccion_sin_url() -> None:
    from agent_review.config_store import build_config_store

    with pytest.raises(RuntimeError, match="Postgres"):
        build_config_store(_settings(environment="production", database_url=""))


def test_build_config_store_en_desarrollo_sin_url_usa_memoria() -> None:
    from agent_review.config_store import build_config_store

    store = build_config_store(_settings(database_url=""))
    assert store.publish(expected=0, overrides={"scope_ignore": "x/"}, actor="ana").revision == 1


def test_publicar_devuelve_lo_escrito_sin_releer_y_no_deja_la_revision_vieja() -> None:
    """El `publish` no puede salir como fallo despues de confirmar la escritura."""
    store = MemoryConfigStore()
    written = store.publish(expected=0, overrides={"llm_max_findings": 3}, actor="ana")
    assert written.revision == 1
    assert written.actor == "ana"
    assert written.overrides == {"llm_max_findings": 3}
    assert written.updated_at is not None


def test_publicar_un_catalogo_viejo_conserva_los_diales_que_no_envia() -> None:
    store = MemoryConfigStore()
    store.publish(
        expected=0,
        overrides={"llm_max_findings": 3, "node_prompts": {"cli": {"instructions": "x"}}},
        actor="migracion-0008",
    )
    written = store.publish(expected=1, overrides={"llm_max_findings": 4}, actor="panel-viejo")
    assert written.overrides["llm_max_findings"] == 4
    assert written.overrides["node_prompts"] == {"cli": {"instructions": "x"}}


def test_un_job_encolado_con_repin_dials_se_acepta_y_lo_pierde() -> None:
    """040 D3 retira `repin_dials`; un job viejo que aún lo traiga sigue valiendo."""
    from agent_review.domain.models import ReviewRequest
    from agent_review.queue import InMemoryReviewQueue
    from agent_review.worker.main import _requeue_or_drop

    queue = InMemoryReviewQueue()
    request = ReviewRequest.model_validate(
        {"repo": "r", "pr_id": 1, "head_sha": "a", "repin_dials": True}
    )
    _requeue_or_drop(queue, request, max_attempts=3)
    retried = queue.dequeue()
    assert retried is not None
    assert retried.attempts == 1
    assert "repin_dials" not in retried.model_dump()


def test_sin_lectura_no_monta_una_review_de_fabrica() -> None:
    """Una lectura fallida no publica la revisión 0 con los defaults del código."""
    from agent_review.domain.models import ReviewRequest
    from agent_review.worker.main import prepare_review

    class _Caido:
        def read(self):  # type: ignore[no-untyped-def]
            raise ConfigReadError("caido")

    request = ReviewRequest(repo="r", pr_id=1, head_sha="a")
    with pytest.raises(ConfigReadError):
        prepare_review(_settings(), _Caido(), None, request)


# --- Operación (040 D9) ------------------------------------------------------------


def test_operacion_conserva_sus_diales_y_la_ingesta_cierra() -> None:
    """Operación ya no es la última: detrás fueron Entorno, Repositorio y la ingesta."""
    from agent_review.panel_config import SECTIONS

    assert SECTIONS[-1] == "Ingesta"
    assert "Operación" in SECTIONS
    operacion = {item.name for item in catalog() if item.section == "Operación"}
    assert {"teams_enabled", "sandbox_enabled", "llm_reviewer_enabled"} <= operacion
    assert {"decision_ttl_s", "node_retry_max_interval_s", "fix_delivery"} <= operacion


@pytest.mark.parametrize(
    "switch", ["teams_enabled", "sandbox_enabled", "llm_reviewer_enabled", "langsmith_enabled"]
)
def test_encender_una_integracion_sin_secretos_es_un_error_con_su_campo(switch: str) -> None:
    # Apagada de partida: `llm_reviewer_enabled` viene encendido de fábrica.
    settings = _settings(**{switch: False})
    form = _form(settings, **{switch: True})
    integrations = {switch: ["SECRETO_QUE_FALTA"]}
    with pytest.raises(ConfigError) as caught:
        _doc(settings, form, integrations=integrations)
    assert caught.value.field == switch
    assert "SECRETO_QUE_FALTA" in str(caught.value)


def test_encender_una_integracion_sin_anuncio_del_worker_es_un_error() -> None:
    settings = _settings()
    with pytest.raises(ConfigError) as caught:
        _doc(settings, _form(settings, teams_enabled=True))
    assert caught.value.field == "teams_enabled"


def test_encender_una_integracion_con_sus_secretos_se_publica() -> None:
    settings = _settings()
    document = _doc(
        settings,
        _form(settings, sandbox_enabled=True),
        integrations={
            "sandbox_enabled": [],
        },
    )
    assert document["sandbox_enabled"] is True


def test_apagar_o_dejar_encendida_una_integracion_no_mira_los_secretos() -> None:
    settings = _settings()
    published = {"teams_enabled": True}
    # Ya encendida: guardar otro dial no exige el anuncio.
    document = _doc(settings, _form(settings, published, llm_max_findings=4), published)
    assert document["teams_enabled"] is True
    off = _doc(settings, _form(settings, published, teams_enabled=False), published)
    assert off["teams_enabled"] is False


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("max_review_attempts", 0),
        ("node_retry_max_attempts", 0),
        ("decision_ttl_s", 1),
        ("checkpoint_retention_days", 0),
        ("node_retry_backoff_factor", 0.5),
    ],
)
def test_operacion_rechaza_valores_que_no_funcionan(name: str, value: object) -> None:
    settings = _settings()
    with pytest.raises(ConfigError) as caught:
        _doc(settings, _form(settings, **{name: value}))
    assert caught.value.field == name


def test_fix_delivery_solo_admite_sus_formatos() -> None:
    settings = _settings()
    with pytest.raises(ConfigError):
        _doc(settings, _form(settings, fix_delivery="zip"))
    document = _doc(settings, _form(settings, fix_delivery="suggestion"))
    assert apply_document(settings, document).fix_delivery == "suggestion"


def test_los_lectores_de_arranque_se_pueden_reiniciar_o_son_web() -> None:
    """053 D9: un lector que el panel no conoce dejaría un aviso sin botón."""
    from agent_review.panel_config import startup_readers
    from agent_review.stack_status.report import RESTARTABLE_SERVICES

    readers = startup_readers()
    assert readers["github_repo"] == ["worker"]
    assert readers["progress_key"] == ["web", "worker"]
    assert "twg_user" not in readers  # nadie lo lee al arrancar (D34)
    for services in readers.values():
        assert set(services) <= RESTARTABLE_SERVICES | {"web"}
