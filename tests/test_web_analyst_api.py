"""El analista desde el escritorio: lanzar, mirar, cancelar y sus topes (090 AN10, AN12)."""

from __future__ import annotations

import threading
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from panel_accounts import sesion_id

from agent_review.analyst.model import (
    CANCELLED,
    CLOSED_STATES,
    DONE,
    FAILED,
    OPEN_STATES,
    QUEUED,
    WORKING,
    AnalystError,
    AnalystSession,
    SessionRequest,
    Usage,
)
from agent_review.analyst.queue import InMemoryAnalystQueue
from agent_review.analyst.store import InMemoryAnalystStore
from agent_review.config_store import ConfigReadError, MemoryConfigStore
from agent_review.eval_jobs import EXAM_NODES
from agent_review.eval_runs import Cell, EvalRunUnavailable, MemoryEvalRunStore
from agent_review.panel_config import ConfigError, publishable_value
from agent_review.web import main as web_main

_URL = "/api/analyst/sessions"
_REQUEST = SessionRequest(max_calls=200, timeout_s=7200.0)
_STATE = ("analyst_store", "analyst_queue", "eval_run_store", "config_store")


class _BaseCaida(InMemoryAnalystStore):
    """Todas las lecturas fallan, como con Postgres parado."""

    def _falla(self, *_args: object, **_kwargs: object) -> Any:
        raise AnalystError("la base de datos no responde: la sesión no se guardó")

    get = list_sessions = active = calls_since = create = _falla  # type: ignore[assignment]


class _ColaCaida(InMemoryAnalystQueue):
    def _falla(self, *_args: object, **_kwargs: object) -> Any:
        raise ConnectionError("redis://alguien:clave@redis")

    enqueue = request_cancel = events = append_event = _falla  # type: ignore[assignment]


class Panel:
    """La app con sus almacenes en memoria y un cliente."""

    def __init__(self, client: TestClient) -> None:
        self.client = client
        self.store = InMemoryAnalystStore()
        self.queue = InMemoryAnalystQueue()
        self.runs = MemoryEvalRunStore()
        self.config = MemoryConfigStore()
        self.instalar()
        # Topes propios: cambiar los de fábrica no tiene que tocar estos tests.
        self.publicar(
            analyst_max_calls=200, analyst_judge_max_calls=300, analyst_daily_max_calls=600
        )

    def instalar(self, **otros: object) -> None:
        state = web_main.app.state
        state.analyst_store = otros.get("store", self.store)
        state.analyst_queue = otros.get("queue", self.queue)
        state.eval_run_store = otros.get("runs", self.runs)
        state.config_store = otros.get("config", self.config)

    def publicar(self, **values: object) -> None:
        current = self.config.read()
        self.config.publish(
            expected=current.revision, overrides={**current.overrides, **values}, actor="ana"
        )

    def get(self, path: str = "", user: str = "ana") -> Any:
        return self.client.get(_URL + path, headers={"X-Panel-Session": sesion_id(user)})

    def post(self, path: str = "", user: str = "ana", **kwargs: Any) -> Any:
        headers = {"X-Panel-Session": sesion_id(user)}
        return self.client.post(_URL + path, headers=headers, **kwargs)

    def lanzar(self, **body: object) -> Any:
        return self.post(json={"confirm": True, **body})

    def gastar(self, calls: int, *, state: str = DONE) -> AnalystSession:
        session = self.store.create(_REQUEST, actor="ana")
        session.usage = Usage(calls=calls)
        session.state = state
        self.store.save(session)
        return session

    def corrida(self, *, cerrada: bool = True, casos: tuple[str, ...] = ("s-reintento",)) -> str:
        run_id = self.runs.open_run(
            mode="report", origin="test", command="", config={}, guide_hash="", cells=[]
        )
        if cerrada:
            run = self.runs.get(run_id)
            assert run is not None
            run.status = "cerrada"
            run.cells = [Cell(name, "grafo") for name in casos]
        return run_id


@pytest.fixture
def panel() -> Iterator[Panel]:
    anterior = {name: getattr(web_main.app.state, name, None) for name in _STATE}
    # Sin `with`: el arranque de la app no hace falta y construiría otros almacenes.
    try:
        yield Panel(TestClient(web_main.app))
    finally:
        for name, value in anterior.items():
            setattr(web_main.app.state, name, value)


# --- Lanzar -------------------------------------------------------------------


def test_lanzar_crea_la_sesion_y_encola_su_id(panel: Panel) -> None:
    run_id = panel.corrida()
    response = panel.lanzar(run_id=run_id, node="verifier", max_calls=50, timeout_s=600)
    assert response.status_code == 201
    body = response.json()
    assert (body["state"], body["closed"], body["actor"]) == (QUEUED, False, "ana")
    assert body["request"] == {
        "run_id": run_id,
        "node": "verifier",
        "max_calls": 50,
        "judge_max_calls": 300,
        "timeout_s": 600,
        "model": "",
        "origin": "mano",
        "autonomy": "propone",
    }
    assert body["usage"] == {"calls": 0, "prompt_tokens": 0, "completion_tokens": 0}
    assert "report" not in body
    assert panel.queue.dequeue() == body["id"]


def test_sin_topes_se_usan_los_publicados(panel: Panel) -> None:
    panel.publicar(analyst_model="opus", analyst_max_calls=80, analyst_timeout_s=900.0)
    pedido = panel.lanzar(run_id=None, node="").json()["request"]
    assert pedido == {
        "run_id": "",
        "node": "",
        "max_calls": 80,
        "judge_max_calls": 300,
        "timeout_s": 900,
        "model": "opus",
        "origin": "mano",
        "autonomy": "propone",
    }


@pytest.mark.parametrize("body", [{}, {"confirm": False}, {"node": "verifier"}])
def test_sin_confirmar_no_se_crea_nada(panel: Panel, body: dict[str, Any]) -> None:
    panel.gastar(12)
    response = panel.post(json=body)
    assert response.status_code == 409
    found = response.json()
    assert found["code"] == "confirm"
    assert found["detail"]
    assert found["estimate"] == {
        "max_calls": 200,
        "judge_max_calls": 300,
        "timeout_s": 7200,
        "model": "",
        "calls_today": 12,
        "daily_max_calls": 600,
    }
    assert len(panel.store.list_sessions()) == 1
    assert panel.queue.dequeue() is None


@pytest.mark.parametrize(
    "body",
    [
        {"node": "publicador"},
        {"run_id": "ev-00000000"},
        {"run_id": "../fuera"},
        {"max_calls": 201},
        {"max_calls": 0},
        {"max_calls": -5},
        {"max_calls": "50"},
        {"max_calls": True},
        {"timeout_s": 7201},
        {"timeout_s": 1},
        {"confirm": "true"},
        {"otro": 1},
        [],
    ],
)
def test_una_peticion_mala_es_400_con_un_texto(panel: Panel, body: Any) -> None:
    pedido = {"confirm": True, **body} if isinstance(body, dict) else body
    response = panel.post(json=pedido)
    assert response.status_code == 400
    assert isinstance(response.json()["detail"], str)
    assert panel.store.list_sessions() == []


@pytest.mark.parametrize("cuerpo", [b"", b"nada", b'{"confirm": true, "timeout_s": NaN}'])
def test_un_cuerpo_ilegible_es_400(panel: Panel, cuerpo: bytes) -> None:
    response = panel.post(content=cuerpo)
    assert response.status_code == 400
    assert panel.store.list_sessions() == []


def test_no_se_parte_de_una_corrida_a_medias(panel: Panel) -> None:
    response = panel.lanzar(run_id=panel.corrida(cerrada=False))
    assert response.status_code == 400
    assert "no ha terminado" in response.json()["detail"]


def test_no_se_parte_de_una_medicion_sin_casos_del_repo(panel: Panel) -> None:
    """Fallaría al empezar. El aviso no nombra el caso: puede ser uno que Claude no ve."""
    response = panel.lanzar(run_id=panel.corrida(casos=("de-fuera",)))
    assert response.status_code == 400
    assert "no están en el repositorio" in response.json()["detail"]
    assert "de-fuera" not in response.text
    assert panel.store.list_sessions() == []
    assert "de-fuera" not in panel.get().text
    # Con uno que sí está basta: los demás no se le enseñan.
    assert panel.lanzar(run_id=panel.corrida(casos=("de-fuera", "s-reintento"))).status_code == 201


def test_los_nodos_son_los_del_examen(panel: Panel, monkeypatch: pytest.MonkeyPatch) -> None:
    from pathlib import Path

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parent / "eval"))
    import examen  # type: ignore[import-not-found]

    assert frozenset(EXAM_NODES) == examen.NODOS
    assert panel.get().json()["nodes"] == list(EXAM_NODES)
    assert len(set(EXAM_NODES)) == len(EXAM_NODES)


def test_con_una_abierta_no_entra_otra(panel: Panel) -> None:
    primera = panel.lanzar().json()["id"]
    for body in ({"confirm": True}, {}):
        response = panel.post(json=body)
        assert response.status_code == 409
        assert (response.json()["code"], response.json()["active"]) == ("busy", primera)


def test_dos_lanzamientos_a_la_vez_dejan_una_sesion(panel: Panel) -> None:
    """Los dos ven que no hay ninguna abierta: decide el alta, no la consulta."""
    barrera = threading.Barrier(2)

    class _Lento(InMemoryAnalystStore):
        def create(self, request: SessionRequest, *, actor: str) -> AnalystSession:
            barrera.wait(timeout=10)
            return super().create(request, actor=actor)

    store = _Lento()
    panel.instalar(store=store)
    respuestas: list[Any] = []
    hilos = [threading.Thread(target=lambda: respuestas.append(panel.lanzar())) for _ in range(2)]
    for hilo in hilos:
        hilo.start()
    for hilo in hilos:
        hilo.join()
    gana, pierde = sorted(respuestas, key=lambda item: item.status_code)
    assert (gana.status_code, pierde.status_code) == (201, 409)
    assert (pierde.json()["code"], pierde.json()["active"]) == ("busy", gana.json()["id"])
    assert [item.id for item in store.list_sessions()] == [gana.json()["id"]]


# --- Tope diario --------------------------------------------------------------


def test_a_la_sesion_le_toca_lo_que_queda_del_dia(panel: Panel) -> None:
    panel.gastar(550)
    estimado = panel.post(json={}).json()["estimate"]
    assert (estimado["max_calls"], estimado["calls_today"]) == (50, 550)
    assert panel.lanzar(max_calls=100).json()["request"]["max_calls"] == 50


def test_gastado_el_dia_no_se_lanza(panel: Panel) -> None:
    panel.gastar(600)
    for body in ({"confirm": True}, {}):
        response = panel.post(json=body)
        assert response.status_code == 409
        found = response.json()
        assert found.pop("detail")
        assert found == {"code": "daily_limit", "calls_today": 600, "daily_max_calls": 600}
    panel.publicar(analyst_daily_max_calls=700)
    assert panel.lanzar().json()["request"]["max_calls"] == 100


def test_lo_de_ayer_en_utc_no_cuenta(panel: Panel) -> None:
    vista: list[datetime] = []

    class _Espia(InMemoryAnalystStore):
        def calls_since(self, moment: datetime) -> int:
            vista.append(moment)
            return super().calls_since(moment)

    panel.instalar(store=_Espia())
    assert panel.get().json()["limits"]["calls_today"] == 0
    [desde] = vista
    assert desde.utcoffset() == timedelta(0)
    assert (desde.hour, desde.minute, desde.second, desde.microsecond) == (0, 0, 0, 0)
    assert timedelta(0) <= datetime.now(UTC) - desde < timedelta(days=1, minutes=1)


# --- Fallos -------------------------------------------------------------------


def test_si_no_se_puede_encolar_la_sesion_no_bloquea_las_siguientes(panel: Panel) -> None:
    panel.instalar(queue=_ColaCaida())
    response = panel.lanzar()
    assert response.status_code == 503
    assert "clave" not in response.text
    [session] = panel.store.list_sessions()
    assert (session.state, session.error) == (FAILED, "no se pudo encolar")
    panel.instalar()
    assert panel.lanzar().status_code == 201


def test_un_corte_con_la_sesion_ya_empezada_no_la_da_por_fallida(panel: Panel) -> None:
    class _Corte(InMemoryAnalystQueue):
        def enqueue(self, session_id: str) -> None:
            assert panel.store.claim(session_id) is not None
            raise ConnectionError("se cortó al contestar")

    panel.instalar(queue=_Corte())
    response = panel.lanzar()
    assert (response.status_code, response.json()["state"]) == (201, "preparando")


def test_sin_redis_no_se_crea_la_sesion(panel: Panel, monkeypatch: pytest.MonkeyPatch) -> None:
    from agent_review.analyst.queue import RedisAnalystQueue

    monkeypatch.setattr(RedisAnalystQueue, "available", lambda _self: False)
    panel.instalar(queue=None)
    assert panel.lanzar().status_code == 503
    assert panel.store.list_sessions() == []
    # Mirar la lista no necesita la cola.
    assert panel.get().status_code == 200


def test_con_la_base_caida_todo_es_503(panel: Panel) -> None:
    panel.instalar(store=_BaseCaida())
    respuestas = [
        panel.get(),
        panel.lanzar(),
        panel.get("/an-00000000"),
        panel.get("/an-00000000/events"),
        panel.post("/an-00000000/cancel"),
    ]
    assert [item.status_code for item in respuestas] == [503] * 5
    assert all(isinstance(item.json()["detail"], str) for item in respuestas)
    assert panel.queue.dequeue() is None


def test_sin_leer_lo_publicado_no_se_lanza_con_los_topes_de_fabrica(panel: Panel) -> None:
    class _Caido(MemoryConfigStore):
        def read(self) -> Any:
            raise ConfigReadError("caído")

    panel.instalar(config=_Caido())
    assert panel.lanzar().status_code == 503
    assert panel.store.list_sessions() == []


def test_sin_leer_la_corrida_no_se_lanza(panel: Panel) -> None:
    class _Caidas(MemoryEvalRunStore):
        def get(self, run_id: str) -> Any:
            raise EvalRunUnavailable("caída")

    panel.instalar(runs=_Caidas())
    assert panel.lanzar(run_id="ev-00000000").status_code == 503


# --- Mirar --------------------------------------------------------------------


def test_la_lista_trae_la_abierta_y_los_topes(panel: Panel) -> None:
    vieja = panel.gastar(12)
    nueva = panel.lanzar().json()["id"]
    body = panel.get(user="leo").json()
    assert [item["id"] for item in body["sessions"]] == [nueva, vieja.id]
    assert all("report" not in item for item in body["sessions"])
    assert body["active"] == nueva
    assert body["limits"] == {
        "max_calls": 200,
        "judge_max_calls": 300,
        "timeout_s": 7200,
        "daily_max_calls": 600,
        "calls_today": 12,
        "model": "",
        "autonomy": "propone",
        "launch": "mano",
        "launch_hour": 2,
    }


def test_al_juez_le_toca_lo_que_deja_claude_en_el_dia(panel: Panel) -> None:
    session = panel.gastar(100)
    # Lo que gastó el juez también cuenta en el día.
    panel.store._items[session.id].judge_calls = 150
    pedido = panel.lanzar(max_calls=200).json()["request"]
    assert (pedido["max_calls"], pedido["judge_max_calls"]) == (200, 150)


def test_el_veredicto_sale_en_la_lista(panel: Panel) -> None:
    session = panel.gastar(7)
    assert panel.get().json()["sessions"][0]["verdict"] is None
    session.verdict = {"verdict": "mejora"}
    panel.store.save(session)
    assert panel.get().json()["sessions"][0]["verdict"] == {"verdict": "mejora"}


def test_sin_sesiones_no_hay_abierta(panel: Panel) -> None:
    body = panel.get().json()
    assert (body["sessions"], body["active"]) == ([], None)


def test_el_detalle_trae_el_informe_y_lo_probado_con_los_nombres_del_contrato(
    panel: Panel,
) -> None:
    session = panel.gastar(7)
    session.report = "# Informe"
    session.protected = ["scripts/eval.py"]
    session.tried = [
        {"node": "verifier", "hypothesis": "leer antes", "result": "mejora"},
        {"node": "seams"},
    ]
    session.finished_at = datetime(2026, 12, 28, 10, tzinfo=UTC)
    panel.store.save(session)
    body = panel.get(f"/{session.id}", user="leo").json()
    assert body["report"] == "# Informe"
    assert body["protected"] == ["scripts/eval.py"]
    assert body["tried"] == [
        {"nodo": "verifier", "hipotesis": "leer antes", "resultado": "mejora"},
        {"nodo": "seams", "hipotesis": "", "resultado": ""},
    ]
    assert body["finished_at"] == "2026-12-28T10:00:00+00:00"
    assert (body["closed"], body["started_at"]) == (True, None)
    guardada = panel.store.get(session.id)
    assert guardada is not None and guardada.tried == session.tried


@pytest.mark.parametrize("session_id", ["an-00000000", "nada"])
def test_una_sesion_que_no_esta_es_404(panel: Panel, session_id: str) -> None:
    assert panel.get(f"/{session_id}").status_code == 404
    assert panel.get(f"/{session_id}/events").status_code == 404
    assert panel.post(f"/{session_id}/cancel").status_code == 404


def test_los_pasos_se_sondean_con_el_cursor(panel: Panel) -> None:
    session_id = panel.lanzar().json()["id"]
    for numero in range(3):
        panel.queue.append_event(session_id, {"at": numero, "kind": "texto", "text": "x"})
    primera = panel.get(f"/{session_id}/events", user="leo").json()
    assert [item["at"] for item in primera["events"]] == [0, 1, 2]
    assert (primera["next"], primera["state"], primera["closed"]) == (3, QUEUED, False)
    assert primera["usage"]["calls"] == 0
    panel.queue.append_event(session_id, {"at": 9, "kind": "fin", "text": "x"})
    segunda = panel.get(f"/{session_id}/events?after=3").json()
    assert ([item["at"] for item in segunda["events"]], segunda["next"]) == ([9], 4)


def test_con_redis_caido_el_directo_es_503(panel: Panel) -> None:
    session_id = panel.lanzar().json()["id"]
    panel.instalar(queue=_ColaCaida())
    response = panel.get(f"/{session_id}/events")
    assert response.status_code == 503
    assert "clave" not in response.text


# --- Cancelar -----------------------------------------------------------------


def test_cancelar_en_cola_la_cierra_al_momento(panel: Panel) -> None:
    session_id = panel.lanzar().json()["id"]
    response = panel.post(f"/{session_id}/cancel")
    assert response.status_code == 202
    body = response.json()
    assert (body["state"], body["closed"], body["error"]) == (
        CANCELLED,
        True,
        "cancelada por ana",
    )
    assert body["finished_at"] is not None
    [fin] = panel.get(f"/{session_id}/events").json()["events"]
    assert fin["kind"] == "fin"
    # El servicio la encuentra en la cola, pero no puede reclamarla.
    assert panel.queue.dequeue() == session_id
    assert panel.store.claim(session_id) is None
    assert panel.lanzar().status_code == 201


def test_cancelar_en_cola_no_necesita_redis(panel: Panel) -> None:
    session_id = panel.lanzar().json()["id"]
    panel.instalar(queue=_ColaCaida())
    assert panel.post(f"/{session_id}/cancel").json()["state"] == CANCELLED


@pytest.mark.parametrize("state", [item for item in OPEN_STATES if item != QUEUED])
def test_una_empezada_solo_se_marca(panel: Panel, state: str) -> None:
    session = panel.gastar(3, state=state)
    response = panel.post(f"/{session.id}/cancel")
    assert (response.status_code, response.json()["state"]) == (202, state)
    assert panel.queue.cancel_requested(session.id)
    guardada = panel.store.get(session.id)
    assert guardada is not None and guardada.state == state


@pytest.mark.parametrize("state", CLOSED_STATES)
def test_una_cerrada_no_se_cancela(panel: Panel, state: str) -> None:
    session = panel.gastar(3, state=state)
    assert panel.post(f"/{session.id}/cancel").status_code == 409
    assert not panel.queue.cancel_requested(session.id)


def test_cancelar_una_empezada_sin_redis_es_503(panel: Panel) -> None:
    session = panel.gastar(3, state=WORKING)
    panel.instalar(queue=_ColaCaida())
    assert panel.post(f"/{session.id}/cancel").status_code == 503


def test_si_el_servicio_la_empieza_a_la_vez_la_cancelacion_se_marca(panel: Panel) -> None:
    class _Carrera(InMemoryAnalystStore):
        def close_queued(self, session_id: str, *, state: str, error: str) -> AnalystSession | None:
            assert self.claim(session_id) is not None
            return super().close_queued(session_id, state=state, error=error)

    panel.instalar(store=_Carrera())
    session_id = panel.lanzar().json()["id"]
    response = panel.post(f"/{session_id}/cancel")
    assert (response.status_code, response.json()["state"]) == (202, "preparando")
    assert panel.queue.cancel_requested(session_id)


# --- Quién puede --------------------------------------------------------------


def test_el_lector_mira_pero_no_manda(panel: Panel) -> None:
    session_id = panel.lanzar().json()["id"]
    assert panel.post(user="leo", json={"confirm": True}).status_code == 403
    # Tampoco se entera de si su petición estaba bien escrita.
    assert panel.post(user="leo", content=b"nada").status_code == 403
    assert panel.post(f"/{session_id}/cancel", user="leo").status_code == 403
    assert panel.get(f"/{session_id}", user="leo").json()["state"] == QUEUED


def test_sin_entrar_no_se_ve_nada(panel: Panel) -> None:
    assert panel.client.get(_URL).status_code == 401
    assert panel.client.post(_URL, json={"confirm": True}).status_code == 401


# --- Diales -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "bien", "mal"),
    [
        ("analyst_max_calls", (1, 5000), (0, 5001)),
        ("analyst_judge_max_calls", (1, 20000), (0, 20001)),
        ("analyst_timeout_s", (300, 21600), (299, 21601)),
        ("analyst_daily_max_calls", (1, 50000), (0, 50001)),
        (
            "analyst_model",
            ("", "opus", "claude-opus-5-6[1m]"),
            ("--dangerously-skip-permissions", "opus --debug", "opus;ls", "x" * 101),
        ),
    ],
)
def test_los_diales_se_comprueban_al_publicar(
    name: str, bien: tuple[object, ...], mal: tuple[object, ...]
) -> None:
    for value in bien:
        assert publishable_value(name, value) == value
    for value in mal:
        with pytest.raises(ConfigError) as caught:
            publishable_value(name, value)
        assert caught.value.field == name


# --- Lo que se aplicó solo y «Deshacer» (AN17) ----------------------------------------


def _publicada(panel: Panel) -> AnalystSession:
    """Una sesión cerrada que publicó un dial."""
    panel.publicar(llm_max_findings=20)
    current = panel.config.read()
    done = panel.config.publish(
        expected=current.revision, overrides={"llm_max_findings": 7}, actor="analista an-x"
    )
    session = panel.gastar(1)
    session.applied = {
        "level": "aplica",
        "revision": done.revision,
        "changed": ["llm_max_findings"],
        "auto_merge": False,
        "missing": [],
    }
    panel.store.save(session)
    return session


def test_el_nivel_publicado_viaja_en_la_sesion(panel: Panel) -> None:
    panel.publicar(analyst_autonomy="aplica", analyst_launch="noche", analyst_launch_hour=4)
    assert panel.lanzar().json()["request"]["autonomy"] == "aplica"
    limits = panel.get().json()["limits"]
    assert (limits["autonomy"], limits["launch"], limits["launch_hour"]) == ("aplica", "noche", 4)


def test_deshacer_devuelve_el_valor_y_queda_en_la_sesion(panel: Panel) -> None:
    session = _publicada(panel)
    response = panel.post(f"/{session.id}/undo")
    assert response.status_code == 200
    current = panel.config.read()
    assert (current.overrides["llm_max_findings"], current.actor) == (20, "ana")
    undone = {"revision": current.revision, "actor": "ana"}
    assert response.json()["applied"]["undone"] == undone
    assert panel.get(f"/{session.id}").json()["applied"]["undone"] == undone
    again = panel.post(f"/{session.id}/undo")
    assert (again.status_code, again.json()["code"]) == (409, "undo")
    assert panel.config.read().revision == current.revision


def test_deshacer_no_pisa_un_cambio_posterior(panel: Panel) -> None:
    session = _publicada(panel)
    panel.publicar(llm_max_findings=9)
    response = panel.post(f"/{session.id}/undo")
    assert response.status_code == 409
    assert "llm_max_findings" in response.json()["detail"]
    assert panel.config.read().overrides["llm_max_findings"] == 9


def test_deshacer_pide_operador_y_una_sesion_terminada(panel: Panel) -> None:
    session = _publicada(panel)
    assert panel.post(f"/{session.id}/undo", user="leo").status_code == 403
    assert panel.config.read().overrides["llm_max_findings"] == 7
    abierta = panel.lanzar().json()["id"]
    assert panel.post(f"/{abierta}/undo").json()["code"] == "open"
    assert panel.post("/an-00000000/undo").status_code == 404
