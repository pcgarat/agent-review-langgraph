"""Las sesiones que salen solas: cada noche o tras una medición peor (090 AN19)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from agent_review.analyst.model import (
    AT_NIGHT,
    DONE,
    FAILED,
    ON_WORSE,
    AnalystSession,
    SessionRequest,
    Usage,
)
from agent_review.analyst.queue import InMemoryAnalystQueue
from agent_review.analyst.schedule import ACTOR, Scheduler
from agent_review.analyst.store import InMemoryAnalystStore
from agent_review.eval_runs import Cell, MemoryEvalRunStore, Run
from agent_review.settings import Settings

_NOCHE = datetime(2026, 12, 31, 2, 5, tzinfo=UTC)


class Mundo:
    def __init__(self) -> None:
        self.now = _NOCHE
        self.store = InMemoryAnalystStore()
        self.queue = InMemoryAnalystQueue()
        self.runs = MemoryEvalRunStore()
        self.dials: dict[str, Any] = {"analyst_launch": "noche"}
        self.compared = 0
        self.scheduler = self.nuevo()

    def nuevo(self) -> Scheduler:
        return Scheduler(
            store=self.store,
            queue=self.queue,
            runs=self.runs,
            settings=lambda: Settings(_env_file=None).model_copy(update=self.dials),
            compare=self.compare,
            seen_cases=lambda: {"a", "b"},
            now=lambda: self.now,
        )

    def compare(self, current: Run, baseline: Run) -> list[dict[str, object]]:
        """El veredicto sale del recall, que es lo único que ponen estos tests."""
        self.compared += 1
        before = {cell.case_name: cell.report for cell in baseline.cells}
        rows: list[dict[str, object]] = []
        for cell in current.cells:
            old = before.get(cell.case_name)
            verdict = ""
            if cell.report is not None and old is not None:
                gap = cell.report["recall"] - old["recall"]
                verdict = "empeora" if gap < 0 else "mejora" if gap > 0 else "no concluyente"
            rows.append({"case": cell.case_name, "verdict": verdict})
        return rows

    def tick(self, *, dentro_de: timedelta = timedelta(0)) -> AnalystSession | None:
        self.now += dentro_de + timedelta(minutes=2)
        return self.scheduler.tick()

    def corrida(
        self, *, hace: timedelta, name: str = "grafo", recording: str = "", **recall: float
    ) -> str:
        run_id = f"ev-{len(self.runs._runs):08d}"
        moment = self.now - hace
        self.runs._runs[run_id] = Run(
            id=run_id,
            created_at=moment,
            closed_at=moment,
            mode="live",
            origin="escritorio",
            command="eval",
            config={"name": name, **({"recording": recording} if recording else {})},
            status="cerrada",
            cells=[Cell(case, name, report={"recall": value}) for case, value in recall.items()],
        )
        return run_id

    def cierra(self, session: AnalystSession, *, calls: int = 0) -> None:
        # El almacén en memoria fecha con el reloj de verdad; aquí manda el del test.
        self.store._items[session.id].created_at = self.now
        session.state, session.usage = DONE, Usage(calls=calls)
        self.store.save(session)


@pytest.fixture
def mundo() -> Mundo:
    return Mundo()


def test_cada_noche_sale_una_con_los_topes_publicados(mundo: Mundo) -> None:
    mundo.dials.update(analyst_autonomy="aplica", analyst_max_calls=80, analyst_model=" opus ")
    session = mundo.tick()
    assert session is not None and session.actor == ACTOR
    assert session.request == SessionRequest(
        max_calls=80,
        timeout_s=7200.0,
        model="opus",
        judge_max_calls=5000,
        origin=AT_NIGHT,
        autonomy="aplica",
    )
    assert mundo.queue.dequeue() == session.id
    mundo.cierra(session)
    # Ni otra vez esa noche, ni tras reiniciar el servicio.
    mundo.scheduler = mundo.nuevo()
    assert mundo.tick(dentro_de=timedelta(hours=1)) is None
    assert mundo.tick(dentro_de=timedelta(hours=23)) is not None


def test_a_mano_no_sale_ninguna(mundo: Mundo) -> None:
    assert Settings.model_fields["analyst_launch"].default == "mano"
    mundo.dials = {}
    mundo.corrida(hace=timedelta(hours=2), a=0.8)
    mundo.corrida(hace=timedelta(hours=1), a=0.2)
    assert mundo.tick() is None


@pytest.mark.parametrize(
    ("moment", "hour", "sale"),
    [
        (datetime(2026, 12, 31, 1, 50, tzinfo=UTC), 2, False),
        (datetime(2026, 12, 31, 7, 50, tzinfo=UTC), 2, True),
        # El servicio estuvo parado toda la noche: a media mañana ya no.
        (datetime(2026, 12, 31, 8, 5, tzinfo=UTC), 2, False),
        # Una ventana que cruza la medianoche.
        (datetime(2026, 12, 31, 1, 0, tzinfo=UTC), 23, True),
        (datetime(2026, 12, 31, 22, 0, tzinfo=UTC), 23, False),
    ],
)
def test_la_ventana_de_la_noche(mundo: Mundo, moment: datetime, hour: int, sale: bool) -> None:
    mundo.now = moment
    mundo.dials["analyst_launch_hour"] = hour
    assert (mundo.tick() is not None) is sale


def test_con_una_abierta_o_sin_presupuesto_entero_no_sale(mundo: Mundo) -> None:
    abierta = mundo.store.create(SessionRequest(max_calls=1, timeout_s=1.0), actor="ana")
    assert mundo.tick() is None
    # Quedan 5999 y una sesión con su juez son 6000.
    mundo.cierra(abierta, calls=1001)
    assert mundo.tick() is None
    mundo.cierra(abierta, calls=1000)
    assert mundo.tick() is not None


def test_una_medicion_peor_lanza_una_sola_que_parte_de_ella(mundo: Mundo) -> None:
    mundo.dials["analyst_launch"] = "empeora"
    mundo.corrida(hace=timedelta(hours=5), a=0.8, b=0.5)
    peor = mundo.corrida(hace=timedelta(hours=1), a=0.2, b=0.5)
    session = mundo.tick()
    assert session is not None
    assert (session.request.run_id, session.request.origin) == (peor, ON_WORSE)
    mundo.cierra(session)
    assert mundo.tick() is None


@pytest.mark.parametrize(
    ("antes", "ahora"),
    [
        ({"a": 0.5}, {"a": 0.5}),
        ({"a": 0.5}, {"a": 0.9}),
        # Uno peor y otro mejor es el azar de siempre.
        ({"a": 0.5, "b": 0.5}, {"a": 0.2, "b": 0.9}),
        # Sin una medida anterior de ese caso no hay con qué comparar.
        ({"b": 0.9}, {"a": 0.1}),
    ],
)
def test_si_no_empeora_no_sale(
    mundo: Mundo, antes: dict[str, float], ahora: dict[str, float]
) -> None:
    mundo.dials["analyst_launch"] = "empeora"
    mundo.corrida(hace=timedelta(hours=5), **antes)
    mundo.corrida(hace=timedelta(hours=1), **ahora)
    assert mundo.tick() is None


def test_cada_caso_se_compara_con_su_ultima_medida(mundo: Mundo) -> None:
    """Las mediciones del escritorio son casi siempre de un caso."""
    mundo.dials["analyst_launch"] = "empeora"
    mundo.corrida(hace=timedelta(hours=9), a=0.1)
    mundo.corrida(hace=timedelta(hours=8), a=0.8)
    mundo.corrida(hace=timedelta(hours=7), b=0.1)
    # Otra configuración no es una referencia.
    mundo.corrida(hace=timedelta(hours=6), name="completa", a=0.0)
    mundo.corrida(hace=timedelta(hours=1), a=0.5)
    assert mundo.tick() is not None


def test_una_grabacion_candidata_ni_lanza_ni_sirve_de_referencia(mundo: Mundo) -> None:
    """Que una prueba salga mal no es que `main` haya empeorado."""
    mundo.dials["analyst_launch"] = "empeora"
    mundo.corrida(hace=timedelta(hours=9), recording="versionada", a=0.5)
    mundo.corrida(hace=timedelta(hours=8), recording="candidata:gr-1", a=0.9)
    mundo.corrida(hace=timedelta(hours=7), recording="versionada", a=0.5)
    mundo.corrida(hace=timedelta(hours=1), recording="candidata:gr-2", a=0.1)
    assert mundo.tick() is None


def test_no_parte_de_una_medicion_sin_casos_del_repo(mundo: Mundo) -> None:
    """Claude no puede verla: la sesión fallaría. Manda la última que sí puede ver."""
    mundo.dials["analyst_launch"] = "empeora"
    mundo.corrida(hace=timedelta(hours=5), a=0.8, fuera=0.9)
    peor = mundo.corrida(hace=timedelta(hours=2), a=0.2)
    mundo.corrida(hace=timedelta(hours=1), fuera=0.1)
    session = mundo.tick()
    assert session is not None and session.request.run_id == peor


def test_un_caso_de_fuera_no_cuenta_para_decidir_si_empeora(mundo: Mundo) -> None:
    mundo.dials["analyst_launch"] = "empeora"
    mundo.corrida(hace=timedelta(hours=5), a=0.5, fuera=0.9)
    mundo.corrida(hace=timedelta(hours=1), a=0.5, fuera=0.1)
    assert mundo.tick() is None


def test_una_medicion_vieja_no_lanza_y_no_se_compara_cada_minuto(mundo: Mundo) -> None:
    mundo.dials["analyst_launch"] = "empeora"
    mundo.corrida(hace=timedelta(hours=5), a=0.5)
    mundo.corrida(hace=timedelta(hours=1), a=0.5)
    for _ in range(5):
        assert mundo.tick() is None
    assert mundo.compared == 1
    mundo.corrida(hace=timedelta(hours=30), a=0.8)
    mundo.runs._runs.pop("ev-00000000")
    mundo.runs._runs.pop("ev-00000001")
    mundo.corrida(hace=timedelta(hours=25), a=0.1)
    assert mundo.tick() is None


def test_mira_como_mucho_una_vez_por_minuto(mundo: Mundo) -> None:
    mundo.dials["analyst_launch"] = "mano"
    mundo.tick()
    mundo.dials["analyst_launch"] = "noche"
    assert mundo.scheduler.tick() is None
    assert mundo.tick() is not None


def test_si_no_se_puede_encolar_no_bloquea_a_las_siguientes(mundo: Mundo) -> None:
    class Caida(InMemoryAnalystQueue):
        def enqueue(self, session_id: str) -> None:
            raise ConnectionError

    mundo.scheduler.queue = Caida()
    with pytest.raises(ConnectionError):
        mundo.tick()
    assert mundo.store.active() is None
    assert mundo.store.list_sessions()[0].state == FAILED
