from __future__ import annotations

from datetime import UTC, datetime, timedelta

import fakeredis
import pytest
import redis

from agent_review.domain.models import ReviewRequest
from agent_review.domain.pending import InMemoryPendingStore, PendingReview, PendingStatus
from agent_review.pending_store import RedisPendingStore


def _request(sha: str = "abc") -> ReviewRequest:
    return ReviewRequest(repo="cqm/emotivoo-v2", pr_id=42, head_sha=sha, pipeline_id="7")


def test_barrera_pasa_a_ready_cuando_llegan_todos() -> None:
    review = PendingReview(request=_request(), expected_tools=["phpstan", "php-cs-fixer"])
    assert review.observe("phpstan", "{}") is PendingStatus.PENDING
    assert review.missing == ["php-cs-fixer"]
    assert review.observe("php-cs-fixer", "{}") is PendingStatus.READY
    assert review.missing == []


def test_observar_un_artefacto_no_retrocede_el_estado() -> None:
    review = PendingReview(request=_request(), expected_tools=["phpstan"])
    assert review.observe("phpstan", "{}") is PendingStatus.READY
    # Un reintento del CI no debe reabrir una review ya completa.
    assert review.observe("otro", "{}") is PendingStatus.READY
    assert review.status is PendingStatus.READY


def test_ttl_ready_degrada_si_falta_algun_artefacto() -> None:
    start = datetime(2026, 1, 1, tzinfo=UTC)
    review = PendingReview(
        request=_request(),
        expected_tools=["phpstan", "php-cs-fixer"],
        created_at=start,
        ttl_ready_s=60,
        ttl_pending_s=3600,
    )
    review.observe("phpstan", "{}", now=start)
    assert review.resolve_timeout(now=start + timedelta(seconds=59)) is None
    assert review.resolve_timeout(now=start + timedelta(seconds=61)) is PendingStatus.DEGRADED
    assert review.missing == ["php-cs-fixer"]


def test_ttl_pending_degrada_si_no_llego_nada() -> None:
    start = datetime(2026, 1, 1, tzinfo=UTC)
    review = PendingReview(
        request=_request(), expected_tools=["phpstan"], created_at=start, ttl_pending_s=600
    )
    assert review.resolve_timeout(now=start + timedelta(seconds=599)) is None
    assert review.resolve_timeout(now=start + timedelta(seconds=601)) is PendingStatus.DEGRADED


def test_un_solo_artefacto_no_usa_el_ttl_largo() -> None:
    # Con un artefacto recibido, el reloj que manda es el de "ready", no el de "pending".
    start = datetime(2026, 1, 1, tzinfo=UTC)
    review = PendingReview(
        request=_request(),
        expected_tools=["phpstan", "php-cs-fixer"],
        created_at=start,
        ttl_ready_s=60,
        ttl_pending_s=100000,
    )
    review.observe("phpstan", "{}", now=start)
    assert review.resolve_timeout(now=start + timedelta(seconds=61)) is PendingStatus.DEGRADED


def test_store_en_memoria_agrupa_por_review_y_barre() -> None:
    store = InMemoryPendingStore(expected_tools=["phpstan", "php-cs-fixer"])
    request = _request()
    assert store.observe(request, "phpstan", "{}") is PendingStatus.PENDING
    assert store.ready() == []

    assert store.observe(request, "php-cs-fixer", "{}") is PendingStatus.READY
    assert [r.key for r in store.ready()] == [request.idempotency_key]


def test_store_en_memoria_degrada_por_ttl() -> None:
    store = InMemoryPendingStore(expected_tools=["phpstan", "php-cs-fixer"])
    request = _request()
    store.observe(request, "phpstan", "{}", ttl_ready_s=0)
    resolved = store.sweep()
    assert [r.status for r in resolved] == [PendingStatus.DEGRADED]


def test_due_lista_la_vencida_sin_degradarla() -> None:
    store = InMemoryPendingStore(expected_tools=["phpstan", "otro"])
    request = _request()
    start = datetime(2026, 1, 1, tzinfo=UTC)
    store.observe(request, "phpstan", "{}", ttl_ready_s=60)
    review = store.get(request.idempotency_key)
    assert review is not None
    review.created_at = start
    later = start + timedelta(seconds=61)
    assert [item.key for item in store.due(now=later)] == [review.key]
    assert review.status is PendingStatus.PENDING
    assert store.sweep(now=later)
    assert review.status is PendingStatus.DEGRADED
    assert [item.key for item in store.due(now=later)] == [review.key]


def test_los_tools_esperados_son_por_review_no_globales() -> None:
    # Contrato de la barrera: el conjunto esperado lo declara el perfil del repo.
    review = PendingReview(request=_request(), expected_tools=["phpstan"])
    assert review.observe("phpstan", "{}") is PendingStatus.READY


def test_json_viejo_sin_marca_de_encolado_sigue_validando() -> None:
    review = PendingReview(request=_request(), expected_tools=["phpstan"])
    raw = review.model_dump(mode="json")
    raw.pop("degraded_enqueued_at")
    loaded = PendingReview.model_validate(raw)
    assert loaded.degraded_enqueued_at is None
    assert loaded.status is PendingStatus.PENDING


class _Rival:
    """Entre el GET y el SET, otro cliente escribe la clave."""

    def __init__(self, client: fakeredis.FakeRedis, other: fakeredis.FakeRedis) -> None:
        self._client = client
        self._other = other
        self._left = 0
        self._key = ""
        self._payload = ""
        self._rotate: ReviewRequest | None = None
        self._n = 0

    def plant(
        self,
        key: str,
        payload: str,
        *,
        times: int = 1,
        rotate: ReviewRequest | None = None,
    ) -> None:
        self._key = key
        self._payload = payload
        self._left = times
        self._rotate = rotate
        self._n = 0

    def get(self, key: str) -> str | None:
        return self._client.get(key)

    def pipeline(self) -> _RivalPipe:
        return _RivalPipe(self)


class _RivalPipe:
    def __init__(self, rival: _Rival) -> None:
        self._rival = rival
        self._pipe = rival._client.pipeline()

    def __enter__(self) -> _RivalPipe:
        self._pipe.__enter__()
        return self

    def __exit__(self, *exc: object) -> bool | None:
        return self._pipe.__exit__(*exc)

    def watch(self, key: str) -> object:
        return self._pipe.watch(key)

    def get(self, key: str) -> str | None:
        raw = self._pipe.get(key)
        rival = self._rival
        if rival._left and key == rival._key:
            rival._left -= 1
            rival._n += 1
            body = rival._payload
            if rival._rotate is not None:
                body = PendingReview(
                    request=rival._rotate,
                    expected_tools=["phpstan"],
                    received={"phpstan": str(rival._n)},
                ).model_dump_json()
            rival._other.set(key, body)
        return raw

    def unwatch(self) -> object:
        return self._pipe.unwatch()

    def multi(self) -> object:
        return self._pipe.multi()

    def set(self, *args: object, **kwargs: object) -> object:
        return self._pipe.set(*args, **kwargs)

    def execute(self) -> object:
        return self._pipe.execute()


def _redis_store(
    tools: list[str],
) -> tuple[RedisPendingStore, fakeredis.FakeRedis, fakeredis.FakeRedis, _Rival]:
    server = fakeredis.FakeServer()
    client = fakeredis.FakeRedis(server=server, decode_responses=True)
    other = fakeredis.FakeRedis(server=server, decode_responses=True)
    rival = _Rival(client, other)
    store = RedisPendingStore(url="redis://unused", expected_tools=tools)
    store._client = rival
    return store, client, other, rival


def test_observe_concurrente_no_pisa_el_otro_artefacto() -> None:
    store, _client, _other, rival = _redis_store(["phpstan", "php-cs-fixer"])
    request = _request()
    intruder = PendingReview(request=request, expected_tools=["phpstan", "php-cs-fixer"])
    intruder.observe("php-cs-fixer", "fixer")
    rival.plant(store._entry_key(request.idempotency_key), intruder.model_dump_json())

    status = store.observe(request, "phpstan", "stan")

    saved = store.get(request.idempotency_key)
    assert saved is not None
    assert status is PendingStatus.READY
    assert saved.received == {"phpstan": "stan", "php-cs-fixer": "fixer"}


def test_marcar_degradada_no_pisa_un_ready_concurrente() -> None:
    store, client, _other, rival = _redis_store(["phpstan", "php-cs-fixer"])
    request = _request()
    store.observe(request, "phpstan", "stan")
    current = store.get(request.idempotency_key)
    assert current is not None
    current.created_at = datetime(2026, 1, 1, tzinfo=UTC)
    current.ttl_ready_s = 60
    entry = store._entry_key(request.idempotency_key)
    client.set(entry, current.model_dump_json())
    ready = current.model_copy(deep=True)
    ready.observe("php-cs-fixer", "fixer")
    assert ready.status is PendingStatus.READY
    rival.plant(entry, ready.model_dump_json())

    store.mark_degraded_enqueued(request.idempotency_key)

    saved = store.get(request.idempotency_key)
    assert saved is not None
    assert saved.status is PendingStatus.READY
    assert saved.received["php-cs-fixer"] == "fixer"
    assert saved.degraded_enqueued_at is None


def test_observe_propaga_si_el_conflicto_no_cesa() -> None:
    store, _client, _other, rival = _redis_store(["phpstan"])
    request = _request()
    rival.plant(store._entry_key(request.idempotency_key), "", times=10, rotate=request)
    with pytest.raises(redis.WatchError):
        store.observe(request, "phpstan", "stan")


def test_redis_caido_no_escribe_en_memoria() -> None:
    class _Down:
        def get(self, key: str) -> str:
            raise redis.exceptions.ConnectionError("down")

        def pipeline(self) -> object:
            raise redis.exceptions.ConnectionError("down")

        def scan_iter(self, match: str | None = None) -> object:
            raise redis.exceptions.ConnectionError("down")

    store = RedisPendingStore(url="redis://unused", expected_tools=["phpstan"])
    store._client = _Down()
    assert not hasattr(store, "_fallback")
    with pytest.raises(redis.exceptions.RedisError):
        store.get("k")
    with pytest.raises(redis.exceptions.RedisError):
        store.due()
    with pytest.raises(redis.exceptions.RedisError):
        store.sweep()
    with pytest.raises(redis.exceptions.RedisError):
        store.observe(_request(), "phpstan", "{}")
