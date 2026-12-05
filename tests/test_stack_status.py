"""Estado de los contenedores: se lista el proyecto y el panel no ve el socket."""

from __future__ import annotations

import json
import os
import socket
import threading
from collections.abc import Mapping
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from agent_review.settings import get_settings
from agent_review.stack_status.docker import http_get
from agent_review.stack_status.main import create_app
from agent_review.stack_status.report import (
    ContainerView,
    DockerUnreadable,
    parse_status,
    views_from,
)
from agent_review.web.main import app
from agent_review.web.stack import fetch_stack

_PROJECT = "agent-review"


def _container(
    service: str,
    *,
    state: str,
    status: str,
    created: int = 1,
    project: str = _PROJECT,
) -> dict[str, object]:
    return {
        "State": state,
        "Status": status,
        "Created": created,
        "Labels": {
            "com.docker.compose.project": project,
            "com.docker.compose.service": service,
        },
    }


def test_parse_status_separa_salud_y_salida() -> None:
    assert parse_status("Up 2 hours (healthy)") == ("healthy", None)
    assert parse_status("Up 5 seconds (health: starting)") == ("starting", None)
    assert parse_status("Up 1 minute (unhealthy)") == ("unhealthy", None)
    assert parse_status("Exited (0) 3 hours ago") == ("", 0)
    assert parse_status("Exited (1) About a minute ago") == ("", 1)
    # El paréntesis de «Restarting» es el recuento, no un código de salida.
    assert parse_status("Restarting (1) 5 seconds ago") == ("", None)


def test_views_from_se_queda_con_el_proyecto_y_prefiere_el_que_corre() -> None:
    containers: list[Mapping[str, object]] = [
        _container("api", state="exited", status="Exited (1) 1 second ago", created=2),
        _container("api", state="running", status="Up 1 second (healthy)", created=1),
        _container("otro", state="running", status="Up 1 second", project="ajeno"),
        _container("worker", state="running", status="Up 4 hours (healthy)"),
    ]
    views = views_from(containers, project=_PROJECT)
    assert [(view.name, view.state, view.health, view.exit_code) for view in views] == [
        ("api", "running", "healthy", None),
        ("worker", "running", "healthy", None),
    ]


def test_http_get_lee_el_cuerpo_y_rechaza_un_500() -> None:
    ok = _serve("ok", b"HTTP/1.0 200 OK\r\n\r\n[]")
    try:
        assert json.loads(http_get(str(ok), "/containers/json")) == []
    finally:
        ok.unlink(missing_ok=True)
    bad = _serve("bad", b"HTTP/1.0 500 ERR\r\n\r\nno")
    try:
        with pytest.raises(DockerUnreadable):
            http_get(str(bad), "/containers/json")
    finally:
        bad.unlink(missing_ok=True)


def test_el_servicio_no_explica_el_fallo() -> None:
    def boom() -> list[ContainerView]:
        raise DockerUnreadable("socket de /var/run/docker.sock")

    client = TestClient(create_app(boom))
    body = client.get("/stack").json()
    assert body == {"available": False, "services": []}
    assert "docker.sock" not in client.get("/stack").text


def test_el_servicio_devuelve_solo_el_resumen() -> None:
    client = TestClient(
        create_app(lambda: [ContainerView(name="api", state="running", health="healthy")])
    )
    assert client.get("/stack").json() == {
        "available": True,
        "services": [{"name": "api", "state": "running", "health": "healthy", "exit_code": None}],
    }
    assert client.get("/healthz").json() == {"status": "ok"}


def test_sin_url_el_panel_no_llama_a_nadie() -> None:
    assert fetch_stack("").available is False


def test_fetch_stack_tolera_un_servicio_caido(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(self: httpx.Client, url: str) -> httpx.Response:
        del self, url
        raise httpx.ConnectError("no")

    monkeypatch.setattr(httpx.Client, "get", broken)
    assert fetch_stack("http://stack-status:8097").available is False


def test_api_stack_exige_sesion_y_un_lector_puede_leerlo(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "panel_session_secret", "ana:lector")
    client = TestClient(app)
    assert client.get("/api/stack").status_code == 401
    app.state.stack_reader = lambda: views_report()
    try:
        response = client.get("/api/stack", headers={"X-Panel-Session": "ana:lector"})
    finally:
        del app.state.stack_reader
    assert response.status_code == 200
    assert response.json()["services"][0]["name"] == "redis"


def test_api_stack_sin_lector_configurado_dice_que_no_hay_lectura() -> None:
    assert TestClient(app).get("/api/stack").json()["available"] is False


def views_report():
    from agent_review.stack_status.report import StackReport

    return StackReport(
        available=True,
        services=[ContainerView(name="redis", state="running", health="healthy")],
    )


def _serve(name: str, payload: bytes) -> Path:
    # El path de un socket UNIX no puede ser largo. `tmp_path` de pytest se pasa.
    path = Path(f"/tmp/ar-stack-{name}-{os.getpid()}.sock")
    path.unlink(missing_ok=True)
    ready = threading.Event()

    def run() -> None:
        server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        server.bind(str(path))
        server.listen(1)
        ready.set()
        conn, _ = server.accept()
        with conn:
            conn.recv(65536)
            conn.sendall(payload)
        server.close()

    threading.Thread(target=run, daemon=True).start()
    assert ready.wait(2)
    return path
