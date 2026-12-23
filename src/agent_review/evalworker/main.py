from __future__ import annotations

import io
import logging
import threading
import time
import traceback
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

from agent_review.eval_jobs import EvalRefused, EvalRequest, measure_errors, run_eval
from agent_review.eval_queue import (
    DONE,
    FAILED,
    RUNNING,
    EvalJob,
    EvalQueue,
    RedisEvalQueue,
    clip_log,
    update_status,
)
from agent_review.eval_recordings import RecordingStore
from agent_review.eval_runs import EvalRunStore
from agent_review.settings import Settings, get_settings

logger = logging.getLogger(__name__)

# Latido que refleja que el worker de evaluación sigue vivo (healthcheck de compose).
HEARTBEAT_PATH = "/tmp/reviews-eval-worker-heartbeat"
ABANDONED = (
    "el eval-worker se reinició con el trabajo a medias; no se repite solo para no "
    "volver a gastar sin confirmar"
)


def build_queue(
    settings: Settings,
    *,
    retry_s: float = 2.0,
    sleep: Callable[[float], None] = time.sleep,
) -> EvalQueue:
    """La cola de Redis, cuando responda.

    No hay cola en memoria de reserva: `web` encola en Redis, y un worker que
    leyera otra cola dejaría cada medida «en cola» para siempre. Sin latido
    mientras espera, el healthcheck lo marca enfermo.
    """
    queue = RedisEvalQueue(url=settings.redis_url)
    while not queue.available():
        logger.warning("Redis no responde; el worker de evaluación espera %.0f s", retry_s)
        sleep(retry_s)
    return queue


def job_request(job: EvalJob) -> EvalRequest:
    """La petición del trabajo. Desde aquí una grabación nunca escribe en el repo."""
    request = EvalRequest.from_dict(job.request)
    return replace(request, origin="escritorio", sink="candidate", compare=None)


def close_abandoned(queue: EvalQueue) -> int:
    """Lo que quedó a medias de un arranque anterior va a la DLQ, no se repite."""
    abandoned = queue.abandon_inflight()
    for job in abandoned:
        queue.dead_letter(job, reason=ABANDONED)
        update_status(queue, job, state=FAILED, finished_at=time.time(), error=ABANDONED)
        logger.error("Trabajo de evaluación %s abandonado a medias", job.job_id)
    return len(abandoned)


def run_job(
    queue: EvalQueue,
    job: EvalJob,
    *,
    store: EvalRunStore | None = None,
    recordings: RecordingStore | None = None,
) -> None:
    """Corre el trabajo y deja su estado. No lanza: el fallo va a la DLQ."""
    buffer = io.StringIO()
    update_status(queue, job, state=RUNNING, started_at=time.time())

    def _progress(event: object) -> None:
        update_status(queue, job, progress=event, log=clip_log(buffer.getvalue()))

    try:
        request = job_request(job)
        outcome = run_eval(
            request,
            out=buffer,
            err=buffer,
            store=store,
            recordings=recordings,
            progress=_progress,
        )
    except EvalRefused as exc:
        _fail(queue, job, buffer, reason=str(exc))
        return
    except measure_errors() as exc:
        _fail(queue, job, buffer, reason=f"medida inválida: {exc}")
        return
    except Exception as exc:
        logger.exception("Fallo inesperado en el trabajo de evaluación %s", job.job_id)
        _fail(queue, job, buffer, reason=f"fallo inesperado: {exc}", error=traceback.format_exc())
        return
    update_status(
        queue,
        job,
        state=DONE,
        finished_at=time.time(),
        run_id=outcome.run_id,
        code=outcome.code,
        log=clip_log(buffer.getvalue()),
    )
    logger.info(
        "Trabajo de evaluación %s cerrado: código %s, corrida %s",
        job.job_id,
        outcome.code,
        outcome.run_id,
    )


def _fail(
    queue: EvalQueue, job: EvalJob, buffer: io.StringIO, *, reason: str, error: str = ""
) -> None:
    queue.dead_letter(job, reason=reason, error=error)
    update_status(
        queue,
        job,
        state=FAILED,
        finished_at=time.time(),
        error=reason,
        log=clip_log(buffer.getvalue()),
    )
    logger.error("Trabajo de evaluación %s a la DLQ: %s", job.job_id, reason)


def poll_once(queue: EvalQueue, *, poll_s: float = 5.0) -> None:
    """Una vuelta: saca un trabajo, lo corre y lo confirma pase lo que pase."""
    try:
        job = queue.dequeue(timeout_s=poll_s)
        if job is None:
            return
        try:
            run_job(queue, job)
        finally:
            queue.ack()
    except Exception:
        logger.exception("Fallo inesperado en el worker de evaluación; se sigue")


def start_heartbeat(path: str = HEARTBEAT_PATH, interval_s: float = 10.0) -> None:
    def _loop() -> None:
        while True:
            _touch_heartbeat(path)
            time.sleep(interval_s)

    threading.Thread(target=_loop, name="eval-worker-heartbeat", daemon=True).start()


def _touch_heartbeat(path: str = HEARTBEAT_PATH) -> None:
    try:
        Path(path).write_text(str(time.time()), encoding="utf-8")
    except OSError:
        logger.debug("No se pudo escribir el latido del worker de evaluación en %s", path)


def run_forever(*, settings: Settings | None = None, queue: EvalQueue | None = None) -> None:
    settings = settings or get_settings()
    logging.basicConfig(level=settings.log_level)
    queue = queue or build_queue(settings)
    closed = close_abandoned(queue)
    logger.info("Worker de evaluación arrancado (083); %d trabajo(s) abandonado(s)", closed)
    start_heartbeat()
    while True:
        poll_once(queue)


def main() -> None:
    run_forever()


if __name__ == "__main__":
    main()
