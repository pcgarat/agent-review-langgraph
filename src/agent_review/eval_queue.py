"""Cola de trabajos de evaluación del gold set (083 D3).

Va aparte de `reviews:jobs`: una medida larga no retrasa la review de un PR. La
consume un solo `eval-worker`, de uno en uno. A diferencia de `reviews:fixes`, un
trabajo que se queda a medias **no** se reentrega al arrancar: volvería a gastar
tokens sin que nadie lo confirme. Va a la DLQ con el motivo.

El estado de cada trabajo (`reviews:evals:progress:<id>`) es lo que enseña el
escritorio mientras corre. No es la verdad de la medida: la verdad es la
corrida que deja en Postgres.
"""

from __future__ import annotations

import json
import logging
import secrets
import time
from collections import deque
from collections.abc import Mapping
from typing import Any, Protocol, runtime_checkable

import redis
from pydantic import BaseModel, Field

from agent_review.redis_utils import build_redis_client, is_transient_redis_error

logger = logging.getLogger(__name__)

EVAL_QUEUE_KEY = "reviews:evals"
EVAL_DEAD_LETTER_KEY = "reviews:evals:dead"
EVAL_PROCESSING_KEY = "reviews:evals:processing"
EVAL_STATUS_PREFIX = "reviews:evals:progress:"
# Lo que el escritorio puede consultar de un trabajo ya cerrado.
EVAL_STATUS_TTL_S = 7 * 24 * 3600
EVAL_DEAD_KEEP = 100
# Cola de salida que se guarda en el estado: lo último, que es donde va el resumen.
LOG_LIMIT = 12_000

QUEUED = "en cola"
RUNNING = "corriendo"
DONE = "hecho"
FAILED = "fallido"


class EvalJob(BaseModel):
    """Un trabajo de evaluación: la petición de `eval_jobs` y lo que costará."""

    job_id: str = Field(default_factory=lambda: "ej-" + secrets.token_hex(4))
    request: dict[str, Any]
    estimate: dict[str, Any] = Field(default_factory=dict)
    actor: str = ""
    enqueued_at: float = Field(default_factory=time.time)


@runtime_checkable
class EvalQueue(Protocol):
    def enqueue(self, job: EvalJob) -> None:
        """Encola y deja el estado `en cola`."""
        ...

    def dequeue(self, *, timeout_s: float = 5.0) -> EvalJob | None: ...

    def ack(self) -> None:
        """Confirma el trabajo que `dequeue` dejó en la lista de procesamiento."""
        ...

    def abandon_inflight(self) -> list[EvalJob]:
        """Lo que quedó en procesamiento de un arranque anterior. Se saca de ella."""
        ...

    def dead_letter(self, job: EvalJob, *, reason: str, error: str = "") -> None: ...

    def dead_letters(self) -> list[dict[str, object]]: ...

    def set_status(self, job_id: str, status: Mapping[str, Any]) -> None: ...

    def status(self, job_id: str) -> dict[str, Any] | None: ...

    def pending(self) -> int: ...


def initial_status(job: EvalJob) -> dict[str, Any]:
    return {
        "job_id": job.job_id,
        "state": QUEUED,
        "request": job.request,
        "estimate": job.estimate,
        "actor": job.actor,
        "enqueued_at": job.enqueued_at,
        "started_at": None,
        "finished_at": None,
        "progress": None,
        "run_id": None,
        "code": None,
        "error": "",
        "log": "",
    }


def update_status(queue: EvalQueue, job: EvalJob, **changes: Any) -> dict[str, Any]:
    """Lee, cambia y vuelve a escribir. Un trabajo solo lo escribe su worker."""
    current = queue.status(job.job_id) or initial_status(job)
    current.update(changes)
    queue.set_status(job.job_id, current)
    return current


def clip_log(text: str) -> str:
    if len(text) <= LOG_LIMIT:
        return text
    return "…\n" + text[-LOG_LIMIT:]


def _dead_payload(job: EvalJob, *, reason: str, error: str) -> str:
    payload: dict[str, object] = {
        "job_id": job.job_id,
        "reason": reason,
        "discarded_at": time.time(),
        "job": job.model_dump(mode="json"),
    }
    if error.strip():
        payload["error"] = clip_log(error.strip())
    return json.dumps(payload, ensure_ascii=False)


def _text(item: object) -> str:
    if isinstance(item, bytes):
        return item.decode(errors="replace")
    return str(item)


class RedisEvalQueue:
    def __init__(
        self,
        *,
        url: str,
        key: str = EVAL_QUEUE_KEY,
        dead_letter_key: str = EVAL_DEAD_LETTER_KEY,
        processing_key: str = EVAL_PROCESSING_KEY,
        status_prefix: str = EVAL_STATUS_PREFIX,
    ) -> None:
        self._client = build_redis_client(url, blocking=True)
        self._key = key
        self._dead = dead_letter_key
        self._processing = processing_key
        self._status = status_prefix
        self._inflight: str | None = None

    def available(self) -> bool:
        try:
            return bool(self._client.ping())
        except redis.exceptions.RedisError:
            return False

    def enqueue(self, job: EvalJob) -> None:
        self.set_status(job.job_id, initial_status(job))
        self._client.rpush(self._key, job.model_dump_json())

    def dequeue(self, *, timeout_s: float = 5.0) -> EvalJob | None:
        try:
            item = self._client.blmove(
                self._key, self._processing, max(1, int(timeout_s)), "LEFT", "RIGHT"
            )
        except Exception as exc:  # noqa: BLE001 - el poll no debe tumbar el worker
            if not is_transient_redis_error(exc):
                raise
            logger.warning("Cola de evaluación no disponible; se reintenta: %s", exc)
            return None
        if item is None:
            return None
        payload = _text(item)
        self._inflight = payload
        try:
            return EvalJob.model_validate_json(payload)
        except ValueError:
            logger.error("Trabajo de evaluación ilegible; se manda a la DLQ")
            self._client.rpush(
                self._dead,
                json.dumps({"reason": "trabajo ilegible", "raw": payload[:2000]}),
            )
            self.ack()
            return None

    def ack(self) -> None:
        if self._inflight is None:
            return
        self._client.lrem(self._processing, 1, self._inflight)
        self._inflight = None

    def abandon_inflight(self) -> list[EvalJob]:
        found: list[EvalJob] = []
        while True:
            item = self._client.lpop(self._processing)
            if item is None:
                break
            try:
                found.append(EvalJob.model_validate_json(_text(item)))
            except ValueError:
                logger.error("Trabajo de evaluación ilegible en procesamiento; se descarta")
        return found

    def dead_letter(self, job: EvalJob, *, reason: str, error: str = "") -> None:
        self._client.rpush(self._dead, _dead_payload(job, reason=reason, error=error))
        self._client.ltrim(self._dead, -EVAL_DEAD_KEEP, -1)

    def dead_letters(self) -> list[dict[str, object]]:
        parsed: list[dict[str, object]] = []
        for item in self._client.lrange(self._dead, 0, -1):
            try:
                entry = json.loads(_text(item))
            except ValueError:
                continue
            if isinstance(entry, dict):
                parsed.append(entry)
        return parsed

    def set_status(self, job_id: str, status: Mapping[str, Any]) -> None:
        self._client.set(
            self._status + job_id,
            json.dumps(dict(status), ensure_ascii=False, default=str),
            ex=EVAL_STATUS_TTL_S,
        )

    def status(self, job_id: str) -> dict[str, Any] | None:
        raw = self._client.get(self._status + job_id)
        if raw is None:
            return None
        try:
            found = json.loads(_text(raw))
        except ValueError:
            return None
        return found if isinstance(found, dict) else None

    def pending(self) -> int:
        return int(self._client.llen(self._key))


class InMemoryEvalQueue:
    """EvalQueue para tests y para un `web` sin Redis."""

    def __init__(self) -> None:
        self._items: deque[str] = deque()
        self._processing: list[str] = []
        self._dead: list[str] = []
        self._status: dict[str, str] = {}

    def enqueue(self, job: EvalJob) -> None:
        self.set_status(job.job_id, initial_status(job))
        self._items.append(job.model_dump_json())

    def dequeue(self, *, timeout_s: float = 5.0) -> EvalJob | None:
        del timeout_s
        if not self._items:
            return None
        payload = self._items.popleft()
        self._processing.append(payload)
        return EvalJob.model_validate_json(payload)

    def ack(self) -> None:
        if self._processing:
            self._processing.pop(0)

    def abandon_inflight(self) -> list[EvalJob]:
        found = [EvalJob.model_validate_json(item) for item in self._processing]
        self._processing.clear()
        return found

    def dead_letter(self, job: EvalJob, *, reason: str, error: str = "") -> None:
        self._dead.append(_dead_payload(job, reason=reason, error=error))

    def dead_letters(self) -> list[dict[str, object]]:
        return [json.loads(item) for item in self._dead]

    def set_status(self, job_id: str, status: Mapping[str, Any]) -> None:
        self._status[job_id] = json.dumps(dict(status), ensure_ascii=False, default=str)

    def status(self, job_id: str) -> dict[str, Any] | None:
        raw = self._status.get(job_id)
        return json.loads(raw) if raw is not None else None

    def pending(self) -> int:
        return len(self._items)
