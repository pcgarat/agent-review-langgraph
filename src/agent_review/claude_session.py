"""Fichero de sesión de Claude (025 S3, 037 D7).

Lo escriben el panel y `make up` y lo lee `claude-runner`. El worker no abre este
fichero: pregunta `GET /session`, que responde sí o no. El token no entra en Redis
ni en el aviso.

Sin caducidad por defecto (`CLAUDE_SESSION_TTL_S=0`): un token vale mientras una
llamada real con él funcione (`POST /session/check` del runner). Un TTL positivo
sigue siendo un techo.

Como orden, dentro del contenedor de `claude-runner` (el token, por stdin):

  python -m agent_review.claude_session write   # guarda el token de stdin
  python -m agent_review.claude_session check   # prueba el de stdin o, vacío, el guardado
"""

from __future__ import annotations

import json
import logging
import os
import sys
import time
from collections.abc import Sequence
from pathlib import Path

logger = logging.getLogger(__name__)

# Lo inyecta el runner en el hijo, a propósito. No está en la lista de
# herencia: el proceso padre no lo tiene en el entorno.
CHILD_TOKEN_ENV = "CLAUDE_CODE_OAUTH_TOKEN"


def write_session(path: Path, token: str, *, ttl_s: float, now: float | None = None) -> None:
    """Guarda el token con modo `0600`. No lo registra.

    `ttl_s` 0 no anota caducidad: el token vale hasta que una comprobación real
    lo rechace (037 D7). Positivo, es un techo.
    """
    if ttl_s < 0:
        raise ValueError("la caducidad de la sesion no puede ser negativa")
    if not token.strip():
        raise ValueError("el token esta vacio")
    path.parent.mkdir(parents=True, exist_ok=True)
    moment = time.time() if now is None else now
    data: dict[str, object] = {"token": token.strip()}
    if ttl_s > 0:
        data["expires_at"] = moment + ttl_s
    payload = json.dumps(data)
    temporary = path.with_name(path.name + ".tmp")
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, payload.encode())
    finally:
        os.close(fd)
    os.chmod(temporary, 0o600)
    os.replace(temporary, path)
    os.chmod(path, 0o600)


def session_active(path: Path, *, now: float | None = None) -> bool:
    """Sí si hay token y no ha pasado su techo, si lo tiene. Si no, lo retira."""
    data = _read(path)
    if data is None:
        return False
    moment = time.time() if now is None else now
    token = data.get("token")
    expires = data.get("expires_at")
    if not isinstance(token, str) or not token.strip():
        _unlink(path)
        return False
    if expires is None:
        return True
    if (
        isinstance(expires, bool)
        or not isinstance(expires, (int, float))
        or float(expires) <= moment
    ):
        _unlink(path)
        return False
    return True


def clear_session(path: Path, *, only_if: str | None = None) -> bool:
    """Retira la sesión: una comprobación real rechazó el token (037 D7).

    Con `only_if`, solo si el fichero sigue guardando ese token: quien comprobó
    un token viejo no borra el que se acaba de guardar. Devuelve si lo retiró.
    """
    if only_if is not None:
        data = _read(path)
        guardado = data.get("token") if data is not None else None
        if not isinstance(guardado, str) or guardado.strip() != only_if.strip():
            return False
    _unlink(path)
    return True


def load_token(path: Path, *, now: float | None = None) -> str | None:
    """Token vigente para el subproceso, o `None` si no hay sesión."""
    if not session_active(path, now=now):
        return None
    data = _read(path)
    if data is None:
        return None
    token = data.get("token")
    if not isinstance(token, str) or not token.strip():
        return None
    return token


def _read(path: Path) -> dict[str, object] | None:
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except OSError:
        logger.warning("No se pudo leer la sesion de Claude")
        return None
    try:
        data = json.loads(raw)
    except ValueError:
        _unlink(path)
        return None
    if not isinstance(data, dict):
        _unlink(path)
        return None
    return data


def _unlink(path: Path) -> None:
    try:
        path.unlink()
    except FileNotFoundError:
        return
    except OSError:
        logger.warning("No se pudo retirar la sesion de Claude caducada")


def _check_via_runner(token: str) -> dict[str, object]:
    """`POST /session/check` del runner de este mismo contenedor."""
    import httpx

    from agent_review.settings import get_settings

    settings = get_settings()
    headers = {}
    bearer = settings.claude_runner_token.strip()
    if bearer:
        headers["Authorization"] = f"Bearer {bearer}"
    body = {"token": token} if token else {}
    response = httpx.post(
        f"http://127.0.0.1:{settings.claude_runner_port}/session/check",
        json=body,
        headers=headers,
        timeout=180,
    )
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict):
        raise ValueError("el runner no devolvio un objeto")
    return payload


def main(argv: Sequence[str] | None = None) -> int:
    """`write` guarda el token de stdin; `check` lo prueba (o el guardado, si vacío).

    El token llega por stdin para que no quede en `ps` ni en el historial.
    `check` imprime `{"valid", "detail"}` y sale con 0 solo si vale.
    """
    args = list(sys.argv[1:] if argv is None else argv)
    if args not in (["write"], ["check"]):
        print("uso: python -m agent_review.claude_session write|check  (token por stdin)")
        return 2
    token = sys.stdin.read().strip()
    if args == ["write"]:
        from agent_review.settings import get_settings

        if not token:
            print("falta el token en stdin", file=sys.stderr)
            return 2
        settings = get_settings()
        write_session(
            Path(settings.claude_session_path), token, ttl_s=settings.claude_session_ttl_s
        )
        print("sesion de Claude guardada")
        return 0
    try:
        payload = _check_via_runner(token)
    except Exception as exc:  # noqa: BLE001 - se informa y se sale con error
        print(json.dumps({"valid": False, "detail": f"no se pudo preguntar al runner: {exc}"}))
        return 1
    print(json.dumps({"valid": bool(payload.get("valid")), "detail": payload.get("detail", "")}))
    return 0 if payload.get("valid") else 1


if __name__ == "__main__":
    sys.exit(main())
