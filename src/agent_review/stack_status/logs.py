"""Vuelca el log de un contenedor de este proyecto y lo redacta antes de salir.

La ruta pública es `GET /stack/{service}/logs`. `GET /containers/{id}/logs`
es solo la llamada al demonio.
"""

from __future__ import annotations

import os
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal
from urllib.parse import quote

from agent_review.stack_file import read_file
from agent_review.stack_launch import Redactor, secret_values
from agent_review.stack_status.docker import (
    LOG_MAX_BYTES,
    LOG_TIMEOUT_S,
    _project_containers,
    http_get_limited,
)
from agent_review.stack_status.report import (
    LOGGABLE_SERVICES,
    ContainerLogLine,
    ContainerLogReport,
    ContainerMissing,
    DockerUnreadable,
    RestartRefused,
    choose_container,
)

_HEADER = 8
_STAMP = re.compile(r"^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(?:\.(\d+))?Z (.*)$")
_STREAM: dict[int, Literal["stdout", "stderr"]] = {1: "stdout", 2: "stderr"}


def parse_frame(buf: bytes, offset: int = 0) -> tuple[int, bytes, int] | None:
    """Una trama completa de Docker: `(stream, payload, siguiente)`.

    None si a partir de `offset` no hay cabecera válida o el payload no cabe.
    Quien parte una trama entre dos lecturas vuelve a llamar con el resto.
    """
    if offset < 0 or offset + _HEADER > len(buf):
        return None
    stream = buf[offset]
    if stream > 2 or buf[offset + 1 : offset + 4] != b"\x00\x00\x00":
        return None
    size = int.from_bytes(buf[offset + 4 : offset + _HEADER], "big")
    if size > LOG_MAX_BYTES:
        return None
    end = offset + _HEADER + size
    if end > len(buf):
        return None
    return stream, buf[offset + _HEADER : end], end


def parse_time(stamp: str, fraction: str) -> str:
    """Nanosegundos de Docker a ISO-8601 con milisegundos."""
    millis = (fraction + "000")[:3]
    return f"{stamp}.{millis}Z"


def log_lines(body: bytes, *, truncated: bool) -> list[ContainerLogLine]:
    """Separa stdout y stderr. Sin trama, el cuerpo es texto de TTY.

    Si el corte dejó el principio a mitad de cabecera, descarta hasta la
    primera trama completa. Si no hay ninguna, lo trata como texto. La trama
    final incompleta no entra.
    """
    start = _first_frame(body, truncated=truncated)
    if start is None:
        return _text_lines(body, "stdout")
    lines: list[ContainerLogLine] = []
    offset = start
    while True:
        frame = parse_frame(body, offset)
        if frame is None:
            break
        stream, payload, offset = frame
        name = _STREAM.get(stream)
        if name is None:
            continue
        lines.extend(_text_lines(payload, name))
    return lines


def read_logs(
    sock_path: str,
    service: str,
    *,
    tail: int,
    max_bytes: int = LOG_MAX_BYTES,
    timeout: float = LOG_TIMEOUT_S,
) -> ContainerLogReport:
    """Las últimas `tail` líneas del contenedor que enseña la fila, ya redactadas."""
    if service not in LOGGABLE_SERVICES:
        raise RestartRefused(service)
    redactor = _secrets()
    project, items = _project_containers(sock_path)
    chosen = choose_container(items, project=project, service=service)
    if chosen is None:
        raise ContainerMissing(service)
    raw_id = chosen.get("Id")
    if not isinstance(raw_id, str) or raw_id == "":
        raise DockerUnreadable("docker no devolvió el contenedor")
    container = _container_name(chosen)
    path = (
        f"/containers/{quote(raw_id, safe='')}/logs"
        "?stdout=1&stderr=1&timestamps=1&follow=0"
        f"&tail={tail}"
    )
    body, truncated = http_get_limited(sock_path, path, timeout=timeout, max_bytes=max_bytes)
    keep = (container, service, project)
    lines = [
        line.model_copy(update={"text": redactor.mask(line.text, keep)})
        for line in log_lines(body, truncated=truncated)
    ]
    return ContainerLogReport(
        service=service,
        container=container,
        at=_now(),
        truncated=truncated,
        lines=lines,
    )


def _first_frame(body: bytes, *, truncated: bool) -> int | None:
    """Primera trama de stdout o stderr.

    Con el cuerpo cortado, stdin no ancla: quitar el primer byte de una
    cabecera real deja un stream 0 cuyo tamaño cabe en la ventana y, si se
    acepta, el resto del volcado se tira.
    """
    if _anchors(body, 0, stdin=not truncated):
        return 0
    if not truncated:
        return None
    last = len(body) - _HEADER
    for offset in range(1, last + 1):
        if _anchors(body, offset, stdin=False):
            return offset
    return None


def _anchors(body: bytes, offset: int, *, stdin: bool) -> bool:
    frame = parse_frame(body, offset)
    if frame is None:
        return False
    return stdin or frame[0] != 0


def _text_lines(payload: bytes, stream: Literal["stdout", "stderr"]) -> list[ContainerLogLine]:
    if payload == b"":
        return []
    parts = payload.split(b"\n")
    if parts[-1] == b"":
        parts.pop()
    lines: list[ContainerLogLine] = []
    for part in parts:
        text = part.decode("utf-8", errors="replace")
        matched = _STAMP.match(text)
        if matched is None:
            lines.append(ContainerLogLine(at="", stream=stream, text=text))
            continue
        stamp, fraction, message = matched.groups()
        lines.append(
            ContainerLogLine(at=parse_time(stamp, fraction or ""), stream=stream, text=message)
        )
    return lines


def _container_name(item: object) -> str:
    if not isinstance(item, dict):
        return ""
    names = item.get("Names")
    if isinstance(names, list) and names and isinstance(names[0], str):
        return names[0].removeprefix("/")
    return ""


def _secrets() -> Redactor:
    """Secretos de los dos ficheros. Sin un fichero legible, no hay volcado.

    Una ruta puesta que no es un fichero, o las dos vacías, no se salta: si
    no, el log saldría en claro con un 200.
    """
    values: dict[str, str] = {}
    configured = False
    for key in ("STACK_DOTENV", "STACK_ENV_FILE"):
        raw = os.environ.get(key, "").strip()
        if raw == "":
            continue
        configured = True
        path = Path(raw)
        if not path.is_file():
            raise DockerUnreadable("no se pudo leer el entorno")
        try:
            values.update(read_file(path))
        except (OSError, UnicodeDecodeError) as exc:
            raise DockerUnreadable("no se pudo leer el entorno") from exc
    if not configured:
        raise DockerUnreadable("no se pudo leer el entorno")
    return Redactor.from_values(secret_values(values))


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")
