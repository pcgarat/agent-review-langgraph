"""URL de clonado por `https` según el VCS (`VCS_PROVIDER`).

La comparten `claude-runner` (checkout de la skill) y `sandbox-runner` (workspace
de lectura y clon del fix). Sin token, la URL va sin credenciales: sirve para un
repo público, y en uno privado el `git fetch` falla con un error claro en vez de
mandar un usuario sin contraseña al host equivocado.

`repo` y los SHA que van a argv de git tienen forma cerrada (`require_repo`,
`require_sha`). Un valor que no casa no llega a `subprocess`.
"""

from __future__ import annotations

import os
import re
import tempfile
from urllib.parse import quote

# `owner/nombre`. Ni saltos de línea (inyectan claves en `.git/config`) ni
# segmentos de más: este sistema clona GitHub y Bitbucket, los dos con dos partes.
_REPO = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
# Un SHA que empiece por `-` sería una opción de git. Solo hex, y de un largo
# que git acepta como abreviatura o como completo.
_SHA = re.compile(r"^[0-9a-f]{7,64}$")

_ASKPASS_PATH: str | None = None


class GitRefError(ValueError):
    """`repo` o SHA que no pueden llegar a argv de git."""


def require_repo(repo: str) -> str:
    """`owner/nombre`. Cualquier otra cosa no se interpola en una URL ni en git."""
    cleaned = repo.strip()
    if _REPO.fullmatch(cleaned) is None:
        raise GitRefError("repo no tiene forma owner/nombre")
    return cleaned


def require_sha(sha: str, *, required: bool = True) -> str:
    """Hex de 7 a 64 caracteres. Vacío solo si `required` es falso."""
    cleaned = sha.strip()
    if not cleaned:
        if required:
            raise GitRefError("el SHA esta vacio")
        return ""
    if _SHA.fullmatch(cleaned.lower()) is None:
        raise GitRefError("el SHA no es hexadecimal de 7 a 64 caracteres")
    return cleaned


def clone_url(repo: str, token: str, *, provider: str = "twg") -> str:
    """`repo` es `owner/name` (GitHub) o `workspace/repo` (Bitbucket).

    El token va en la URL. Quien deje esa URL en un remoto la escribe en
    `.git/config`: el clon de lectura usa `clone_remote` y no esta función.
    """
    repo = require_repo(repo)
    token = quote(token.strip(), safe="")
    if provider == "github":
        if not token:
            return f"https://github.com/{repo}.git"
        # `x-access-token` es el usuario que GitHub acepta para un token.
        return f"https://x-access-token:{token}@github.com/{repo}.git"
    if not token:
        return f"https://bitbucket.org/{repo}.git"
    # `x-token-auth` es el usuario que Bitbucket acepta para un access token.
    return f"https://x-token-auth:{token}@bitbucket.org/{repo}.git"


def clone_remote(repo: str, token: str, *, provider: str = "twg") -> str:
    """URL de `remote add` sin el secreto.

    Con token, el usuario del proveedor va en la URL (`x-access-token` o
    `x-token-auth`) y la contraseña la pide git por `GIT_ASKPASS`. Sin token,
    la URL es la pública: un `fetch` anónimo no se queda esperando contraseña.
    """
    repo = require_repo(repo)
    if provider == "github":
        host = "github.com"
        user = "x-access-token@" if token.strip() else ""
    else:
        host = "bitbucket.org"
        user = "x-token-auth@" if token.strip() else ""
    return f"https://{user}{host}/{repo}.git"


def credential_env(token: str) -> dict[str, str]:
    """Entorno para que git pida la contraseña sin escribirla en `.git/config`.

    Vacío si no hay token: el `fetch` anónimo no hereda un askpass. El script
    no contiene el secreto; lo lee de `REVIEWS_GIT_TOKEN` en el hijo. Un helper
    de credenciales vacío evita que git guarde la contraseña en el clon.
    """
    secret = token.strip()
    if not secret:
        return {}
    return {
        "GIT_ASKPASS": _askpass_path(),
        "GIT_TERMINAL_PROMPT": "0",
        "REVIEWS_GIT_TOKEN": secret,
        "GIT_CONFIG_COUNT": "1",
        "GIT_CONFIG_KEY_0": "credential.helper",
        "GIT_CONFIG_VALUE_0": "",
    }


def _askpass_path() -> str:
    global _ASKPASS_PATH
    if _ASKPASS_PATH is not None and os.path.isfile(_ASKPASS_PATH):
        return _ASKPASS_PATH
    fd, path = tempfile.mkstemp(prefix="reviews-git-askpass-", suffix=".sh")
    try:
        os.write(fd, b"#!/bin/sh\nprintf '%s\\n' \"$REVIEWS_GIT_TOKEN\"\n")
    finally:
        os.close(fd)
    os.chmod(path, 0o700)
    _ASKPASS_PATH = path
    return path
