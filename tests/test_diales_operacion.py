"""Diales de «Operación» (040 D9, bloque B3).

Lo publicado en la interfaz manda también en lo que antes se leía una vez al
arrancar: intentos, TTL de decisión, retención, reintentos de nodo y los tres
interruptores de integración. Cada consumidor lee lo publicado al tomar el job o
en cada ciclo, sin reiniciar el proceso.
"""

from __future__ import annotations

import importlib
from typing import Any

import pytest
from fastapi.testclient import TestClient

from agent_review.config_store import MemoryConfigStore
from agent_review.domain.models import (
    FixJob,
    FixWaitRequest,
    ReviewRequest,
)
from agent_review.errors import TransientError
from agent_review.fixworker.main import _consume
from agent_review.models_config import ModelsConfig
from agent_review.models_registry import ModelRegistry
from agent_review.panel_config import initial_values
from agent_review.paused_store import InMemoryPausedStore
from agent_review.queue import InMemoryFixQueue, InMemoryReviewQueue
from agent_review.settings import Settings, get_settings
from agent_review.web.bandeja import BandejaService

worker = importlib.import_module("agent_review.worker.main")

_CONFIG = ModelsConfig(
    providers={"nan": {"base_url": "https://x/v1", "api_key": "k"}},
    models={"modelo-a": {"provider": "nan"}},
)


def _settings(**overrides: object) -> Settings:
    return Settings(_env_file=None, database_url="", **overrides)


def _request(head_sha: str = "abc") -> ReviewRequest:
    return ReviewRequest(repo="acme/app", pr_id=1, head_sha=head_sha)


def _publish(store: MemoryConfigStore, **values: object) -> None:
    current = store.read()
    store.publish(expected=current.revision, overrides={**current.overrides, **values}, actor="ana")


# --- El bucle del worker lee lo publicado sin reiniciar ---------------------------


def test_el_bucle_ve_lo_publicado_nuevo_en_cada_lectura() -> None:
    store = MemoryConfigStore()
    live = worker.LiveDials(_settings(), store)
    assert live.refresh().max_review_attempts == 3
    _publish(store, max_review_attempts=7, checkpoint_retention_days=2.0)
    assert live.refresh().max_review_attempts == 7
    assert live.settings.checkpoint_retention_days == 2.0
    _publish(store, max_review_attempts=1)
    assert live.refresh().max_review_attempts == 1


def test_sin_almacen_el_bucle_se_queda_con_los_settings() -> None:
    settings = _settings()
    assert worker.LiveDials(settings).refresh() is settings


def test_una_pausa_toma_el_ttl_publicado_cuando_empieza() -> None:
    from agent_review.domain.models import ApprovalRequest

    store = MemoryConfigStore()
    live = worker.LiveDials(_settings(), store)
    live.refresh()
    paused = InMemoryPausedStore(ttl_s=lambda: live.settings.decision_ttl_s)
    approval = ApprovalRequest(
        repo="acme/app", pr_id=1, head_sha="abc", review_key="k1", pending=[]
    )
    first = paused.pause(_request("uno"), approval)
    assert first.ttl_s == 7 * 24 * 3600.0
    _publish(store, decision_ttl_s=3600.0)
    live.refresh()
    second = paused.pause(_request("dos"), approval)
    assert second.ttl_s == 3600.0
    # Una pausa de fix sigue con su TTL explícito.
    third = paused.pause(_request("tres"), approval, ttl_s=60.0)
    assert third.ttl_s == 60.0


def test_la_retencion_del_historico_se_lee_al_escribir() -> None:
    from datetime import UTC, datetime, timedelta

    import fakeredis

    from agent_review.domain.history import ReviewEnd, ReviewSummary
    from agent_review.history_store import RedisReviewHistory

    days = {"value": 30.0}
    history = RedisReviewHistory(
        url="",
        retention_days=lambda: days["value"],
        client=fakeredis.FakeRedis(decode_responses=True),
    )
    now = datetime.now(UTC)

    def _summary(key: str, ago_days: float) -> ReviewSummary:
        return ReviewSummary(
            review_key=key,
            repo="acme/app",
            pr_id=1,
            head_sha="abc",
            finished_at=now - timedelta(days=ago_days),
            end=ReviewEnd.COMPLETE,
        )

    history.record(_summary("vieja", 5))
    history.record(_summary("nueva", 0))
    assert {item.review_key for item in history.recent()} == {"vieja", "nueva"}
    days["value"] = 1.0
    history.record(_summary("otra", 0))
    assert {item.review_key for item in history.recent()} == {"nueva", "otra"}


# --- Reintentos de nodo y entrega: el grafo de cada job ---------------------------


@pytest.fixture
def captured(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    seen: list[dict[str, Any]] = []

    def _fake(settings: Settings, **kwargs: Any) -> object:
        seen.append({"settings": settings, **kwargs})
        return object()

    monkeypatch.setattr(worker, "build_runtime", _fake)
    return seen


def _mount(store: MemoryConfigStore, request: ReviewRequest) -> Any:
    return worker._review_runtime(
        _settings(
            llm_model_correctness="modelo-a",
            llm_model_fixer="",
            llm_model_verifier="",
        ),
        store,
        None,
        request,
        vcs=None,
        chat=None,
        progress=None,
        registry=ModelRegistry(_CONFIG, env={}, roles={"correctness": "modelo-a"}),
        cancellation=None,
        budget_client=None,
    )


def test_cada_job_monta_el_grafo_con_los_reintentos_y_la_entrega_publicados(
    captured: list[dict[str, Any]],
) -> None:
    store = MemoryConfigStore()
    _publish(store, node_retry_max_attempts=5, fix_delivery="suggestion", sandbox_enabled=True)
    _mount(store, _request("uno"))
    _publish(store, node_retry_max_attempts=1, fix_delivery="diff", sandbox_enabled=False)
    _mount(store, _request("dos"))
    first, second = captured[0]["settings"], captured[1]["settings"]
    assert worker.node_retry_policy(first).max_attempts == 5
    assert worker.node_retry_policy(second).max_attempts == 1
    assert type(worker.build_delivery(first)).__name__ == "SuggestionFormatter"
    assert type(worker.build_delivery(second)).__name__ == "DiffFormatter"
    runner = {"sandbox_runner_url": "http://sandbox-runner:8099"}
    assert worker.verification_enabled(first.model_copy(update=runner)) is True
    assert worker.verification_enabled(second.model_copy(update=runner)) is False


def test_el_interruptor_del_llm_se_aplica_a_las_reviews_nuevas(
    captured: list[dict[str, Any]],
) -> None:
    store = MemoryConfigStore()
    _publish(store, llm_reviewer_enabled=False)
    apagado = _mount(store, _request("uno"))
    _publish(store, llm_reviewer_enabled=True)
    encendido = _mount(store, _request("dos"))
    assert apagado.dial_snapshot["models"]["correctness"] is None
    assert captured[0]["registry"].model_for("correctness") is None
    assert encendido.dial_snapshot["models"]["correctness"] == "modelo-a"
    assert captured[1]["registry"].model_for("correctness") == "modelo-a"


def test_el_worker_monta_el_registro_aunque_el_dial_este_apagado() -> None:
    """El arranque no mira el interruptor: es un dial (040 D9)."""
    settings = _settings(llm_api_key="sk-real")
    assert settings.llm_reviewer_enabled is False
    assert worker.build_registry(settings).model_for("correctness") is None
    assert (
        worker.build_registry(settings, gated=False).model_for("correctness")
        == settings.llm_model_correctness
    )


# --- Intentos de la wave: viajan en el job hasta el worker de fixes --------------


def _job(**extra: object) -> FixJob:
    request = _request()
    return FixJob(review_key=request.review_key, request=request, wave=_wave(), **extra)


def _wave() -> FixWaitRequest:
    from agent_review.domain.models import VerifyJob

    request = _request()
    return FixWaitRequest(
        review_key=request.review_key,
        repo="acme/app",
        pr_id=1,
        head_sha="abc",
        jobs=[
            VerifyJob(
                run_key="run-1",
                finding_id="f1",
                attempt=1,
                repo="acme/app",
                head_sha="abc",
                patch="diff",
                recipes=["tests"],
            )
        ],
    )


def test_la_cola_del_worker_sella_la_wave_con_los_intentos_publicados() -> None:
    inner = InMemoryFixQueue()
    worker.WaveAttempts(inner, 5).enqueue(_job())
    taken = inner.dequeue(timeout_s=0)
    assert taken is not None
    assert taken.max_attempts == 5
    # Una wave que ya trae los suyos (un reencolado) los conserva.
    worker.WaveAttempts(inner, 9).enqueue(_job(max_attempts=2))
    again = inner.dequeue(timeout_s=0)
    assert again is not None
    assert again.max_attempts == 2


class _FailingSandbox:
    def verify(self, request: Any) -> Any:
        raise TransientError("runner caído")


@pytest.mark.parametrize(("stamped", "dead"), [(1, True), (5, False)])
def test_el_worker_de_fixes_usa_los_intentos_que_trae_la_wave(stamped: int, dead: bool) -> None:
    queue = InMemoryFixQueue()
    _consume(
        queue,
        InMemoryReviewQueue(),
        _FailingSandbox(),  # type: ignore[arg-type]
        _job(max_attempts=stamped),
        max_attempts=3,
    )
    assert bool(queue.dead_letters()) is dead


# --- Teams en el panel: lo publicado en cada uso ----------------------------------


def test_la_bandeja_dice_si_teams_esta_encendido_ahora() -> None:
    flag = {"on": False}
    service = BandejaService(
        paused=InMemoryPausedStore(),
        cards=None,  # type: ignore[arg-type]
        submitter=None,  # type: ignore[arg-type]
        queue=InMemoryReviewQueue(),
        teams_enabled=lambda: flag["on"],
    )
    assert service.view().teams_enabled is False
    flag["on"] = True
    assert service.view().teams_enabled is True


def test_retirar_la_tarjeta_solo_con_teams_encendido() -> None:
    from agent_review.teams_bot.withdrawal import SwitchedWithdrawal

    calls: list[str] = []

    class _Inner:
        def withdraw(self, *, review_key: str, repo: str, pr_id: int) -> None:
            calls.append(review_key)

    flag = {"on": False}
    switched = SwitchedWithdrawal(_Inner(), lambda: flag["on"])
    switched.withdraw(review_key="a", repo="r", pr_id=1)
    flag["on"] = True
    switched.withdraw(review_key="b", repo="r", pr_id=1)
    assert calls == ["b"]


# --- Encender una integración desde la interfaz ----------------------------------


class _Pins:
    def dial_pins(self) -> list[tuple[str, int]]:
        return []


@pytest.fixture
def panel(monkeypatch: pytest.MonkeyPatch) -> tuple[TestClient, MemoryConfigStore, dict]:
    from agent_review.web.main import app

    store = MemoryConfigStore()
    announced: dict[str, Any] = {}
    monkeypatch.setattr(app.state, "config_store", store, raising=False)
    monkeypatch.setattr(app.state, "read_model", _Pins(), raising=False)
    monkeypatch.setattr(app.state, "engines_reader", lambda: announced or None, raising=False)
    from panel_accounts import AuthedClient

    return AuthedClient(app), store, announced


def test_encender_teams_sin_sus_secretos_responde_400_con_el_campo(panel: Any) -> None:
    client, store, announced = panel
    announced["integrations"] = {
        "teams_enabled": ["TEAMS_BOT_ID", "TEAMS_BOT_TOKEN"],
        "sandbox_enabled": [],
        "llm_reviewer_enabled": [],
    }
    values = initial_values(get_settings(), {})
    values["teams_enabled"] = True
    response = client.post("/config", json={"revision": 0, "values": values})
    assert response.status_code == 400
    detail = response.json()["detail"]
    assert detail["field"] == "teams_enabled"
    assert "TEAMS_BOT_ID" in detail["detail"]
    assert store.read().revision == 0


def test_encender_el_sandbox_con_sus_secretos_se_publica(panel: Any) -> None:
    client, store, announced = panel
    announced["integrations"] = {
        "teams_enabled": ["TEAMS_BOT_ID"],
        "sandbox_enabled": [],
        "llm_reviewer_enabled": [],
    }
    values = initial_values(get_settings(), {})
    values["sandbox_enabled"] = True
    response = client.post("/config", json={"revision": 0, "values": values})
    assert response.status_code == 200
    assert store.read().overrides["sandbox_enabled"] is True


def test_sin_anuncio_del_worker_no_se_enciende_una_integracion(panel: Any) -> None:
    client, store, _announced = panel
    values = initial_values(get_settings(), {})
    values["llm_reviewer_enabled"] = True
    response = client.post("/config", json={"revision": 0, "values": values})
    assert response.status_code == 400
    assert response.json()["detail"]["field"] == "llm_reviewer_enabled"


def test_el_worker_anuncia_lo_que_falta_por_integracion() -> None:
    from agent_review.engines import engines_snapshot
    from agent_review.settings import integrations_status

    status = integrations_status(_settings())
    snapshot = engines_snapshot(None, None, integrations=status)
    assert snapshot["integrations"] == status
    assert "integrations" not in engines_snapshot(None, None)
