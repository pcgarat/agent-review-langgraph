"""Las sesiones que salen solas (090 AN19, D11): cada noche o tras medir peor.

Lo mira el propio servicio entre sesión y sesión, así que nunca hay dos a la vez. Publicar
el dial es la autorización de gasto (D12); los topes son los mismos que a mano.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from agent_review.analyst.launch import Limits, limits_of, start_of_day
from agent_review.analyst.model import (
    AT_NIGHT,
    FAILED,
    ON_WORSE,
    AnalystBusy,
    AnalystSession,
)
from agent_review.analyst.ports import AnalystQueue, AnalystStore
from agent_review.eval_runs import VERSIONADA, EvalRunStore
from agent_review.settings import Settings

logger = logging.getLogger(__name__)

ACTOR = "programado"
CHECK_EVERY_S = 60.0
# Pasada esta ventana, la noche se da por perdida: con el servicio parado hasta mediodía no
# sale una sesión en plena jornada, que comparte cupo con las reviews.
NIGHT_WINDOW = timedelta(hours=6)
# Una medición más vieja ya no avisa de nada.
WORSE_WINDOW = timedelta(hours=24)
# Corridas anteriores que se miran para saber cuánto daba antes cada caso.
BASELINES = 20
# La configuración que corre el grafo de producción.
GRAPH_CONFIG = "grafo"

Compare = Callable[[Any, Any], Sequence[dict[str, object]]]


@dataclass
class Scheduler:
    store: AnalystStore
    queue: AnalystQueue
    runs: EvalRunStore
    # Lo publicado ahora. Lanza si no se puede leer: entonces no sale nada.
    settings: Callable[[], Settings]
    # `eval_jobs.compare_runs`: el veredicto de cada caso frente a otra corrida.
    compare: Compare
    # Los casos del repo. Claude no puede partir de una medición que no tenga ninguno.
    seen_cases: Callable[[], Collection[str]]
    now: Callable[[], datetime] = lambda: datetime.now(UTC)
    _checked: datetime | None = field(default=None, init=False)
    # La última medición mirada y si empeoraba: compararla otra vez cada minuto sobra.
    _judged: tuple[str, bool] = field(default=("", False), init=False)

    def tick(self) -> AnalystSession | None:
        """Lanza una sesión si toca. Como mucho mira una vez por minuto."""
        now = self.now()
        if self._checked is not None and (now - self._checked).total_seconds() < CHECK_EVERY_S:
            return None
        self._checked = now
        settings = self.settings()
        launch = settings.analyst_launch
        if launch not in ("empeora", "noche", "empeora-y-noche") or self.store.active() is not None:
            return None
        limits = limits_of(settings, self.store.calls_since(start_of_day(now)))
        if limits.left_today < limits.max_calls + limits.judge_max_calls:
            # Media sesión gasta el cupo de Claude y acaba sin juzgar: mejor mañana.
            return None
        recent = self.store.list_sessions()
        # Primero lo que ha empeorado: tiene de dónde partir.
        if launch != "noche" and (run_id := self._worse(recent, now)):
            return self._launch(limits, ON_WORSE, run_id)
        if launch != "empeora" and _night_due(recent, now, limits.launch_hour):
            return self._launch(limits, AT_NIGHT, "")
        return None

    def _launch(self, limits: Limits, origin: str, run_id: str) -> AnalystSession | None:
        try:
            created = self.store.create(limits.request(run_id=run_id, origin=origin), actor=ACTOR)
        except AnalystBusy:
            return None
        try:
            self.queue.enqueue(created.id)
        except Exception:
            # Abierta y sin encolar, bloquearía a todas las siguientes.
            self.store.close_queued(created.id, state=FAILED, error="no se pudo encolar")
            raise
        logger.info("Sesión %s lanzada sola (%s)", created.id, origin)
        return created

    def _worse(self, recent: Sequence[AnalystSession], now: datetime) -> str:
        """La última medición del grafo, si empeora y nadie ha partido aún de ella."""
        seen = frozenset(self.seen_cases())
        found = [
            item
            for item in self.runs.list_runs()
            if item["status"] == "cerrada"
            and item["config"] == GRAPH_CONFIG
            # Medir una grabación provisional no dice nada de `main`.
            and item["recording"] == VERSIONADA
            and isinstance(item["cases"], list)
            and not seen.isdisjoint(item["cases"])
        ]
        if not found:
            return ""
        newest, run_id = found[0], str(found[0]["id"])
        closed = newest["closed_at"] or newest["created_at"]
        if now - datetime.fromisoformat(str(closed)) > WORSE_WINDOW:
            return ""
        if any(session.request.run_id == run_id for session in recent):
            return ""
        if self._judged[0] != run_id:
            self._judged = (run_id, self._got_worse(run_id, found[1:], seen))
        return run_id if self._judged[1] else ""

    def _got_worse(
        self, run_id: str, older: Sequence[dict[str, object]], seen: frozenset[str]
    ) -> bool:
        """Más casos peor que mejor, cada uno frente a su última medida anterior.

        Una medida de una sola vuelta tiene ruido: esto decide si merece la pena mirar, no
        si algo se aplica.
        """
        current = self.runs.get(run_id)
        if current is None:
            return False
        pending = {cell.case_name for cell in current.cells} & seen
        verdicts: list[str] = []
        for item in older[:BASELINES]:
            cases = item["cases"]
            if not pending or item["mode"] != current.mode or not isinstance(cases, list):
                continue
            baseline = self.runs.get(str(item["id"])) if pending & set(cases) else None
            if baseline is None:
                continue
            for row in self.compare(current, baseline):
                if row["case"] in pending and row["verdict"]:
                    pending.discard(str(row["case"]))
                    verdicts.append(str(row["verdict"]))
        return verdicts.count("empeora") > verdicts.count("mejora")


def _night_due(recent: Sequence[AnalystSession], now: datetime, hour: int) -> bool:
    """Si estamos en la ventana de esta noche y su sesión aún no ha salido."""
    start = start_of_day(now) + timedelta(hours=hour)
    if start > now:
        # La ventana de ayer puede cruzar la medianoche.
        start -= timedelta(days=1)
    if now - start >= NIGHT_WINDOW:
        return False
    return not any(
        session.request.origin == AT_NIGHT and session.created_at >= start for session in recent
    )
