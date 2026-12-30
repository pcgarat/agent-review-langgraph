"""Cola `reviews:analyses` y pasos en directo del analista (090 AN5)."""

from __future__ import annotations

from typing import Any

import fakeredis
import pytest
import redis

from agent_review.analyst import queue as module
from agent_review.analyst.model import new_session_id
from agent_review.analyst.ports import AnalystQueue
from agent_review.analyst.queue import (
    ANALYSES_KEY,
    CANCEL_PREFIX,
    EVENT_TEXT_MAX,
    EVENTS_PREFIX,
    PROCESSING_KEY,
    InMemoryAnalystQueue,
    RedisAnalystQueue,
)


def _redis_queue(client: Any = None) -> RedisAnalystQueue:
    queue = RedisAnalystQueue(url="redis://localhost:6379/0")
    queue._client = client or fakeredis.FakeRedis(decode_responses=True)
    return queue


@pytest.fixture(params=["memoria", "redis"])
def queue(request: pytest.FixtureRequest) -> AnalystQueue:
    return InMemoryAnalystQueue() if request.param == "memoria" else _redis_queue()


def _step(n: int) -> dict[str, Any]:
    return {"at": float(n), "kind": "paso", "text": f"paso {n}"}


def _texts(events: list[dict[str, Any]]) -> list[str]:
    return [event["text"] for event in events]


def test_las_sesiones_salen_en_orden_y_confirmadas_no_quedan_en_vuelo(queue: AnalystQueue) -> None:
    first, second = new_session_id(), new_session_id()
    queue.enqueue(first)
    queue.enqueue(second)
    assert queue.dequeue(timeout_s=1) == first
    queue.ack()
    assert queue.dequeue(timeout_s=1) == second
    queue.ack()
    assert queue.dequeue(timeout_s=1) is None
    assert queue.abandon_inflight() == []


def test_lo_que_quedo_a_medias_se_devuelve_una_vez_y_no_vuelve_a_salir(queue: AnalystQueue) -> None:
    session_id = new_session_id()
    queue.enqueue(session_id)
    assert queue.dequeue(timeout_s=1) == session_id
    assert queue.abandon_inflight() == [session_id]
    assert queue.abandon_inflight() == []
    assert queue.dequeue(timeout_s=1) is None


def test_otro_arranque_recoge_lo_del_anterior() -> None:
    client = fakeredis.FakeRedis(decode_responses=True)
    before = _redis_queue(client)
    session_id = new_session_id()
    before.enqueue(session_id)
    assert before.dequeue(timeout_s=1) == session_id
    assert _redis_queue(client).abandon_inflight() == [session_id]


def test_un_identificador_ilegible_se_descarta() -> None:
    client = fakeredis.FakeRedis(decode_responses=True)
    queue = _redis_queue(client)
    client.rpush(ANALYSES_KEY, "../../etc")
    client.rpush(PROCESSING_KEY, "no-es-una-sesion")
    assert queue.dequeue(timeout_s=1) is None
    assert queue.abandon_inflight() == []
    assert client.llen(PROCESSING_KEY) == 0


class _Broken:
    """Un Redis que se ha caído."""

    def __init__(self, error: Exception) -> None:
        self._error = error

    def __getattr__(self, name: str) -> Any:
        def _fail(*args: object, **kwargs: object) -> Any:
            raise self._error

        return _fail


def test_un_corte_de_redis_no_tumba_la_espera_ni_la_sesion_en_curso() -> None:
    queue = _redis_queue(_Broken(redis.exceptions.ConnectionError("reiniciando")))
    assert queue.dequeue(timeout_s=1) is None
    assert queue.cancel_requested("an-00000000") is False
    queue.append_event("an-00000000", _step(1))
    assert queue.available() is False
    # Quien pide cancelar sí se entera de que no se pudo.
    with pytest.raises(redis.exceptions.ConnectionError):
        queue.request_cancel("an-00000000")


def test_un_fallo_que_no_es_de_redis_no_se_calla() -> None:
    queue = _redis_queue(_Broken(ValueError("programa mal escrito")))
    with pytest.raises(ValueError):
        queue.dequeue(timeout_s=1)


def test_cancelar_es_de_una_sesion(queue: AnalystQueue) -> None:
    first, second = new_session_id(), new_session_id()
    queue.request_cancel(first)
    assert queue.cancel_requested(first)
    assert not queue.cancel_requested(second)


def test_los_pasos_se_leen_desde_el_cursor(queue: AnalystQueue) -> None:
    session_id = new_session_id()
    assert queue.events(session_id) == ([], 0)
    for n in range(3):
        queue.append_event(session_id, _step(n))
    found, cursor = queue.events(session_id)
    assert _texts(found) == ["paso 0", "paso 1", "paso 2"]
    assert queue.events(session_id, after=cursor) == ([], cursor)
    queue.append_event(session_id, _step(3))
    found, cursor = queue.events(session_id, after=cursor)
    assert _texts(found) == ["paso 3"]
    assert cursor == 4
    assert queue.events(new_session_id()) == ([], 0)


def test_el_cursor_sigue_valiendo_cuando_la_lista_se_recorta(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(module, "EVENTS_KEEP", 5)
    for queue in (InMemoryAnalystQueue(), _redis_queue()):
        session_id = new_session_id()
        cursor, seen = 0, []
        for n in range(23):
            queue.append_event(session_id, _step(n))
            if n % 3 == 0:
                found, cursor = queue.events(session_id, after=cursor)
                seen += _texts(found)
        found, cursor = queue.events(session_id, after=cursor)
        # Ni uno repetido ni uno perdido, aunque la lista solo guarde cinco.
        assert seen + _texts(found) == [f"paso {n}" for n in range(23)]
        assert cursor == 23
        # Quien llega tarde ve los últimos; los recortados ya no están.
        assert _texts(queue.events(session_id)[0]) == [f"paso {n}" for n in range(18, 23)]
        assert _texts(queue.events(session_id, after=2)[0])[0] == "paso 18"


def test_un_cursor_de_otra_lista_empieza_de_nuevo(queue: AnalystQueue) -> None:
    session_id = new_session_id()
    queue.append_event(session_id, _step(0))
    found, cursor = queue.events(session_id, after=99)
    assert _texts(found) == ["paso 0"]
    assert cursor == 1


def test_un_paso_enorme_se_corta(queue: AnalystQueue) -> None:
    session_id = new_session_id()
    queue.append_event(session_id, {"at": 1.0, "kind": "paso", "text": "x" * (EVENT_TEXT_MAX * 2)})
    [event], _cursor = queue.events(session_id)
    assert len(event["text"]) == EVENT_TEXT_MAX


def test_lo_de_una_sesion_caduca() -> None:
    client = fakeredis.FakeRedis(decode_responses=True)
    queue = _redis_queue(client)
    session_id = new_session_id()
    queue.append_event(session_id, _step(0))
    queue.request_cancel(session_id)
    keys = {str(key) for key in client.keys("*")}
    assert keys == {
        CANCEL_PREFIX + session_id,
        EVENTS_PREFIX + session_id,
        EVENTS_PREFIX + session_id + ":total",
    }
    assert all(client.ttl(key) > 0 for key in keys)
