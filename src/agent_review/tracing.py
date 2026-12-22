"""Trazas de la review en LangSmith (079).

Todo lo que el worker sabe de LangSmith vive aquí: el cliente, la activación por
contexto y la redacción. LangGraph emite un *run* por nodo él solo; lo que no ve
(el modelo, las lecturas del bucle, la llamada al runner) lo instrumenta su frontera.

Se enciende con los diales del job, no con el entorno (spec, decisión 2): el worker
abre `job_context` alrededor de la review y `tracing_context(enabled=False)` deja el
proceso callado aunque haya un `LANGSMITH_TRACING=true` heredado.

La traza nunca tumba una review (decisión 6): el SDK envía por lotes en un hilo de
fondo y aquí cualquier fallo de montaje se registra y se sigue sin traza.
"""

from __future__ import annotations

import hashlib
import logging
import re
import threading
from collections.abc import Callable, Generator, Mapping, Sequence
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any, NamedTuple
from urllib.parse import quote, urlsplit, urlunsplit

from agent_review.adapters.text_utils import redact_text

if TYPE_CHECKING:
    from langsmith import Client
    from langsmith.run_trees import RunTree

    from agent_review.domain.models import ReviewRequest
    from agent_review.ports.llm import LlmReply
    from agent_review.settings import Settings

logger = logging.getLogger(__name__)

# Tope del `flush` al terminar un job y al apagarse. LangSmith lento o caído no
# puede retener el worker más que esto (decisión 6).
FLUSH_TIMEOUT_S = 5.0

# Claves del estado que llevan código: el diff y los ficheros del contexto (decisión
# 8). Cualquier texto bajo ellas sale como tamaño y huella. Los prompts completos ya
# van en el *run* del modelo.
LARGE_KEYS = frozenset({"diff", "contents", "docs", "solutions", "change_map"})

# Red de seguridad para un campo grande con otro nombre: LangSmith descarta entero un
# *run* desmesurado, y un nodo que falta hace que la traza mienta.
MAX_TEXT_BYTES = 256 * 1024

# El anonimizador del SDK deja sin mirar lo que pasa de 10 niveles; el estado de la
# review anida hallazgos dentro de resultados dentro de mapas.
_MAX_DEPTH = 64

# Credenciales habituales que el proceso no conoce por valor (decisión 7). Solo al
# principio de una palabra: sin el límite, `sk-` casa dentro de `desk-booking` y tapa
# el nombre del repo en los metadatos, `thread_id` incluido.
_TOKEN_PATTERNS = re.compile(
    r"(?<![A-Za-z0-9_-])(?:"
    r"gh[pousr]_[A-Za-z0-9]{20,}"
    r"|github_pat_[A-Za-z0-9_]{20,}"
    r"|sk-[A-Za-z0-9_-]{16,}"
    r"|xox[abposr]-[A-Za-z0-9-]{10,}"
    r"|lsv2_[a-z]{2}_[A-Za-z0-9_]{16,}"
    r")"
)
_AUTHORIZATION = re.compile(
    r"(?i)(authorization[\"']?\s*[:=]\s*[\"']?)(?:(?:bearer|basic|token)\s+)?[^\s\"',}]+"
)
# `https://usuario:token@host`, como en una URL de clonado.
_URL_CREDENTIALS = re.compile(r"(://[^/\s:@]+:)[^@\s/]+@")
# El *router* del fan-out devuelve `Send`, que el SDK serializa con su `repr`: el
# estado entero de la rama, diff incluido, en un solo texto que ninguna clave nombra.
_SEND_REPR = re.compile(r"^Send\(node='([^']*)'")


def summarize(text: str) -> str:
    """Tamaño y huella de un texto que no sale entero."""
    data = text.encode("utf-8", errors="replace")
    return f"<{len(data)} bytes sha256:{hashlib.sha256(data).hexdigest()[:16]}>"


def redact(text: str, secrets: Sequence[str]) -> str:
    """Tapa los secretos del proceso y los patrones de credenciales habituales."""
    cleaned = redact_text(text, secrets)
    cleaned = _TOKEN_PATTERNS.sub("***", cleaned)
    cleaned = _AUTHORIZATION.sub(r"\1***", cleaned)
    return _URL_CREDENTIALS.sub(r"\1***@", cleaned)


def known_secrets(settings: Settings) -> tuple[str, ...]:
    """Valores de los secretos declarados en el contrato (ADR-0022) que trae el proceso.

    Los mismos que tapa `redact_text` en el CLI. Un campo `plain` (una URL, el nombre
    de una cola) no es un secreto. Suma el token de twg sustituido desde el panel: el
    worker usa el del fichero, y `TWG_BBC_TOKEN` se queda con el anterior.
    """
    from agent_review.settings import is_missing, secret_declarations
    from agent_review.vcs_token import read_token

    values: list[str] = []
    for name, secret in secret_declarations().items():
        if secret.expect != "secret":
            continue
        value = str(getattr(settings, name.lower(), "") or "")
        if not is_missing(value):
            values.append(value)
    rotated = read_token(settings.twg_bbc_token_file)
    if rotated is not None:
        values.append(rotated)
    return tuple(sorted(set(values)))


def build_anonymizer(secrets: Sequence[str]) -> Callable[[Any], Any]:
    """El anonimizador del cliente: recorta el estado grande y tapa credenciales.

    El SDK solo llama a una función: con `anonymizer` no usa `hide_inputs` ni
    `hide_outputs` como filtros. Por eso el recorte por clave (decisión 8) va aquí,
    por la ruta de cada texto. Corre sobre entradas, salidas, metadatos y errores.
    """
    from langsmith.anonymizer import create_anonymizer

    def replace(text: str, path: list[str | int]) -> str:
        if _is_model_text(path):
            # El prompt y la respuesta del modelo pasan enteros, con la redacción: son
            # lo que se viene a mirar, y la ventana del modelo ya los acota.
            return redact(text, secrets)
        if any(isinstance(step, str) and step in LARGE_KEYS for step in path):
            return summarize(text)
        send = _SEND_REPR.match(text)
        if send is not None:
            return f"Send(node={send.group(1)!r}) {summarize(text)}"
        if len(text) > MAX_TEXT_BYTES // 4 and len(text.encode("utf-8")) > MAX_TEXT_BYTES:
            return summarize(text)
        return redact(text, secrets)

    return create_anonymizer(replace, max_depth=_MAX_DEPTH)


def _is_model_text(path: Sequence[str | int]) -> bool:
    """`messages[i].content` de la entrada o `choices[i].message.content` de la salida.

    Son las rutas que escribe `llm_inputs` y `llm_outputs`. Ninguna clave del estado
    del grafo se llama `messages` ni `choices`.
    """
    match list(path):
        case ["messages", int(), "content"] | ["choices", int(), "message", "content"]:
            return True
    return False


class _ClientKey(NamedTuple):
    endpoint: str
    api_key: str
    payloads: str
    secrets: tuple[str, ...]


def client_options(key: _ClientKey) -> dict[str, Any]:
    """Argumentos del `Client`. Los tests montan el suyo con estos mismos.

    En modo `metadatos` las entradas y salidas salen vacías; el árbol, los tiempos,
    los metadatos y los tokens (`usage_metadata` va en los metadatos) se quedan.
    """
    metadata_only = key.payloads == "metadatos"
    return {
        "api_url": key.endpoint,
        "api_key": key.api_key,
        "anonymizer": build_anonymizer(key.secrets),
        "hide_inputs": metadata_only,
        "hide_outputs": metadata_only,
        "hide_metadata": False,
    }


def _new_client(key: _ClientKey) -> Client:
    from langsmith import Client

    # Envío por lotes en fondo, el de por defecto: el camino síncrono sí puede lanzar.
    return Client(**client_options(key))


class _Clients:
    """Un cliente por (endpoint, clave, modo, secretos), reutilizado entre jobs.

    Cada `Client` arranca su hilo de envío: uno nuevo por job dejaría hilos
    colgando. Un cambio de dial crea otro y cierra el anterior con tope.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._key: _ClientKey | None = None
        self._client: Client | None = None
        # Los tests sustituyen la fábrica por una que no sale a la red.
        self.factory: Callable[[_ClientKey], Client] = _new_client

    def get(self, key: _ClientKey) -> Client:
        with self._lock:
            if self._client is not None and self._key == key:
                return self._client
            previous = self._client
            self._client = self.factory(key)
            self._key = key
        if previous is not None:
            _close_quietly(previous, FLUSH_TIMEOUT_S)
        return self._client

    def flush(self, timeout: float) -> None:
        client = self._client
        if client is None:
            return
        try:
            client.flush(timeout=timeout)
        except Exception:
            logger.warning("No se pudo vaciar la cola de trazas de LangSmith", exc_info=True)

    def close(self, timeout: float) -> None:
        with self._lock:
            client, self._client, self._key = self._client, None, None
        if client is not None:
            _close_quietly(client, timeout)


def _close_quietly(client: Client, timeout: float) -> None:
    try:
        client.close(timeout=timeout)
    except Exception:
        logger.warning("No se pudo cerrar el cliente de LangSmith", exc_info=True)


CLIENTS = _Clients()


# Hosts de la API de LangSmith: el global y los regionales (`eu.api…`). El endpoint
# recibe `LANGSMITH_API_KEY` y los prompts; un dial libre los mandaría a cualquier
# host, como un `base_url` del registro con un secreto de tercero.
_LANGSMITH_API_HOST = "api.smith.langchain.com"


def endpoint_problem(value: str) -> str | None:
    """Por qué `value` no vale como `langsmith_endpoint`, o `None` si vale.

    Vacío no vale: el SDK lo toma por ausente y cae en la API de EE. UU.
    """
    parts = urlsplit(value.strip())
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or not (
        host == _LANGSMITH_API_HOST or host.endswith("." + _LANGSMITH_API_HOST)
    ):
        return f"tiene que ser la API https de LangSmith (https://…{_LANGSMITH_API_HOST})"
    if parts.username or parts.password or parts.port is not None:
        return "no puede llevar usuario, contraseña ni puerto"
    return None


def client_key(settings: Settings) -> _ClientKey | None:
    """El cliente que pide lo publicado, o `None` si la traza está apagada."""
    from agent_review.settings import is_missing

    if not settings.langsmith_enabled:
        return None
    problem = endpoint_problem(settings.langsmith_endpoint)
    if problem is not None:
        # Publicar uno así responde 400; esto es un valor anterior a esa comprobación.
        logger.warning("langsmith_endpoint no vale (%s); sin traza", problem)
        return None
    if is_missing(settings.langsmith_api_key):
        # Publicar el dial sin la clave responde 400; esto es un despliegue que la
        # perdió después. La review sigue sin traza.
        logger.warning("langsmith_enabled está encendido y falta LANGSMITH_API_KEY; sin traza")
        return None
    return _ClientKey(
        endpoint=settings.langsmith_endpoint.strip().rstrip("/"),
        api_key=settings.langsmith_api_key,
        payloads=settings.langsmith_payloads,
        secrets=known_secrets(settings),
    )


def langsmith_thread(thread_id: str) -> str:
    """El hilo del checkpointer tal como lo agrupa LangSmith (decisión 5, enmienda).

    La interfaz de LangSmith lista un hilo con `/` pero no lo abre, y toda
    `review_key` empieza por `owner/repo`. `~` no cabe en un nombre de repositorio
    de GitHub ni de Bitbucket, así que la sustitución no confunde dos hilos.
    """
    return thread_id.replace("/", "~")


def job_metadata(
    settings: Settings,
    request: ReviewRequest,
    dial_snapshot: Mapping[str, object] | None,
) -> dict[str, object]:
    """Lo que permite filtrar las trazas de una review (decisión 5).

    `thread_id` es el hilo de LangSmith (`langsmith_thread`). El worker lo pasa
    también en los metadatos del `graph.invoke`, y aquí cubre los *runs* que nacen
    fuera del grafo, como la llamada al runner. `review_key` junta la pasada
    completa y la degradada, que son hilos distintos.
    """
    snapshot = dial_snapshot or {}
    engine = snapshot.get("engine") or settings.review_engine
    metadata: dict[str, object] = {
        "review_key": request.review_key,
        "thread_id": langsmith_thread(request.thread_id),
        "repo": request.repo,
        "pr_id": request.pr_id,
        "head_sha": request.head_sha,
        "engine": str(engine),
        "policy_version": str(settings.autonomy_policy.get("version", "")),
    }
    models = snapshot.get("models")
    if isinstance(models, Mapping):
        for role, model in sorted(models.items()):
            if model:
                metadata[f"model_{role}"] = str(model)
    if request.goldset:
        metadata["goldset"] = request.goldset
    return metadata


def job_tags(
    settings: Settings,
    request: ReviewRequest,
    dial_snapshot: Mapping[str, object] | None,
) -> list[str]:
    engine = (dial_snapshot or {}).get("engine") or settings.review_engine
    tags = [str(engine)]
    if request.degraded:
        tags.append("degradada")
    if request.goldset:
        tags.append("goldset")
    return tags


@contextmanager
def job_context(
    settings: Settings | None,
    request: ReviewRequest,
    dial_snapshot: Mapping[str, object] | None = None,
) -> Generator[None]:
    """Contexto de traza de un job: el de los diales publicados, o apagado.

    Sin `settings` (un grafo inyectado en tests), con el dial apagado o si montar el
    cliente falla, el contexto queda apagado: ni un byte sale, ni con
    `LANGSMITH_TRACING=true` en el entorno.
    """
    from langsmith import tracing_context

    context = None
    if settings is not None:
        try:
            key = client_key(settings)
            if key is not None:
                context = tracing_context(
                    enabled=True,
                    client=CLIENTS.get(key),
                    project_name=settings.langsmith_project,
                    metadata=job_metadata(settings, request, dial_snapshot),
                    tags=job_tags(settings, request, dial_snapshot),
                )
        except Exception:
            logger.exception("No se pudo montar la traza de %s; sigue sin ella", request.review_key)
            context = None
    with context if context is not None else tracing_context(enabled=False):
        yield


def flush(timeout: float = FLUSH_TIMEOUT_S) -> None:
    """Vacía lo pendiente con tope. Nunca lanza."""
    CLIENTS.flush(timeout)


def close(timeout: float = FLUSH_TIMEOUT_S) -> None:
    """Vacía y cierra el cliente al apagar el worker. Nunca lanza."""
    CLIENTS.close(timeout)


# --- fronteras que LangGraph no ve (bloque C) ------------------------------------


class BoundaryRun:
    """El *run* de una frontera, o nada si la traza está apagada.

    `finish` deja las salidas y los tokens. Nunca lanza: un fallo del SDK al
    cerrar se registra y la llamada sigue (decisión 6).
    """

    def __init__(self, run: RunTree | None = None) -> None:
        self._run = run

    @property
    def active(self) -> bool:
        return self._run is not None

    def finish(
        self,
        outputs: Mapping[str, Any],
        *,
        usage_metadata: Mapping[str, Any] | None = None,
    ) -> None:
        if self._run is None:
            return
        try:
            if usage_metadata is not None:
                self._run.set(usage_metadata=dict(usage_metadata))  # type: ignore[arg-type]
            self._run.end(outputs=dict(outputs))
        except Exception:
            logger.warning("No se pudo cerrar el run %s", self._run.name, exc_info=True)


_OFF = BoundaryRun()


@contextmanager
def boundary_run(
    name: str,
    *,
    run_type: str,
    inputs: Mapping[str, Any],
    metadata: Mapping[str, Any] | None = None,
) -> Generator[BoundaryRun]:
    """Un *run* hijo del nodo en curso para lo que LangGraph no ve.

    El modelo, las lecturas del bucle y la llamada al runner pasan por aquí: es el
    único sitio que importa `langsmith` fuera del cliente. Fuera de un contexto de
    traza no crea nada y cuesta mirar un `contextvar`. Si el SDK falla al abrir o al
    cerrar, la llamada sigue sin *run*. Una excepción de la llamada cierra el *run*
    con error y se relanza tal cual.
    """
    from langsmith import trace
    from langsmith.utils import tracing_is_enabled

    if not tracing_is_enabled():
        yield _OFF
        return
    try:
        span = trace(
            name,
            run_type=run_type,  # type: ignore[arg-type]
            inputs=dict(inputs),
            metadata=dict(metadata or {}),
        )
        run = span.__enter__()
    except Exception:
        logger.warning("No se pudo abrir el run %s; sigue sin él", name, exc_info=True)
        yield _OFF
        return
    try:
        yield BoundaryRun(run)
    except BaseException as exc:
        _exit_quietly(span, exc)
        raise
    _exit_quietly(span, None)


def _exit_quietly(span: Any, exc: BaseException | None) -> None:
    try:
        if exc is None:
            span.__exit__(None, None, None)
        else:
            span.__exit__(type(exc), exc, exc.__traceback__)
    except Exception:
        logger.warning("No se pudo cerrar un run de LangSmith", exc_info=True)


def llm_inputs(system: str, prompt: str) -> dict[str, Any]:
    """Entrada de un *run* `llm` en el formato de chat que LangSmith pinta."""
    return {
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": prompt},
        ]
    }


def llm_outputs(reply: LlmReply) -> dict[str, Any]:
    """Salida de un *run* `llm`: la de `/chat/completions`, que es lo que respondió."""
    return {
        "choices": [
            {
                "message": {"role": "assistant", "content": reply.text},
                "finish_reason": reply.finish_reason,
            }
        ]
    }


def usage_metadata(reply: LlmReply) -> dict[str, Any]:
    """El `usage` de la respuesta en el formato de LangSmith (decisión 4).

    El SDK no traduce el bloque `usage` de OpenAI. `completion_tokens` ya incluye
    el razonamiento, como `output_tokens` en LangSmith. `cached_tokens` en `None`
    es «no medido», no 0: entonces no se manda.
    """
    usage: dict[str, Any] = {
        "input_tokens": reply.prompt_tokens,
        "output_tokens": reply.completion_tokens,
        "total_tokens": reply.total_tokens,
    }
    if reply.cached_tokens is not None:
        usage["input_token_details"] = {"cache_read": reply.cached_tokens}
    if reply.reasoning_tokens:
        usage["output_token_details"] = {"reasoning": reply.reasoning_tokens}
    return usage


# --- el enlace de la ficha (bloque D) --------------------------------------------

# Sufijo de un hilo bajo la URL del proyecto en la interfaz de LangSmith,
# comprobado con la primera traza real el 2026-12-21 (plan, decisión 7).
_THREAD_SUFFIX = "/t/"


def thread_url(settings: Settings, thread_id: str) -> str | None:
    """URL del hilo en LangSmith, o `None` si la ficha no debe enlazar (decisión 9).

    La clave es de solo escritura y no puede pedir los UUID de la organización y
    del proyecto: la base es el dial `langsmith_project_url`, que una persona copia
    de la interfaz. Con el dial de LangSmith apagado o la URL vacía, no hay enlace.
    La consulta y el fragmento de la URL copiada (filtros, vista) se descartan.
    """
    if not settings.langsmith_enabled:
        return None
    base = settings.langsmith_project_url.strip()
    if not base:
        return None
    parts = urlsplit(base)
    if parts.scheme not in {"http", "https"} or not parts.netloc:
        return None
    path = parts.path.rstrip("/") + _THREAD_SUFFIX + quote(langsmith_thread(thread_id), safe="")
    return urlunsplit((parts.scheme, parts.netloc, path, "", ""))
