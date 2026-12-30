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
from panel_accounts import sesion_id

from agent_review.gold_git import GoldGitError
from agent_review.stack_launch import LaunchLog, StackLaunchError
from agent_review.stack_status.docker import http_get, restart_service
from agent_review.stack_status.main import create_app
from agent_review.stack_status.report import (
    RESTARTABLE_SERVICES,
    ContainerView,
    DockerUnreadable,
    RestartRefused,
    parse_status,
    views_from,
)
from agent_review.web.main import app
from agent_review.web.stack import RestartFailed, ask_restart, ask_up, fetch_stack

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


def test_api_stack_exige_sesion_y_un_lector_puede_leerlo() -> None:
    client = TestClient(app)
    assert client.get("/api/stack").status_code == 401
    app.state.stack_reader = lambda: views_report()
    try:
        response = client.get("/api/stack", headers={"X-Panel-Session": sesion_id("leo")})
    finally:
        del app.state.stack_reader
    assert response.status_code == 200
    assert response.json()["services"][0]["name"] == "redis"


def test_restart_service_elige_el_que_corre_y_rechaza_el_panel() -> None:
    assert "web" not in RESTARTABLE_SERVICES
    with pytest.raises(RestartRefused):
        restart_service("/tmp/no-existe.sock", "web")
    seen: list[bytes] = []
    listed = json.dumps(
        [
            {
                "Id": "viejo",
                "State": "exited",
                "Created": 1,
                "Labels": {
                    "com.docker.compose.project": _PROJECT,
                    "com.docker.compose.service": "worker",
                },
            },
            {
                "Id": "vivo",
                "State": "running",
                "Created": 2,
                "Labels": {
                    "com.docker.compose.project": _PROJECT,
                    "com.docker.compose.service": "worker",
                },
            },
        ]
    ).encode()
    sock = _script(
        "restart",
        [
            b"HTTP/1.0 200 OK\r\n\r\n"
            b'{"Config":{"Labels":{"com.docker.compose.project":"agent-review"}}}',
            b"HTTP/1.0 200 OK\r\n\r\n" + listed,
            b"HTTP/1.0 204 No Content\r\n\r\n",
        ],
        seen,
    )
    try:
        restart_service(str(sock), "worker")
    finally:
        sock.unlink(missing_ok=True)
    assert b"POST /containers/vivo/restart?t=10" in seen[-1]


def test_el_servicio_no_reinicia_postgres_ni_explica_el_socket() -> None:
    called: list[str] = []

    def restarter(service: str) -> None:
        called.append(service)
        raise DockerUnreadable("socket de /var/run/docker.sock")

    client = TestClient(create_app(restarter=restarter))
    refused = client.post("/stack/postgres/restart")
    assert refused.status_code == 404
    assert called == []
    assert "docker.sock" not in refused.text
    failed = client.post("/stack/worker/restart")
    assert failed.status_code == 502
    assert failed.json()["detail"] == "no se pudo reiniciar"
    assert "docker.sock" not in failed.text


def test_api_restart_exige_operador_y_no_acepta_el_panel() -> None:
    client = TestClient(app)
    assert client.post("/api/stack/worker/restart").status_code == 401
    lector = client.post("/api/stack/worker/restart", headers={"X-Panel-Session": sesion_id("leo")})
    assert lector.status_code == 403
    asked: list[str] = []
    app.state.stack_restarter = lambda service: asked.append(service)
    try:
        ok = client.post("/api/stack/worker/restart", headers={"X-Panel-Session": sesion_id()})
        refused = client.post("/api/stack/web/restart", headers={"X-Panel-Session": sesion_id()})
    finally:
        del app.state.stack_restarter
    assert ok.status_code == 200
    assert ok.json() == {"service": "worker"}
    assert asked == ["worker"]
    assert refused.status_code == 404


def test_la_huella_del_codigo_tiene_su_ruta() -> None:
    def _sin_repo() -> str:
        raise GoldGitError("no está el repositorio", status_code=503)

    ok = TestClient(create_app(gold_digest=lambda: "sha256:abc")).get("/gold/code-digest")
    assert ok.json() == {"code_digest": "sha256:abc"}
    caido = TestClient(create_app(gold_digest=_sin_repo)).get("/gold/code-digest")
    assert caido.status_code == 503


def test_stack_up_no_devuelve_el_detalle() -> None:
    def launcher(log: LaunchLog) -> None:
        del log
        raise StackLaunchError("token=secreto")

    response = TestClient(create_app(launcher=launcher)).post("/stack/up")
    assert response.status_code == 502
    assert response.json()["detail"] == "no se pudo arrancar el resto"
    assert "secreto" not in response.text


def test_api_stack_up_exige_operador() -> None:
    assert TestClient(app).post("/api/stack/up").status_code == 401
    asked: list[str] = []
    app.state.stack_launcher = lambda: asked.append("up")
    try:
        ok = TestClient(app).post("/api/stack/up", headers={"X-Panel-Session": sesion_id()})
    finally:
        del app.state.stack_launcher
    assert ok.status_code == 200
    assert ok.json() == {"started": True}
    assert asked == ["up"]


def test_stack_up_deja_el_log_y_lo_sirve_desde_after() -> None:
    log = LaunchLog()

    def launcher(current: LaunchLog) -> None:
        current.step("paso uno")
        current.add("salida", "Container reviews-api-1  Creating")
        current.error("FileNotFoundError: docker")
        raise StackLaunchError("no se pudo arrancar")

    client = TestClient(create_app(launcher=launcher, launch_log=log))
    assert client.post("/stack/up").status_code == 502
    body = client.get("/stack/up/log").json()
    assert body["running"] is False
    assert body["run"] == 1
    assert [(line["kind"], line["text"]) for line in body["lines"]] == [
        ("paso", "paso uno"),
        ("salida", "Container reviews-api-1  Creating"),
        ("error", "FileNotFoundError: docker"),
    ]
    tail = client.get("/stack/up/log", params={"after": 2}).json()
    assert [line["seq"] for line in tail["lines"]] == [3]
    assert tail["next"] == 3


def test_stack_up_rechaza_un_segundo_arranque_y_lo_anota() -> None:
    log = LaunchLog()
    assert log.begin()
    client = TestClient(create_app(launcher=lambda _log: None, launch_log=log))
    response = client.post("/stack/up")
    assert response.status_code == 409
    assert "en curso" in client.get("/stack/up/log").json()["lines"][-1]["text"]
    log.end()
    assert client.post("/stack/up").status_code == 200
    assert client.get("/stack/up/log").json()["run"] == 2


def test_stack_up_anota_un_fallo_inesperado() -> None:
    log = LaunchLog()

    def launcher(current: LaunchLog) -> None:
        del current
        raise RuntimeError("se rompió")

    client = TestClient(create_app(launcher=launcher, launch_log=log))
    assert client.post("/stack/up").status_code == 502
    assert log.snapshot()["running"] is False
    assert "RuntimeError: se rompió" in client.get("/stack/up/log").text


def test_api_stack_up_log_es_del_operador() -> None:
    client = TestClient(app)
    assert client.get("/api/stack/up/log").status_code == 401
    lector = client.get("/api/stack/up/log", headers={"X-Panel-Session": sesion_id("leo")})
    assert lector.status_code == 403
    asked: list[int] = []

    def reader(after: int) -> dict[str, object]:
        asked.append(after)
        return {"run": 1, "running": False, "next": 0, "lines": []}

    app.state.stack_up_log = reader
    try:
        ok = client.get(
            "/api/stack/up/log", params={"after": 7}, headers={"X-Panel-Session": sesion_id()}
        )
    finally:
        del app.state.stack_up_log
    assert ok.status_code == 200
    assert asked == [7]


def test_api_stack_up_log_sin_stack_status_da_502() -> None:
    response = TestClient(app).get("/api/stack/up/log", headers={"X-Panel-Session": sesion_id()})
    assert response.status_code == 502


def test_ask_up_reenvia_el_409() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(409, json={"detail": "ya hay un arranque en curso"})

    with (
        httpx.Client(transport=httpx.MockTransport(handler)) as http,
        pytest.raises(RestartFailed) as caught,
    ):
        ask_up("http://stack-status:8097", client=http)
    assert caught.value.status_code == 409


def test_ask_restart_sin_url_no_llama() -> None:
    with pytest.raises(RestartFailed) as caught:
        ask_restart("", "worker")
    assert caught.value.status_code == 502


def test_api_stack_sin_lector_configurado_dice_que_no_hay_lectura() -> None:
    response = TestClient(app).get("/api/stack", headers={"X-Panel-Session": sesion_id()})
    assert response.json()["available"] is False


def views_report():
    from agent_review.stack_status.report import StackReport

    return StackReport(
        available=True,
        services=[ContainerView(name="redis", state="running", health="healthy")],
    )


def _script(name: str, payloads: list[bytes], seen: list[bytes]) -> Path:
    path = Path(f"/tmp/ar-stack-{name}-{os.getpid()}.sock")
    path.unlink(missing_ok=True)
    ready = threading.Event()

    def run() -> None:
        server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        server.bind(str(path))
        server.listen(1)
        ready.set()
        for payload in payloads:
            conn, _ = server.accept()
            with conn:
                seen.append(conn.recv(65536))
                conn.sendall(payload)
        server.close()

    threading.Thread(target=run, daemon=True).start()
    assert ready.wait(2)
    return path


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
