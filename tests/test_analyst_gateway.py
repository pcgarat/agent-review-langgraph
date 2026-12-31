"""La pasarela del analista (090 AN2): cuenta, corta y no enseña la clave real.

Sin red: el proveedor es un `MockTransport`. Solo el streaming y los cortes a medias
usan dos servidores en 127.0.0.1, porque el transporte ASGI de httpx acumula el cuerpo.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import httpx
import pytest
import uvicorn
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.requests import Request
from starlette.responses import StreamingResponse

from agent_review.adapters.openai_llm import OpenAiCompatibleLlm
from agent_review.analyst import gateway
from agent_review.analyst.gateway import Session, UsageMeter, build_app
from agent_review.analyst.gateway_client import HttpGatewayAdmin
from agent_review.analyst.model import AnalystError, Usage
from agent_review.analyst.ports import GatewayAdmin
from agent_review.errors import is_transient
from agent_review.ports.llm import LlmError, LlmTransientError

REAL_KEY = "sk-clave/real-del-proveedor"
TOKEN = "token-de-administracion"
ADMIN = {"Authorization": f"Bearer {TOKEN}"}
SID = "an-0123abcd"
CHAT = "/v1/chat/completions"
REPLY = {
    "choices": [{"message": {"content": "hola"}, "finish_reason": "stop"}],
    "usage": {"prompt_tokens": 7, "completion_tokens": 3},
}
SSE = (
    b'data: {"choices":[{"delta":{"content":"ho"}}]}\n\n'
    b'data: {"choices":[{"delta":{"content":"la"},"finish_reason":"stop"}]}\n\n'
    b'data: {"choices":[],"usage":{"prompt_tokens":11,"completion_tokens":5}}\n\n'
    b"data: [DONE]\n\n"
)

Handler = Callable[[httpx.Request], Awaitable[httpx.Response]]


class Provider:
    """Un proveedor falso que apunta lo que le llega."""

    def __init__(self, respond: Callable[[httpx.Request], httpx.Response] | None = None) -> None:
        self.requests: list[httpx.Request] = []
        self._respond = respond or (lambda _: httpx.Response(200, json=REPLY))

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self._respond(request)


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


async def _sin_esperar(_seconds: float) -> None:
    return None


def _app(
    provider: Handler,
    *,
    clock: Callable[[], float] | None = None,
    sleep: gateway.Sleep = _sin_esperar,
) -> FastAPI:
    return build_app(
        api_key=REAL_KEY,
        admin_token=lambda: TOKEN,
        provider_url="https://proveedor.test/v1",
        client=httpx.AsyncClient(transport=httpx.MockTransport(provider)),
        clock=clock or Clock(),
        sleep=sleep,
    )


def _open(client: TestClient, *, max_calls: int = 5, ttl_s: float = 60, sid: str = SID) -> dict:
    body = {"id": sid, "max_calls": max_calls, "ttl_s": ttl_s}
    response = client.post("/admin/sessions", json=body, headers=ADMIN)
    assert response.status_code == 201, response.text
    return {"Authorization": f"Bearer {response.json()['key']}"}


def _spend(client: TestClient, sid: str = SID) -> dict[str, Any]:
    response = client.get(f"/admin/sessions/{sid}", headers=ADMIN)
    assert response.status_code == 200
    return response.json()


def _code(response: Any) -> str:
    return str(response.json()["error"]["code"])


# --- El tope ---------------------------------------------------------------


def test_corta_en_el_tope_aunque_insista() -> None:
    provider = Provider()
    client = TestClient(_app(provider))
    key = _open(client, max_calls=2)
    codes = [client.post(CHAT, json={}, headers=key).status_code for _ in range(6)]
    assert codes == [200, 200, 402, 402, 402, 402]
    assert len(provider.requests) == 2
    assert _spend(client)["calls"] == 2
    assert _spend(client)["state"] == "agotada"
    # Tampoco queda abierta la otra ruta.
    assert client.get("/v1/models", headers=key).status_code == 402


async def test_con_llamadas_a_la_vez_no_sale_ni_una_de_mas() -> None:
    release = asyncio.Event()
    seen = 0

    async def slow(_: httpx.Request) -> httpx.Response:
        nonlocal seen
        seen += 1
        await release.wait()
        return httpx.Response(200, json=REPLY)

    transport = httpx.ASGITransport(app=_app(slow))
    async with httpx.AsyncClient(transport=transport, base_url="http://gw") as client:
        opened = await client.post(
            "/admin/sessions", json={"id": SID, "max_calls": 3, "ttl_s": 60}, headers=ADMIN
        )
        key = {"Authorization": f"Bearer {opened.json()['key']}"}
        calls = [asyncio.create_task(client.post(CHAT, json={}, headers=key)) for _ in range(40)]
        # Las 37 rechazadas acaban con las otras 3 todavía en vuelo.
        while sum(call.done() for call in calls) < 37:
            await asyncio.sleep(0)
        assert seen == 3
        release.set()
        codes = [response.status_code for response in await asyncio.gather(*calls)]
    assert seen == 3
    assert sorted(codes) == [200] * 3 + [402] * 37


def test_una_llamada_que_falla_tambien_cuenta() -> None:
    def down(_: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("sin red")

    client = TestClient(_app(Provider(down)))
    key = _open(client, max_calls=1)
    assert client.post(CHAT, json={}, headers=key).status_code == 502
    assert client.post(CHAT, json={}, headers=key).status_code == 402


# --- Caducidad, cierre y claves --------------------------------------------


def test_al_caducar_corta() -> None:
    clock, provider = Clock(), Provider()
    client = TestClient(_app(provider, clock=clock))
    key = _open(client, ttl_s=60)
    assert client.post(CHAT, json={}, headers=key).status_code == 200
    clock.now += 60
    refused = client.post(CHAT, json={}, headers=key)
    assert (refused.status_code, _code(refused)) == (403, "session_expired")
    assert len(provider.requests) == 1
    assert _spend(client)["state"] == "caducada"


def test_cerrar_anula_la_clave_y_se_puede_repetir() -> None:
    provider = Provider()
    client = TestClient(_app(provider))
    key = _open(client)
    client.post(CHAT, json={}, headers=key)
    first = client.delete(f"/admin/sessions/{SID}", headers=ADMIN)
    again = client.delete(f"/admin/sessions/{SID}", headers=ADMIN)
    assert first.status_code == again.status_code == 200
    assert first.json() == again.json()
    assert first.json()["calls"] == 1 and first.json()["state"] == "cerrada"
    refused = client.post(CHAT, json={}, headers=key)
    assert (refused.status_code, _code(refused)) == (403, "session_closed")
    assert len(provider.requests) == 1


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Authorization": "Bearer "},
        {"Authorization": "Bearer inventada"},
        {"Authorization": "Basic inventada"},
        {"Authorization": b"Bearer clav\xe9"},
        ADMIN,
        {"Authorization": f"Bearer {REAL_KEY}"},
    ],
)
def test_una_clave_mala_no_llega_al_proveedor(headers: dict) -> None:
    provider = Provider()
    client = TestClient(_app(provider))
    _open(client)
    assert client.post(CHAT, json={}, headers=headers).status_code == 401
    assert client.get("/v1/models", headers=headers).status_code == 401
    assert provider.requests == []


def test_la_administracion_exige_su_token() -> None:
    client = TestClient(_app(Provider()))
    session_key = _open(client)
    for headers in ({}, session_key, {"Authorization": b"Bearer \xe9"}):
        assert client.post("/admin/sessions", json={}, headers=headers).status_code == 401
        assert client.get(f"/admin/sessions/{SID}", headers=headers).status_code == 401
        assert client.delete(f"/admin/sessions/{SID}", headers=headers).status_code == 401
    assert _spend(client)["state"] == "abierta"


def test_sin_token_de_administracion_no_entra_nadie(tmp_path: Path) -> None:
    app = build_app(api_key=REAL_KEY, admin_token=lambda: gateway.read_token(tmp_path / "no"))
    client = TestClient(app)
    for headers in ({}, {"Authorization": "Bearer "}, ADMIN):
        assert client.get(f"/admin/sessions/{SID}", headers=headers).status_code == 401
    assert client.get("/healthz").status_code == 200


@pytest.mark.parametrize(
    "body",
    [
        {"id": SID, "max_calls": 0, "ttl_s": 60},
        {"id": SID, "max_calls": True, "ttl_s": 60},
        {"id": SID, "max_calls": 1, "ttl_s": 0},
        {"id": "../x", "max_calls": 1, "ttl_s": 60},
        {"id": SID, "max_calls": 1},
        [],
    ],
)
def test_una_sesion_mal_pedida_no_se_abre(body: Any) -> None:
    client = TestClient(_app(Provider()))
    assert client.post("/admin/sessions", json=body, headers=ADMIN).status_code == 422
    assert client.get(f"/admin/sessions/{SID}", headers=ADMIN).status_code == 404


def test_una_sesion_no_se_abre_dos_veces() -> None:
    client = TestClient(_app(Provider()))
    _open(client)
    body = {"id": SID, "max_calls": 99, "ttl_s": 60}
    assert client.post("/admin/sessions", json=body, headers=ADMIN).status_code == 409


# --- Qué se reenvía --------------------------------------------------------


def test_solo_pasa_el_cuerpo_con_la_clave_real() -> None:
    provider = Provider()
    client = TestClient(_app(provider))
    key = _open(client)
    raw = b'{"model": "m",  "messages": []}'
    extra = {"X-Raro": "1", "Cookie": "a=b", "Content-Type": "text/plain"}
    client.post(f"{CHAT}?x=1", content=raw, headers={**key, **extra})
    sent = provider.requests[0]
    assert str(sent.url) == "https://proveedor.test/v1/chat/completions"
    assert sent.content == raw
    assert sent.headers["authorization"] == f"Bearer {REAL_KEY}"
    assert sent.headers["content-type"] == "application/json"
    assert "x-raro" not in sent.headers and "cookie" not in sent.headers


def test_solo_hay_dos_rutas_de_datos() -> None:
    provider = Provider(lambda _: httpx.Response(200, json={"data": [{"id": "m"}]}))
    client = TestClient(_app(provider))
    key = _open(client)
    assert client.get("/v1/models", headers=key).json() == {"data": [{"id": "m"}]}
    # Listar modelos no genera nada: no gasta.
    assert _spend(client)["calls"] == 0
    for path in ("/v1/embeddings", "/v1/completions", "/v1/models/m", "/docs", "/openapi.json"):
        assert client.post(path, json={}, headers=key).status_code == 404
    assert client.get(CHAT, headers=key).status_code == 405
    assert len(provider.requests) == 1


def test_un_cuerpo_enorme_no_sale_ni_cuenta(monkeypatch: pytest.MonkeyPatch) -> None:
    provider = Provider()
    client = TestClient(_app(provider))
    monkeypatch.setattr(gateway, "MAX_BODY_BYTES", 1000)
    key = _open(client)
    assert client.post(CHAT, content=b"x" * 1001, headers=key).status_code == 413
    assert provider.requests == [] and _spend(client)["calls"] == 0


def test_no_sigue_redirecciones() -> None:
    provider = Provider(lambda _: httpx.Response(302, headers={"location": "https://otro.test/"}))
    client = TestClient(_app(provider))
    response = client.post(CHAT, json={}, headers=_open(client))
    assert (response.status_code, _code(response)) == (424, "provider_redirect")
    assert "location" not in response.headers and "otro.test" not in response.text
    assert len(provider.requests) == 1


def test_un_error_del_proveedor_llega_con_su_estado_y_su_motivo() -> None:
    def busy(_: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"error": "despacio"}, headers={"retry-after": "3"})

    client = TestClient(_app(Provider(busy)))
    response = client.post(CHAT, json={}, headers=_open(client))
    assert response.status_code == 429
    assert response.headers["retry-after"] == "3"
    assert response.json() == {"error": "despacio"}


@pytest.mark.parametrize(
    ("retry_after", "waits"),
    [(None, [2.0, 4.0]), ("1", [1.0, 1.0]), ("3600", [2.0, 4.0]), ("mañana", [2.0, 4.0])],
)
def test_un_proveedor_saturado_se_espera_y_cuenta_una_sola_llamada(
    retry_after: str | None, waits: list[float]
) -> None:
    headers = {"retry-after": retry_after.encode()} if retry_after else {}
    left = iter([429, 429])
    provider = Provider(
        lambda _: (
            httpx.Response(status, headers=headers)
            if (status := next(left, 200)) == 429
            else httpx.Response(200, json=REPLY)
        )
    )
    slept: list[float] = []

    async def sleep(seconds: float) -> None:
        slept.append(seconds)

    client = TestClient(_app(provider, sleep=sleep))
    response = client.post(CHAT, json={"a": 1}, headers=_open(client))
    assert response.status_code == 200 and slept == waits
    assert [json.loads(item.content) for item in provider.requests] == [{"a": 1}] * 3
    assert _spend(client)["calls"] == 1


async def test_cerrar_corta_la_espera_de_un_proveedor_saturado() -> None:
    waiting = asyncio.Event()

    async def sleep(_seconds: float) -> None:
        waiting.set()
        await asyncio.Event().wait()

    provider = Provider(lambda _: httpx.Response(429))
    transport = httpx.ASGITransport(app=_app(provider, sleep=sleep))
    async with (
        asyncio.timeout(20),
        httpx.AsyncClient(transport=transport, base_url="http://gw") as client,
    ):
        opened = await client.post(
            "/admin/sessions", json={"id": SID, "max_calls": 3, "ttl_s": 60}, headers=ADMIN
        )
        key = {"Authorization": f"Bearer {opened.json()['key']}"}
        call = asyncio.create_task(client.post(CHAT, json={}, headers=key))
        await waiting.wait()
        await client.delete(f"/admin/sessions/{SID}", headers=ADMIN)
        response = await call
    assert (response.status_code, _code(response)) == (403, "session_closed")
    assert len(provider.requests) == 1


@pytest.mark.parametrize("status", [200, 302, 400, 401, 403, 500])
@pytest.mark.parametrize("path", [CHAT, "/v1/models"])
def test_la_clave_real_no_sale_nunca(
    status: int, path: str, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)

    def gossip(request: httpx.Request) -> httpx.Response:
        auth = request.headers["authorization"]
        # Tal cual y como la escriben otros serializadores JSON.
        body = json.dumps({"error": f"clave {auth}", "eco": "@"}).replace(
            "@", REAL_KEY.replace("/", "\\/")
        )
        headers = {"x-eco": auth, "location": f"/{REAL_KEY}", "retry-after": REAL_KEY}
        return httpx.Response(status, text=body, headers=headers)

    client = TestClient(_app(Provider(gossip)))
    key = _open(client)
    response = client.request("GET" if path != CHAT else "POST", path, headers=key)
    seen = response.text + str(dict(response.headers)) + caplog.text
    assert "real-del-proveedor" not in seen
    assert response.status_code == {200: 424, 302: 424, 401: 424, 403: 424}.get(status, status)
    assert key["Authorization"].removeprefix("Bearer ") not in caplog.text


# --- Tokens ----------------------------------------------------------------


def test_suma_los_tokens_de_una_respuesta_entera() -> None:
    client = TestClient(_app(Provider()))
    key = _open(client)
    for _ in range(2):
        assert client.post(CHAT, json={}, headers=key).json() == REPLY
    spend = _spend(client)
    assert (spend["calls"], spend["prompt_tokens"], spend["completion_tokens"]) == (2, 14, 6)


def test_el_stream_pasa_tal_cual_y_suma_su_usage() -> None:
    def stream(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=SSE, headers={"content-type": "text/event-stream"})

    client = TestClient(_app(Provider(stream)))
    response = client.post(CHAT, json={"stream": True}, headers=_open(client))
    assert response.content == SSE
    assert response.headers["content-type"].startswith("text/event-stream")
    spend = _spend(client)
    assert (spend["prompt_tokens"], spend["completion_tokens"]) == (11, 5)


@pytest.mark.parametrize("size", [1, 2, 7, 64, 10_000])
@pytest.mark.parametrize("newline", [b"\n", b"\r\n"])
def test_el_usage_se_lee_aunque_venga_partido(size: int, newline: bytes) -> None:
    session = Session(SID, 1, 0.0)
    meter = UsageMeter(session)
    # Sin el salto final: el último trozo también cuenta.
    raw = SSE.split(b"data: [DONE]")[0].rstrip().replace(b"\n", newline)
    for start in range(0, len(raw), size):
        meter.feed(raw[start : start + size])
    meter.flush()
    assert session.usage == Usage(0, 11, 5)


def test_un_usage_acumulado_en_cada_trozo_no_se_suma_dos_veces() -> None:
    session = Session(SID, 1, 0.0, usage=Usage(1, 100, 100))
    meter = UsageMeter(session)
    for done in (1, 2, 3):
        usage = {"usage": {"prompt_tokens": 10, "completion_tokens": done}}
        meter.feed(b"data: " + json.dumps(usage).encode() + b"\n\n")
    meter.feed(b'data: {"usage": null}\n\ndata: {"usage" roto\n\n')
    assert session.usage == Usage(1, 110, 103)


def test_una_linea_enorme_no_se_guarda_ni_estropea_la_siguiente(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(gateway, "MAX_LINE_BYTES", 100)
    session = Session(SID, 1, 0.0)
    meter = UsageMeter(session)
    meter.feed(b'data: {"usage": ' + b"x" * 90)
    meter.feed(b"x" * 90)
    meter.feed(b'\ndata: {"usage":{"prompt_tokens":1,"completion_tokens":2}}\n')
    assert session.usage == Usage(0, 1, 2)


# --- Con servidores de verdad ----------------------------------------------


@asynccontextmanager
async def _serve(app: FastAPI) -> AsyncIterator[str]:
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="error"))
    task = asyncio.create_task(server.serve())
    try:
        while not server.started:
            assert not task.done()
            await asyncio.sleep(0.005)
        port = server.servers[0].sockets[0].getsockname()[1]
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = server.force_exit = True
        await task


class SlowProvider:
    """Manda un trozo, y el resto cuando el test lo dice."""

    def __init__(self) -> None:
        self.resume = asyncio.Event()
        self.released = asyncio.Event()
        self.app = FastAPI()
        self.app.post("/v1/chat/completions")(self._chat)

    async def _chat(self, _: Request) -> StreamingResponse:
        return StreamingResponse(self._body(), media_type="text/event-stream")

    async def _body(self) -> AsyncIterator[bytes]:
        try:
            yield SSE[:60]
            await self.resume.wait()
            yield SSE[60:]
        finally:
            self.released.set()


@asynccontextmanager
async def _stack(
    *, ttl_s: float = 60
) -> AsyncIterator[tuple[SlowProvider, httpx.AsyncClient, dict]]:
    provider = SlowProvider()
    async with _serve(provider.app) as upstream:
        app = build_app(api_key=REAL_KEY, admin_token=lambda: TOKEN, provider_url=f"{upstream}/v1")
        async with _serve(app) as url, httpx.AsyncClient(base_url=url, trust_env=False) as client:
            opened = await client.post(
                "/admin/sessions", json={"id": SID, "max_calls": 9, "ttl_s": ttl_s}, headers=ADMIN
            )
            yield provider, client, {"Authorization": f"Bearer {opened.json()['key']}"}


async def test_el_grafo_no_reintenta_contra_el_tope() -> None:
    """El adaptador de verdad, por HTTP: el corte es un fallo permanente."""
    async with (
        asyncio.timeout(20),
        _serve(_app(Provider())) as url,
        httpx.AsyncClient(base_url=url, trust_env=False) as client,
    ):
        opened = await client.post(
            "/admin/sessions", json={"id": SID, "max_calls": 1, "ttl_s": 60}, headers=ADMIN
        )
        llm = OpenAiCompatibleLlm(api_key=opened.json()["key"], model="m", base_url=f"{url}/v1")

        def _call() -> str:
            return llm.complete(system="s", prompt="p", max_tokens=5).text

        assert await asyncio.to_thread(_call) == "hola"
        with pytest.raises(LlmError, match="402") as failure:
            await asyncio.to_thread(_call)
    assert not isinstance(failure.value, LlmTransientError)
    assert not is_transient(failure.value)


async def test_el_primer_trozo_llega_antes_de_que_acabe_el_proveedor() -> None:
    async with (
        asyncio.timeout(20),
        _stack() as (provider, client, key),
        client.stream("POST", CHAT, json={}, headers=key) as response,
    ):
        chunks = response.aiter_bytes()
        received = await anext(chunks)
        assert received == SSE[:60]
        provider.resume.set()
        async for chunk in chunks:
            received += chunk
        assert received == SSE


async def test_cerrar_corta_un_stream_a_medias() -> None:
    async with asyncio.timeout(20), _stack() as (provider, client, key):
        async with client.stream("POST", CHAT, json={}, headers=key) as response:
            chunks = response.aiter_bytes()
            await anext(chunks)
            closed = await client.delete(f"/admin/sessions/{SID}", headers=ADMIN)
            assert closed.json()["calls"] == 1
            # Conexión rota, no un final limpio: a medias no puede parecer completo.
            with pytest.raises(httpx.RemoteProtocolError):
                await anext(chunks)
        await provider.released.wait()


async def test_la_caducidad_corta_un_stream_a_medias() -> None:
    async with asyncio.timeout(20), _stack(ttl_s=0.5) as (provider, client, key):
        with pytest.raises(httpx.RemoteProtocolError):
            await client.post(CHAT, json={}, headers=key)
        await provider.released.wait()


async def test_si_el_cliente_se_va_se_suelta_al_proveedor() -> None:
    async with asyncio.timeout(20), _stack() as (provider, client, key):
        async with client.stream("POST", CHAT, json={}, headers=key) as response:
            await anext(response.aiter_bytes())
        await provider.released.wait()


# --- El cliente de administración ------------------------------------------


def _admin(tmp_path: Path, client: Any, token: str = TOKEN) -> HttpGatewayAdmin:
    path = tmp_path / "token"
    path.write_text(token + "\n", encoding="utf-8")
    return HttpGatewayAdmin("http://testserver/", path, client=client)


def test_el_cliente_abre_mira_y_cierra(tmp_path: Path) -> None:
    http = TestClient(_app(Provider()))
    admin: GatewayAdmin = _admin(tmp_path, http)
    grant = admin.open(SID, max_calls=2, ttl_s=60)
    assert grant.base_url == "http://testserver/v1"
    http.post(
        f"{grant.base_url}/chat/completions",
        json={},
        headers={"Authorization": f"Bearer {grant.key}"},
    )
    assert admin.usage(SID) == Usage(1, 7, 3)
    assert admin.close(SID) == admin.close(SID) == Usage(1, 7, 3)


def test_tras_un_reinicio_cerrar_no_falla_y_mirar_lo_dice(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    admin = _admin(tmp_path, TestClient(_app(Provider())))
    with pytest.raises(AnalystError, match="no conoce la sesión"):
        admin.usage(SID)
    assert admin.close(SID) == Usage()
    assert "no conoce la sesión" in caplog.text


def test_los_fallos_de_la_pasarela_son_un_error_del_analista(tmp_path: Path) -> None:
    def down(_: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("sin red")

    http = httpx.Client(transport=httpx.MockTransport(down))
    with pytest.raises(AnalystError, match="no contesta"):
        _admin(tmp_path, http).close(SID)
    # Un 404 que no es de la pasarela no vale como «ya estaba cerrada».
    http = httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(404)))
    with pytest.raises(AnalystError, match="404"):
        _admin(tmp_path, http).close(SID)
    with pytest.raises(AnalystError, match="401"):
        _admin(tmp_path, TestClient(_app(Provider())), token="otro").usage(SID)
    with pytest.raises(AnalystError, match="token"):
        HttpGatewayAdmin("http://x", tmp_path / "falta").usage(SID)


# --- El arranque -----------------------------------------------------------


def test_sin_clave_del_proveedor_no_arranca(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_API_KEY", " ")
    with pytest.raises(SystemExit, match="LLM_API_KEY"):
        gateway.main()


def test_arranca_en_su_puerto_y_saca_la_clave_del_entorno(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    started: dict[str, Any] = {}
    monkeypatch.setattr(uvicorn, "run", lambda app, **kwargs: started.update(kwargs))
    monkeypatch.setenv("LLM_API_KEY", REAL_KEY)
    monkeypatch.setenv("ANALYST_GATEWAY_PORT", "4321")
    gateway.main()
    assert started["port"] == 4321
    # La cuenta vive en memoria: con dos procesos el tope se doblaría.
    assert started["workers"] == 1
    assert "LLM_API_KEY" not in os.environ


def test_una_direccion_de_proveedor_mala_no_arranca(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_API_KEY", REAL_KEY)
    monkeypatch.setenv(gateway.PROVIDER_URL_ENV, "api.nan.builders/v1")
    with pytest.raises(SystemExit, match=gateway.PROVIDER_URL_ENV):
        gateway.main()
