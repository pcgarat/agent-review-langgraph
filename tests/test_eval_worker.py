"""Cola `reviews:evals` y el `eval-worker` (083 GE6, GE7)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import fakeredis
import pytest

from agent_review import eval_jobs
from agent_review.eval_jobs import EvalRequest
from agent_review.eval_queue import (
    DONE,
    EVAL_DEAD_KEEP,
    FAILED,
    QUEUED,
    EvalJob,
    EvalQueue,
    InMemoryEvalQueue,
    RedisEvalQueue,
)
from agent_review.eval_recordings import MemoryRecordingStore
from agent_review.eval_runs import MemoryEvalRunStore
from agent_review.evalworker import main as worker

GOLD = Path(__file__).resolve().parents[1] / "tests" / "eval" / "gold"


def _redis_queue(client: fakeredis.FakeRedis | None = None) -> RedisEvalQueue:
    queue = RedisEvalQueue(url="redis://localhost:6379/0")
    queue._client = client or fakeredis.FakeRedis(decode_responses=True)  # type: ignore[assignment]
    return queue


@pytest.fixture(params=["memoria", "redis"])
def queue(request: pytest.FixtureRequest) -> EvalQueue:
    if request.param == "memoria":
        return InMemoryEvalQueue()
    return _redis_queue()


def _job(**fields: Any) -> EvalJob:
    # La medida de siempre: las grabaciones versionadas son de `correctness` (088).
    request = EvalRequest(**{"config": "correctness", **fields})
    return EvalJob(request=request.to_dict(), actor="ana")


def test_encolar_deja_el_estado_en_cola_y_el_trabajo_sale_entero(queue: EvalQueue) -> None:
    job = _job(cases=("s-reembolso",))
    queue.enqueue(job)
    status = queue.status(job.job_id)
    assert status is not None
    assert status["state"] == QUEUED
    assert status["actor"] == "ana"
    assert queue.pending() == 1
    taken = queue.dequeue(timeout_s=1)
    assert taken == job
    queue.ack()
    assert queue.pending() == 0
    assert queue.abandon_inflight() == []


def test_lo_que_quedo_en_vuelo_no_vuelve_a_la_cola() -> None:
    client = fakeredis.FakeRedis(decode_responses=True)
    first = _redis_queue(client)
    job = _job(mode="record", cases=("s-reembolso",))
    first.enqueue(job)
    assert first.dequeue(timeout_s=1) is not None

    restarted = _redis_queue(client)
    assert worker.close_abandoned(restarted) == 1
    assert restarted.pending() == 0
    [dead] = restarted.dead_letters()
    assert dead["job_id"] == job.job_id
    assert "no se repite solo" in str(dead["reason"])
    status = restarted.status(job.job_id)
    assert status is not None and status["state"] == FAILED


def test_la_dlq_guarda_los_ultimos() -> None:
    queue = _redis_queue()
    for _ in range(EVAL_DEAD_KEEP + 3):
        queue.dead_letter(_job(), reason="x")
    assert len(queue.dead_letters()) == EVAL_DEAD_KEEP


def test_un_replay_encolado_deja_su_corrida_y_el_avance(queue: EvalQueue) -> None:
    job = _job(cases=("s-reembolso",), origin="cli")
    queue.enqueue(job)
    taken = queue.dequeue(timeout_s=1)
    assert taken is not None
    runs = MemoryEvalRunStore()
    worker.run_job(queue, taken, store=runs)
    queue.ack()
    status = queue.status(job.job_id)
    assert status is not None
    assert status["state"] == DONE
    assert status["code"] == 0
    assert status["progress"] == {
        "case": "s-reembolso",
        "index": 0,
        "total": 1,
        "state": "termina",
    }
    assert '"recall"' in status["log"]
    run = runs.get(str(status["run_id"]))
    assert run is not None
    assert run.origin == "escritorio"


def test_grabar_desde_un_trabajo_nunca_escribe_en_el_caso(
    queue: EvalQueue, monkeypatch: pytest.MonkeyPatch
) -> None:
    harness, _banco = eval_jobs.load_modules()
    case = harness.load_case(GOLD / "s-reembolso")
    versioned = harness.Recording.load(GOLD / "s-reembolso" / "recorded.json")

    def _live(_ctx: Any, *, recording: Any, role: str = "correctness", tracker: Any = None) -> Any:
        return harness.RecordingLlm(
            harness.ReplayLlm(versioned, case, role=role), recording, role=role, tracker=tracker
        )

    monkeypatch.setattr(eval_jobs, "_live_llm", _live)
    fichero = GOLD / "s-reembolso" / "recorded.json"
    antes = fichero.read_bytes()
    # Aunque la petición diga `file`, el trabajo graba en una candidata.
    job = _job(mode="record", cases=("s-reembolso",), sink="file")
    queue.enqueue(job)
    taken = queue.dequeue(timeout_s=1)
    assert taken is not None
    grabaciones = MemoryRecordingStore()
    worker.run_job(queue, taken, store=MemoryEvalRunStore(), recordings=grabaciones)
    assert fichero.read_bytes() == antes
    assert len(grabaciones.list("s-reembolso")) == 1
    status = queue.status(job.job_id)
    assert status is not None and status["state"] == DONE


def test_un_trabajo_que_no_se_puede_correr_va_a_la_dlq_con_el_motivo(queue: EvalQueue) -> None:
    job = _job(candidate="gr-nada")
    queue.enqueue(job)
    taken = queue.dequeue(timeout_s=1)
    assert taken is not None
    worker.run_job(queue, taken, recordings=MemoryRecordingStore())
    status = queue.status(job.job_id)
    assert status is not None
    assert status["state"] == FAILED
    assert "no existe la candidata" in status["error"]
    [dead] = queue.dead_letters()
    assert dead["job_id"] == job.job_id


def test_una_vuelta_confirma_el_trabajo_aunque_falle(
    queue: EvalQueue, monkeypatch: pytest.MonkeyPatch
) -> None:
    def _rompe(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("se cae")

    monkeypatch.setattr(worker, "run_job", _rompe)
    queue.enqueue(_job())
    worker.poll_once(queue, poll_s=1)
    assert queue.pending() == 0
    assert queue.abandon_inflight() == []


def test_sin_redis_el_worker_espera_y_no_lee_otra_cola(monkeypatch: pytest.MonkeyPatch) -> None:
    """Una cola en memoria de reserva dejaría lo que encola `web` «en cola» para siempre."""
    respuestas = iter([False, False, True])
    monkeypatch.setattr(RedisEvalQueue, "available", lambda self: next(respuestas))
    esperas: list[float] = []
    built = worker.build_queue(
        worker.Settings(redis_url="redis://redis:6379/0"), retry_s=0.5, sleep=esperas.append
    )
    assert isinstance(built, RedisEvalQueue)
    assert esperas == [0.5, 0.5]
