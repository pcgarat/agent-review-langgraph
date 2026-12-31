"""La pasarela del analista (090 D2): pone la clave del proveedor, cuenta y corta.

Claude recibe una clave de sesión que solo vale aquí. La del proveedor no sale de este
proceso, y el tope no depende de que Claude obedezca. Proxy propio porque LiteLLM sin
base de datos no crea claves, y sus topes son de gasto o de ritmo, no de llamadas.

El estado vive en memoria: si el proceso se reinicia, las claves dejan de valer. Es lo
que se quiere, porque falla cerrado. Por eso corre con **un solo proceso**.

Los cortes son `4xx` y nunca `429`: `is_transient` los da por permanentes y el grafo no
reintenta contra un tope.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import os
import secrets
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx
import uvicorn
from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from starlette.types import Receive, Scope, Send

from agent_review.analyst.config import load_config
from agent_review.analyst.model import Usage

logger = logging.getLogger(__name__)

PROVIDER_URL_ENV = "ANALYST_GATEWAY_PROVIDER_URL"
DEFAULT_PROVIDER_URL = "https://api.nan.builders/v1"
# Un diff grande con contexto cabe de sobra; más es un error o un abuso.
MAX_BODY_BYTES = 32 * 1024 * 1024
# Una línea SSE con `usage` ocupa menos de 1 KB. Más allá no se guarda para mirarla.
MAX_LINE_BYTES = 1024 * 1024
# `read` es el silencio entre trozos, no el total: un razonador sin streaming calla
# minutos. El total lo limita la caducidad de la sesión.
UPSTREAM_TIMEOUT = httpx.Timeout(connect=15, read=900, write=120, pool=30)

# Esperas ante un 429 del proveedor, cuyo cupo comparte todo el stack. Suman medio
# minuto: el cliente del grafo se va a los 60 s y repetiría una llamada aún en marcha.
BUSY_WAITS_S = (2.0, 4.0, 8.0, 16.0)

Sleep = Callable[[float], Awaitable[None]]


class Refused(Exception):
    """Un corte de la pasarela. El mensaje lo lee el cliente: nunca lleva un secreto."""

    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


class StreamCut(RuntimeError):
    """El stream se corta a medias. Se aborta la conexión para que no parezca completo."""


@dataclass
class Session:
    id: str
    max_calls: int
    expires_at: float
    usage: Usage = field(default_factory=Usage)
    closed: bool = False
    # Plazos de lo que está en vuelo. Cerrar los adelanta y corta.
    running: set[asyncio.Timeout] = field(default_factory=set)


class SessionBook:
    """Las sesiones y su cuenta.

    Todo corre en el bucle de eventos y ningún método espera: entre mirar el tope y
    sumar no se cuela otra llamada.
    """

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        # No se borran: cerrar dos veces devuelve el mismo gasto, y son unas pocas al día.
        self._sessions: dict[str, Session] = {}
        # Por huella: ni la memoria guarda la clave, ni la búsqueda la compara.
        self._keys: dict[str, Session] = {}

    def open(self, session_id: str, *, max_calls: int, ttl_s: float) -> str:
        if session_id in self._sessions:
            raise Refused(409, "session_exists", f"la sesión {session_id} ya se abrió")
        key = "analista-" + secrets.token_urlsafe(32)
        session = Session(session_id, max_calls, self._clock() + ttl_s)
        self._sessions[session_id] = session
        self._keys[_digest(key)] = session
        return key

    def get(self, session_id: str) -> Session:
        session = self._sessions.get(session_id)
        if session is None:
            raise Refused(
                404,
                "session_unknown",
                f"la pasarela no conoce la sesión {session_id}: no se abrió o se reinició",
            )
        return session

    def close(self, session_id: str) -> Session:
        session = self.get(session_id)
        session.closed = True
        now = asyncio.get_running_loop().time()
        for scope in session.running:
            if not scope.expired():
                scope.reschedule(now)
        return session

    def by_key(self, key: str) -> Session:
        session = self._keys.get(_digest(key)) if key else None
        if session is None:
            raise Refused(401, "invalid_key", "clave de sesión desconocida")
        return session

    def state(self, session: Session) -> str:
        if session.closed:
            return "cerrada"
        if self._clock() >= session.expires_at:
            return "caducada"
        return "agotada" if session.usage.calls >= session.max_calls else "abierta"

    def check_alive(self, session: Session) -> None:
        state = self.state(session)
        if state in ("cerrada", "caducada"):
            code = "session_closed" if state == "cerrada" else "session_expired"
            raise Refused(403, code, f"la sesión {session.id} está {state}")

    def check_open(self, session: Session) -> None:
        self.check_alive(session)
        if session.usage.calls >= session.max_calls:
            # 402 y no 403: el cliente del grafo solo enseña el número.
            raise Refused(
                402,
                "call_limit",
                f"la sesión {session.id} llegó a su tope de {session.max_calls} llamadas",
            )

    def count_call(self, session: Session) -> None:
        """Mira y suma de una vez. Lo que se cuenta no se devuelve aunque falle después."""
        self.check_open(session)
        used = session.usage
        session.usage = Usage(used.calls + 1, used.prompt_tokens, used.completion_tokens)

    @asynccontextmanager
    async def while_alive(self, session: Session) -> AsyncIterator[None]:
        """Corta lo que haya dentro cuando la sesión caduca o se cierra."""
        self.check_alive(session)
        try:
            async with asyncio.timeout(session.expires_at - self._clock()) as scope:
                session.running.add(scope)
                try:
                    yield
                finally:
                    session.running.discard(scope)
        except TimeoutError:
            state = "cerrada" if session.closed else "caducada"
            code = "session_closed" if session.closed else "session_expired"
            message = f"la sesión {session.id} está {state}"
            raise Refused(403, code, message) from None


class UsageMeter:
    """Los tokens de una llamada, sin acumular su stream.

    Hay proveedores que mandan `usage` en cada trozo con el total hasta ahí: vale el
    último, y a la sesión se le suma solo la diferencia.
    """

    def __init__(self, session: Session) -> None:
        self._session = session
        self._prompt = 0
        self._completion = 0
        self._line = bytearray()
        self._skipping = False

    def feed(self, chunk: bytes) -> None:
        """Un trozo del stream SSE. Una línea puede venir partida entre varios."""
        *complete, rest = chunk.split(b"\n")
        for piece in complete:
            self._append(piece)
            self.flush()
        self._append(rest)

    def flush(self) -> None:
        """Cierra la línea en curso. Al final del stream puede faltar el salto."""
        line, skipped = bytes(self._line), self._skipping
        self._line.clear()
        self._skipping = False
        if skipped or not line.startswith(b"data:") or b'"usage"' not in line:
            return
        self.read(line[5:])

    def read(self, raw: bytes) -> None:
        """Un documento JSON con `usage`. Uno ilegible no rompe la llamada."""
        try:
            data = json.loads(raw)
        except (ValueError, RecursionError):
            return
        usage = data.get("usage") if isinstance(data, dict) else None
        # Tras cerrar, el gasto que se devolvió es el final.
        if not isinstance(usage, dict) or self._session.closed:
            return
        prompt = _count(usage.get("prompt_tokens"), self._prompt)
        completion = _count(usage.get("completion_tokens"), self._completion)
        total = self._session.usage
        self._session.usage = Usage(
            total.calls,
            total.prompt_tokens + prompt - self._prompt,
            total.completion_tokens + completion - self._completion,
        )
        self._prompt, self._completion = prompt, completion

    def _append(self, piece: bytes) -> None:
        if self._skipping:
            return
        if len(self._line) + len(piece) > MAX_LINE_BYTES:
            self._line.clear()
            self._skipping = True
            return
        self._line += piece


class _Relay(StreamingResponse):
    """Suelta la conexión del proveedor pase lo que pase con el cliente."""

    def __init__(self, upstream: httpx.Response, body: AsyncIterator[bytes]) -> None:
        super().__init__(
            body,
            status_code=upstream.status_code,
            headers={"cache-control": "no-cache"},
            media_type="text/event-stream",
        )
        self._upstream = upstream

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            await self._upstream.aclose()


class OpenSession(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=r"^[A-Za-z0-9._-]{1,64}$")
    max_calls: int = Field(ge=1, strict=True)
    ttl_s: float = Field(gt=0, le=7 * 24 * 3600, allow_inf_nan=False)


class Forwarder:
    """Las dos rutas del proveedor, con la clave real puesta aquí."""

    def __init__(
        self,
        book: SessionBook,
        client: httpx.AsyncClient,
        *,
        provider_url: str,
        api_key: str,
        sleep: Sleep = asyncio.sleep,
    ) -> None:
        self._book = book
        self._client = client
        self._url = provider_url.rstrip("/")
        self._api_key = api_key
        self._sleep = sleep

    async def send(
        self, session: Session, method: str, path: str, content: bytes | None = None
    ) -> Response:
        """Reenvía. De la petición del cliente solo pasa el cuerpo."""
        # Sin comprimir: el `usage` se lee al vuelo y los trozos no se retienen.
        headers = {"authorization": f"Bearer {self._api_key}", "accept-encoding": "identity"}
        if content is not None:
            headers["content-type"] = "application/json"
        request = self._client.build_request(
            method, f"{self._url}{path}", content=content, headers=headers
        )
        upstream: httpx.Response | None = None
        relayed = False
        try:
            async with self._book.while_alive(session):
                upstream = await self._client.send(request, stream=True, follow_redirects=False)
                # Aquí y no en el cliente: así una llamada rechazada cuenta una sola vez.
                for planned in BUSY_WAITS_S:
                    if upstream.status_code != 429:
                        break
                    wait_s = _busy_wait(upstream.headers.get("retry-after"), planned)
                    logger.info("pasarela: el proveedor está saturado; otra vez en %.0f s", wait_s)
                    await upstream.aclose()
                    await self._sleep(wait_s)
                    upstream = await self._client.send(request, stream=True, follow_redirects=False)
                meter = UsageMeter(session)
                kind = upstream.headers.get("content-type", "")
                if upstream.status_code == 200 and kind.startswith("text/event-stream"):
                    relayed = True
                    return _Relay(upstream, self._relay(session, upstream, meter))
                body = await upstream.aread()
            if upstream.is_success:
                meter.read(body)
            return self._whole(upstream, body)
        except httpx.TimeoutException as exc:
            logger.warning("pasarela: el proveedor no contesta (%s)", type(exc).__name__)
            raise Refused(504, "provider_timeout", "el proveedor no contesta a tiempo") from None
        except httpx.HTTPError as exc:
            logger.warning("pasarela: fallo de red (%s)", type(exc).__name__)
            raise Refused(502, "provider_unreachable", "no hay conexión con el proveedor") from None
        finally:
            if upstream is not None and not relayed:
                await upstream.aclose()

    async def _relay(
        self, session: Session, upstream: httpx.Response, meter: UsageMeter
    ) -> AsyncIterator[bytes]:
        chunks = upstream.aiter_bytes()
        while True:
            # El plazo rodea cada lectura y no el `yield`: ahí manda el cliente.
            try:
                async with self._book.while_alive(session):
                    chunk = await anext(chunks, None)
            except Refused as exc:
                logger.info("pasarela: stream cortado, %s", exc.message)
                raise StreamCut(exc.message) from None
            except httpx.HTTPError as exc:
                logger.warning("pasarela: stream roto (%s)", type(exc).__name__)
                raise StreamCut("el proveedor cortó el stream") from None
            if chunk is None:
                meter.flush()
                return
            meter.feed(chunk)
            yield chunk

    def _whole(self, upstream: httpx.Response, body: bytes) -> Response:
        """Una respuesta entera. Lo que pueda repetir la clave no se reenvía."""
        status = upstream.status_code
        if 300 <= status < 400:
            logger.error("pasarela: el proveedor redirige (HTTP %s)", status)
            raise Refused(424, "provider_redirect", "el proveedor redirige: revisa su dirección")
        if status in (401, 403):
            # Suelen citar la clave, entera o a trozos.
            logger.error("pasarela: el proveedor rechaza la clave real (HTTP %s)", status)
            raise Refused(
                424, "provider_auth", f"el proveedor rechazó la clave de la pasarela ({status})"
            )
        if self._leaks(body):
            logger.error("pasarela: la respuesta del proveedor repetía la clave; no se reenvía")
            raise Refused(
                status if status >= 400 else 424,
                "provider_error",
                f"el proveedor respondió {status}; el cuerpo se omite",
            )
        # Solo estas dos cabeceras: las demás son del proveedor y no hacen falta.
        kept = {
            name: value
            for name in ("content-type", "retry-after")
            if (value := upstream.headers.get(name)) and self._api_key not in value
        }
        return Response(body, status_code=status, headers=kept)

    def _leaks(self, body: bytes) -> bool:
        escaped = json.dumps(self._api_key)[1:-1]
        forms = {self._api_key, escaped, escaped.replace("/", "\\/")}
        return any(form.encode() in body for form in forms)


def _busy_wait(retry_after: str | None, planned: float) -> float:
    """Lo que pide el proveedor, si es un número y no pasa de lo que toca esperar."""
    try:
        asked = float(retry_after or "")
    except ValueError:
        return planned
    return asked if 0 <= asked <= planned else planned


def build_app(
    *,
    api_key: str,
    admin_token: Callable[[], str],
    provider_url: str = DEFAULT_PROVIDER_URL,
    client: httpx.AsyncClient | None = None,
    clock: Callable[[], float] = time.monotonic,
    sleep: Sleep = asyncio.sleep,
) -> FastAPI:
    """La aplicación. `admin_token` se lee en cada petición: el fichero puede rotar."""
    book = SessionBook(clock)
    # Sin tope de conexiones: una llamada ya contada no espera turno.
    http = client or httpx.AsyncClient(
        timeout=UPSTREAM_TIMEOUT, limits=httpx.Limits(max_connections=None)
    )
    forwarder = Forwarder(book, http, provider_url=provider_url, api_key=api_key, sleep=sleep)

    @asynccontextmanager
    async def _lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        if client is None:
            await http.aclose()

    app = FastAPI(
        title="analista-gateway",
        lifespan=_lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        redirect_slashes=False,
    )

    @app.exception_handler(Refused)
    async def _refused(_: Request, exc: Refused) -> JSONResponse:
        # La forma de error de OpenAI: los clientes ya saben leerla.
        error = {"message": exc.message, "type": "analyst_gateway", "code": exc.code}
        return JSONResponse({"error": error}, status_code=exc.status)

    def _require_admin(request: Request) -> None:
        expected = admin_token().strip()
        # Sin token no hay administración: vacío no puede casar con vacío.
        if not expected or not hmac.compare_digest(_bearer(request), expected.encode()):
            raise Refused(401, "invalid_admin_token", "token de administración inválido")

    def _session_of(request: Request) -> Session:
        session = book.by_key(_bearer(request).decode("latin-1"))
        book.check_open(session)
        return session

    def _report(session: Session) -> dict[str, Any]:
        return {
            "id": session.id,
            "state": book.state(session),
            "max_calls": session.max_calls,
            **session.usage.to_dict(),
        }

    @app.get("/healthz")
    async def _healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/admin/sessions")
    async def _open(request: Request) -> JSONResponse:
        # El token, antes que el cuerpo: sin él no se valida nada.
        _require_admin(request)
        try:
            body = OpenSession.model_validate_json(await _read_body(request))
        except ValueError:
            raise Refused(
                422, "invalid_session", "se espera {id, max_calls ≥ 1, 0 < ttl_s ≤ 7 días}"
            ) from None
        key = book.open(body.id, max_calls=body.max_calls, ttl_s=body.ttl_s)
        logger.info("pasarela: sesión %s abierta, tope %s", body.id, body.max_calls)
        return JSONResponse({"id": body.id, "key": key}, status_code=201)

    @app.get("/admin/sessions/{session_id}")
    async def _usage(session_id: str, request: Request) -> dict[str, Any]:
        _require_admin(request)
        return _report(book.get(session_id))

    @app.delete("/admin/sessions/{session_id}")
    async def _close(session_id: str, request: Request) -> dict[str, Any]:
        _require_admin(request)
        report = _report(book.close(session_id))
        logger.info("pasarela: sesión %s cerrada, %s llamadas", report["id"], report["calls"])
        return report

    @app.get("/v1/models")
    async def _models(request: Request) -> Response:
        # No genera nada: exige la sesión viva y con saldo, pero no cuenta como llamada.
        return await forwarder.send(_session_of(request), "GET", "/models")

    @app.post("/v1/chat/completions")
    async def _chat(request: Request) -> Response:
        session = _session_of(request)
        content = await _read_body(request)
        # Aquí y no antes: leer el cuerpo espera, y en ese rato pasan otras llamadas.
        book.count_call(session)
        return await forwarder.send(session, "POST", "/chat/completions", content)

    return app


def _bearer(request: Request) -> bytes:
    scheme, _, value = request.headers.get("authorization", "").partition(" ")
    # En bytes: `compare_digest` no admite texto que no sea ASCII.
    return value.strip().encode("latin-1") if scheme.lower() == "bearer" else b""


async def _read_body(request: Request) -> bytes:
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_BODY_BYTES:
            raise Refused(413, "body_too_large", f"el cuerpo pasa de {MAX_BODY_BYTES} bytes")
    return bytes(body)


def _digest(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8", "surrogatepass")).hexdigest()


def _count(value: Any, previous: int) -> int:
    return value if type(value) is int and value >= 0 else previous


def read_token(path: Path) -> str:
    """El token de administración. Vacío si no se puede leer: nadie entra."""
    try:
        return path.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        logger.error("pasarela: no se puede leer el token de administración")
        return ""


def main() -> None:
    config = load_config()
    # Fuera del entorno en cuanto se lee: nada que cuelgue de aquí debe heredarla.
    api_key = os.environ.pop("LLM_API_KEY", "").strip()
    if not api_key:
        raise SystemExit("Falta LLM_API_KEY: la pasarela no puede llamar al proveedor")
    provider_url = os.environ.get(PROVIDER_URL_ENV, "").strip() or DEFAULT_PROVIDER_URL
    parts = urlsplit(provider_url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise SystemExit(f"{PROVIDER_URL_ENV} no es una dirección http(s)")
    logging.basicConfig(level=logging.INFO)
    app = build_app(
        api_key=api_key,
        admin_token=lambda: read_token(config.gateway_token_file),
        provider_url=provider_url,
    )
    # Un solo proceso: la cuenta vive en memoria. Al parar no espera a un razonador.
    uvicorn.run(
        app,
        host="0.0.0.0",
        port=config.gateway_port,
        workers=1,
        server_header=False,
        timeout_graceful_shutdown=5,
    )


if __name__ == "__main__":
    main()
