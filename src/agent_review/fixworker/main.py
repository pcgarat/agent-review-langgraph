from __future__ import annotations

import logging
import time
from pathlib import Path

from agent_review.adapters.http_sandbox import HttpSandboxAdapter, SandboxError
from agent_review.deployment import knobs_reader
from agent_review.domain.models import (
    FixJob,
    FixResolution,
    FixResolutions,
)
from agent_review.errors import is_transient
from agent_review.ports.sandbox import SandboxPort, VerifyRequest
from agent_review.profile import sandbox_timeout_s
from agent_review.queue import (
    FixQueue,
    InMemoryFixQueue,
    InMemoryReviewQueue,
    RedisFixQueue,
    RedisReviewQueue,
    ReviewQueue,
    start_inflight_heartbeat,
)
from agent_review.settings import Settings, get_settings, require_fix_worker_secrets

logger = logging.getLogger(__name__)


def _knobs() -> dict[str, object]:
    return {}


def _knob_int(name: str) -> int | None:
    value = _knobs().get(name)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return int(value)


def _knob_float(name: str) -> float | None:
    value = _knobs().get(name)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
        return None
    return float(value)


def _knob_str(name: str) -> str | None:
    value = _knobs().get(name)
    return value if isinstance(value, str) else None


# Latido que refleja que el worker de fixes sigue vivo (healthcheck de compose).
HEARTBEAT_PATH = "/tmp/reviews-fix-worker-heartbeat"


def build_fix_queue(settings: Settings) -> FixQueue:
    queue = RedisFixQueue(url=settings.redis_url)
    if queue.available():
        return queue
    logger.warning("Redis no disponible en el worker de fixes; cola en memoria")
    return InMemoryFixQueue()


def build_review_queue(settings: Settings) -> ReviewQueue:
    """Cola de reanudacion: la misma de reviews, donde encola la resolucion."""
    queue = RedisReviewQueue(url=settings.redis_url)
    if queue.available():
        return queue
    logger.warning("Redis no disponible; cola de reviews en memoria")
    return InMemoryReviewQueue()


def build_sandbox(settings: Settings) -> SandboxPort:
    """Adaptador HTTP del `sandbox-runner`. Es la unica dependencia externa."""
    return HttpSandboxAdapter(
        base_url=settings.sandbox_runner_url,
        token=settings.sandbox_runner_token,
        timeout_s=sandbox_timeout_s(settings),
    )


def verify_job(
    sandbox: SandboxPort, job: FixJob, *, recipes: list[str] | None = None
) -> FixResolutions:
    """Verifica la wave entera de un job (`POST /verify` por cada `VerifyJob`).

    Secuencial en v1 (el runner es concurrencia 1). Un fallo transitorio del
    runner sube para que el job se reencole; un `SandboxError` (4xx: peticion no
    atendible) se traduce a `outcome="error"` por `VerifyJob`, sin reintentar (el
    fix quedara `NOT_VERIFIABLE`, que es lo honesto: la verificacion no corrio).
    """
    del recipes  # las recipes viajan en cada `VerifyJob` del contrato
    items: list[FixResolution] = []
    for verify in job.wave.jobs:
        request = VerifyRequest(
            run_key=verify.run_key,
            repo=verify.repo,
            head_sha=verify.head_sha,
            patch=verify.patch,
            recipes=verify.recipes,
            targets=verify.targets,
            profile=job.profile,
            console_max_lines=_knob_int("sandbox_console_buffer_lines"),
            docker_bin=_knob_str("sandbox_docker_bin"),
            registry_host=_knob_str("sandbox_registry_host"),
            registry_user=_knob_str("sandbox_registry_user"),
        )
        try:
            report = sandbox.verify(request)
        except SandboxError as exc:
            items.append(FixResolution(run_key=verify.run_key, outcome="error", error=str(exc)))
            continue
        items.append(
            FixResolution(
                run_key=verify.run_key,
                outcome="passed" if report.passed else "failed",
                checks=report.results,
                image_digest=report.image_digest,
            )
        )
    return FixResolutions(items=items)


def _consume(
    queue: FixQueue,
    review_queue: ReviewQueue,
    sandbox: SandboxPort,
    job: FixJob,
    *,
    max_attempts: int,
) -> None:
    """Resuelve una wave y encola la reanudacion. Reintenta ante fallo transitorio.

    `max_attempts` es el del proceso (el default del código). Una wave que trae el
    suyo, publicado cuando el worker de reviews la encoló, manda (040 D9).
    """
    if job.max_attempts is not None:
        max_attempts = job.max_attempts
    # Idempotencia (R8): una reentrega tras una caida no relanza el runner.
    done_keys = [v.run_key for v in job.wave.jobs]
    if done_keys and all(queue.is_done(key) for key in done_keys):
        logger.info("Wave %s ya resuelta; no se relanza la verificacion", job.review_key)
        return
    try:
        resolutions = verify_job(sandbox, job)
    except Exception as exc:
        if is_transient(exc):
            logger.warning(
                "Fallo transitorio verificando %s (%s); se reencola", job.review_key, exc
            )
        else:
            logger.exception("Fallo inesperado verificando %s", job.review_key)
        _requeue_or_drop(queue, job, max_attempts=max_attempts)
        return
    # Primero la reanudacion, despues la marca: una caida (o un Redis caido) entre
    # ambas deja la wave sin marcar y una reentrega la vuelve a resolver (el runner
    # es idempotente por `run_key`). Al reves, la reentrega veria la wave marcada y
    # saldria sin encolar nada: la reanudacion se perderia hasta el TTL. Una
    # reanudacion duplicada es inocua: el worker de reviews descarta la que no
    # corresponde a la wave pendiente del hilo.
    resume = job.request.model_copy(update={"fix_resolution": resolutions})
    review_queue.enqueue(resume)
    for key in done_keys:
        queue.mark_done(key)
    logger.info(
        "Wave %s resuelta (%d verificacion(es)); reanudacion encolada",
        job.review_key,
        len(resolutions.items),
    )


def _requeue_or_drop(queue: FixQueue, job: FixJob, *, max_attempts: int) -> None:
    if job.attempts + 1 >= max_attempts:
        logger.error(
            "Wave %s agoto los %d intentos; se manda a la DLQ de fixes",
            job.review_key,
            max_attempts,
        )
        queue.dead_letter(job, reason=f"intentos agotados ({max_attempts})")
        return
    retry = job.model_copy(update={"attempts": job.attempts + 1})
    queue.enqueue(retry)
    logger.warning(
        "Wave %s reencolada para el intento %d/%d",
        job.review_key,
        retry.attempts + 1,
        max_attempts,
    )


def start_heartbeat(path: str = HEARTBEAT_PATH, interval_s: float = 10.0) -> None:
    import threading

    def _loop() -> None:
        while True:
            _touch_heartbeat(path)
            time.sleep(interval_s)

    threading.Thread(target=_loop, name="fix-worker-heartbeat", daemon=True).start()


def _touch_heartbeat(path: str = HEARTBEAT_PATH) -> None:
    try:
        Path(path).write_text(str(time.time()), encoding="utf-8")
    except OSError:
        logger.debug("No se pudo escribir el latido del worker de fixes en %s", path)


def run_forever(
    *,
    settings: Settings | None = None,
    queue: FixQueue | None = None,
    review_queue: ReviewQueue | None = None,
    sandbox: SandboxPort | None = None,
    poll_s: float | None = None,
) -> None:
    settings = settings or get_settings()
    global _knobs
    _knobs = knobs_reader(settings.redis_url)
    require_fix_worker_secrets(settings)
    logging.basicConfig(level=settings.log_level)
    queue = queue or build_fix_queue(settings)
    review_queue = review_queue or build_review_queue(settings)
    sandbox = sandbox or build_sandbox(settings)
    poll = poll_s if poll_s is not None else settings.fix_poll_s
    logger.info("Worker de fixes arrancado (Fase 3-E7)")
    start_heartbeat()
    start_inflight_heartbeat(queue)
    while True:
        published = _knob_float("fix_poll_s")
        poll_once(
            queue,
            review_queue,
            sandbox,
            poll_s=published if poll_s is None and published is not None else poll,
            max_attempts=settings.max_fix_attempts_job,
        )


def poll_once(
    queue: FixQueue,
    review_queue: ReviewQueue,
    sandbox: SandboxPort,
    *,
    poll_s: float,
    max_attempts: int,
) -> None:
    """Una vuelta del bucle: saca un job y lo resuelve sin tumbar el proceso.

    Se confirma el job solo si `_consume` termina sin lanzar. Un reencolado o un
    pase a la DLQ tras un fallo de verificacion tambien confirman. Si lanza —el
    encolado de la reanudacion, el del reintento o la propia DLQ— no se confirma:
    el job sigue en vuelo y `reclaim_inflight` lo reintenta. Se registra y se sigue.
    """
    try:
        queue.reclaim_inflight()
        job = queue.dequeue(timeout_s=poll_s)
        if job is None:
            return
        try:
            _consume(queue, review_queue, sandbox, job, max_attempts=max_attempts)
        except Exception:
            logger.exception(
                "Fallo resolviendo la wave %s; no se confirma y la reclamacion lo reintentara",
                job.review_key,
            )
            return
        queue.ack()
    except Exception:
        logger.exception("Fallo inesperado en el worker de fixes; se sigue con el siguiente job")


def main() -> None:
    run_forever()


if __name__ == "__main__":
    main()
