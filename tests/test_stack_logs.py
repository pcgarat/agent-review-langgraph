"""Log de un contenedor: tramas, redacción por tramos y la ruta de stack-status."""

from __future__ import annotations

import json
import os
import socket
import threading
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from panel_accounts import sesion_id

from agent_review.stack_launch import Redactor
from agent_review.stack_status.docker import DockerUnreadable, http_get_limited
from agent_review.stack_status.logs import log_lines, parse_frame, parse_time, read_logs
from agent_review.stack_status.main import create_app
from agent_review.stack_status.report import ContainerLogReport, RestartRefused
from agent_review.web.main import app
from agent_review.web.stack import RestartFailed, ask_container_log

_LINE = "2026-12-07T09:11:58.004123456Z "


def _frame(stream: int, text: str) -> bytes:
    payload = text.encode()
    return bytes([stream, 0, 0, 0]) + len(payload).to_bytes(4, "big") + payload


def test_parse_time_recorta_a_milisegundos() -> None:
    assert parse_time("2026-12-07T09:11:58", "004123456") == "2026-12-07T09:11:58.004Z"
    assert parse_time("2026-12-07T09:11:58", "4") == "2026-12-07T09:11:58.400Z"


def test_una_trama_partida_en_dos_lecturas_se_completa() -> None:
    raw = _frame(1, f"{_LINE}hola\n") + _frame(2, f"{_LINE}aviso\n")
    assert parse_frame(raw[:10]) is None
    head = parse_frame(raw[:10] + raw[10:])
    assert head is not None
    _stream, payload, nxt = head
    assert payload == f"{_LINE}hola\n".encode()
    tail = parse_frame(raw, nxt)
    assert tail is not None
    assert tail[0] == 2
    lines = log_lines(raw, truncated=False)
    assert [(line.stream, line.at, line.text) for line in lines] == [
        ("stdout", "2026-12-07T09:11:58.004Z", "hola"),
        ("stderr", "2026-12-07T09:11:58.004Z", "aviso"),
    ]


def test_el_tty_no_busca_cabecera_y_el_corte_si() -> None:
    plain = log_lines(b"hola tty\n", truncated=False)
    assert [(line.stream, line.text) for line in plain] == [("stdout", "hola tty")]
    broken = b"\xff\x00" + _frame(1, f"{_LINE}sigue\n") + b"\x01\x00\x00"
    lines = log_lines(broken, truncated=True)
    assert [line.text for line in lines] == ["sigue"]
    assert log_lines(b"sin trama", truncated=True)[0].text == "sin trama"


def test_el_secreto_se_tapa_fuera_del_nombre() -> None:
    redactor = Redactor.from_values(["reviews"])
    text = "reviews-worker-1 postgresql://reviews:reviews@db/reviews"
    assert redactor.mask(text, ("reviews-worker-1", "worker", "reviews")) == (
        "reviews-worker-1 postgresql://•••:•••@db/•••"
    )


def test_la_ventana_se_queda_con_el_final(tmp_path: Path) -> None:
    del tmp_path
    body = b"0123456789abcdef"
    sock = _serve(b"HTTP/1.0 200 OK\r\n\r\n" + body)
    try:
        got, truncated = http_get_limited(str(sock), "/containers/x/logs", timeout=2, max_bytes=4)
    finally:
        sock.unlink(missing_ok=True)
    assert truncated is True
    assert got == b"cdef"


def test_el_corte_de_un_byte_no_vacia_el_log() -> None:
    """El tamaño desplazado cabe: con un cuerpo corto, parse_frame lo rechaza y el test no ve el fallo."""
    frame = _frame(1, f"{_LINE}cae\n")
    body = (frame * 250)[1:]
    lines = log_lines(body, truncated=True)
    assert lines
    assert all(line.text == "cae" for line in lines)
    assert len(lines) > 1


def test_el_corte_a_mitad_de_cabecera_conserva_la_trama_siguiente() -> None:
    frame = _frame(1, f"{_LINE}cae\n")
    sock = _serve(b"HTTP/1.0 200 OK\r\n\r\n" + (b"x" * 40) + frame)
    try:
        body, truncated = http_get_limited(
            str(sock), "/containers/x/logs", timeout=2, max_bytes=len(frame) + 5
        )
    finally:
        sock.unlink(missing_ok=True)
    assert truncated is True
    assert [line.text for line in log_lines(body, truncated=truncated)] == ["cae"]


def test_el_plazo_del_socket_es_global() -> None:
    path = Path(f"/tmp/ar-log-lento-{os.getpid()}.sock")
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
            threading.Event().wait(2)
        server.close()

    threading.Thread(target=run, daemon=True).start()
    assert ready.wait(2)
    try:
        with pytest.raises(DockerUnreadable):
            http_get_limited(str(path), "/containers/x/logs", timeout=0.2, max_bytes=100)
    finally:
        path.unlink(missing_ok=True)


def test_read_logs_redacta_y_pide_follow_cero(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    dotenv = tmp_path / ".env"
    dotenv.write_text("POSTGRES_PASSWORD=reviews\n", encoding="utf-8")
    monkeypatch.setenv("STACK_DOTENV", str(dotenv))
    monkeypatch.delenv("STACK_ENV_FILE", raising=False)
    line = f"{_LINE}reviews-worker-1 postgresql://reviews:reviews@db/reviews\n"
    listed = json.dumps(
        [
            {
                "Id": "abc",
                "Names": ["/reviews-worker-1"],
                "State": "running",
                "Created": 1,
                "Labels": {
                    "com.docker.compose.project": "reviews",
                    "com.docker.compose.service": "worker",
                },
            }
        ]
    ).encode()
    body = b'{"Config":{"Labels":{"com.docker.compose.project":"reviews"}}}'
    seen: list[bytes] = []
    sock = _script(
        [
            b"HTTP/1.0 200 OK\r\n\r\n" + body,
            b"HTTP/1.0 200 OK\r\n\r\n" + listed,
            b"HTTP/1.0 200 OK\r\n\r\n" + _frame(1, line),
        ],
        seen,
    )
    try:
        report = read_logs(str(sock), "worker", tail=20, timeout=2)
    finally:
        sock.unlink(missing_ok=True)
    assert b"follow=0" in seen[-1]
    assert b"tail=20" in seen[-1]
    assert b"/containers/abc/logs" in seen[-1]
    assert report.container == "reviews-worker-1"
    assert report.truncated is False
    assert report.lines[0].text == "reviews-worker-1 postgresql://•••:•••@db/•••"
    with pytest.raises(RestartRefused):
        read_logs("/tmp/no-hace-falta.sock", "postgres", tail=1)


def test_sin_entorno_legible_no_devuelve_el_log(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("STACK_DOTENV", str(tmp_path / "ausente.env"))
    monkeypatch.delenv("STACK_ENV_FILE", raising=False)
    with pytest.raises(DockerUnreadable, match="entorno"):
        read_logs("/tmp/no-se-abre.sock", "worker", tail=1)

    monkeypatch.delenv("STACK_DOTENV", raising=False)
    with pytest.raises(DockerUnreadable, match="entorno"):
        read_logs("/tmp/no-se-abre.sock", "worker", tail=1)


def test_la_ruta_no_habla_con_el_demonio_si_el_nombre_no_esta() -> None:
    called: list[str] = []

    def reader(service: str, tail: int) -> ContainerLogReport:
        called.append(service)
        return ContainerLogReport(
            service=service, container="c", at="2026-12-07T09:12:03.410Z", truncated=False, lines=[]
        )

    client = TestClient(create_app(log_reader=reader))
    assert client.get("/stack/postgres/logs").status_code == 404
    assert client.get("/stack/worker/logs?tail=0").status_code == 422
    assert client.get("/stack/worker/logs?tail=5001").status_code == 422
    ok = client.get("/stack/worker/logs")
    assert called == ["worker"]
    assert ok.status_code == 200
    assert ok.json()["container"] == "c"


def test_api_logs_es_del_operador_y_no_llama_fuera_de_la_lista() -> None:
    client = TestClient(app)
    assert client.get("/api/stack/worker/logs").status_code == 401
    lector = client.get("/api/stack/worker/logs", headers={"X-Panel-Session": sesion_id("leo")})
    assert lector.status_code == 403
    asked: list[tuple[str, int]] = []

    def reader(service: str, tail: int) -> ContainerLogReport:
        asked.append((service, tail))
        return ContainerLogReport(
            service=service,
            container="reviews-worker-1",
            at="2026-12-07T09:12:03.410Z",
            truncated=True,
            lines=[],
        )

    app.state.stack_container_log = reader
    try:
        ok = client.get("/api/stack/worker/logs?tail=10", headers={"X-Panel-Session": sesion_id()})
        refused = client.get("/api/stack/postgres/logs", headers={"X-Panel-Session": sesion_id()})
    finally:
        del app.state.stack_container_log
    assert ok.status_code == 200
    assert ok.json()["truncated"] is True
    assert ok.json()["service"] == "worker"
    assert asked == [("worker", 10)]
    assert refused.status_code == 404


def test_ask_container_log_sin_proceso_es_502(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(RestartFailed) as missing:
        ask_container_log("", "worker", tail=1)
    assert missing.value.status_code == 502
    with pytest.raises(RestartFailed) as refused:
        ask_container_log("http://stack-status", "postgres", tail=1)
    assert refused.value.status_code == 404

    def broken(self: httpx.Client, url: str, params: object = None) -> httpx.Response:
        del self, url, params
        raise httpx.ConnectError("no")

    monkeypatch.setattr(httpx.Client, "get", broken)
    with pytest.raises(RestartFailed) as down:
        ask_container_log("http://stack-status:8097", "worker", tail=1)
    assert down.value.status_code == 502


def test_el_cliente_de_web_espera_quince_segundos(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[float | None] = []
    real = httpx.Client

    def handler(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(
            200,
            json={
                "service": "worker",
                "container": "reviews-worker-1",
                "at": "2026-12-07T09:12:03.410Z",
                "truncated": False,
                "lines": [],
            },
        )

    def wrapped(*args: object, **kwargs: object) -> httpx.Client:
        timeout = kwargs.get("timeout")
        seen.append(timeout if isinstance(timeout, (int, float)) else None)
        kwargs["transport"] = httpx.MockTransport(handler)
        return real(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(httpx, "Client", wrapped)
    report = ask_container_log("http://stack-status", "worker", tail=3)
    assert report.service == "worker"
    assert seen == [15.0]


def _serve(payload: bytes) -> Path:
    path = Path(f"/tmp/ar-log-uno-{os.getpid()}.sock")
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


def _script(payloads: list[bytes], seen: list[bytes]) -> Path:
    path = Path(f"/tmp/ar-log-script-{os.getpid()}.sock")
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
