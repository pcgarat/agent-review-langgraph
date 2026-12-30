"""Cliente de administración de la pasarela del analista (090 D2)."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx

from agent_review.analyst.model import AnalystError, Usage
from agent_review.analyst.ports import GatewayGrant

logger = logging.getLogger(__name__)


class HttpGatewayAdmin:
    """`GatewayAdmin` por HTTP. El token se lee en cada orden: lo crea el arranque."""

    def __init__(
        self,
        url: str,
        token_file: Path,
        *,
        client: httpx.Client | None = None,
        timeout_s: float = 10.0,
    ) -> None:
        self._url = url.rstrip("/")
        self._token_file = token_file
        # Sin proxies del entorno: es la red del stack y el token no debe salir de ella.
        self._client = client or httpx.Client(trust_env=False, timeout=timeout_s)

    def open(self, session_id: str, *, max_calls: int, ttl_s: float) -> GatewayGrant:
        body = {"id": session_id, "max_calls": max_calls, "ttl_s": ttl_s}
        response = self._send("POST", "/admin/sessions", body)
        key = _document(response).get("key")
        if not isinstance(key, str) or not key:
            raise AnalystError("la pasarela no devolvió una clave de sesión")
        return GatewayGrant(base_url=f"{self._url}/v1", key=key)

    def usage(self, session_id: str) -> Usage:
        """El gasto hasta ahora. Lanza si la pasarela no conoce la sesión: su clave ya
        no vale y no tiene sentido seguir."""
        return _usage(self._send("GET", _path(session_id)))

    def close(self, session_id: str) -> Usage:
        """Una sesión desconocida ya está cerrada: avisa y devuelve gasto cero.

        El gasto se perdió con el reinicio. Quien cierra se queda con el último que leyó.
        """
        response = self._send("DELETE", _path(session_id), allow_unknown=True)
        if response.status_code == 404:
            logger.warning("%s; su gasto se ha perdido", _reason(response))
            return Usage()
        return _usage(response)

    def _send(
        self,
        method: str,
        path: str,
        body: dict[str, Any] | None = None,
        *,
        allow_unknown: bool = False,
    ) -> httpx.Response:
        try:
            token = self._token_file.read_text(encoding="utf-8").strip()
        except (OSError, UnicodeDecodeError) as exc:
            raise AnalystError("no se puede leer el token de la pasarela") from exc
        if not token:
            raise AnalystError("el token de la pasarela está vacío")
        try:
            response = self._client.request(
                method,
                f"{self._url}{path}",
                json=body,
                headers={"Authorization": f"Bearer {token}"},
            )
        except httpx.HTTPError as exc:
            raise AnalystError(f"la pasarela no contesta ({type(exc).__name__})") from exc
        unknown = response.status_code == 404 and _code(response) == "session_unknown"
        if response.is_success or (allow_unknown and unknown):
            return response
        raise AnalystError(f"la pasarela respondió {response.status_code}: {_reason(response)}")


def _path(session_id: str) -> str:
    return f"/admin/sessions/{quote(session_id, safe='')}"


def _document(response: httpx.Response) -> dict[str, Any]:
    try:
        data = response.json()
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _error(response: httpx.Response) -> dict[str, Any]:
    error = _document(response).get("error")
    return error if isinstance(error, dict) else {}


def _code(response: httpx.Response) -> str:
    return str(_error(response).get("code") or "")


def _reason(response: httpx.Response) -> str:
    return str(_error(response).get("message") or "sin detalle")


def _usage(response: httpx.Response) -> Usage:
    data = _document(response)
    try:
        return Usage(
            calls=int(data["calls"]),
            prompt_tokens=int(data["prompt_tokens"]),
            completion_tokens=int(data["completion_tokens"]),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise AnalystError("la pasarela devolvió un gasto ilegible") from exc
