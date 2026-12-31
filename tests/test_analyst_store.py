"""Sesiones del analista: una abierta a la vez y nada a medias (090 AN5).

Los casos con Postgres se saltan sin `PANEL_CONFIG_TEST_DATABASE_URL`, como los de
`test_migrations.py`.
"""

from __future__ import annotations

import os
import re
import threading
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from agent_review.analyst.judge_store import (
    ANSWERED,
    JUDGING,
    REFERENCE_DAYS,
    InMemoryJudgementStore,
    JudgementStore,
    JudgeRequest,
    PostgresJudgementStore,
)
from agent_review.analyst.model import (
    CANCELLED,
    CLOSED_STATES,
    DONE,
    FAILED,
    OPEN_STATES,
    PREPARING,
    QUEUED,
    WORKING,
    AnalystBusy,
    AnalystError,
    AnalystSession,
    SessionRequest,
    Usage,
)
from agent_review.analyst.ports import AnalystStore
from agent_review.analyst.store import (
    STARTED_STATES,
    InMemoryAnalystStore,
    PostgresAnalystStore,
    try_analyst_store,
)
from agent_review.analyst.verdict import GroupScore, Verdict, not_judged
from agent_review.migrations import MIGRATIONS, Migration

_URL = os.environ.get("PANEL_CONFIG_TEST_DATABASE_URL", "").strip()
_pg = pytest.mark.skipif(not _URL, reason="sin PANEL_CONFIG_TEST_DATABASE_URL")
_DEAD_URL = "postgresql://alguien:clave-secreta@127.0.0.1:1/x"
_REQUEST = SessionRequest(max_calls=300, timeout_s=3600.0, run_id="ev-1", node="verifier")


def _migration_31() -> Migration:
    [migration] = [item for item in MIGRATIONS if item.version == 31]
    assert migration.name == "sesiones_del_analista"
    return migration


def _migration_32() -> Migration:
    [migration] = [item for item in MIGRATIONS if item.version == 32]
    assert migration.name == "juez_del_analista"
    return migration


def _migration_40() -> Migration:
    [migration] = [item for item in MIGRATIONS if item.version == 40]
    assert migration.name == "lo_que_aplica_el_analista"
    return migration


def _postgres() -> PostgresAnalystStore:
    import psycopg

    # Solo la tabla de esta migración: las demás son de `test_migrations.py`.
    with psycopg.connect(_URL, autocommit=True) as conn:
        conn.execute(
            "DROP TABLE IF EXISTS analyst_judgements, analyst_factory_passes, analyst_sessions"
        )
        _migration_31().apply(conn)
        _migration_32().apply(conn)
        _migration_40().apply(conn)
    found = try_analyst_store(_URL)
    assert isinstance(found, PostgresAnalystStore)
    return found


@pytest.fixture(params=["memoria", "postgres"])
def store(request: pytest.FixtureRequest) -> AnalystStore:
    if request.param == "memoria":
        return InMemoryAnalystStore()
    if not _URL:
        pytest.skip("define PANEL_CONFIG_TEST_DATABASE_URL para probar con Postgres")
    return _postgres()


def _close(store: AnalystStore, session: AnalystSession, state: str = DONE) -> None:
    session.state = state
    store.save(session)


def test_una_sesion_nueva_queda_en_cola_con_lo_que_se_pidio(store: AnalystStore) -> None:
    session = store.create(_REQUEST, actor="ana")
    assert session.state == QUEUED
    assert session.request == _REQUEST
    assert session.actor == "ana"
    assert session.created_at.tzinfo is not None
    assert store.get(session.id) == session
    assert store.active() == session
    assert store.get("an-00000000") is None


def test_solo_hay_una_abierta(store: AnalystStore) -> None:
    session = store.create(_REQUEST, actor="ana")
    for state in OPEN_STATES:
        session.state = state
        store.save(session)
        with pytest.raises(AnalystBusy, match="ya hay una sesión"):
            store.create(_REQUEST, actor="leo")
    for state in CLOSED_STATES:
        _close(store, session, state)
        assert store.active() is None
        session = store.create(_REQUEST, actor="leo")


def test_de_dos_peticiones_a_la_vez_solo_entra_una(store: AnalystStore) -> None:
    barrier = threading.Barrier(8)
    created: list[str] = []
    refused: list[str] = []

    def _launch() -> None:
        barrier.wait()
        try:
            created.append(store.create(_REQUEST, actor="ana").id)
        except AnalystError as exc:
            refused.append(str(exc))

    threads = [threading.Thread(target=_launch) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(created) == 1
    assert len(refused) == 7
    assert all("ya hay una sesión" in reason for reason in refused)


def test_guardar_escribe_todo_menos_lo_que_se_pidio(store: AnalystStore) -> None:
    session = store.create(_REQUEST, actor="ana")
    created_at = session.created_at
    now = datetime.now(UTC).replace(microsecond=0)
    changed = AnalystSession(
        id=session.id,
        request=SessionRequest(max_calls=1, timeout_s=1.0),
        actor="otro",
        state=DONE,
        created_at=now - timedelta(days=9),
        started_at=now,
        finished_at=now,
        base_sha="a" * 40,
        head_sha="b" * 40,
        branch=f"analista/{session.id}",
        usage=Usage(calls=7, prompt_tokens=5_000_000_000, completion_tokens=3),
        title="título",
        summary="resumen",
        report="# informe",
        tried=[{"node": "verifier", "hypothesis": "h", "result": "mejora"}],
        pr_url="https://github.com/x/y/pull/1",
        protected=["tests/eval/harness.py"],
        verdict={"verdict": "mejora", "seen": {"cases": 7}},
        # Es del `juez`: guardar la sesión no lo pisa.
        judge_calls=99,
        error="",
    )
    store.save(changed)
    found = store.get(session.id)
    assert found is not None
    assert (found.request, found.actor, found.created_at) == (_REQUEST, "ana", created_at)
    changed.request, changed.actor, changed.created_at = _REQUEST, "ana", created_at
    changed.judge_calls = 0
    assert found == changed


def test_lo_devuelto_es_una_copia(store: AnalystStore) -> None:
    session = store.create(_REQUEST, actor="ana")
    session.tried.append({"node": "x"})
    session.state = FAILED
    found = store.get(session.id)
    assert found is not None
    assert found.tried == []
    assert found.state == QUEUED


def test_no_se_guarda_un_estado_inventado_ni_una_sesion_que_no_existe(store: AnalystStore) -> None:
    session = store.create(_REQUEST, actor="ana")
    session.state = "casi"
    with pytest.raises(AnalystError, match="estado"):
        store.save(session)
    with pytest.raises(AnalystError, match="no existe"):
        store.save(AnalystSession(id="an-00000000", request=_REQUEST, state=DONE))


def test_reabrir_una_cerrada_no_salta_el_limite(store: AnalystStore) -> None:
    old = store.create(_REQUEST, actor="ana")
    _close(store, old)
    store.create(_REQUEST, actor="ana")
    old.state = WORKING
    with pytest.raises(AnalystError, match="ya hay una sesión"):
        store.save(old)


def test_la_lista_va_de_la_mas_nueva_a_la_mas_vieja(store: AnalystStore) -> None:
    ids = []
    for _ in range(4):
        session = store.create(_REQUEST, actor="ana")
        _close(store, session)
        ids.append(session.id)
    assert [item.id for item in store.list_sessions()] == ids[::-1]
    assert [item.id for item in store.list_sessions(limit=2)] == ids[:1:-1]


def test_reclamar_la_pasa_a_preparando_una_sola_vez(store: AnalystStore) -> None:
    session = store.create(_REQUEST, actor="ana")
    claimed = store.claim(session.id)
    assert claimed is not None
    assert (claimed.state, claimed.request) == (PREPARING, _REQUEST)
    assert claimed.started_at is not None
    assert store.get(session.id) == claimed
    assert store.claim(session.id) is None
    assert store.claim("an-00000000") is None


def test_cerrar_en_cola_no_toca_una_empezada_ni_una_cerrada(store: AnalystStore) -> None:
    session = store.create(_REQUEST, actor="ana")
    closed = store.close_queued(session.id, state=CANCELLED, error="cancelada por ana")
    assert closed is not None
    assert (closed.state, closed.error) == (CANCELLED, "cancelada por ana")
    assert closed.finished_at is not None
    assert store.get(session.id) == closed
    assert store.active() is None
    # Ni se reabre ni cambia el motivo.
    assert store.claim(session.id) is None
    assert store.close_queued(session.id, state=FAILED, error="otro") is None
    assert store.get(session.id) == closed
    otra = store.create(_REQUEST, actor="ana")
    for state in STARTED_STATES:
        otra.state = state
        store.save(otra)
        assert store.close_queued(otra.id, state=CANCELLED, error="x") is None
    assert store.close_queued("an-00000000", state=CANCELLED, error="x") is None
    with pytest.raises(AnalystError, match="cerrado"):
        store.close_queued(otra.id, state=WORKING, error="")


def test_entre_reclamar_y_cancelar_a_la_vez_gana_uno(store: AnalystStore) -> None:
    for _ in range(5):
        session = store.create(_REQUEST, actor="ana")
        barrier = threading.Barrier(2)
        won: list[AnalystSession] = []

        def _run(
            action: Callable[[], AnalystSession | None],
            barrier: threading.Barrier = barrier,
            won: list[AnalystSession] = won,
        ) -> None:
            barrier.wait()
            found = action()
            if found is not None:
                won.append(found)

        def _claim(target: str = session.id) -> AnalystSession | None:
            return store.claim(target)

        def _cancel(target: str = session.id) -> AnalystSession | None:
            return store.close_queued(target, state=CANCELLED, error="x")

        threads = [threading.Thread(target=_run, args=(item,)) for item in (_claim, _cancel)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        assert len(won) == 1
        found = store.get(session.id)
        assert found is not None and found.state == won[0].state
        _close(store, found)


def test_el_gasto_del_dia_suma_las_sesiones_creadas_desde_entonces(store: AnalystStore) -> None:
    before = datetime.now(UTC) - timedelta(minutes=5)
    assert store.calls_since(before) == 0
    for calls in (10, 5):
        session = store.create(_REQUEST, actor="ana")
        session.usage = Usage(calls=calls)
        _close(store, session, CANCELLED)
    assert store.calls_since(before) == 15
    assert store.calls_since(datetime.now(UTC) + timedelta(minutes=5)) == 0


@pytest.mark.parametrize("state", STARTED_STATES)
def test_lo_empezado_en_otro_arranque_acaba_fallida(store: AnalystStore, state: str) -> None:
    session = store.create(_REQUEST, actor="ana")
    session.state = state
    store.save(session)
    assert store.close_open(reason="se reinició") == [session.id]
    found = store.get(session.id)
    assert found is not None
    assert (found.state, found.error) == (FAILED, "se reinició")
    assert found.finished_at is not None
    assert store.close_open(reason="otra vez") == []


def test_lo_que_esta_en_cola_sigue_esperando(store: AnalystStore) -> None:
    session = store.create(_REQUEST, actor="ana")
    assert store.close_open(reason="se reinició") == []
    active = store.active()
    assert active is not None and active.id == session.id


@_pg
def test_un_texto_con_caracteres_imposibles_no_pierde_la_sesion() -> None:
    store = _postgres()
    session = store.create(_REQUEST, actor="ana")
    session.report = "antes\0después \ud800"
    session.tried = [{"node": "x\0", "hypothesis": "\ud800", "result": "ñ"}]
    _close(store, session)
    found = store.get(session.id)
    assert found is not None
    assert found.report == "antesdespués ?"
    assert found.tried == [{"node": "x", "hypothesis": "?", "result": "ñ"}]


@_pg
def test_sin_migrar_el_motivo_lo_dice() -> None:
    import psycopg

    store = _postgres()
    with psycopg.connect(_URL, autocommit=True) as conn:
        conn.execute("DROP TABLE analyst_sessions CASCADE")
    with pytest.raises(AnalystError, match="migrada"):
        store.active()
    assert try_analyst_store(_URL) is None


def test_con_la_base_caida_hay_un_motivo_sin_credenciales() -> None:
    assert try_analyst_store("") is None
    assert try_analyst_store(_DEAD_URL) is None
    with pytest.raises(AnalystError, match="la base de datos no responde") as caught:
        PostgresAnalystStore(_DEAD_URL, timeout=1).create(_REQUEST, actor="ana")
    assert "clave-secreta" not in str(caught.value)
    assert "alguien" not in str(caught.value)


def test_el_indice_nombra_los_estados_cerrados_del_modelo() -> None:
    """La migración está congelada: un estado cerrado nuevo pide otra."""

    class _Conn:
        def __init__(self) -> None:
            self.sql: list[str] = []

        def execute(self, sql: str) -> Any:
            self.sql.append(sql)

    conn = _Conn()
    _migration_31().apply(conn)
    [index] = [sql for sql in conn.sql if "UNIQUE INDEX" in sql]
    where = index.split("NOT IN", 1)[1]
    assert set(re.findall(r"'([^']+)'", where)) == set(CLOSED_STATES)
    assert "analyst_sessions_una_abierta" in index


# --- El encargo al `juez` (AN14) ------------------------------------------------------


@pytest.fixture(params=["memoria", "postgres"])
def encargos(request: pytest.FixtureRequest) -> tuple[JudgementStore, str]:
    if request.param == "memoria":
        return InMemoryJudgementStore(), "an-0123abcd"
    if not _URL:
        pytest.skip("define PANEL_CONFIG_TEST_DATABASE_URL para probar con Postgres")
    session = _postgres().create(_REQUEST, actor="ana")
    return PostgresJudgementStore(_URL), session.id


def test_un_encargo_va_y_vuelve(encargos: tuple[JudgementStore, str]) -> None:
    store, session_id = encargos
    request = JudgeRequest(session_id, "a" * 40, "b" * 40, 500, candidate="x", protected=("p",))
    assert store.get(session_id) is None and store.claim() is None
    store.ask(request)
    assert not store.beat(session_id, "aún nadie lo ha recogido")
    assert store.claim() == request
    assert store.claim() is None
    assert store.beat(session_id, "va por la mitad")
    found = store.get(session_id)
    assert found is not None
    assert (found.state, found.progress, found.verdict) == (JUDGING, "va por la mitad", None)
    assert found.idle_s < 5
    verdict = Verdict("mejora", seen=GroupScore("mejora", 7), usage=Usage(calls=3))
    store.answer(session_id, verdict)
    found = store.get(session_id)
    assert found is not None and found.verdict == verdict
    # Una respuesta no se retira ni se cambia.
    store.drop(session_id)
    store.answer(session_id, Verdict("empeora"))
    found = store.get(session_id)
    assert found is not None and (found.state, found.verdict) == (ANSWERED, verdict)


def test_retirar_un_encargo_avisa_al_juez(encargos: tuple[JudgementStore, str]) -> None:
    store, session_id = encargos
    store.ask(JudgeRequest(session_id, "a" * 40, "b" * 40, 500))
    store.claim()
    store.drop(session_id)
    assert not store.beat(session_id, "sigo")


@pytest.mark.parametrize("recogido", [False, True])
def test_retirarlos_todos_no_toca_lo_contestado(
    encargos: tuple[JudgementStore, str], recogido: bool
) -> None:
    store, session_id = encargos
    store.ask(JudgeRequest(session_id, "a" * 40, "b" * 40, 500))
    if recogido:
        store.claim()
    assert store.drop_all() == [session_id]
    assert store.claim() is None and not store.beat(session_id, "sigo")
    assert store.drop_all() == []


def test_lo_que_el_juez_dejo_a_medias_se_contesta(encargos: tuple[JudgementStore, str]) -> None:
    store, session_id = encargos
    store.ask(JudgeRequest(session_id, "a" * 40, "b" * 40, 500))
    assert store.close_started(not_judged("se reinició")) == []
    store.claim()
    assert store.close_started(not_judged("se reinició")) == [session_id]
    found = store.get(session_id)
    assert found is not None and found.verdict is not None
    assert found.verdict.reason == "se reinició"


def test_las_pasadas_de_fabrica_se_guardan_por_base_y_caso(
    encargos: tuple[JudgementStore, str],
) -> None:
    store, _ = encargos
    passes = [{"tp": n, "fn": 1, "fp": 0, "fp_labeled": 0} for n in range(3)]
    store.keep_reference("base", "caso", passes)
    assert store.reference("base", "caso") == passes
    assert store.reference("otra", "caso") == [] == store.reference("base", "otro")
    store.keep_reference("base", "caso", passes[:1])
    assert store.reference("base", "caso") == passes[:1]


@_pg
def test_las_pasadas_de_fabrica_caducan() -> None:
    import psycopg

    store = PostgresJudgementStore(_URL)
    store.keep_reference("base", "viejo", [{"tp": 1, "fn": 1, "fp": 0, "fp_labeled": 0}])
    with psycopg.connect(_URL, autocommit=True) as conn:
        conn.execute(
            "UPDATE analyst_factory_passes SET created_at = now() - make_interval(days => %s)",
            (REFERENCE_DAYS + 1,),
        )
    assert store.reference("base", "viejo") == []


@_pg
def test_lo_que_gasta_el_juez_cuenta_en_el_dia_aunque_se_cancele() -> None:
    sessions = _postgres()
    session = sessions.create(_REQUEST, actor="ana")
    session.usage = Usage(calls=10)
    _close(sessions, session, CANCELLED)
    PostgresJudgementStore(_URL).spend(session.id, 40)
    # Guardarla después no lo borra.
    sessions.save(session)
    assert sessions.calls_since(datetime.now(UTC) - timedelta(minutes=5)) == 50


def test_con_la_base_caida_el_juez_no_ensena_credenciales() -> None:
    with pytest.raises(AnalystError) as caught:
        PostgresJudgementStore(_DEAD_URL, timeout=1).claim()
    assert "clave-secreta" not in str(caught.value) and "127.0.0.1" not in str(caught.value)


def test_lo_aplicado_va_y_vuelve(store: AnalystStore) -> None:
    session = store.create(_REQUEST, actor="ana")
    assert session.applied == {}
    session.applied = {"level": "aplica", "revision": 59, "changed": ["x"], "missing": ["é"]}
    store.save(session)
    found = store.get(session.id)
    assert found is not None and found.applied == session.applied
    _close(store, session)
