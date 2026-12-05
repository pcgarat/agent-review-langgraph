"""Lee el demonio por el socket y se queda con el proyecto de este proceso.

`GET` nada más: listar e inspeccionarse. El cuerpo de Docker no sale de aquí.
"""

from __future__ import annotations

import json
import socket
from collections.abc import Mapping
from urllib.parse import quote

from agent_review.stack_status.report import ContainerView, DockerUnreadable, views_from

_SOCKET_TIMEOUT_S = 2.0


def http_get(sock_path: str, path: str, *, timeout: float = _SOCKET_TIMEOUT_S) -> bytes:
    request = f"GET {path} HTTP/1.0\r\nHost: docker\r\n\r\n".encode()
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
    if len(parts) < 2 or parts[1] != b"200":
        raise DockerUnreadable("docker no respondió 200")
    return body


def read_project(sock_path: str) -> list[ContainerView]:
    """Contenedores del mismo proyecto Compose que este proceso."""
    host = socket.gethostname()
    try:
        info = json.loads(http_get(sock_path, f"/containers/{quote(host, safe='')}/json"))
    except json.JSONDecodeError as exc:
        raise DockerUnreadable("docker devolvió un JSON ilegible") from exc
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
        listed = json.loads(http_get(sock_path, f"/containers/json?all=1&filters={filters}"))
    except json.JSONDecodeError as exc:
        raise DockerUnreadable("docker devolvió un JSON ilegible") from exc
    if not isinstance(listed, list):
        raise DockerUnreadable("docker no devolvió una lista")
    items = [item for item in listed if isinstance(item, Mapping)]
    return views_from(items, project=project)
