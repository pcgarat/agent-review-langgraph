"""Arranca el perfil `stack` con un argv fijo.

Lo ejecuta `stack-status`, no `web`. El directorio y los ficheros salen del
entorno del propio proceso, que Compose fija. No hay shell y no se acepta
una orden del navegador.

Dos cosas que no son obvias:

- Compose interpola con el entorno del proceso por encima de `--env-file`.
  Por eso corre con un entorno mínimo (:func:`compose_env`): si heredara el
  `ENVIRONMENT` de `stack-status`, el valor de `data/stack.env` no llegaría a
  los servicios que lo interpolan. `PWD` se fija al directorio del proyecto:
  el Compose lo usa en los bind y dentro del contenedor no existe.
- `up` nombra solo los servicios del perfil (:func:`profile_services`). Sin
  nombres, Compose reconciliaría también el plano de control y podría
  recrear `stack-status`, que es quien está ejecutando la orden.
"""

from __future__ import annotations

import json
import logging
import os
import shlex
import subprocess
from collections.abc import Mapping, Sequence

logger = logging.getLogger(__name__)

_TIMEOUT_S = 300.0
PROFILE = "stack"

# Lo único del entorno de `stack-status` que necesita el cliente de Docker.
_KEEP = ("PATH", "HOME", "LANG", "LC_ALL", "TZ")
_KEEP_PREFIX = "DOCKER_"


class StackLaunchError(Exception):
    """Compose no arrancó el perfil. El mensaje no lleva secretos ni el stderr."""


def base_argv(*, compose: str, directory: str, dotenv: str, stack_file: str) -> list[str]:
    argv = shlex.split(compose)
    if not argv:
        raise StackLaunchError("no hay orden de compose")
    argv.append("--project-directory")
    argv.append(directory)
    if dotenv:
        argv.extend(("--env-file", dotenv))
    argv.extend(("--env-file", stack_file, "--profile", PROFILE))
    return argv


def compose_argv(
    *, compose: str, directory: str, dotenv: str, stack_file: str, services: Sequence[str]
) -> list[str]:
    if not services:
        raise StackLaunchError("el perfil no tiene servicios")
    base = base_argv(compose=compose, directory=directory, dotenv=dotenv, stack_file=stack_file)
    return [*base, "up", "-d", "--no-build", *services]


def compose_env(environ: Mapping[str, str], directory: str) -> dict[str, str]:
    """Entorno mínimo para Compose: sin las claves que debe dar `data/stack.env`."""
    env = {
        key: value for key, value in environ.items() if key in _KEEP or key.startswith(_KEEP_PREFIX)
    }
    env["PWD"] = directory
    return env


def profile_services(config: Mapping[str, object]) -> list[str]:
    """Los servicios de `config --format json` que están en el perfil, en orden de nombre."""
    services = config.get("services")
    if not isinstance(services, Mapping):
        return []
    found: list[str] = []
    for name, spec in services.items():
        profiles = spec.get("profiles") if isinstance(spec, Mapping) else None
        if isinstance(profiles, list) and PROFILE in profiles:
            found.append(str(name))
    return sorted(found)


def _run(argv: list[str], *, cwd: str, env: Mapping[str, str]) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            argv,
            cwd=cwd,
            env=dict(env),
            capture_output=True,
            text=True,
            timeout=_TIMEOUT_S,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        logger.warning("no se pudo arrancar el perfil stack: %s", type(exc).__name__)
        raise StackLaunchError("no se pudo arrancar") from exc


def launch_profile(
    *,
    compose: str | None = None,
    directory: str | None = None,
    dotenv: str | None = None,
    stack_file: str | None = None,
) -> None:
    """`docker compose --profile stack up -d --no-build <servicios del perfil>`."""
    compose_cmd = (compose if compose is not None else os.environ.get("STACK_COMPOSE", "")).strip()
    project = (
        directory if directory is not None else os.environ.get("STACK_COMPOSE_DIR", "")
    ).strip()
    env_file = (dotenv if dotenv is not None else os.environ.get("STACK_DOTENV", "")).strip()
    stack = (stack_file if stack_file is not None else os.environ.get("STACK_ENV_FILE", "")).strip()
    if compose_cmd == "":
        compose_cmd = "docker compose"
    if project == "" or stack == "":
        raise StackLaunchError("este proceso no tiene el directorio del proyecto")
    env = compose_env(os.environ, project)
    base = base_argv(compose=compose_cmd, directory=project, dotenv=env_file, stack_file=stack)
    config = _run([*base, "config", "--format", "json"], cwd=project, env=env)
    if config.returncode != 0:
        logger.warning("compose config del perfil stack salió con %s", config.returncode)
        raise StackLaunchError("no se pudo leer el Compose")
    try:
        services = profile_services(json.loads(config.stdout))
    except (json.JSONDecodeError, AttributeError) as exc:
        raise StackLaunchError("no se pudo leer el Compose") from exc
    argv = compose_argv(
        compose=compose_cmd,
        directory=project,
        dotenv=env_file,
        stack_file=stack,
        services=services,
    )
    completed = _run(argv, cwd=project, env=env)
    if completed.returncode != 0:
        logger.warning("compose del perfil stack salió con %s", completed.returncode)
        raise StackLaunchError("no se pudo arrancar")
