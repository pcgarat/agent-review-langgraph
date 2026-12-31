"""Una sesión del analista de principio a fin (090). Sin red propia: todo son puertos."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from agent_review.adapters.text_utils import redact_text
from agent_review.analyst.model import (
    CANCELLED,
    CHECKING,
    DONE,
    FAILED,
    JUDGING,
    NO_GAIN,
    PREPARING,
    PUBLISHING,
    WORKING,
    AnalystError,
    AnalystSession,
    GuardResult,
    SessionCancelled,
)
from agent_review.analyst.ports import (
    AnalystQueue,
    AnalystStore,
    Applier,
    ClaudeWorker,
    GatewayAdmin,
    Guard,
    JudgeDesk,
    Publisher,
    Workspace,
)

logger = logging.getLogger(__name__)

ABANDONED = "el analista se reinició con la sesión a medias; no se repite sola"
# La clave de la pasarela vive un poco más que el CLI: quien corta es el tope de tiempo.
KEY_GRACE_S = 300.0
# Cada cuánto se apunta el gasto mientras Claude trabaja.
USAGE_EVERY_S = 10.0


@dataclass(frozen=True)
class Service:
    store: AnalystStore
    queue: AnalystQueue
    gateway: GatewayAdmin
    workspace: Workspace
    claude: ClaudeWorker
    guard: Guard
    judge: JudgeDesk
    publisher: Publisher
    applier: Applier
    body: Callable[[AnalystSession, GuardResult], str]
    # Los secretos de este proceso, leídos en cada sesión: el token de Claude cambia.
    secrets: Callable[[], Sequence[str]]
    # Vacío si Claude puede arrancar; si no, el motivo (la red aún no está cerrada).
    fenced: Callable[[], str]
    # Mata lo que quede corriendo del usuario de Claude.
    sweep: Callable[[], None]
    clock: Callable[[], float] = time.monotonic

    def close_abandoned(self) -> list[str]:
        """Al arrancar: lo que quedó a medias acaba `fallida` y no gasta otra vez (D12).

        Lo primero, el `juez`: con la sesión cerrada y su encargo vivo, seguiría midiendo
        para nadie y no atendería a la siguiente.
        """
        self.judge.abandon()
        for session_id in self.queue.abandon_inflight():
            session = self.store.get(session_id)
            if session is not None and not session.closed:
                self._finish(session, FAILED, error=ABANDONED)
        return self.store.close_open(reason=ABANDONED)

    def poll_once(self, *, poll_s: float = 5.0) -> None:
        session_id = self.queue.dequeue(timeout_s=poll_s)
        if session_id is None:
            return
        try:
            self.run(session_id)
        finally:
            self.queue.ack()

    def run(self, session_id: str) -> None:
        """No lanza: un fallo se queda escrito en la sesión."""
        # Reclamarla es lo primero: `web` puede cancelarla mientras está `en cola`, y
        # desde aquí `save` ya no puede pisar esa cancelación.
        session = self.store.claim(session_id)
        if session is None:
            logger.warning("La sesión %s no existe o ya no está en cola; se salta", session_id)
            return
        secrets: list[str] = []
        try:
            secrets.extend(self.secrets())
            self._run(session, secrets)
        except SessionCancelled:
            self._finish(session, CANCELLED, error="cancelada")
        except AnalystError as exc:
            self._finish(session, FAILED, error=redact_text(str(exc), secrets))
        except Exception as exc:
            # El detalle, al log y ya redactado: puede traer una URL con credencial.
            logger.error(
                "Fallo inesperado en la sesión %s: %s: %s",
                session_id,
                type(exc).__name__,
                redact_text(str(exc), secrets),
            )
            self._finish(session, FAILED, error=f"fallo inesperado ({type(exc).__name__})")

    def _run(self, session: AnalystSession, secrets: list[str]) -> None:
        self._stop_if_cancelled(session)
        # Antes de gastar: sin token no habría PR, y sin red cerrada no hay Claude.
        for missing in (self.publisher.ready(), self.fenced()):
            if missing:
                raise AnalystError(missing)
        self._step(session, PREPARING, "Preparando el clon desde main")
        # Un proceso de otra sesión podría cambiar el clon mientras se hace.
        self.sweep()
        prepared = self.workspace.prepare(session)
        session.branch, session.base_sha = prepared.branch, prepared.base_sha
        self._stop_if_cancelled(session)

        grant = self.gateway.open(
            session.id,
            max_calls=session.request.max_calls,
            ttl_s=session.request.timeout_s + KEY_GRACE_S,
        )
        # Anulada al cerrar, pero tampoco tiene que aparecer en un commit público.
        secrets.append(grant.key)
        try:
            self._step(session, WORKING, "Claude trabaja en su rama")
            outcome = self.claude.run(
                session,
                prepared,
                grant,
                on_event=lambda event: self._event(session.id, event),
                cancelled=self._watch(session),
            )
        finally:
            self._close_gateway(session)
        session.title = redact_text(outcome.title, secrets)
        session.summary = redact_text(outcome.summary, secrets)
        session.report = redact_text(outcome.report, secrets)
        session.tried = [
            {key: redact_text(value, secrets) for key, value in item.items()}
            for item in outcome.tried
        ]
        self._stop_if_cancelled(session)
        if not outcome.improved:
            self._finish(session, NO_GAIN)
            return

        self._step(session, CHECKING, "Comprobando la rama")
        bundle = self.workspace.bundle(prepared)
        # El git del bundle corre como Claude, con su configuración: pudo dejar algo.
        self.sweep()
        if bundle is None:
            raise AnalystError("Claude dice que mejora, pero la rama no tiene commits")
        result, session.head_sha = self.guard.check(session, prepared, bundle, secrets)
        session.protected = list(result.protected)
        if result.blocked:
            raise AnalystError("la rama no se sube: " + "; ".join(result.blocked))
        self._stop_if_cancelled(session)

        self._step(session, JUDGING, "El juez mide la rama")
        verdict = self.judge.judge(
            session,
            candidate=outcome.candidate,
            on_progress=lambda text: self._event(
                session.id, {"at": time.time(), "kind": "estado", "text": text}
            ),
            cancelled=lambda: self.queue.cancel_requested(session.id),
        )
        session.verdict = verdict.to_dict()
        self._stop_if_cancelled(session)

        # También sin su visto bueno: el PR es una propuesta y lleva la tabla (D8).
        self._step(session, PUBLISHING, "Subiendo la rama y abriendo el PR")
        session.pr_url = self.publisher.publish(
            session,
            head_sha=session.head_sha,
            body=self.body(session, result),
            secrets=secrets,
            cancelled=lambda: self.queue.cancel_requested(session.id),
        )
        self._apply(session, result, secrets)
        self._finish(session, DONE)

    def _apply(self, session: AnalystSession, result: GuardResult, secrets: list[str]) -> None:
        """Con el PR abierto la sesión ya vale: un fallo aquí no la hace fallida."""
        # Guardado antes: un reinicio a mitad no pierde la dirección del PR.
        self.store.save(session)

        def _published(applied: dict[str, Any]) -> None:
            """Guardado ya: si el servicio cae ahora, «Deshacer» sigue sabiendo qué deshace."""
            session.applied = applied
            try:
                self.store.save(session)
            except Exception as exc:  # noqa: BLE001 - se guarda otra vez al cerrar
                logger.error("No se pudo guardar lo de %s: %s", session.id, type(exc).__name__)

        try:
            session.applied = self.applier.apply(
                session,
                result,
                secrets,
                cancelled=lambda: self.queue.cancel_requested(session.id),
                on_published=_published,
            )
        except Exception as exc:
            logger.error("No se pudo aplicar %s: %s", session.id, type(exc).__name__)
            # Lo que ya se publicó sigue en vigor: no se borra.
            session.applied = {
                "level": session.request.autonomy,
                **session.applied,
                "missing": [f"fallo inesperado al aplicar ({type(exc).__name__})"],
            }
        if session.applied.get("revision"):
            text = f"Publicada la revisión {session.applied['revision']} de Configuración"
            self._event(session.id, {"at": time.time(), "kind": "estado", "text": text})
        if session.applied.get("auto_merge"):
            text = "GitHub aceptará el PR cuando el CI esté en verde"
            self._event(session.id, {"at": time.time(), "kind": "estado", "text": text})

    def _watch(self, session: AnalystSession) -> Callable[[], bool]:
        """Lo que se mira mientras Claude trabaja: el gasto y si alguien ha cancelado."""
        last = self.clock()

        def _cancelled() -> bool:
            nonlocal last
            if self.clock() - last >= USAGE_EVERY_S:
                last = self.clock()
                try:
                    session.usage = self.gateway.usage(session.id)
                    self.store.save(session)
                except AnalystError as exc:
                    logger.warning("Sin el gasto de %s por ahora: %s", session.id, exc)
            return self.queue.cancel_requested(session.id)

        return _cancelled

    def _close_gateway(self, session: AnalystSession) -> None:
        """Anula la clave. Un fallo aquí no tapa cómo acabó Claude: la clave caduca sola.

        Una pasarela reiniciada dice cero. Se queda la cuenta mayor, porque de ella
        sale el tope diario.
        """
        try:
            final = self.gateway.close(session.id)
        except AnalystError as exc:
            logger.warning("No se pudo cerrar la clave de %s: %s", session.id, exc)
            return
        if final.calls >= session.usage.calls:
            session.usage = final

    def _stop_if_cancelled(self, session: AnalystSession) -> None:
        if self.queue.cancel_requested(session.id):
            raise SessionCancelled()

    def _step(self, session: AnalystSession, state: str, text: str) -> None:
        session.state = state
        self.store.save(session)
        self._event(session.id, {"at": time.time(), "kind": "estado", "text": text})

    def _finish(self, session: AnalystSession, state: str, *, error: str = "") -> None:
        session.state, session.error = state, error
        session.finished_at = datetime.now(UTC)
        self.store.save(session)
        logger.info("Sesión %s: %s", session.id, state)
        text = f"{state.capitalize()}: {error or session.pr_url or session.summary}".rstrip(": ")
        self._event(session.id, {"at": time.time(), "kind": "fin", "text": text})

    def _event(self, session_id: str, event: dict[str, Any]) -> None:
        """Un paso que no se puede guardar no tumba la sesión."""
        try:
            self.queue.append_event(session_id, event)
        except Exception as exc:  # noqa: BLE001 - es solo lo que se ve en directo
            logger.warning("No se pudo guardar un paso de %s: %s", session_id, type(exc).__name__)
