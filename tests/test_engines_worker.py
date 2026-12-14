"""El worker monta el motor y los modelos de cada review y los anuncia (036, bloque C)."""

from __future__ import annotations

import importlib
import json
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from dials import sin_modelos

from agent_review.adapters.claude_client import HttpClaudeRunner
from agent_review.config_store import MemoryConfigStore
from agent_review.domain.models import ReviewRequest
from agent_review.engines import (
    ENGINES_KEY,
    ChoiceError,
    announce,
    check_choice,
    engines_snapshot,
    read_engines,
)
from agent_review.models_config import ModelsConfig
from agent_review.models_registry import ModelRegistry, RegistryProvider
from agent_review.queue import InMemoryReviewQueue
from agent_review.review_meta_store import InMemoryReviewMetaStore
from agent_review.settings import Settings

# `agent_review.worker.main` es también el nombre de una función del paquete.
worker = importlib.import_module("agent_review.worker.main")

_CONFIG = ModelsConfig(
    providers={"nan": {"base_url": "https://x/v1", "api_key": "k"}},
    models={
        "modelo-a": {"provider": "nan"},
        "modelo-b": {"provider": "nan"},
        "modelo-c": {"provider": "nan"},
    },
)


def _registry() -> ModelRegistry:
    return ModelRegistry(_CONFIG, env={}, roles={"correctness": "modelo-a", "verifier": "modelo-b"})


def _request(head_sha: str = "abc", **extra: object) -> ReviewRequest:
    return ReviewRequest(repo="acme/app", pr_id=1, head_sha=head_sha, pipeline_id="7", **extra)


def _settings(**overrides: object) -> Settings:
    """El registro publicado es `_CONFIG` (040 D7): contra él se valida un modelo.

    Las personas con modelo, encendidas como deja la migración 0004 (040 D9).
    """
    # El de fábrica apunta a la siembra, que este registro de prueba no tiene: se
    # parte de ningún rol con modelo y se encienden correctness y el verificador.
    values = sin_modelos(
        **{
            "llm_reviewer_enabled": True,
            "llm_model_correctness": "modelo-a",
            "llm_model_verifier": "modelo-b",
            **overrides,
        }
    )
    values.setdefault("models_registry", _CONFIG.model_dump(mode="json"))
    return Settings(_env_file=None, database_url="", **values)


@pytest.fixture
def captured(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """`build_runtime` falso: se queda con los `Settings` y el registro de cada montaje."""
    seen: list[dict[str, Any]] = []

    def _fake(settings: Settings, **kwargs: Any) -> object:
        seen.append({"settings": settings, **kwargs})
        return object()

    monkeypatch.setattr(worker, "build_runtime", _fake)
    return seen


def _mount(store: MemoryConfigStore, request: ReviewRequest, *, saver: Any = None) -> Any:
    return worker._review_runtime(
        _settings(),
        store,
        saver,
        request,
        vcs=None,
        chat=None,
        progress=None,
        registry=_registry(),
        cancellation=None,
        budget_client=None,
    )


def test_dos_reviews_seguidas_usan_cada_una_lo_publicado_sin_reiniciar(
    captured: list[dict[str, Any]],
) -> None:
    store = MemoryConfigStore()
    store.publish(expected=0, overrides={"llm_model_security": "modelo-c"}, actor="ana")
    first = _mount(store, _request("uno"))
    store.publish(
        expected=1,
        overrides={"review_engine": "claude", "claude_model": "glm5.3-flash"},
        actor="ana",
    )
    second = _mount(store, _request("dos"))

    assert (first.engine, first.cli_model) == ("llm", None)
    assert captured[0]["registry"].model_for("security") == "modelo-c"
    assert captured[0]["registry"].model_for("correctness") == "modelo-a"
    assert (second.engine, second.cli_model) == ("claude", "glm5.3-flash")
    assert captured[1]["settings"].review_engine == "claude"


def test_reanudar_conserva_motor_y_modelos_aunque_cambien_los_diales(
    captured: list[dict[str, Any]],
) -> None:
    store = MemoryConfigStore()
    store.publish(expected=0, overrides={"review_engine": "llm"}, actor="ana")
    snapshot = {"revision": 0, "overrides": {}, "engine": "claude", "models": {"cli": "claude"}}
    saver = SimpleNamespace(
        get_tuple=lambda config: SimpleNamespace(
            checkpoint={"channel_values": {"dial_snapshot": snapshot}}
        )
    )
    mounted = _mount(store, _request(), saver=saver)
    assert (mounted.engine, mounted.cli_model) == ("claude", "claude")
    assert captured[0]["settings"].review_engine == "claude"


def test_reanudar_tras_publicar_usa_el_dial_nuevo_con_motor_y_modelos_del_hilo(
    captured: list[dict[str, Any]],
) -> None:
    """040 D3 y D4: el tramo nuevo lee lo publicado salvo el motor y los modelos."""
    store = MemoryConfigStore()
    store.publish(expected=0, overrides={"llm_max_findings": 3}, actor="ana")
    snapshot = {
        "revision": 1,
        "overrides": {"llm_max_findings": 3},
        "engine": "llm",
        "models": {"correctness": "modelo-a", "verifier": "modelo-b"},
        "segments": [{"revision": 1, "at": "2026-12-05T09:00:00+00:00"}],
    }
    store.publish(
        expected=1,
        overrides={
            "llm_max_findings": 5,
            "review_engine": "claude",
            "claude_model": "glm5.3-flash",
            "llm_model_correctness": "modelo-c",
        },
        actor="ana",
    )

    mounted = _mount(store, _request(), saver=_pinned_saver(snapshot))

    effective = captured[0]["settings"]
    assert effective.llm_max_findings == 5
    assert effective.review_engine == "llm"
    assert mounted.engine == "llm"
    assert captured[0]["registry"].model_for("correctness") == "modelo-a"
    assert captured[0]["registry"].model_for("verifier") == "modelo-b"
    assert mounted.dial_snapshot["revision"] == 2
    assert mounted.dial_snapshot["engine"] == "llm"
    assert mounted.dial_snapshot["models"] == {"correctness": "modelo-a", "verifier": "modelo-b"}
    assert [segment["revision"] for segment in mounted.dial_snapshot["segments"]] == [1, 2]


def test_un_verificador_repetido_va_a_la_dlq_sin_reintentar(
    captured: list[dict[str, Any]],
) -> None:
    store = MemoryConfigStore()
    store.publish(expected=0, overrides={"llm_model_verifier": "modelo-a"}, actor="ana")
    queue = InMemoryReviewQueue()
    mounted = worker._mount_or_requeue(
        _settings(),
        store,
        None,
        queue,
        _request(),
        vcs=None,
        chat=None,
        progress=None,
        registry=_registry(),
        cancellation=None,
        budget_client=None,
    )
    assert mounted is None
    assert captured == []
    assert queue.dequeue(timeout_s=0) is None
    [dead] = queue.dead_letters()
    assert "modelos no disponibles" in str(dead["reason"])


def test_con_el_runner_caido_el_job_claude_va_a_la_dlq() -> None:
    queue = InMemoryReviewQueue()
    invoked: list[object] = []
    graph = SimpleNamespace(invoke=lambda *a, **k: invoked.append(a))
    worker.dispatch_job(
        queue,
        graph,  # type: ignore[arg-type]
        _request(),
        max_attempts=3,
        claude_session=lambda: None,
        claude_health=lambda: False,
        claude_model="claude",
    )
    assert invoked == []
    [dead] = queue.dead_letters()
    assert "motor claude no disponible" in str(dead["reason"])


def _pinned_saver(snapshot: dict[str, object]) -> Any:
    return SimpleNamespace(
        get_tuple=lambda config: SimpleNamespace(
            checkpoint={"channel_values": {"dial_snapshot": snapshot}}
        )
    )


def test_olvidar_un_hilo_con_un_modelo_retirado_no_va_a_la_dlq(
    captured: list[dict[str, Any]],
) -> None:
    """El modelo fijado ya no está en el YAML: olvidar es la salida (ADR-0042)."""
    snapshot = {
        "revision": 0,
        "overrides": {},
        "engine": "llm",
        "models": {"correctness": "modelo-retirado", "verifier": "modelo-b"},
    }
    saver = _pinned_saver(snapshot)
    with pytest.raises(worker.ModelsConfigError):
        _mount(MemoryConfigStore(), _request(), saver=saver)

    mounted = _mount(MemoryConfigStore(), _request(forget=True), saver=saver)

    assert mounted.engine == "llm"
    assert captured[-1]["registry"].model_for("correctness") == "modelo-a"


def test_olvidar_con_el_proveedor_no_monta_el_modelo_pineado(
    captured: list[dict[str, Any]],
) -> None:
    store = MemoryConfigStore()
    store.publish(
        expected=0,
        overrides={"llm_model_correctness": "modelo-a", "llm_model_verifier": "modelo-b"},
        actor="ana",
    )
    snapshot = {
        "revision": 1,
        "overrides": {},
        "engine": "llm",
        "models": {"correctness": "modelo-retirado", "verifier": "modelo-b"},
    }
    mounted = worker._review_runtime(
        _settings(),
        store,
        _pinned_saver(snapshot),
        _request(forget=True),
        vcs=None,
        chat=None,
        progress=None,
        registry=RegistryProvider(_settings(), store),
        cancellation=None,
        budget_client=None,
    )
    registry = captured[-1]["registry"]
    assert mounted.engine == "llm"
    assert registry.model_for("correctness") == "modelo-a"
    assert registry.port_for("correctness") is not None


def test_con_el_runner_caido_olvidar_un_hilo_claude_no_va_a_la_dlq() -> None:
    queue = InMemoryReviewQueue()
    request = _request(forget=True)
    queue.enqueue(_request())
    graph = SimpleNamespace(invoke=lambda *a, **k: None, checkpointer=None)
    worker.dispatch_job(
        queue,
        graph,  # type: ignore[arg-type]
        request,
        max_attempts=3,
        claude_session=lambda: "session",
        claude_health=lambda: False,
        claude_model="claude",
    )
    assert queue.dead_letters() == []
    assert queue.parked() == []
    assert queue.dequeue(timeout_s=0) is None


def test_sin_runner_un_job_claude_va_a_la_dlq() -> None:
    queue = InMemoryReviewQueue()
    worker._engine_unavailable(queue, _request())
    [dead] = queue.dead_letters()
    assert "CLAUDE_RUNNER_URL" in str(dead["reason"])


def test_sin_runner_si_la_dlq_falla_el_fallo_sube() -> None:
    class _Dead:
        def dead_letter(self, request: object, *, reason: str, error: str = "") -> None:
            del request, reason, error
            raise RuntimeError("redis")

    with pytest.raises(RuntimeError, match="redis"):
        worker._engine_unavailable(_Dead(), _request())  # type: ignore[arg-type]


def test_cada_sonda_suelta_solo_lo_que_resuelve() -> None:
    queue = InMemoryReviewQueue()
    queue.park(_request("sesion"), reason="session")
    queue.park(_request("gateway"), reason="gateway")
    assert worker.releases_for("glm5.3-flash") == ("gateway",)
    assert worker.releases_for("claude") == ("session",)
    assert worker.releases_for(None) == ("session", "gateway")
    worker.claude_blocker(queue, lambda: None, releases=worker.releases_for("glm5.3-flash"))
    assert [request.head_sha for request in queue.parked()] == ["sesion"]


def test_el_barrido_suelta_sesion_y_gateway_por_separado() -> None:
    queue = InMemoryReviewQueue()
    queue.park(_request("sesion"), reason="session")
    queue.park(_request("gateway"), reason="gateway")
    runner = SimpleNamespace(
        blocker=lambda model=None: "session" if model == "claude" else None,
    )
    worker.sweep_claude_parking(queue, runner, "deepseek-v4-flash")  # type: ignore[arg-type]
    assert [request.head_sha for request in queue.parked()] == ["sesion"]


def test_la_meta_guarda_motor_y_modelos_aunque_no_haya_titulo() -> None:
    meta = InMemoryReviewMetaStore()
    snapshot = {"engine": "llm", "models": {"correctness": "modelo-a", "security": None}}
    worker._save_pr_meta(_request(), None, meta, snapshot)
    saved = meta.get(_request().review_key)
    assert saved is not None
    assert saved.engine == "llm"
    assert saved.models == {"correctness": "modelo-a", "security": None}


def test_un_fallo_del_vcs_no_borra_el_titulo_guardado() -> None:
    meta = InMemoryReviewMetaStore()
    pr = SimpleNamespace(title="Arreglar el saldo")

    class _Vcs:
        def __init__(self) -> None:
            self.fail = False

        def get_pull_request(self, repo: str, pr_id: int) -> Any:
            if self.fail:
                raise RuntimeError("VCS caído")
            return pr

    vcs = _Vcs()
    worker._save_pr_meta(_request(), vcs, meta, None)  # type: ignore[arg-type]
    vcs.fail = True
    worker._save_pr_meta(_request(), vcs, meta, {"engine": "llm", "models": {}})  # type: ignore[arg-type]

    saved = meta.get(_request().review_key)
    assert saved is not None
    assert (saved.pr_title, saved.engine) == ("Arreglar el saldo", "llm")


def test_el_cliente_manda_el_modelo_al_runner() -> None:
    seen: list[httpx.Request] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path == "/run":
            return httpx.Response(200, json={"stdout": "[]"})
        if request.url.path == "/healthz":
            return httpx.Response(200, json={"status": "ok"})
        return httpx.Response(200, json={"active": False, "reason": "gateway"})

    runner = HttpClaudeRunner(
        url="http://runner",
        token="t",
        timeout_s=5,
        client=httpx.Client(transport=httpx.MockTransport(_handler)),
    )
    runner.run(repo="acme/app", pr_id=1, head_sha="abc", base_sha="def", model="glm5.3-flash")
    assert runner.blocker("glm5.3-flash") == "gateway"
    assert runner.healthy() is True
    assert json.loads(seen[0].content)["model"] == "glm5.3-flash"
    assert seen[1].url.params["model"] == "glm5.3-flash"


# --- Anuncio ----------------------------------------------------------------


class _Runner:
    def __init__(self, *, healthy: bool = True, session: bool = True, gateway: bool = True) -> None:
        self._healthy = healthy
        self._session = session
        self._gateway = gateway

    def healthy(self) -> bool:
        return self._healthy

    def blocker(self, model: str | None = None) -> str | None:
        if model == "claude":
            return None if self._session else "session"
        return None if self._gateway else "gateway"


def test_el_anuncio_lista_los_modelos_de_cada_motor() -> None:
    snapshot = engines_snapshot(_registry(), _Runner(session=False, gateway=False))
    llm = snapshot["llm"]
    claude = snapshot["claude"]
    assert isinstance(llm, dict) and isinstance(claude, dict)
    assert llm["models"] == ["modelo-a", "modelo-b", "modelo-c"]
    assert "bindings" not in llm
    assert claude["available"] is True
    assert claude["models"]["claude"]["available"] is True
    assert "sin sesión" in claude["models"]["claude"]["warning"]
    assert claude["models"]["glm5.3-flash"]["available"] is False


def test_con_el_runner_caido_claude_no_se_anuncia() -> None:
    claude = engines_snapshot(_registry(), _Runner(healthy=False))["claude"]
    assert isinstance(claude, dict)
    assert claude["available"] is False
    assert claude["reason"] == "claude-runner no responde"
    assert engines_snapshot(_registry(), None)["claude"]["available"] is False  # type: ignore[index]


class _Redis:
    def __init__(self) -> None:
        self.data: dict[str, str] = {}
        self.ttl: dict[str, int] = {}

    def set(self, key: str, value: str, ex: int) -> None:
        self.data[key] = value
        self.ttl[key] = ex

    def get(self, key: str) -> str | None:
        return self.data.get(key)


def test_el_anuncio_viaja_por_redis_con_ttl() -> None:
    client = _Redis()
    assert read_engines(client) is None
    announce(client, engines_snapshot(_registry(), _Runner()))
    assert client.ttl[ENGINES_KEY] > 60
    engines = read_engines(client)
    assert engines is not None
    assert engines["claude"]["available"] is True


# --- Validación del guardado --------------------------------------------------


def _engines(**runner: bool) -> dict[str, Any]:
    return json.loads(json.dumps(engines_snapshot(_registry(), _Runner(**runner))))


def test_con_claude_apagar_los_diales_llm_no_exige_persona() -> None:
    check_choice(
        _settings(
            review_engine="claude",
            llm_model_correctness="",
            llm_model_security="",
            llm_model_verifier="",
            llm_model_fixer="",
        ),
        _engines(),
        changed={
            "llm_model_correctness",
            "llm_model_security",
            "llm_model_verifier",
            "llm_model_fixer",
        },
    )


def test_no_se_publica_claude_si_el_runner_no_esta() -> None:
    with pytest.raises(ChoiceError) as error:
        check_choice(
            _settings(review_engine="claude"), _engines(healthy=False), changed={"review_engine"}
        )
    assert error.value.field == "review_engine"
    with pytest.raises(ChoiceError):
        check_choice(_settings(review_engine="claude"), None, changed={"review_engine"})


def test_un_modelo_del_cluster_con_el_gateway_caido_no_se_publica() -> None:
    settings = _settings(claude_model="glm5.3-flash")
    with pytest.raises(ChoiceError) as error:
        check_choice(settings, _engines(gateway=False), changed={"claude_model"})
    assert error.value.field == "claude_model"
    # Si no cambia en este guardado, no bloquea otros diales.
    check_choice(settings, _engines(gateway=False), changed={"llm_max_findings"})


def test_claude_sin_sesion_se_puede_elegir() -> None:
    check_choice(
        _settings(claude_model="claude"), _engines(session=False), changed={"claude_model"}
    )


def test_un_modelo_que_no_esta_en_el_registro_no_se_publica() -> None:
    with pytest.raises(ChoiceError) as error:
        check_choice(
            _settings(llm_model_security="fantasma"), _engines(), changed={"llm_model_security"}
        )
    assert error.value.field == "llm_model_security"


def test_el_verificador_no_puede_ser_el_modelo_de_una_persona() -> None:
    with pytest.raises(ChoiceError) as error:
        check_choice(
            _settings(llm_model_security="modelo-b", llm_model_verifier="modelo-b"),
            _engines(),
            changed={"llm_model_security", "llm_model_verifier"},
        )
    assert error.value.field == "llm_model_verifier"


def test_apagar_todas_las_personas_no_se_publica() -> None:
    with pytest.raises(ChoiceError, match="personas"):
        check_choice(
            _settings(llm_model_correctness="off"), _engines(), changed={"llm_model_correctness"}
        )


# --- Diales documento al montar (040 D7) ----------------------------------------


def test_el_modelo_de_cada_review_sale_del_dial(
    captured: list[dict[str, Any]],
) -> None:
    """Publicar otro dial llega al siguiente job. El registro no elige el modelo."""
    from agent_review.models_registry import RegistryProvider

    dials = {
        "llm_reviewer_enabled": True,
        "llm_model_correctness": "modelo-a",
        "llm_model_fixer": "",
        "llm_model_verifier": "",
    }
    store = MemoryConfigStore()
    registries = RegistryProvider(_settings(**dials), store)
    published = _CONFIG.model_dump(mode="json")
    store.publish(expected=0, overrides={"models_registry": published, **dials}, actor="ana")

    def _mount_with_provider(request: ReviewRequest) -> Any:
        return worker._review_runtime(
            _settings(**dials),
            store,
            None,
            request,
            vcs=None,
            chat=None,
            progress=None,
            registry=registries,
            cancellation=None,
            budget_client=None,
        )

    _mount_with_provider(_request("uno"))
    assert captured[0]["registry"].model_for("correctness") == "modelo-a"

    dials["llm_model_correctness"] = "modelo-c"
    store.publish(expected=1, overrides={"models_registry": published, **dials}, actor="ana")
    _mount_with_provider(_request("dos"))
    assert captured[1]["registry"].model_for("correctness") == "modelo-c"
    assert registries.current().model_for("correctness") == "modelo-c"


def test_el_perfil_publicado_viaja_con_la_wave_de_fixes(
    captured: list[dict[str, Any]],
) -> None:
    """El runner no lee la base: el perfil va en el `FixJob` que encola el worker."""
    from agent_review.domain.models import FixJob, FixWaitRequest
    from agent_review.queue import InMemoryFixQueue

    store = MemoryConfigStore()
    profile = {"repo": "acme/app", "verify": ["lint"], "checks": {"lint": "make lint"}}
    store.publish(expected=0, overrides={"repo_profile": profile}, actor="ana")
    mounted = _mount(store, _request())
    assert mounted.profile == profile
    assert captured[0]["settings"].repo_profile == profile

    queue = InMemoryFixQueue()
    request = _request()
    wave = FixWaitRequest(review_key=request.review_key, repo="acme/app", pr_id=1, head_sha="abc")
    job_queue = worker.with_profile(queue, mounted.profile)
    worker._enqueue_wave(job_queue, request, wave)
    job = queue.dequeue(timeout_s=0)
    assert isinstance(job, FixJob)
    assert job.profile == profile
    # Sin perfil (un grafo inyectado), la cola es la de siempre.
    assert worker.with_profile(queue, None) is queue
