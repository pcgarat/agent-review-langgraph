"""Lanzar una review desde el panel con la URL del pull request."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from panel_accounts import sesion_id

from agent_review.queue import InMemoryReviewQueue
from agent_review.web import main as web_main
from agent_review.web.launch import LaunchError, LaunchService

_URL = "https://github.com/cqm/emotivoo-v2/pull/42"


@pytest.fixture
def client() -> TestClient:
    return TestClient(web_main.app)


def _service(expected: str = "cqm/emotivoo-v2") -> tuple[LaunchService, InMemoryReviewQueue]:
    queue = InMemoryReviewQueue()
    return LaunchService(queue, expected_repo=expected), queue


def test_encola_el_lanzamiento_sin_sha_y_audita_al_actor(client: TestClient) -> None:
    service, queue = _service()
    with client as c:
        web_main.app.state.launcher = service
        response = c.post(
            "/api/launch",
            headers={"X-Panel-Session": sesion_id()},
            json={"url": _URL},
        )
    assert response.status_code == 202
    body = response.json()
    assert body["status"] == "encolada"
    assert body["repo"] == "cqm/emotivoo-v2"
    assert body["pr_id"] == 42
    assert body["pipeline_id"] == "panel"
    assert body["actor"] == "ana"
    assert "review_key" not in body
    queued = queue.dequeue()
    assert queued is not None
    assert queued.launch is True
    assert queued.head_sha == ""
    assert queued.review_key == "cqm/emotivoo-v2:42::panel"


def test_un_repo_distinto_no_se_encola(client: TestClient) -> None:
    service, queue = _service()
    with client as c:
        web_main.app.state.launcher = service
        response = c.post(
            "/api/launch",
            headers={"X-Panel-Session": sesion_id()},
            json={"url": "https://github.com/otra/cosa/pull/1"},
        )
    assert response.status_code == 400
    assert "no admitido" in response.text
    assert queue.dequeue() is None


def test_una_url_irreconocible_es_400(client: TestClient) -> None:
    service, _queue = _service()
    with client as c:
        web_main.app.state.launcher = service
        response = c.post(
            "/api/launch",
            headers={"X-Panel-Session": sesion_id()},
            json={"url": "https://example.com/no"},
        )
    assert response.status_code == 400


def test_sin_url_es_400(client: TestClient) -> None:
    service, _queue = _service()
    with client as c:
        web_main.app.state.launcher = service
        response = c.post(
            "/api/launch",
            headers={"X-Panel-Session": sesion_id()},
            json={},
        )
    assert response.status_code == 400


def test_un_formulario_de_otra_web_no_lanza(client: TestClient) -> None:
    service, queue = _service()
    with client as c:
        web_main.app.state.launcher = service
        c.cookies.set("panel_session", sesion_id())
        response = c.post(
            "/api/launch",
            headers={"Content-Type": "text/plain", "Origin": "https://evil.example"},
            content=_URL.encode(),
        )
    assert response.status_code == 403
    assert queue.dequeue() is None


def test_el_lector_no_lanza(client: TestClient) -> None:
    service, queue = _service()
    with client as c:
        web_main.app.state.launcher = service
        response = c.post(
            "/api/launch",
            headers={"X-Panel-Session": sesion_id("leo")},
            json={"url": _URL},
        )
    assert response.status_code == 403
    assert queue.dequeue() is None


def test_acepta_el_mismo_repo_con_otra_capitalizacion() -> None:
    service, queue = _service("cqm/emotivoo-v2")
    launched = service.launch("https://github.com/CQM/Emotivoo-V2/pull/7", actor="ana")
    assert launched.repo == "cqm/emotivoo-v2"
    assert queue.dequeue() is not None


def test_sin_repo_configurado_conserva_el_de_la_url() -> None:
    service, _queue = _service("")
    launched = service.launch(_URL, actor="ana")
    assert launched.repo == "cqm/emotivoo-v2"


def test_el_error_de_parseo_es_launch_error() -> None:
    service, _queue = _service()
    with pytest.raises(LaunchError):
        service.launch("no", actor="ana")


# --- Motor (036 D9) --------------------------------------------------------


class _Caido:
    def read(self) -> object:
        from agent_review.config_store import ConfigReadError

        raise ConfigReadError("postgres caído")


def test_el_lanzamiento_lleva_el_motor_publicado(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from agent_review.config_store import MemoryConfigStore

    store = MemoryConfigStore()
    store.publish(expected=0, overrides={"review_engine": "claude"}, actor="ana")
    service, queue = _service()
    with client as c:
        web_main.app.state.launcher = service
        monkeypatch.setattr(web_main.app.state, "config_store", store, raising=False)
        response = c.post(
            "/api/launch", headers={"X-Panel-Session": sesion_id()}, json={"url": _URL}
        )
    assert response.status_code == 202
    assert response.json()["pipeline_id"] == "panel-claude"
    assert response.json()["engine"] == "claude"
    queued = queue.dequeue()
    assert queued is not None
    assert queued.engine == "claude"
    assert queued.review_key == "cqm/emotivoo-v2:42::panel-claude"


def test_sin_leer_el_motor_publicado_no_se_encola(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, queue = _service()
    with client as c:
        web_main.app.state.launcher = service
        monkeypatch.setattr(web_main.app.state, "config_store", _Caido(), raising=False)
        response = c.post(
            "/api/launch", headers={"X-Panel-Session": sesion_id()}, json={"url": _URL}
        )
    assert response.status_code == 503
    assert queue.dequeue() is None


def test_cada_motor_es_otra_ejecucion_del_mismo_commit() -> None:
    service, _queue = _service()
    llm = service.launch(_URL, actor="ana", engine="llm")
    claude = service.launch(_URL, actor="ana", engine="claude")
    assert (llm.pipeline_id, llm.engine) == ("panel", "llm")
    assert (claude.pipeline_id, claude.engine) == ("panel-claude", "claude")


def test_un_motor_desconocido_no_se_lanza() -> None:
    service, queue = _service()
    with pytest.raises(LaunchError, match="Motor"):
        service.launch(_URL, actor="ana", engine="otro")
    assert queue.dequeue() is None


def test_el_repo_esperado_se_pregunta_en_cada_lanzamiento() -> None:
    queue = InMemoryReviewQueue()
    current = {"repo": "cqm/otro"}
    service = LaunchService(queue, expected_repo=lambda: current["repo"])
    with pytest.raises(LaunchError, match="no admitido"):
        service.launch(_URL, actor="op")
    current["repo"] = "cqm/emotivoo-v2"
    assert service.launch(_URL, actor="op").repo == "cqm/emotivoo-v2"


def test_launch_repo_lee_el_proveedor_de_stack_env(tmp_path, monkeypatch) -> None:
    """053 D13: `web` no recibe VCS_PROVIDER; manda el anunciado y, sin él, el fichero."""
    from types import SimpleNamespace

    from agent_review.config_store import MemoryConfigStore

    stack = tmp_path / "stack.env"
    stack.write_text("VCS_PROVIDER=github\n", encoding="utf-8")
    settings = web_main._settings().model_copy(
        update={"stack_env_file": str(stack), "vcs_provider": "twg"}
    )
    monkeypatch.setattr(web_main, "_settings", lambda: settings)
    store = MemoryConfigStore()
    store.publish(
        expected=0,
        overrides={
            "github_owner": "cqm",
            "github_repo": "reviews",
            "bitbucket_workspace": "cqm",
            "bitbucket_repo": "emotivoo-v2",
        },
        actor="op",
    )
    announced: dict[str, object] | None = None
    owner = SimpleNamespace(
        state=SimpleNamespace(config_store=store, deployment_reader=lambda: announced)
    )
    assert web_main.launch_repo(owner) == "cqm/reviews"  # type: ignore[arg-type]
    stack.write_text("VCS_PROVIDER=twg\n", encoding="utf-8")
    assert web_main.launch_repo(owner) == "cqm/emotivoo-v2"  # type: ignore[arg-type]

    # Con anuncio manda el worker en marcha: lo guardado cuenta al recrearlo.
    stack.write_text("VCS_PROVIDER=github\n", encoding="utf-8")
    announced = {
        "announced": True,
        "items": [{"name": "vcs_provider", "kind": "value", "value": "twg"}],
    }
    assert web_main.launch_repo(owner) == "cqm/emotivoo-v2"  # type: ignore[arg-type]
