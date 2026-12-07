"""Qué contenedor arrancó cuándo y cuál tiene el entorno desfasado (ADR-0059).

`web` cruza la hora de arranque con el historial de los diales. Aquí solo se
mira Docker y Compose. Un valor nunca sale de este módulo: se devuelve el nombre
de la variable que ya no coincide.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote

from pydantic import BaseModel, Field

from agent_review.stack_file import read_file
from agent_review.stack_status.docker import _project_containers, http_get
from agent_review.stack_status.report import ContainerMissing, DockerUnreadable, choose_container

PROFILE = "stack"

# Docker da nanosegundos; `fromisoformat` acepta hasta microsegundos.
_FRACTION = re.compile(r"\.(\d{6})\d*")


class ServicePending(BaseModel):
    name: str
    started_at: str
    env: list[str] = Field(default_factory=list)


class PendingReport(BaseModel):
    available: bool
    services: list[ServicePending] = Field(default_factory=list)


def parse_started(raw: object) -> datetime | None:
    """`State.StartedAt` de Docker. `None` si nunca arrancó o no se entiende."""
    if not isinstance(raw, str) or raw == "" or raw.startswith("0001-"):
        return None
    text = _FRACTION.sub(r".\1", raw.strip()).replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)


def expected_environment(config: Mapping[str, object]) -> dict[str, dict[str, str]]:
    """Entorno que daría Compose hoy a cada servicio del perfil `stack`.

    Una variable sin valor (`KEY:` o `null`) no se compara: Compose no la fija.
    Si `config` deja un `env_file` sin fundir, se lee aquí, por debajo de
    `environment`, como hace Compose. `compose config` escribe cada `$` de un
    valor como `$$` para que su salida se pueda volver a leer; el contenedor
    tiene el `$` solo, así que se deshace antes de comparar.
    """
    services = config.get("services")
    if not isinstance(services, Mapping):
        return {}
    found: dict[str, dict[str, str]] = {}
    for name, spec in services.items():
        if not isinstance(spec, Mapping):
            continue
        profiles = spec.get("profiles")
        if not (isinstance(profiles, list) and PROFILE in profiles):
            continue
        env: dict[str, str] = {}
        for item in _env_files(spec.get("env_file")):
            env.update(read_file(Path(item)))
        raw = spec.get("environment")
        if isinstance(raw, Mapping):
            for key, value in raw.items():
                if value is not None:
                    env[str(key)] = _unescape(str(value))
        elif isinstance(raw, list):
            for entry in raw:
                key, sep, value = str(entry).partition("=")
                if sep:
                    env[key] = _unescape(value)
        found[str(name)] = env
    return found


def _unescape(value: str) -> str:
    """Deshace el `$$` con el que `compose config` escapa un `$` literal."""
    return value.replace("$$", "$")


def _env_files(raw: object) -> list[str]:
    items = raw if isinstance(raw, list) else [raw] if raw else []
    paths: list[str] = []
    for item in items:
        if isinstance(item, str):
            paths.append(item)
        elif isinstance(item, Mapping) and isinstance(item.get("path"), str):
            paths.append(str(item["path"]))
    return paths


def drifted(expected: Mapping[str, str], actual: Sequence[str]) -> list[str]:
    """Nombres de las variables cuyo valor en el contenedor no es el esperado."""
    current: dict[str, str] = {}
    for entry in actual:
        key, _, value = entry.partition("=")
        current[key] = value
    return sorted(key for key, value in expected.items() if current.get(key, "") != value)


Inspector = Callable[[str], Mapping[str, object]]


def inspect_container(sock_path: str, container_id: str) -> Mapping[str, object]:
    try:
        body = json.loads(http_get(sock_path, f"/containers/{quote(container_id, safe='')}/json"))
    except json.JSONDecodeError as exc:
        raise DockerUnreadable("docker devolvió un JSON ilegible") from exc
    if not isinstance(body, dict):
        raise DockerUnreadable("docker no devolvió el contenedor")
    return body


def pending_from(
    project: str,
    containers: Sequence[Mapping[str, object]],
    expected: Mapping[str, Mapping[str, str]],
    inspect: Inspector,
) -> list[ServicePending]:
    """Un registro por servicio en marcha del proyecto. Los parados no cuentan:
    `compose up` los crea con lo de hoy."""
    names = sorted(
        {
            str(labels.get("com.docker.compose.service"))
            for item in containers
            if isinstance(labels := item.get("Labels"), dict)
            and labels.get("com.docker.compose.project") == project
            and labels.get("com.docker.compose.service")
        }
    )
    found: list[ServicePending] = []
    for name in names:
        chosen = choose_container(containers, project=project, service=name)
        if chosen is None or chosen.get("State") != "running":
            continue
        raw_id = chosen.get("Id")
        if not isinstance(raw_id, str) or raw_id == "":
            continue
        try:
            info = inspect(raw_id)
        except ContainerMissing:
            continue
        state = info.get("State")
        started = parse_started(state.get("StartedAt") if isinstance(state, Mapping) else None)
        if started is None:
            continue
        env: list[str] = []
        if name in expected:
            config = info.get("Config")
            actual = config.get("Env") if isinstance(config, Mapping) else None
            env = drifted(expected[name], actual if isinstance(actual, list) else [])
        found.append(ServicePending(name=name, started_at=started.isoformat(), env=env))
    return found


def read_pending(sock_path: str, config: Mapping[str, object]) -> list[ServicePending]:
    project, containers = _project_containers(sock_path)
    return pending_from(
        project,
        containers,
        expected_environment(config),
        lambda container_id: inspect_container(sock_path, container_id),
    )
