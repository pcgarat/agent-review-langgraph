"""Traduce la lista de Docker a lo que puede ver el panel.

El panel no recibe el JSON de Docker: ni el comando, ni los montajes, ni las
variables. Solo el servicio de Compose, el estado y, si lo hay, la salud y el
código de salida.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Literal

from pydantic import BaseModel, Field

_HEALTH = re.compile(r"\((?:health: )?(healthy|unhealthy|starting)\)")
_EXITED = re.compile(r"^Exited \((\d+)\)")
# Un servicio con varias réplicas enseña la que más importa: en marcha gana a
# parada, y entre iguales gana la más nueva.
_RANK = {
    "running": 0,
    "restarting": 1,
    "paused": 2,
    "created": 3,
    "removing": 4,
    "exited": 5,
    "dead": 6,
}


class ContainerView(BaseModel):
    name: str
    state: str
    health: str = ""
    exit_code: int | None = None


class StackReport(BaseModel):
    available: bool
    services: list[ContainerView] = Field(default_factory=list)


class ContainerLogLine(BaseModel):
    at: str
    stream: Literal["stdout", "stderr"]
    text: str


class ContainerLogReport(BaseModel):
    service: str
    container: str
    at: str
    truncated: bool
    lines: list[ContainerLogLine] = Field(default_factory=list)


# Los que vuelven solos. No están el panel, los datos, el gateway ni el de un solo uso
# (ADR-0052). `stack-status` tampoco: reiniciarse a sí mismo cortaría la petición.
RESTARTABLE_SERVICES = frozenset(
    {
        "api",
        "worker",
        "fix-worker",
        "eval-worker",
        "sandbox-runner",
        "claude-runner",
        "analista",
        "juez",
        "teams-bot",
    }
)
# Mismo conjunto hoy, otro nombre: leer el log no es reiniciar (ADR-0060).
LOGGABLE_SERVICES = RESTARTABLE_SERVICES


class DockerUnreadable(Exception):
    """El socket no responde o este proceso no es un servicio de Compose."""


class ContainerMissing(Exception):
    """Ese servicio no tiene contenedor en este proyecto."""


class RestartRefused(Exception):
    """El nombre no está en la lista de los que se pueden reiniciar."""


def parse_status(status: str) -> tuple[str, int | None]:
    """Salud y código de salida a partir del texto de `docker ps`."""
    health_match = _HEALTH.search(status)
    health = health_match.group(1) if health_match else ""
    exit_match = _EXITED.search(status)
    exit_code = int(exit_match.group(1)) if exit_match else None
    return health, exit_code


def _labels(item: Mapping[str, object]) -> dict[str, str]:
    raw = item.get("Labels")
    if not isinstance(raw, dict):
        return {}
    return {str(key): str(value) for key, value in raw.items()}


def _created(item: Mapping[str, object]) -> int:
    raw = item.get("Created")
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return 0
    return int(raw)


def choose_container(
    containers: Sequence[Mapping[str, object]], *, project: str, service: str
) -> Mapping[str, object] | None:
    """El contenedor que pinta el panel: en marcha gana a parado, y si no el más nuevo."""
    matches = [
        item
        for item in containers
        if _labels(item).get("com.docker.compose.project") == project
        and _labels(item).get("com.docker.compose.service") == service
    ]
    if not matches:
        return None
    return min(matches, key=lambda item: (_RANK.get(str(item.get("State")), 9), -_created(item)))


def views_from(containers: Sequence[Mapping[str, object]], *, project: str) -> list[ContainerView]:
    """Un contenedor por servicio de `project`. El resto del demonio no sale."""
    names: set[str] = set()
    for item in containers:
        labels = _labels(item)
        if labels.get("com.docker.compose.project") != project:
            continue
        name = labels.get("com.docker.compose.service", "")
        if name != "":
            names.add(name)
    views: list[ContainerView] = []
    for name in names:
        chosen = choose_container(containers, project=project, service=name)
        if chosen is None:
            continue
        health, exit_code = parse_status(str(chosen.get("Status") or ""))
        views.append(
            ContainerView(
                name=name,
                state=str(chosen.get("State") or ""),
                health=health,
                exit_code=exit_code,
            )
        )
    views.sort(key=lambda view: view.name)
    return views
