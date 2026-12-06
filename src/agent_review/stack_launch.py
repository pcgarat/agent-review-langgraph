"""Arranca el perfil `stack` con un argv fijo.

Lo ejecuta `stack-status`, no `web`. El directorio y los ficheros salen del
entorno del propio proceso, que Compose fija. No hay shell y no se acepta
una orden del navegador.
"""

from __future__ import annotations

import logging
import os
import shlex
import subprocess

logger = logging.getLogger(__name__)

_TIMEOUT_S = 300.0


class StackLaunchError(Exception):
    """Compose no arrancó el perfil. El mensaje no lleva secretos ni el stderr."""


def compose_argv(*, compose: str, directory: str, dotenv: str, stack_file: str) -> list[str]:
    argv = shlex.split(compose)
    if not argv:
        raise StackLaunchError("no hay orden de compose")
    argv.append("--project-directory")
    argv.append(directory)
    if dotenv:
        argv.extend(("--env-file", dotenv))
    argv.extend(("--env-file", stack_file, "--profile", "stack", "up", "-d", "--no-build"))
    return argv


def launch_profile(
    *,
    compose: str | None = None,
    directory: str | None = None,
    dotenv: str | None = None,
    stack_file: str | None = None,
) -> None:
    """`docker compose --profile stack up -d --no-build` sobre este repo."""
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
    argv = compose_argv(compose=compose_cmd, directory=project, dotenv=env_file, stack_file=stack)
    try:
        completed = subprocess.run(
            argv,
            cwd=project,
            capture_output=True,
            text=True,
            timeout=_TIMEOUT_S,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        logger.warning("no se pudo arrancar el perfil stack: %s", type(exc).__name__)
        raise StackLaunchError("no se pudo arrancar") from exc
    if completed.returncode != 0:
        logger.warning("compose del perfil stack salió con %s", completed.returncode)
        raise StackLaunchError("no se pudo arrancar")
