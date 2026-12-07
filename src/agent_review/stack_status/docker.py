"""Habla con el demonio por el socket y se queda con el proyecto de este proceso.

Lista con `GET`, reinicia con `POST .../restart` y lee el log con
`GET /containers/{id}/logs`. El cuerpo de Docker no sale de aquí.
"""

from __future__ import annotations

import json
import socket
import time
from collections.abc import Mapping
from urllib.parse import quote

from agent_review.stack_status.report import (
    RESTARTABLE_SERVICES,
    ContainerMissing,
    ContainerView,
    DockerUnreadable,
    RestartRefused,
    choose_container,
    views_from,
)

_SOCKET_TIMEOUT_S = 2.0
_RESTART_TIMEOUT_S = 40.0
LOG_TIMEOUT_S = 10.0
LOG_MAX_BYTES = 2 * 1024 * 1024
_OK = {200, 204}


def http_get(sock_path: str, path: str, *, timeout: float = _SOCKET_TIMEOUT_S) -> bytes:
    return http_exchange(sock_path, "GET", path, timeout=timeout)


def http_exchange(sock_path: str, method: str, path: str, *, timeout: float) -> bytes:
    lines = [f"{method} {path} HTTP/1.0", "Host: docker"]
    if method != "GET":
        lines.append("Content-Length: 0")
    request = ("\r\n".join(lines) + "\r\n\r\n").encode()
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.settimeout(timeout)
            sock.connect(sock_path)
            sock.sendall(request)
            chunks: list[bytes] = []
            while True:
                chunk = sock.recv(65536)
                if not chunk:
                    break
                chunks.append(chunk)
    except OSError as exc:
        raise DockerUnreadable("no se pudo leer Docker") from exc
    raw = b"".join(chunks)
    head, _, body = raw.partition(b"\r\n\r\n")
    status = head.split(b"\r\n", 1)[0]
    parts = status.split()
    if len(parts) < 2:
        raise DockerUnreadable("docker no respondió")
    try:
        code = int(parts[1])
    except ValueError as exc:
        raise DockerUnreadable("docker no respondió") from exc
    if code == 404:
        raise ContainerMissing("no está")
    if code not in _OK:
        raise DockerUnreadable("docker no respondió")
    return body


def http_get_limited(
    sock_path: str, path: str, *, timeout: float, max_bytes: int
) -> tuple[bytes, bool]:
    """Lee un `GET` hasta EOF y se queda con los últimos `max_bytes` del cuerpo.

    El plazo es global: se comprueba en cada `recv`, no solo al armar el socket.
    `truncated` es cierto si se tiró el principio del cuerpo.
    """
    if max_bytes < 1:
        raise ValueError("max_bytes")
    deadline = time.monotonic() + timeout
    request = f"GET {path} HTTP/1.0\r\nHost: docker\r\n\r\n".encode()
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            _arm(sock, deadline)
            sock.connect(sock_path)
            _arm(sock, deadline)
            sock.sendall(request)
            head, pending = _read_headers(sock, deadline)
            body, truncated = _body_window(sock, deadline, pending, max_bytes)
    except OSError as exc:
        raise DockerUnreadable("no se pudo leer Docker") from exc
    _raise_for_status(head)
    return body, truncated


def _arm(sock: socket.socket, deadline: float) -> None:
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise DockerUnreadable("no se pudo leer Docker")
    sock.settimeout(remaining)


def _read_headers(sock: socket.socket, deadline: float) -> tuple[bytes, bytes]:
    buf = bytearray()
    marker = b"\r\n\r\n"
    while marker not in buf:
        if len(buf) > 65536:
            raise DockerUnreadable("docker no respondió")
        _arm(sock, deadline)
        chunk = sock.recv(65536)
        if not chunk:
            break
        buf.extend(chunk)
    head, sep, rest = bytes(buf).partition(marker)
    if sep == b"":
        raise DockerUnreadable("docker no respondió")
    return head, rest


def _body_window(
    sock: socket.socket, deadline: float, pending: bytes, max_bytes: int
) -> tuple[bytes, bool]:
    window = bytearray(pending)
    truncated = len(window) > max_bytes
    if truncated:
        del window[: len(window) - max_bytes]
    while True:
        _arm(sock, deadline)
        try:
            chunk = sock.recv(65536)
        except TimeoutError as exc:
            raise DockerUnreadable("no se pudo leer Docker") from exc
        if not chunk:
            break
        window.extend(chunk)
        if len(window) > max_bytes:
            del window[: len(window) - max_bytes]
            truncated = True
    return bytes(window), truncated


def _raise_for_status(head: bytes) -> None:
    status = head.split(b"\r\n", 1)[0]
    parts = status.split()
    if len(parts) < 2:
        raise DockerUnreadable("docker no respondió")
    try:
        code = int(parts[1])
    except ValueError as exc:
        raise DockerUnreadable("docker no respondió") from exc
    if code == 404:
        raise ContainerMissing("no está")
    if code not in _OK:
        raise DockerUnreadable("docker no respondió")


def read_project(sock_path: str) -> list[ContainerView]:
    """Contenedores del mismo proyecto Compose que este proceso."""
    project, items = _project_containers(sock_path)
    return views_from(items, project=project)


def restart_service(sock_path: str, service: str) -> None:
    """Reinicia el contenedor que el panel enseña para ese servicio."""
    if service not in RESTARTABLE_SERVICES:
        raise RestartRefused(service)
    project, items = _project_containers(sock_path)
    chosen = choose_container(items, project=project, service=service)
    if chosen is None:
        raise ContainerMissing(service)
    raw = chosen.get("Id")
    if not isinstance(raw, str) or raw == "":
        raise DockerUnreadable("docker no devolvió el contenedor")
    http_exchange(
        sock_path,
        "POST",
        f"/containers/{quote(raw, safe='')}/restart?t=10",
        timeout=_RESTART_TIMEOUT_S,
    )


def _project_containers(sock_path: str) -> tuple[str, list[Mapping[str, object]]]:
    host = socket.gethostname()
    try:
        info = json.loads(
            http_exchange(
                sock_path,
                "GET",
                f"/containers/{quote(host, safe='')}/json",
                timeout=_SOCKET_TIMEOUT_S,
            )
        )
    except json.JSONDecodeError as exc:
        raise DockerUnreadable("docker devolvió un JSON ilegible") from exc
    except ContainerMissing as exc:
        raise DockerUnreadable("este proceso no es un servicio de Compose") from exc
    if not isinstance(info, dict):
        raise DockerUnreadable("docker no devolvió el contenedor")
    config = info.get("Config")
    labels = config.get("Labels") if isinstance(config, dict) else None
    project = ""
    if isinstance(labels, dict):
        raw = labels.get("com.docker.compose.project")
        project = raw if isinstance(raw, str) else ""
    if project == "":
        raise DockerUnreadable("este proceso no es un servicio de Compose")
    filters = quote(
        json.dumps({"label": [f"com.docker.compose.project={project}"]}, separators=(",", ":")),
        safe="",
    )
    try:
        listed = json.loads(
            http_exchange(
                sock_path,
                "GET",
                f"/containers/json?all=1&filters={filters}",
                timeout=_SOCKET_TIMEOUT_S,
            )
        )
    except json.JSONDecodeError as exc:
        raise DockerUnreadable("docker devolvió un JSON ilegible") from exc
    except ContainerMissing as exc:
        raise DockerUnreadable("docker no devolvió una lista") from exc
    if not isinstance(listed, list):
        raise DockerUnreadable("docker no devolvió una lista")
    return project, [item for item in listed if isinstance(item, Mapping)]
