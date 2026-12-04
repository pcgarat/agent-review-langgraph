from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime
from typing import Protocol, runtime_checkable

import redis

from agent_review.domain.models import ReviewRequest
from agent_review.domain.pending import PendingReview, PendingStatus
from agent_review.redis_utils import build_redis_client

logger = logging.getLogger(__name__)

KEY_PREFIX = "reviews:pending"
# La ventana de vida del registro debe superar el TTL de la review para poder
# degradarla, pero no ser eterna: los zombies se descartan solos.
DEFAULT_TTL_S = 7 * 24 * 3600
# Reintentos del WATCH ante escrituras concurrentes del mismo registro. Si se
# agotan, el error sube: el webhook libera el claim y el CI puede repetir.
_CAS_ATTEMPTS = 5


@runtime_checkable
class PendingStore(Protocol):
    def observe(self, request: ReviewRequest, tool: str, payload: str) -> PendingStatus: ...

    def get(self, key: str) -> PendingReview | None: ...

    def due(self, *, now: datetime | None = None) -> list[PendingReview]: ...

    def sweep(self, *, now: datetime | None = None) -> list[PendingReview]: ...

    def mark_degraded_enqueued(self, key: str, *, now: datetime | None = None) -> None:
        """Persiste DEGRADED después de encolar. No-op si ya no procede."""
        ...


class RedisPendingStore:
    """Registra, por review, que artefactos del CI han llegado.

    Un fallo de Redis se propaga. El registro en memoria es otro store
    (`InMemoryPendingStore`), el que se construye cuando no hay Redis: no es
    un respaldo de este proceso.
    """

    def __init__(
        self,
        *,
        url: str,
        expected_tools: list[str] | None = None,
        ttl_ready_s: float = 1200.0,
        ttl_pending_s: float = 24 * 3600.0,
        key_ttl_s: int = DEFAULT_TTL_S,
        key: str = KEY_PREFIX,
    ) -> None:
        self._client = build_redis_client(url)
        self._key = key
        self._expected = expected_tools or []
        self._ttl_ready_s = ttl_ready_s
        self._ttl_pending_s = ttl_pending_s
        self._key_ttl_s = key_ttl_s

    def available(self) -> bool:
        try:
            return bool(self._client.ping())
        except redis.exceptions.RedisError:
            return False

    def _entry_key(self, key: str) -> str:
        return f"{self._key}:{key}"

    def _update(
        self,
        entry_key: str,
        apply: Callable[[PendingReview | None], PendingReview | None],
    ) -> PendingReview | None:
        """GET, mutación en Python y SET. Escribe solo si la clave no cambió.

        `apply` devuelve la review a guardar, o None para no escribir. La
        lógica de `observe` y `resolve_timeout` se queda en el modelo.
        """
        last: redis.exceptions.WatchError | None = None
        for _ in range(_CAS_ATTEMPTS):
            with self._client.pipeline() as pipe:
                try:
                    pipe.watch(entry_key)  # type: ignore[no-untyped-call]
                    raw = pipe.get(entry_key)
                    current = PendingReview.model_validate_json(raw) if raw is not None else None
                    updated = apply(current)
                    if updated is None:
                        pipe.unwatch()
                        return None
                    pipe.multi()
                    pipe.set(entry_key, updated.model_dump_json(), ex=self._key_ttl_s)
                    pipe.execute()
                    return updated
                except redis.exceptions.WatchError as exc:
                    last = exc
        assert last is not None
        raise last

    def observe(self, request: ReviewRequest, tool: str, payload: str) -> PendingStatus:
        entry_key = self._entry_key(request.idempotency_key)

        def apply(current: PendingReview | None) -> PendingReview:
            review = current or PendingReview(
                request=request,
                expected_tools=list(self._expected),
                ttl_ready_s=self._ttl_ready_s,
                ttl_pending_s=self._ttl_pending_s,
            )
            review.observe(tool, payload)
            return review

        updated = self._update(entry_key, apply)
        assert updated is not None
        return updated.status

    def get(self, key: str) -> PendingReview | None:
        raw = self._client.get(self._entry_key(key))
        if raw is None:
            return None
        try:
            return PendingReview.model_validate_json(raw)
        except ValueError:
            logger.error("Registro pending corrupto para %s", key)
            return None

    def due(self, *, now: datetime | None = None) -> list[PendingReview]:
        """Vencidas o ya degradadas. No escribe: quien degrada es el barrido del worker."""
        found: list[PendingReview] = []
        for key in self._client.scan_iter(match=f"{self._key}:*"):
            raw = self._client.get(key)
            if raw is None:
                continue
            try:
                review = PendingReview.model_validate_json(raw)
            except ValueError:
                logger.error("Registro pending corrupto al listar")
                continue
            if review.status is PendingStatus.DEGRADED or review.is_expired(now=now):
                found.append(review)
        return found

    def sweep(self, *, now: datetime | None = None) -> list[PendingReview]:
        resolved: list[PendingReview] = []
        for key in self._client.scan_iter(match=f"{self._key}:*"):
            entry_key = key if isinstance(key, str) else key.decode()

            def apply(current: PendingReview | None) -> PendingReview | None:
                if current is None or current.resolve_timeout(now=now) is None:
                    return None
                return current

            review = self._update(entry_key, apply)
            if review is not None:
                resolved.append(review)
        return resolved

    def mark_degraded_enqueued(self, key: str, *, now: datetime | None = None) -> None:
        entry_key = self._entry_key(key)

        def apply(current: PendingReview | None) -> PendingReview | None:
            if current is None or not current.mark_degraded_enqueued(now=now):
                return None
            return current

        self._update(entry_key, apply)
