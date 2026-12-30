"""Cola de sesiones del analista y sus pasos en directo (090 D12).

Mismo trato que `reviews:evals`: una sesión cada vez y **sin reentrega**. Lo que quedó
a medias de otro arranque se devuelve en `abandon_inflight()` y sale de la cola: repetirlo
gastaría modelo sin que nadie lo confirme.

Aquí no está la verdad de la sesión, que vive en Postgres (`store.py`). En Redis van el
turno, la petición de cancelar y los pasos que el escritorio enseña mientras corre.
"""

from __future__ import annotations

import json
import logging
from collections import deque
from collections.abc import Mapping, Sequence
from typing import Any

import redis

from agent_review.analyst.model import SESSION_ID
from agent_review.redis_utils import build_redis_client, is_transient_redis_error

logger = logging.getLogger(__name__)

ANALYSES_KEY = "reviews:analyses"
PROCESSING_KEY = f"{ANALYSES_KEY}:processing"
CANCEL_PREFIX = f"{ANALYSES_KEY}:cancel:"
EVENTS_PREFIX = f"{ANALYSES_KEY}:events:"
# Junto a la lista de pasos va cuántos se han escrito en total. Sin él, el cursor
# se descuadra en cuanto la lista se recorta por delante.
EVENTS_TOTAL_SUFFIX = ":total"

# Pasos que se guardan por sesión: los últimos.
EVENTS_KEEP = 1_000
# Un paso es una línea del directo, no la salida entera de una orden.
EVENT_TEXT_MAX = 4_000
# Lo que se puede consultar de una sesión ya cerrada.
EVENTS_TTL_S = 7 * 24 * 3600
# Más que cualquier sesión: la marca no caduca mientras la sesión corre.
CANCEL_TTL_S = 2 * 24 * 3600


def _text(item: object) -> str:
    if isinstance(item, bytes):
        return item.decode(errors="replace")
    return str(item)


def _dump_event(event: Mapping[str, Any]) -> str:
    body = dict(event)
    text = body.get("text")
    if isinstance(text, str) and len(text) > EVENT_TEXT_MAX:
        body["text"] = text[: EVENT_TEXT_MAX - 1] + "…"
    return json.dumps(body, ensure_ascii=True, default=str)


def _window(items: Sequence[object], total: int, after: int) -> tuple[list[dict[str, Any]], int]:
    """Los pasos posteriores a `after`. `items` son los últimos de `total`.

    El cursor es cuántos pasos se han leído desde el principio, no una posición en la
    lista. Si apunta más allá del total, es de otra lista (Redis se vació): se empieza
    de nuevo en vez de callar para siempre.
    """
    first = total - len(items)
    start = max(after, 0)
    if start > total:
        start = 0
    found: list[dict[str, Any]] = []
    for item in items[max(start - first, 0) :]:
        try:
            event = json.loads(_text(item))
        except ValueError:
            continue
        if isinstance(event, dict):
            found.append(event)
    return found, total


class RedisAnalystQueue:
    def __init__(self, *, url: str) -> None:
        self._client = build_redis_client(url, blocking=True)
        self._inflight: str | None = None

    def available(self) -> bool:
        try:
            return bool(self._client.ping())
        except redis.exceptions.RedisError:
            return False

    def enqueue(self, session_id: str) -> None:
        self._client.rpush(ANALYSES_KEY, session_id)

    def dequeue(self, *, timeout_s: float = 5.0) -> str | None:
        try:
            item = self._client.blmove(
                ANALYSES_KEY, PROCESSING_KEY, max(1, int(timeout_s)), "LEFT", "RIGHT"
            )
        except Exception as exc:  # noqa: BLE001 - el poll no debe tumbar el servicio
            if not is_transient_redis_error(exc):
                raise
            logger.warning("Cola del analista no disponible; se reintenta: %s", exc)
            return None
        if item is None:
            return None
        self._inflight = _text(item)
        if SESSION_ID.fullmatch(self._inflight) is None:
            logger.error("Sesión ilegible en la cola del analista; se descarta")
            self.ack()
            return None
        return self._inflight

    def ack(self) -> None:
        if self._inflight is None:
            return
        self._client.lrem(PROCESSING_KEY, 1, self._inflight)
        self._inflight = None

    def abandon_inflight(self) -> list[str]:
        found: list[str] = []
        while True:
            item = self._client.lpop(PROCESSING_KEY)
            if item is None:
                return found
            session_id = _text(item)
            if SESSION_ID.fullmatch(session_id) is not None:
                found.append(session_id)

    def request_cancel(self, session_id: str) -> None:
        self._client.set(CANCEL_PREFIX + session_id, "1", ex=CANCEL_TTL_S)

    def cancel_requested(self, session_id: str) -> bool:
        """Con Redis caído dice que no: se pregunta otra vez enseguida, y un corte de
        un segundo no puede tirar una sesión de una hora."""
        try:
            return bool(self._client.exists(CANCEL_PREFIX + session_id))
        except Exception as exc:  # noqa: BLE001 - solo se perdona lo transitorio
            if not is_transient_redis_error(exc):
                raise
            logger.warning("No se pudo mirar si hay que cancelar %s: %s", session_id, exc)
            return False

    def append_event(self, session_id: str, event: dict[str, Any]) -> None:
        """Un paso que no se puede escribir se pierde: solo es el directo."""
        key = EVENTS_PREFIX + session_id
        total_key = key + EVENTS_TOTAL_SUFFIX
        try:
            # En una transacción: la lista y su total siempre casan para quien lee.
            with self._client.pipeline(transaction=True) as pipe:
                pipe.rpush(key, _dump_event(event))
                pipe.incr(total_key)
                pipe.ltrim(key, -EVENTS_KEEP, -1)
                pipe.expire(key, EVENTS_TTL_S)
                pipe.expire(total_key, EVENTS_TTL_S)
                pipe.execute()
        except Exception as exc:  # noqa: BLE001 - solo se perdona lo transitorio
            if not is_transient_redis_error(exc):
                raise
            logger.warning("Se pierde un paso de %s: %s", session_id, exc)

    def events(self, session_id: str, *, after: int = 0) -> tuple[list[dict[str, Any]], int]:
        key = EVENTS_PREFIX + session_id
        with self._client.pipeline(transaction=True) as pipe:
            pipe.lrange(key, 0, -1)
            pipe.get(key + EVENTS_TOTAL_SUFFIX)
            items, total = pipe.execute()
        return _window(items, max(int(total or 0), len(items)), after)


class InMemoryAnalystQueue:
    """`AnalystQueue` para tests y para un `web` sin Redis."""

    def __init__(self) -> None:
        self._items: deque[str] = deque()
        self._processing: list[str] = []
        self._cancelled: set[str] = set()
        self._events: dict[str, deque[str]] = {}
        self._totals: dict[str, int] = {}

    def enqueue(self, session_id: str) -> None:
        self._items.append(session_id)

    def dequeue(self, *, timeout_s: float = 5.0) -> str | None:
        del timeout_s
        if not self._items:
            return None
        session_id = self._items.popleft()
        self._processing.append(session_id)
        return session_id

    def ack(self) -> None:
        if self._processing:
            self._processing.pop(0)

    def abandon_inflight(self) -> list[str]:
        found = list(self._processing)
        self._processing.clear()
        return found

    def request_cancel(self, session_id: str) -> None:
        self._cancelled.add(session_id)

    def cancel_requested(self, session_id: str) -> bool:
        return session_id in self._cancelled

    def append_event(self, session_id: str, event: dict[str, Any]) -> None:
        items = self._events.setdefault(session_id, deque(maxlen=EVENTS_KEEP))
        items.append(_dump_event(event))
        self._totals[session_id] = self._totals.get(session_id, 0) + 1

    def events(self, session_id: str, *, after: int = 0) -> tuple[list[dict[str, Any]], int]:
        items = list(self._events.get(session_id, ()))
        return _window(items, self._totals.get(session_id, 0), after)
