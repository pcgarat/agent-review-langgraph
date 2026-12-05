"""Fichero que sustituye a `TWG_BBC_TOKEN` sin recrear el proceso (047).

Lo escribe el panel y lo leen el worker y `claude-runner` en cada uso. Sin
fichero, o con la ruta vacía, vale el entorno. El valor no se registra.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Callable
from pathlib import Path
from urllib.parse import quote

import httpx

logger = logging.getLogger(__name__)

_BITBUCKET = "https://api.bitbucket.org/2.0/repositories"
HttpGet = Callable[[str, dict[str, str]], int]


class BitbucketRejected(Exception):
    """El repositorio no aceptó el token. El mensaje no lo incluye."""


class BitbucketUnavailable(Exception):
    """No se pudo completar la prueba. El mensaje no incluye el token."""


def read_token(path: str) -> str | None:
    """Token del fichero, o `None` si no hay sustitución usable."""
    text = path.strip()
    if not text:
        return None
    try:
        raw = Path(text).read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except OSError:
        logger.warning("No se pudo leer el token de twg sustituido")
        return None
    token = raw.strip()
    if not token or any(char.isspace() for char in token):
        if token:
            logger.warning("El token de twg sustituido no es una sola linea")
        return None
    return token


def write_token(path: Path, token: str) -> None:
    """Guarda una línea con modo `0600`. Un token vacío o con espacios no se escribe."""
    cleaned = token.strip()
    if not cleaned or any(char.isspace() for char in cleaned):
        raise ValueError("el token esta vacio")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, cleaned.encode())
    finally:
        os.close(fd)
    os.chmod(temporary, 0o600)
    os.replace(temporary, path)
    os.chmod(path, 0o600)


def clear_token(path: Path) -> None:
    """Borra la sustitución. Si no había fichero, no hace nada."""
    try:
        path.unlink()
    except FileNotFoundError:
        return
    except OSError:
        logger.warning("No se pudo retirar el token de twg sustituido")
        raise


def probe_bitbucket(
    *,
    workspace: str,
    repo: str,
    token: str,
    user: str,
    get: HttpGet | None = None,
) -> None:
    """`GET` del repositorio. Bearer y, si hace falta, Basic con el usuario.

    Es la prueba de `probar_bitbucket` cuando no hay CLI. Un rechazo o una
    caída no arrastran el token en el mensaje.
    """
    space = workspace.strip()
    name = repo.strip()
    if not space or not name:
        raise BitbucketRejected("Falta el espacio o el repositorio")
    url = f"{_BITBUCKET}/{quote(space, safe='')}/{quote(name, safe='')}"
    request = get or _http_status
    status = request(url, {"Authorization": f"Bearer {token}"})
    if status == 401 and user.strip():
        import base64

        basic = base64.b64encode(f"{user.strip()}:{token}".encode()).decode()
        status = request(url, {"Authorization": f"Basic {basic}"})
    if status == 200:
        return
    if status >= 500:
        raise BitbucketUnavailable("Bitbucket no respondio")
    raise BitbucketRejected("Bitbucket rechazo el token")


def _http_status(url: str, headers: dict[str, str]) -> int:
    try:
        response = httpx.get(url, headers=headers, timeout=20.0, follow_redirects=False)
    except httpx.HTTPError as exc:
        raise BitbucketUnavailable("No se pudo hablar con Bitbucket") from exc
    return response.status_code
