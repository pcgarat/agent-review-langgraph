"""El lado del `analista` ante el `juez`: pide, espera y se cansa de esperar (090 AN14)."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass

from agent_review.analyst.judge_store import ANSWERED, JudgementStore, JudgeRequest
from agent_review.analyst.model import AnalystError, AnalystSession, SessionCancelled
from agent_review.analyst.verdict import Verdict, not_judged

logger = logging.getLogger(__name__)

# El `juez` da señales cada diez segundos. Sin ninguna en este rato, o está parado o no
# está desplegado: el trabajo de Claude no se pierde por eso.
SILENCE_S = 600.0


@dataclass(frozen=True)
class StoreJudgeDesk:
    """`JudgeDesk` sobre la tabla que comparten los dos servicios."""

    store: JudgementStore
    poll_s: float = 5.0
    silence_s: float = SILENCE_S
    sleep: Callable[[float], None] = time.sleep

    def judge(
        self,
        session: AnalystSession,
        *,
        candidate: str,
        on_progress: Callable[[str], None],
        cancelled: Callable[[], bool],
    ) -> Verdict:
        if session.protected:
            # Ni se encarga: una rama que toca el examen no se juzga (D5).
            return not_judged("la rama toca lo que decide la medida: la revisa una persona")
        if session.request.judge_max_calls < 1:
            return not_judged("no quedaban llamadas para el juez en el tope de hoy")
        try:
            return self._wait(session, candidate, on_progress, cancelled)
        except SessionCancelled:
            self._drop(session.id)
            raise
        except AnalystError as exc:
            self._drop(session.id)
            return not_judged(str(exc))

    def abandon(self) -> None:
        """Solo hay un `analista`: al arrancar, todo encargo sin contestar es huérfano."""
        dropped = self.store.drop_all()
        if dropped:
            logger.info("%d encargo(s) al juez retirados: ya nadie los espera", len(dropped))

    def _wait(
        self,
        session: AnalystSession,
        candidate: str,
        on_progress: Callable[[str], None],
        cancelled: Callable[[], bool],
    ) -> Verdict:
        self.store.ask(
            JudgeRequest(
                session_id=session.id,
                base_sha=session.base_sha,
                head_sha=session.head_sha,
                max_calls=session.request.judge_max_calls,
                candidate=candidate,
                protected=tuple(session.protected),
            )
        )
        shown = ""
        blind_s = 0.0
        while True:
            if cancelled():
                raise SessionCancelled()
            try:
                found = self.store.get(session.id)
            except AnalystError:
                # Un corte de la base no tira horas de medida.
                blind_s += self.poll_s
                if blind_s > self.silence_s:
                    raise
                self.sleep(self.poll_s)
                continue
            blind_s = 0.0
            if found is None:
                raise AnalystError("el encargo al juez ha desaparecido")
            if found.state == ANSWERED and found.verdict is not None:
                return found.verdict
            if found.idle_s > self.silence_s:
                raise AnalystError("el juez no contesta: revisa el servicio juez")
            if found.progress != shown:
                shown = found.progress
                on_progress(shown)
            self.sleep(self.poll_s)

    def _drop(self, session_id: str) -> None:
        try:
            self.store.drop(session_id)
        except AnalystError as exc:
            # El `juez` lo sabrá al dar su próxima señal o, si no, acabará solo.
            logger.warning("No se pudo retirar el encargo de %s: %s", session_id, exc)
