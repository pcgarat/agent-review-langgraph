from __future__ import annotations

import json
import logging

import httpx
import pytest

from agent_review.adapters.openai_llm import OpenAiCompatibleLlm
from agent_review.errors import is_transient
from agent_review.ports.llm import LlmContextWindowError, LlmError, LlmTruncatedError

_LLM_LOGGER = "agent_review.adapters.openai_llm"


def _client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def _ok(request: httpx.Request) -> httpx.Response:
    assert request.headers["authorization"] == "Bearer secret"
    return httpx.Response(
        200,
        json={
            "choices": [{"message": {"content": '{"findings": []}'}, "finish_reason": "stop"}],
            "usage": {
                "prompt_tokens": 30,
                "completion_tokens": 8,
                "completion_tokens_details": {"reasoning_tokens": 3},
            },
        },
    )


def _payload(request: httpx.Request) -> dict:
    return json.loads(request.content)


def test_adaptador_devuelve_el_contenido() -> None:
    llm = OpenAiCompatibleLlm(
        api_key="secret", model="gpt-x", base_url="https://example.test/v1", client=_client(_ok)
    )
    reply = llm.complete(system="s", prompt="p", max_tokens=10)
    assert reply.text == '{"findings": []}'
    assert reply.finish_reason == "stop"


def test_adaptador_expone_el_usage_real() -> None:
    llm = OpenAiCompatibleLlm(api_key="secret", model="m", client=_client(_ok))
    reply = llm.complete(system="s", prompt="p", max_tokens=10)
    assert (reply.prompt_tokens, reply.completion_tokens) == (30, 8)
    # El razonamiento consume tokens que no aparecen en el texto: la estimacion
    # por caracteres no los cuenta y por eso el `usage` es la fuente de verdad.
    assert reply.reasoning_tokens == 3
    assert reply.total_tokens == 38


def test_sin_usage_los_contadores_son_cero() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]})

    llm = OpenAiCompatibleLlm(api_key="k", model="m", client=_client(handler))
    reply = llm.complete(system="s", prompt="p", max_tokens=1)
    assert (reply.prompt_tokens, reply.completion_tokens, reply.reasoning_tokens) == (0, 0, 0)
    # 024 E3: sin campo de cache no se inventa un 0; es «no medido».
    assert reply.cached_tokens is None


@pytest.mark.parametrize(
    "extra",
    [
        {"prompt_tokens_details": {"cached_tokens": 24}},
        {"prompt_cache_hit_tokens": 24},
        {"cache_read_input_tokens": 24},
    ],
    ids=["openai", "deepseek", "anthropic"],
)
def test_el_cache_del_proveedor_se_normaliza(extra: dict) -> None:
    # 024 S2: tres dialectos del `usage`, una sola columna. Si el proveedor lo
    # reporta, se lee; el orden solo decide cuando vienen varios.
    usage = {"prompt_tokens": 30, "completion_tokens": 8, **extra}

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}],
                "usage": usage,
            },
        )

    llm = OpenAiCompatibleLlm(api_key="k", model="m", client=_client(handler))

    assert llm.complete(system="s", prompt="p", max_tokens=1).cached_tokens == 24


def test_gana_el_dialecto_de_openai_cuando_vienen_varios() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "ok"}}],
                "usage": {
                    "prompt_tokens": 30,
                    "prompt_tokens_details": {"cached_tokens": 10},
                    "prompt_cache_hit_tokens": 24,
                },
            },
        )

    llm = OpenAiCompatibleLlm(api_key="k", model="m", client=_client(handler))

    assert llm.complete(system="s", prompt="p", max_tokens=1).cached_tokens == 10


def test_adaptador_envia_system_y_prompt() -> None:
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured.update(_payload(request))
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]})

    llm = OpenAiCompatibleLlm(api_key="k", model="m", client=_client(handler))
    llm.complete(system="ERES", prompt="MIRA", max_tokens=7)

    assert captured["messages"][0] == {"role": "system", "content": "ERES"}
    assert captured["messages"][1] == {"role": "user", "content": "MIRA"}
    assert captured["temperature"] == 0


def test_defaults_del_registro_llegan_al_payload() -> None:
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured.update(_payload(request))
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]})

    llm = OpenAiCompatibleLlm(
        api_key="k", model="m", client=_client(handler), defaults={"reasoning_effort": "none"}
    )
    llm.complete(system="s", prompt="p", max_tokens=1)
    assert captured["reasoning_effort"] == "none"


def test_json_object_solo_si_el_modelo_lo_declara() -> None:
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured.update(_payload(request))
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}]})

    llm = OpenAiCompatibleLlm(
        api_key="k", model="m", client=_client(handler), json_mode="json_object"
    )
    llm.complete(system="s", prompt="MIRA EL DIFF", max_tokens=1)
    assert captured["response_format"] == {"type": "json_object"}
    # `json_object` exige que el prompt mencione JSON, o el proveedor da 400.
    assert "JSON" in captured["messages"][1]["content"]


def test_json_schema_pedido_a_un_modelo_que_no_lo_declara_se_omite() -> None:
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured.update(_payload(request))
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}]})

    # El modelo declara `json_object`; pedirle `json_schema` es un 400 permanente,
    # asi que el adaptador no lo envia.
    llm = OpenAiCompatibleLlm(
        api_key="k", model="m", client=_client(handler), json_mode="json_object"
    )
    llm.complete(system="s", prompt="p", max_tokens=1, json_mode="json_schema")
    assert "response_format" not in captured


def test_json_schema_con_esquema_se_envia() -> None:
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured.update(_payload(request))
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}]})

    llm = OpenAiCompatibleLlm(
        api_key="k", model="m", client=_client(handler), json_mode="json_schema"
    )
    llm.complete(
        system="s",
        prompt="p",
        max_tokens=1,
        json_mode="json_schema",
        response_schema={"type": "object"},
    )
    assert captured["response_format"]["type"] == "json_schema"
    assert captured["response_format"]["json_schema"]["schema"] == {"type": "object"}


def _captura(json_mode: str | None) -> tuple[OpenAiCompatibleLlm, dict]:
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured.update(_payload(request))
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}]})

    llm = OpenAiCompatibleLlm(
        api_key="k",
        model="m",
        client=_client(handler),
        json_mode=json_mode,  # type: ignore[arg-type]
    )
    return llm, captured


def test_sin_json_mode_declarado_no_se_envia_response_format_aunque_se_pida() -> None:
    """La persona pide `json_object`, pero un modelo que no lo declara no lo recibe.

    Es la via implicita de `LLM_*` y cualquier modelo sin `json_mode` en el YAML:
    un proveedor que no lo admite responderia 400 en cada review.
    """
    llm, captured = _captura(None)
    llm.complete(system="s", prompt="p", max_tokens=1, json_mode="json_object")
    assert "response_format" not in captured


def test_un_modelo_con_json_schema_admite_json_object() -> None:
    llm, captured = _captura("json_schema")
    llm.complete(system="s", prompt="p", max_tokens=1, json_mode="json_object")
    assert captured["response_format"] == {"type": "json_object"}


def test_json_schema_declarado_sin_esquema_se_omite() -> None:
    """Sin peticion explicita se usa lo declarado, pero sin esquema no es utilizable."""
    llm, captured = _captura("json_schema")
    llm.complete(system="s", prompt="p", max_tokens=1)
    assert "response_format" not in captured


def test_reasoning_sube_el_techo_de_tokens() -> None:
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured.update(_payload(request))
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}]})

    llm = OpenAiCompatibleLlm(
        api_key="k", model="m", client=_client(handler), reasoning_min_max_tokens=16384
    )
    llm.complete(system="s", prompt="p", max_tokens=64)
    # Con razonamiento la API sube el limite por su cuenta: declararlo evita que
    # la estimacion de coste mienta.
    assert captured["max_tokens"] == 16384


def test_la_respuesta_vacia_por_longitud_es_un_error() -> None:
    # Un razonador puede gastar todo el presupuesto en `reasoning_content` y
    # devolver `content: null` con 200 OK. Tratarlo como 0 hallazgos publicaria
    # una review limpia que no reviso nada.
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {"content": None, "reasoning_content": "..."},
                        "finish_reason": "length",
                    }
                ]
            },
        )

    llm = OpenAiCompatibleLlm(api_key="k", model="m", client=_client(handler))
    with pytest.raises(LlmError, match="finish_reason=length"):
        llm.complete(system="s", prompt="p", max_tokens=64)


def test_error_http_se_convierte_en_llm_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="boom")

    llm = OpenAiCompatibleLlm(api_key="k", model="m", client=_client(handler))
    with pytest.raises(LlmError):
        llm.complete(system="s", prompt="p", max_tokens=1)


def test_respuesta_sin_choices_es_llm_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"nope": True})

    llm = OpenAiCompatibleLlm(api_key="k", model="m", client=_client(handler))
    with pytest.raises(LlmError):
        llm.complete(system="s", prompt="p", max_tokens=1)


def test_modelo_vacio_falla_en_construccion() -> None:
    with pytest.raises(ValueError):
        OpenAiCompatibleLlm(api_key="k", model="")


# --- Streaming (021 R1/R2/R8) ---


def _sse(*chunks: dict, done: bool = True) -> bytes:
    body = "".join(f"data: {json.dumps(chunk)}\n\n" for chunk in chunks)
    if done:
        body += "data: [DONE]\n\n"
    return body.encode()


_STREAM = _sse(
    {"choices": [{"delta": {"role": "assistant", "reasoning_content": "Miro el "}}]},
    {"choices": [{"delta": {"reasoning_content": "diff."}}]},
    {"choices": [{"delta": {"content": '{"findings"'}}]},
    {"choices": [{"delta": {"content": ": []}"}, "finish_reason": "stop"}]},
    {
        "choices": [],
        "usage": {
            "prompt_tokens": 40,
            "completion_tokens": 12,
            "completion_tokens_details": {"reasoning_tokens": 5},
        },
    },
)


def _stream_handler(body: bytes, captured: dict | None = None):
    def handler(request: httpx.Request) -> httpx.Response:
        if captured is not None:
            captured.update(_payload(request))
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=body)

    return handler


def test_pide_siempre_streaming_con_usage() -> None:
    captured: dict = {}
    llm = OpenAiCompatibleLlm(
        api_key="k", model="m", client=_client(_stream_handler(_STREAM, captured))
    )
    llm.complete(system="s", prompt="p", max_tokens=10)
    assert captured["stream"] is True
    assert captured["stream_options"] == {"include_usage": True}


def test_streaming_acumula_contenido_razonamiento_y_usage() -> None:
    llm = OpenAiCompatibleLlm(api_key="k", model="m", client=_client(_stream_handler(_STREAM)))
    reply = llm.complete(system="s", prompt="p", max_tokens=10)
    assert reply.text == '{"findings": []}'
    assert reply.reasoning == "Miro el diff."
    assert reply.finish_reason == "stop"
    assert (reply.prompt_tokens, reply.completion_tokens, reply.reasoning_tokens) == (40, 12, 5)


def test_on_reasoning_recibe_los_trozos_en_orden() -> None:
    trozos: list[str] = []
    llm = OpenAiCompatibleLlm(api_key="k", model="m", client=_client(_stream_handler(_STREAM)))
    llm.complete(system="s", prompt="p", max_tokens=10, on_reasoning=trozos.append)
    assert trozos == ["Miro el ", "diff."]


def test_un_oyente_que_falla_no_cambia_la_respuesta() -> None:
    def roto(_: str) -> None:
        raise RuntimeError("panel caido")

    llm = OpenAiCompatibleLlm(api_key="k", model="m", client=_client(_stream_handler(_STREAM)))
    reply = llm.complete(system="s", prompt="p", max_tokens=10, on_reasoning=roto)
    assert reply.text == '{"findings": []}'


def test_lineas_vacias_y_sin_done_se_toleran() -> None:
    body = b": keep-alive\n\n" + _sse(
        {"choices": [{"delta": {"content": "ok"}, "finish_reason": "stop"}]}, done=False
    )
    llm = OpenAiCompatibleLlm(api_key="k", model="m", client=_client(_stream_handler(body)))
    assert llm.complete(system="s", prompt="p", max_tokens=10).text == "ok"


def test_razonamiento_que_agota_max_tokens_sin_respuesta_es_error() -> None:
    # La prueba del 2026-10-17: 43 194 tokens de razonamiento y `length` sin content.
    body = _sse(
        {"choices": [{"delta": {"reasoning_content": "pienso mucho"}}]},
        {"choices": [{"delta": {}, "finish_reason": "length"}]},
    )
    llm = OpenAiCompatibleLlm(api_key="k", model="m", client=_client(_stream_handler(body)))
    with pytest.raises(LlmError, match="finish_reason=length"):
        llm.complete(system="s", prompt="p", max_tokens=10)


def test_un_corte_a_mitad_del_stream_es_transitorio() -> None:
    from agent_review.ports.llm import LlmTransientError

    class _Cortado(httpx.SyncByteStream):
        def __iter__(self):
            yield _sse({"choices": [{"delta": {"reasoning_content": "a"}}]}, done=False)
            raise httpx.ReadError("conexion cerrada")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, stream=_Cortado())

    llm = OpenAiCompatibleLlm(api_key="k", model="m", client=_client(handler))
    with pytest.raises(LlmTransientError):
        llm.complete(system="s", prompt="p", max_tokens=10)


def test_sin_streaming_tambien_devuelve_el_razonamiento() -> None:
    # Un proveedor que ignora `stream` responde JSON: se lee igual (sonda §3.1).
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {"content": "391", "reasoning_content": "17*23=391"},
                        "finish_reason": "stop",
                    }
                ]
            },
        )

    trozos: list[str] = []
    llm = OpenAiCompatibleLlm(api_key="k", model="m", client=_client(handler))
    reply = llm.complete(system="s", prompt="p", max_tokens=10, on_reasoning=trozos.append)
    assert (reply.text, reply.reasoning, trozos) == ("391", "17*23=391", ["17*23=391"])


def _ok_vacio(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}]})


def test_el_realce_tambien_se_recorta_al_techo(caplog: pytest.LogCaptureFixture) -> None:
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured.update(_payload(request))
        return _ok_vacio(request)

    llm = OpenAiCompatibleLlm(
        api_key="k",
        model="gemma4",
        client=_client(handler),
        reasoning_min_max_tokens=65536,
        max_output_tokens=32768,
    )
    with caplog.at_level(logging.INFO, logger=_LLM_LOGGER):
        reply = llm.complete(system="s", prompt="p", max_tokens=64)

    assert captured["max_tokens"] == 32768
    assert "max_completion_tokens" not in captured
    assert reply.capped_from == 64
    assert "llm.output_capped modelo=gemma4 pedido=64 efectivo=32768 techo=32768" in caplog.text


def test_un_techo_por_encima_del_pedido_no_recorta(caplog: pytest.LogCaptureFixture) -> None:
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured.update(_payload(request))
        return _ok_vacio(request)

    llm = OpenAiCompatibleLlm(
        api_key="k", model="m", client=_client(handler), max_output_tokens=1000
    )
    with caplog.at_level(logging.INFO, logger=_LLM_LOGGER):
        reply = llm.complete(system="s", prompt="p", max_tokens=64)

    assert captured["max_tokens"] == 64
    assert reply.capped_from is None
    assert "llm.output_capped" not in caplog.text


def test_max_completion_tokens_viaja_solo() -> None:
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured.update(_payload(request))
        return _ok_vacio(request)

    llm = OpenAiCompatibleLlm(
        api_key="k",
        model="qwen",
        client=_client(handler),
        defaults={"max_tokens": 999, "temperature": 0},
        output_budget_param="max_completion_tokens",
    )
    llm.complete(system="s", prompt="p", max_tokens=64)

    assert captured["max_completion_tokens"] == 64
    assert "max_tokens" not in captured
    assert captured["temperature"] == 0


def test_sin_ventana_un_prompt_enorme_se_envia() -> None:
    called = False

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return _ok_vacio(request)

    llm = OpenAiCompatibleLlm(api_key="k", model="m", client=_client(handler))
    llm.complete(system="s", prompt="x" * 100_000, max_tokens=8)
    assert called


def test_la_ventana_que_no_cabe_no_llama_al_proveedor(caplog: pytest.LogCaptureFixture) -> None:
    # 40+40 caracteres: estimado 20. Con margen 0.10 y 16 de salida, 22+16=38 > 30.
    called = False

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return _ok_vacio(request)

    llm = OpenAiCompatibleLlm(
        api_key="k",
        model="modelo-ventana",
        client=_client(handler),
        context_window=30,
        safety_margin=0.10,
    )
    with (
        caplog.at_level(logging.INFO, logger=_LLM_LOGGER),
        pytest.raises(LlmContextWindowError) as exc,
    ):
        llm.complete(system="a" * 40, prompt="b" * 40, max_tokens=16)

    err = exc.value
    deficit = 20 * (1 + 0.10) + 16 - 30
    message = str(err)
    assert not called
    assert isinstance(err, LlmError)
    assert is_transient(err) is False
    assert "modelo-ventana" in message
    assert "estimado=20" in message
    assert "context_window=30" in message
    assert f"deficit={deficit}" in message
    assert "llm_batch_max_chars" in message
    assert "llm_context_max_chars" in message
    assert "modelo con mas ventana" in message
    assert "llm.tokens" not in caplog.text
    assert "llm.output_capped" not in caplog.text


def test_margen_cero_cabe_si_el_crudo_iguala_la_ventana() -> None:
    # El mismo tamaño con margen 0.10 no cabe (38 > 36); a 0, 20+16 == 36 y se envía.
    system, prompt = "a" * 40, "b" * 40
    tight = OpenAiCompatibleLlm(
        api_key="k",
        model="modelo-ventana",
        client=_client(_ok_vacio),
        context_window=36,
        safety_margin=0.10,
    )
    with pytest.raises(LlmContextWindowError):
        tight.complete(system=system, prompt=prompt, max_tokens=16)

    called = False

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return _ok_vacio(request)

    exact = OpenAiCompatibleLlm(
        api_key="k",
        model="modelo-ventana",
        client=_client(handler),
        context_window=36,
        safety_margin=0.0,
    )
    reply = exact.complete(system=system, prompt=prompt, max_tokens=16)
    assert called
    assert reply.capped_from is None


def test_margen_cero_falla_si_el_crudo_ya_supera() -> None:
    called = False

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return _ok_vacio(request)

    llm = OpenAiCompatibleLlm(
        api_key="k",
        model="modelo-ventana",
        client=_client(handler),
        context_window=35,
        safety_margin=0.0,
    )
    with pytest.raises(LlmContextWindowError, match="estimado=20"):
        llm.complete(system="a" * 40, prompt="b" * 40, max_tokens=16)
    assert not called


def test_el_aviso_json_entra_en_la_estimacion_de_la_ventana() -> None:
    # Sin el aviso, 1+1 == 2 y cabría. El aviso añade tokens y ya no cabe.
    called = False

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return _ok_vacio(request)

    llm = OpenAiCompatibleLlm(
        api_key="k",
        model="m",
        client=_client(handler),
        json_mode="json_object",
        context_window=2,
        safety_margin=0.0,
    )
    with pytest.raises(LlmContextWindowError):
        llm.complete(system="", prompt="abcd", max_tokens=1)
    assert not called


def test_longitud_con_texto_devuelve_la_respuesta_y_el_recorte() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": '{"findings": []}'}, "finish_reason": "length"}]
            },
        )

    llm = OpenAiCompatibleLlm(api_key="k", model="m", client=_client(handler), max_output_tokens=32)
    reply = llm.complete(system="s", prompt="p", max_tokens=100)
    assert reply.text == '{"findings": []}'
    assert reply.capped_from == 100


def test_longitud_sin_texto_sigue_siendo_truncado() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {"content": None, "reasoning_content": "..."},
                        "finish_reason": "length",
                    }
                ]
            },
        )

    llm = OpenAiCompatibleLlm(api_key="k", model="m", client=_client(handler))
    with pytest.raises(LlmTruncatedError, match="finish_reason=length") as caught:
        llm.complete(system="s", prompt="p", max_tokens=64)
    assert caught.value.capped_from is None


def test_longitud_vacia_tras_recorte_conserva_el_pedido() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert body["max_tokens"] == 32
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {"content": None, "reasoning_content": "..."},
                        "finish_reason": "length",
                    }
                ]
            },
        )

    llm = OpenAiCompatibleLlm(api_key="k", model="m", client=_client(handler), max_output_tokens=32)
    with pytest.raises(LlmTruncatedError, match="finish_reason=length") as caught:
        llm.complete(system="s", prompt="p", max_tokens=100)
    assert caught.value.capped_from == 100


def test_el_usage_deja_el_cociente_de_caracteres(caplog: pytest.LogCaptureFixture) -> None:
    system, prompt = "abcd" * 4, "efgh" * 4

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 1},
            },
        )

    llm = OpenAiCompatibleLlm(api_key="k", model="gemma4", client=_client(handler))
    with caplog.at_level(logging.INFO, logger=_LLM_LOGGER):
        llm.complete(system=system, prompt=prompt, max_tokens=4)

    assert (
        "llm.tokens chars_por_token=3.2000 modelo=gemma4 estimado=8 prompt_tokens=10" in caplog.text
    )
