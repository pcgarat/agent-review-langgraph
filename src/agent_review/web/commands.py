"""Comandos del panel (iniciativa 019, OP29-OP32, W6).

El panel es CQRS-lite: **encola** comandos y nunca muta el estado del grafo (W3).
Toda la semantica de negocio vive aqui, en un puerto pequeno (`ReviewCommands`), de
modo que los endpoints solo validan la sesion y traducen el resultado.

Las tres operaciones son distintas a proposito (spec §5.5):

- **Cancelar**: una review que no ha publicado se aborta limpiamente; una que **ya
  publicado** solo puede cancelar lo pendiente (los comentarios del PR se quedan).
  Para lo que corre o espera en cola basta la marca `reviews:cancel:<key>`; para una
  review **pausada** se encola el `request` marcado, porque no hay ningun nodo que
  mire la marca. Una pausa de **fix** no lleva marca: su cancelacion es una
  reanudacion normal (la wave como no verificable) y la marca la abortaria.
- **Reintentar**: retira la marca (si la review se cancelo) y reencola el `request`
  de un descarte de la DLQ con `attempts=0`.
- **Reanudar**: reencola la reanudacion de una pausa humana. Reanudar **es** decidir:
  una pausa humana espera a una persona, asi que reanudar sin decidir equivale a
  resolver los pendientes como `expired` (lo que ya hace el TTL, pero a peticion).
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from enum import StrEnum
from typing import Protocol

from agent_review.claude_activity import review_target
from agent_review.decision import DecisionError, build_decision
from agent_review.domain.models import (
    DecisionOutcome,
    FindingDecision,
    FixResolution,
    FixResolutions,
    HitlDecision,
    ReviewRequest,
)
from agent_review.domain.paused import PausedReview, PauseKind
from agent_review.paused_store import PausedStore
from agent_review.queue import InFlight, ReviewQueue
from agent_review.teams_bot.decisions import DecisionSubmitter, SubmitStatus

logger = logging.getLogger(__name__)

# Actor de auditoria cuando la sesion no identifica a nadie (dev/test).
DEFAULT_ACTOR = "panel"


class CommandError(Exception):
    """Un comando no aplica al estado actual de la review; la API responde `409`."""


class CommandEffect(StrEnum):
    """Que hizo el comando, para que la UI lo explique sin volver a leer el estado."""

    CANCELLED = "cancelled"  # aborta sin publicar (en cola, en vuelo o pausa humana)
    CANCELLED_PENDING = "cancelled_pending"  # ya habia publicado: solo lo pendiente
    RETRIED = "retried"
    RESUMED = "resumed"
    DECIDED = "decided"  # decision humana explicita encolada (022)
    FORGOTTEN = "forgotten"  # borrado local encolado; el worker lo aplica (ADR-0034)
    RELAUNCHED = "relaunched"  # el mismo borrado y, al terminar, un lanzamiento nuevo


class CancellationMarker(Protocol):
    """Escribe la marca de cancelacion (OP26). El worker la lee en la frontera.

    `clear` la retira al reintentar: la marca sobrevive al aborto como *tombstone*
    y, sin retirarla, el reintento se abortaria al desencolar.
    """

    def mark(self, review_key: str) -> None: ...

    def clear(self, review_key: str) -> None: ...


class ReviewCommands(Protocol):
    """Los comandos del panel, ya resueltos contra el estado (W6)."""

    def cancel(self, review_key: str, *, actor: str) -> CommandEffect: ...

    def retry(self, review_key: str, *, actor: str) -> CommandEffect: ...

    def forget(self, review_key: str, *, actor: str) -> CommandEffect: ...

    def relaunch(self, review_key: str, *, actor: str, engine: str) -> CommandEffect: ...

    def resume(self, review_key: str, *, actor: str) -> CommandEffect: ...

    def decide(
        self, review_key: str, *, actor: str, items: list[FindingDecision]
    ) -> CommandEffect: ...


class CommandService:
    """Semantica de los comandos sobre la cola, el inbox y la marca (OP29-OP32)."""

    def __init__(
        self,
        *,
        queue: ReviewQueue,
        paused: PausedStore,
        cancellation: CancellationMarker,
        submitter: DecisionSubmitter | None = None,
    ) -> None:
        self._queue = queue
        self._paused = paused
        self._cancellation = cancellation
        # Si esta, la decision del detalle comparte el sello con Teams y la bandeja.
        self._submitter = submitter

    def cancel(self, review_key: str, *, actor: str) -> CommandEffect:
        """Cancela una review, con la semantica por estado de la spec §5.4.

        Una pausa de fix es **posterior a publicar**: cancelarla es «cancelar lo
        pendiente» (el fix queda no verificable), nunca deshacer lo publicado. Una
        pausa humana es previa a publicar: cancelar es limpio y no deja comentarios.

        La pausa de fix **no** se marca: el worker abortaria con la marca el propio
        job de cancelacion (borrando el hilo) y la reanudacion tardia del fix-worker
        re-ejecutaria la review desde cero. Sin marca, el job resuelve la wave y el
        hilo queda completado; la reanudacion real que llegue despues es un no-op.
        """
        paused = self._paused.get(review_key)
        if paused is not None and paused.kind is PauseKind.FIX:
            self._queue.enqueue(_fix_cancellation(paused))
            logger.info("Cancelado lo pendiente de %s (actor=%s)", review_key, actor)
            return CommandEffect.CANCELLED_PENDING
        self._cancellation.mark(review_key)
        if paused is None:
            # En cola o en vuelo: la marca basta, la frontera de nodo aborta.
            logger.info("Cancelacion marcada para %s (actor=%s)", review_key, actor)
            return CommandEffect.CANCELLED
        self._queue.enqueue(paused.request.model_copy(update={"cancelled": True}))
        logger.info("Cancelada la review pausada %s (actor=%s)", review_key, actor)
        return CommandEffect.CANCELLED

    def retry(self, review_key: str, *, actor: str) -> CommandEffect:
        """Reencola un descarte de la DLQ con `attempts=0` (spec §5.5).

        Reintentar es la orden explicita de que la review vuelva a correr, asi que
        retira antes una marca de cancelacion que pudiera quedar: si no, el worker
        abortaria el reintento al desencolarlo y el panel habria dicho `RETRIED`.

        El descarte se **saca** de la DLQ (`take_dead_letter`, atomico) antes de
        reencolar: un segundo clic ya no lo encuentra (`409`) en vez de encolar otra
        copia. Si reencolar falla, el descarte vuelve a la DLQ para no perderlo.
        """
        entry = self._queue.take_dead_letter(review_key)
        if entry is None:
            raise CommandError(f"{review_key} no esta en la DLQ")
        request = ReviewRequest.model_validate(entry["request"])
        try:
            self._cancellation.clear(review_key)
            self._queue.enqueue(request.model_copy(update={"attempts": 0, "cancelled": False}))
        except Exception:
            self._queue.dead_letter(request, reason=str(entry.get("reason", "reintento fallido")))
            raise
        logger.info("Reintento encolado para %s (actor=%s)", review_key, actor)
        return CommandEffect.RETRIED

    def forget(self, review_key: str, *, actor: str) -> CommandEffect:
        """Encola el borrado local de una ejecucion (ADR-0034).

        Sube la generacion antes de encolar, y retira las copias que aun estan
        en la cola, para que no arranquen y rehagan lo que se va a borrar. El
        worker, al tomar el job, borra el hilo y el artefacto. Los comentarios
        ya publicados en el PR se quedan.

        Una review que un worker esta ejecutando no se borra (`409`): con el
        worker secuencial, terminaria y publicaria antes del borrado.
        """
        request = _request_to_forget(review_key)
        generation = self._retire(review_key)
        self._queue.enqueue(
            request.model_copy(
                update={"forget": True, "generation": generation, "attempts": 0, "cancelled": False}
            )
        )
        logger.info("Borrado encolado para %s (actor=%s)", review_key, actor)
        return CommandEffect.FORGOTTEN

    def relaunch(self, review_key: str, *, actor: str, engine: str) -> CommandEffect:
        """El mismo borrado que Eliminar y, al terminar, un lanzamiento nuevo.

        El lanzamiento lo encola el worker cuando el borrado ya ha corrido, en
        el mismo job: dos peticiones seguidas podrían lanzar antes de borrar.

        Un caso del gold set que ya no carga no se relanza ni se borra (`409`).
        """
        if engine not in ("llm", "claude"):
            raise CommandError(f"Motor {engine!r} desconocido")
        request = _request_to_forget(review_key)
        goldset = request.repo.split("/", 1)[1] if request.repo.startswith("goldset/") else ""
        if goldset:
            _check_case(goldset)
        generation = self._retire(review_key)
        self._queue.enqueue(
            request.model_copy(
                update={
                    "forget": True,
                    "relaunch": True,
                    "engine": engine,
                    "goldset": goldset,
                    "generation": generation,
                    "attempts": 0,
                    "cancelled": False,
                }
            )
        )
        logger.info(
            "Relanzamiento encolado para %s (actor=%s, motor=%s)", review_key, actor, engine
        )
        return CommandEffect.RELAUNCHED

    def resume(self, review_key: str, *, actor: str) -> CommandEffect:
        """Reencola la reanudacion de una pausa humana (spec §5.5).

        No inventa aprobaciones: resuelve los pendientes como `expired`, que es el
        mismo camino que sigue el TTL cuando nadie decide, y deja el `actor` para que
        la reanudacion quede auditada como una accion del panel.
        """
        paused = self._paused.get(review_key)
        if paused is None:
            raise CommandError(f"{review_key} no esta pausada")
        if paused.kind is not PauseKind.HUMAN:
            raise CommandError(f"{review_key} no es una pausa humana")
        decision = HitlDecision(
            review_key=review_key,
            actor=actor,
            items=[
                FindingDecision(
                    finding_id=item.finding_id,
                    outcome=DecisionOutcome.EXPIRED,
                    note="reanudada desde el panel sin decision explicita",
                )
                for item in paused.human_request.pending
            ],
        )
        self._queue.enqueue(paused.request.model_copy(update={"decision": decision}))
        logger.info("Reanudacion encolada para %s (actor=%s)", review_key, actor)
        return CommandEffect.RESUMED

    def decide(self, review_key: str, *, actor: str, items: list[FindingDecision]) -> CommandEffect:
        """Encola una decision humana explicita (022, H1).

        La construye y valida con `build_decision`, la misma funcion que usan el CLI,
        la API y el bot de Teams: el panel es un cliente mas del canal de decision, no
        una segunda regla. `build_decision` exige que los `items` cubran **todos** los
        pendientes y solo esos; si no, `CommandError` (`409`).
        """
        paused = self._paused.get(review_key)
        if paused is None:
            raise CommandError(f"{review_key} no esta pausada")
        if paused.kind is not PauseKind.HUMAN:
            raise CommandError(f"{review_key} no es una pausa humana")
        if self._submitter is not None:
            return self._decide_sealed(review_key, actor=actor, items=items)
        try:
            decision = build_decision(paused, actor=actor, items=items, reviewed_key=review_key)
        except DecisionError as exc:
            raise CommandError(str(exc)) from exc
        self._queue.enqueue(paused.request.model_copy(update={"decision": decision}))
        logger.info(
            "Decision encolada desde el panel para %s: %d hallazgo(s), actor=%s",
            review_key,
            len(decision.items),
            decision.actor,
        )
        return CommandEffect.DECIDED

    def _retire(self, review_key: str) -> int:
        """Sube la generacion y retira lo encolado, si ningun worker la ejecuta.

        Se mira dos veces. La primera evita tocar nada en el caso normal. La
        segunda cierra la carrera con un worker que tome una copia entre esa
        mirada y la subida: si la tomo antes de subir, pudo leer la generacion
        vieja y publicaria antes del borrado, asi que tampoco se borra. Si la
        tomo despues, no se sabe desde aqui si corre (un lanzamiento adopta la
        generacion nueva): en ambos casos basta repetir el clic cuando termine.
        """
        self._refuse_in_flight(review_key)
        generation = self._queue.bump_generation(review_key)
        self._queue.withdraw(review_key)
        self._refuse_in_flight(review_key, raced=True)
        return generation

    def _refuse_in_flight(self, review_key: str, *, raced: bool = False) -> None:
        held = self._queue.in_flight(review_key)
        if held is None:
            return
        if held is InFlight.FORGET:
            raise CommandError(f"{review_key} ya se esta eliminando; espera a que termine")
        if raced:
            raise CommandError(
                f"{review_key} la tomo un worker mientras se eliminaba; "
                "espera a que termine y vuelve a intentarlo"
            )
        raise CommandError(
            f"{review_key} sigue en un worker; espera a que termine o cancélala antes"
        )

    def _decide_sealed(
        self, review_key: str, *, actor: str, items: list[FindingDecision]
    ) -> CommandEffect:
        """La misma decision que la bandeja y Teams: gana la primera."""
        assert self._submitter is not None
        outcome = self._submitter.submit_items(review_key, actor=actor, items=items, origin="panel")
        if outcome.status is SubmitStatus.ENQUEUED:
            return CommandEffect.DECIDED
        if outcome.status is SubmitStatus.ALREADY_DECIDED:
            who = outcome.actor or "otra persona"
            raise CommandError(f"La decision ya la tomo {who}")
        raise CommandError(outcome.reason or "La review ya no esta pausada")


def _fix_cancellation(paused: PausedReview) -> ReviewRequest:
    """Reanudacion de una wave cancelada: todos los jobs como no verificables.

    Es lo que ya hace el TTL de la wave (`FIX_VERIFY_TTL_S`), pero a peticion. No se
    mata el contenedor del PR (riesgo R3): se descarta la reanudacion y el runner
    acaba solo.
    """
    stamp = datetime.now(UTC).isoformat()
    items = [
        FixResolution(
            run_key=job.run_key,
            outcome="error",
            error=f"wave cancelada desde el panel a las {stamp}",
        )
        for job in paused.fix_request.jobs
    ]
    return paused.request.model_copy(update={"fix_resolution": FixResolutions(items=items)})


def _check_case(name: str) -> None:
    from agent_review.goldset import GoldsetError, load_case

    try:
        load_case(name)
    except GoldsetError as exc:
        raise CommandError(f"No se puede relanzar el caso {name}: {exc}") from exc


def _request_to_forget(review_key: str) -> ReviewRequest:
    target = review_target(review_key)
    if target is None:
        raise CommandError(f"{review_key} no identifica un commit")
    repo, pr_id, head_sha = target
    prefix = f"{repo}:{pr_id}:{head_sha}"
    pipeline = review_key[len(prefix) + 1 :] if review_key.startswith(prefix + ":") else ""
    request = ReviewRequest(
        repo=repo, pr_id=pr_id, head_sha=head_sha, pipeline_id=pipeline, forget=True
    )
    if request.review_key != review_key:
        raise CommandError(f"{review_key} no identifica un commit")
    return request


def build_command_service(
    *,
    queue: ReviewQueue,
    paused: PausedStore,
    cancellation: CancellationMarker,
    submitter: DecisionSubmitter | None = None,
) -> CommandService:
    """Raiz de composicion del servicio de comandos del panel (OP29-OP32)."""
    return CommandService(
        queue=queue, paused=paused, cancellation=cancellation, submitter=submitter
    )
