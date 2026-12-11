from __future__ import annotations

import json
import logging
from collections.abc import Callable, Iterator
from typing import Any, Literal

import httpx

from agent_review.errors import is_transient
from agent_review.llm_limit import limiter
from agent_review.ports.llm import (
    JsonMode,
    LlmContextWindowError,
    LlmError,
    LlmReply,
    LlmTransientError,
    LlmTruncatedError,
)
from agent_review.tokens import estimate_tokens

logger = logging.getLogger(__name__)

# El presupuesto de salida viaja en una sola clave. `defaults` no puede meter la
# otra ni pisar la elegida: un proveedor que recibe las dos rechaza la peticion.
_OUTPUT_BUDGET_KEYS = frozenset({"max_tokens", "max_completion_tokens"})


class OpenAiCompatibleLlm:
    """Proveedor LLM por HTTP con el contrato `/chat/completions`.

    Es el formato que hablan OpenAI, Azure OpenAI, Groq, vLLM, Ollama y buena
    parte de los gateways internos; con `base_url` se apunta a cualquiera de
    ellos sin tocar el codigo. Se separa del `LlmReviewer` (que solo conoce el
    puerto) para poder inyectar un fake en tests.

    El modelo declara sus capacidades en el registro (`json_mode`, y los
    `defaults` del proveedor: `temperature`, `reasoning_effort`...). El adaptador
    **no** adivina: pide al modelo lo que el modelo declara saber hacer.

    La ventana, el techo de salida, el nombre del parametro y el margen llegan
    por el constructor. Quien monta el adaptador desde el registro pasa el dial;
    el adaptador no lee `Settings`. El margen por defecto es `0.0`: un doble de
    test sin margen no cambia de golpe.
    """

    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        base_url: str = "",
        timeout_s: float = 60.0,
        defaults: dict[str, Any] | None = None,
        json_mode: JsonMode | None = None,
        reasoning_min_max_tokens: int | None = None,
        context_window: int | None = None,
        max_output_tokens: int | None = None,
        output_budget_param: Literal["max_tokens", "max_completion_tokens"] = "max_tokens",
        safety_margin: float = 0.0,
        client: httpx.Client | None = None,
    ) -> None:
        if not model:
            raise ValueError("El modelo LLM no puede estar vacio")
        self._api_key = api_key
        self._model = model
        self._base_url = (base_url or "https://api.openai.com/v1").rstrip("/")
        self._timeout = timeout_s
        self._defaults = dict(defaults or {})
        # Capacidad declarada del modelo; solo se envia si el modelo la soporta.
        self._json_mode = json_mode
        self._reasoning_min_max_tokens = reasoning_min_max_tokens
        self._context_window = context_window
        self._max_output_tokens = max_output_tokens
        self._output_budget_param = output_budget_param
        self._safety_margin = safety_margin
        self._client = client

    def complete(
        self,
        *,
        system: str,
        prompt: str,
        max_tokens: int,
        json_mode: JsonMode | None = None,
        response_schema: dict[str, Any] | None = None,
        on_reasoning: Callable[[str], None] | None = None,
    ) -> LlmReply:
        effective_json = self._effective_json_mode(json_mode, response_schema)
        # `json_object` exige que el prompt mencione la palabra JSON, o el proveedor
        # lo rechaza con 400. Se anade al prompt, no a la respuesta, y entra en la
        # estimacion de la ventana.
        if effective_json == "json_object" and "JSON" not in prompt:
            prompt = f"{prompt}\n\nResponde con JSON valido."
        # Orden fijo: realce, techo, ventana, POST.
        candidate = self._effective_max_tokens(max_tokens)
        effective = candidate
        capped_from: int | None = None
        if self._max_output_tokens is not None and candidate > self._max_output_tokens:
            effective = self._max_output_tokens
            capped_from = max_tokens
        estimated = estimate_tokens(system, prompt)
        if self._context_window is not None:
            compared = estimated * (1 + self._safety_margin) + effective
            if compared > self._context_window:
                raise LlmContextWindowError(
                    f"el prompt no cabe en la ventana declarada del modelo {self._model}: "
                    f"estimado={estimated} context_window={self._context_window} "
                    f"deficit={compared - self._context_window} "
                    f"(llm_batch_max_chars, llm_context_max_chars o modelo con mas ventana)"
                )
        if capped_from is not None:
            logger.info(
                "llm.output_capped modelo=%s pedido=%s efectivo=%s techo=%s",
                self._model,
                max_tokens,
                effective,
                self._max_output_tokens,
            )
        budget_key = (
            "max_completion_tokens"
            if self._output_budget_param == "max_completion_tokens"
            else "max_tokens"
        )
        payload: dict[str, Any] = {
            "model": self._model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
            budget_key: effective,
            # Siempre en streaming (021 R8): una llamada que razona minutos no se
            # queda muda, y el gateway no la corta a los ~116 s con un 408. Si el
            # proveedor ignora `stream`, se lee la respuesta normal (`_read`).
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        # Los defaults del registro; el presupuesto elegido no se pisa ni se duplica.
        for key, value in self._defaults.items():
            if key in _OUTPUT_BUDGET_KEYS or key in payload:
                continue
            payload[key] = value
        if "temperature" not in payload:
            payload["temperature"] = 0
        if effective_json is not None:
            payload["response_format"] = self._response_format(effective_json, response_schema)

        text, reasoning, usage, finish_reason = self._post(payload, on_reasoning)
        prompt_tokens = int(usage.get("prompt_tokens", 0) or 0)
        if prompt_tokens > 0:
            logger.info(
                "llm.tokens chars_por_token=%.4f modelo=%s estimado=%s prompt_tokens=%s",
                (len(system) + len(prompt)) / prompt_tokens,
                self._model,
                estimated,
                prompt_tokens,
            )
        if finish_reason == "length" and not text.strip():
            # Un razonador agota el presupuesto en `reasoning_content` y devuelve
            # `content: null` con 200 OK. Tratarlo como 0 hallazgos publicaria una
            # review limpia que no reviso nada: es un error trazable. Es de la
            # llamada, no del proveedor: `LlmTruncatedError` deja que el bucle de
            # herramientas pierda solo ese turno en vez del lote entero.
            raise LlmTruncatedError(
                f"el modelo {self._model!r} agoto max_tokens={effective} sin contenido "
                f"(finish_reason=length)",
                capped_from=capped_from,
            )
        return LlmReply(
            text=text,
            prompt_tokens=prompt_tokens,
            completion_tokens=int(usage.get("completion_tokens", 0) or 0),
            reasoning_tokens=int(
                (usage.get("completion_tokens_details") or {}).get("reasoning_tokens", 0) or 0
            ),
            cached_tokens=_cached_tokens(usage),
            finish_reason=str(finish_reason or ""),
            reasoning=reasoning,
            capped_from=capped_from,
        )

    def _effective_json_mode(
        self, requested: JsonMode | None, response_schema: dict[str, Any] | None
    ) -> JsonMode | None:
        """Modo JSON que se pide de verdad, segun lo que el modelo declare.

        Si el modelo no declara `json_mode`, no se envia `response_format`, lo pida
        quien lo pida: pedir un formato a quien no lo soporta es un 400 permanente,
        no un reintento. Un modelo que declara `json_schema` tambien admite
        `json_object`.
        """
        if self._json_mode is None:
            return None
        mode = requested if requested is not None else self._json_mode
        if mode == "json_schema" and self._json_mode != "json_schema":
            logger.warning(
                "El modelo %s no declara json_schema; se omite response_format",
                self._model,
            )
            return None
        if mode == "json_schema" and response_schema is None:
            # Sin esquema, `json_schema` no es utilizable; se degrada a sin formato.
            logger.warning("json_schema pedido sin esquema; se omite response_format")
            return None
        return mode

    def _effective_max_tokens(self, max_tokens: int) -> int:
        """Suelo de razonamiento: si el modelo lo declara y el pedido queda por debajo, sube.

        El techo de salida (`max_output_tokens`) se aplica despues, en `complete`.
        Se declara en el registro (`reasoning_min_max_tokens`) para que la
        estimacion de coste no mienta cuando el proveedor sube el limite.
        """
        if self._reasoning_min_max_tokens and max_tokens < self._reasoning_min_max_tokens:
            return self._reasoning_min_max_tokens
        return max_tokens

    def _response_format(
        self, json_mode: JsonMode, response_schema: dict[str, Any] | None
    ) -> dict[str, Any]:
        if json_mode == "json_object":
            return {"type": "json_object"}
        return {
            "type": "json_schema",
            "json_schema": {"name": "response", "schema": response_schema or {}, "strict": False},
        }

    def _post(
        self, payload: dict[str, Any], on_reasoning: Callable[[str], None] | None
    ) -> tuple[str, str, dict[str, Any], str]:
        """Contenido, razonamiento, `usage` y `finish_reason` de una llamada."""
        headers = {"Content-Type": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        url = f"{self._base_url}/chat/completions"
        client = self._client if self._client is not None else httpx.Client()
        try:
            with limiter.slot(self._base_url):
                return self._post_limited(client, url, headers, payload, on_reasoning)
        finally:
            if self._client is None:
                client.close()

    def _post_limited(
        self,
        client: httpx.Client,
        url: str,
        headers: dict[str, str],
        payload: dict[str, Any],
        on_reasoning: Callable[[str], None] | None,
    ) -> tuple[str, str, dict[str, Any], str]:
        try:
            with client.stream(
                "POST", url, json=payload, headers=headers, timeout=self._timeout
            ) as response:
                response.raise_for_status()
                if response.headers.get("content-type", "").startswith("text/event-stream"):
                    return _read_stream(response.iter_lines(), on_reasoning)
                response.read()
                return _read_message(response.json(), on_reasoning)
        except httpx.HTTPError as exc:
            # Solo red, 5xx y 429 cambian entre intentos; un 4xx es permanente. Un
            # corte a mitad del stream es de transporte: tambien transitorio.
            error = LlmTransientError if is_transient(exc) else LlmError
            raise error(f"Fallo del proveedor LLM: {exc}") from exc


def _cached_tokens(usage: dict[str, Any]) -> int | None:
    """Tokens del prefijo servidos de la cache del proveedor (024 E3).

    Tres dialectos conocidos, en orden: `prompt_tokens_details.cached_tokens`
    (OpenAI-compatible), `prompt_cache_hit_tokens` (DeepSeek) y
    `cache_read_input_tokens` (Anthropic). Si no viene ninguno, `None`: el
    proveedor **no lo reporta**, que no es lo mismo que no cachear. Inventar un 0
    cerraria la pregunta al reves.
    """
    details = usage.get("prompt_tokens_details")
    if isinstance(details, dict) and details.get("cached_tokens") is not None:
        return int(details["cached_tokens"])
    for key in ("prompt_cache_hit_tokens", "cache_read_input_tokens"):
        value = usage.get(key)
        if value is not None:
            return int(value)
    return None


def _read_message(
    data: Any, on_reasoning: Callable[[str], None] | None
) -> tuple[str, str, dict[str, Any], str]:
    """Respuesta sin streaming (proveedor que ignora `stream`, o dobles de test)."""
    try:
        choice = data["choices"][0]
        message = choice["message"]
        content = message["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise LlmError("Respuesta del proveedor LLM sin 'choices[0].message.content'") from exc
    if content is None:
        content = ""
    if not isinstance(content, str):
        raise LlmError("El contenido de la respuesta LLM no es texto")
    reasoning = str(message.get("reasoning_content") or "")
    if reasoning:
        _emit(on_reasoning, reasoning)
    usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
    return content, reasoning, usage, str(choice.get("finish_reason") or "")


def _read_stream(
    lines: Iterator[str], on_reasoning: Callable[[str], None] | None
) -> tuple[str, str, dict[str, Any], str]:
    """Acumula un stream SSE de `/chat/completions` (021 R1).

    Cada `data:` trae un `delta` con trozos de `reasoning_content` o de `content`;
    el `usage` llega en el ultimo *chunk* (`stream_options.include_usage`).
    """
    content: list[str] = []
    reasoning: list[str] = []
    usage: dict[str, Any] = {}
    finish = ""
    for line in lines:
        if not line.startswith("data:"):
            continue
        data = line[5:].strip()
        if not data or data == "[DONE]":
            continue
        try:
            chunk = json.loads(data)
        except json.JSONDecodeError as exc:
            raise LlmError(f"Chunk del stream LLM ilegible: {data[:80]!r}") from exc
        if isinstance(chunk.get("usage"), dict):
            usage = chunk["usage"]
        for choice in chunk.get("choices") or []:
            delta = choice.get("delta") or {}
            piece = delta.get("reasoning_content")
            if isinstance(piece, str) and piece:
                reasoning.append(piece)
                _emit(on_reasoning, piece)
            text = delta.get("content")
            if isinstance(text, str):
                content.append(text)
            finish = str(choice.get("finish_reason") or finish)
    return "".join(content), "".join(reasoning), usage, finish


def _emit(on_reasoning: Callable[[str], None] | None, piece: str) -> None:
    """Entrega un trozo de razonamiento. *Best-effort*: el oyente nunca corta la
    llamada ni cambia la respuesta (021 R2)."""
    if on_reasoning is None:
        return
    try:
        on_reasoning(piece)
    except Exception:
        logger.exception("El oyente del razonamiento fallo; se ignora")
