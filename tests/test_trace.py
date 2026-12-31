"""Recorrido de una review desde el checkpointer (iniciativa 019, OP1/OP2/OP4).

El test fuerte es `test_recorrido_coincide_con_get_state_history`: contrasta la
reconstruccion que hace `read_trace` (solo con el `saver`) contra el calculo de
`next` que hace LangGraph en `get_state_history`. Si una version futura de LangGraph
cambia el canal de las aristas (`branch:to:`) o los `Send` del fan-out, es este test
el que lo delata, no el panel en produccion.
"""

from __future__ import annotations

import logging

import pytest
from langgraph.checkpoint.base import BaseCheckpointSaver, CheckpointTuple
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Send
from test_checkpointer import _approve, _fix_graph, _FixVcs, _OneFinding
from test_worker import FakeVcs, _CountingReviewer, _escalating_finding, _hitl_graph

from agent_review.checkpointer import build_reader_checkpointer, build_serde
from agent_review.domain.models import (
    DecisionOutcome,
    Finding,
    FindingDecision,
    HitlDecision,
    ReviewerResult,
    ReviewRequest,
    Severity,
    ToolUsage,
    Verdict,
    VerificationResult,
)
from agent_review.domain.trace import ReviewTrace, TraceNode
from agent_review.graph.build import ReviewState, build_graph
from agent_review.policy.engine import PolicyEngine
from agent_review.trace import (
    OUTPUT_NODES,
    _build_trace,
    _Context,
    _personas_of,
    _prologue_output,
    _retries,
    _safe_output,
    _scope_output,
    read_trace,
)
from agent_review.worker.main import process_request

# Orden real del grafo llm (docs/arquitectura.md §3) hasta que pausa.
# Con el orquestador apagado los cuatro nodos corren y no llaman al modelo.
_PREFIX = [
    "scope",
    "depth",
    "intent",
    "learnings_match",
    "select",
    "reviewer",
    "merge",
    "verify",
    "policy",
    "hitl",
]


def _memory_saver() -> InMemorySaver:
    return InMemorySaver(serde=build_serde())


def _read_graph(saver: BaseCheckpointSaver[object]) -> CompiledStateGraph[ReviewState]:
    """Grafo minimo sobre un saver ya poblado, solo para `get_state_history`.

    `read_trace` no necesita el grafo; el test contrasta contra el, y
    `get_state_history` es un metodo del grafo compilado. Las personas y el VCS no
    intervienen en la lectura de un hilo ya escrito.
    """
    return build_graph(
        vcs=FakeVcs(),
        reviewers=[_OneFinding()],
        policy=PolicyEngine.from_file("tests/fixtures/autonomy.yaml"),
    ).compile(checkpointer=saver)


def _paused_human() -> tuple[BaseCheckpointSaver[object], ReviewRequest]:
    """Hilo pausado esperando una decision humana."""
    request = ReviewRequest(repo="r", pr_id=1, head_sha="abc", pipeline_id="paused")
    graph = _hitl_graph(FakeVcs(), _CountingReviewer(_escalating_finding()))
    process_request(graph, request)
    return _saver_of(graph), request


def _saver_of(graph: object) -> BaseCheckpointSaver[object]:
    saver = graph.checkpointer  # type: ignore[attr-defined]
    assert saver is not None
    return saver  # type: ignore[no-any-return]


def _completed() -> tuple[BaseCheckpointSaver[object], ReviewRequest]:
    """Hilo completado: la pausa humana se resuelve, publica y termina."""
    request = ReviewRequest(repo="r", pr_id=1, head_sha="abc", pipeline_id="done")
    graph = _hitl_graph(FakeVcs(), _CountingReviewer(_escalating_finding()))
    process_request(graph, request)
    decision = HitlDecision(
        review_key=request.review_key,
        actor="alice",
        items=[FindingDecision(finding_id="w1", outcome=DecisionOutcome.APPROVED)],
    )
    process_request(graph, request.model_copy(update={"decision": decision}))
    return _saver_of(graph), request


def _in_progress() -> tuple[BaseCheckpointSaver[object], ReviewRequest]:
    """Hilo a medias: `publish` falla y el hilo queda con ese nodo pendiente."""

    class _FailingPublishVcs(FakeVcs):
        def post_comment(self, repo: str, pr_id: int, body: str) -> None:
            del repo, pr_id, body
            raise RuntimeError("resumen caido (transitorio)")

    request = ReviewRequest(repo="r", pr_id=1, head_sha="abc", pipeline_id="mid")
    graph = build_graph(
        vcs=_FailingPublishVcs(),
        reviewers=[_OneFinding()],
        policy=PolicyEngine.from_file("tests/fixtures/autonomy.yaml"),
    ).compile(checkpointer=_memory_saver())
    with pytest.raises(RuntimeError):
        process_request(graph, request)
    return _saver_of(graph), request


def test_el_gasto_la_forma_y_el_pr_quedan_en_el_recorrido() -> None:
    """Cada nodo guarda sus tokens y la ficha pinta el grafo de aquel arranque."""

    class _Priced(_CountingReviewer):
        def review(self, **kwargs: object):  # type: ignore[no-untyped-def]
            result = super().review(**kwargs)
            return result.model_copy(update={"tokens_used": 42})

    request = ReviewRequest(repo="r", pr_id=1, head_sha="abc", pipeline_id="gasto")
    graph = _hitl_graph(FakeVcs(), _Priced(_escalating_finding()))
    process_request(graph, request)
    trace = read_trace(graph.checkpointer, request.thread_id)

    assert trace is not None
    assert trace.pr_url == "https://example.test/pr"
    assert trace.source_branch == "f"
    assert trace.tokens == 42
    assert trace.shape.nodes[:5] == ["scope", "depth", "intent", "learnings_match", "select"]
    assert ["scope", "depth"] in trace.shape.edges
    assert ["select", "reviewer"] in trace.shape.edges
    reviewer = next(node for node in trace.nodes if node.name == "reviewer")
    assert reviewer.tokens == 42
    assert "Naming" in reviewer.output
    scope = next(node for node in trace.nodes if node.name == "scope")
    assert "ficheros" in scope.output


def test_cada_persona_queda_aparte_en_el_recorrido() -> None:
    """El fan-out no se suma en un solo cuadrado: cada persona trae lo suyo."""

    class _Priced:
        name = "correctness"

        def review(self, **kwargs: object) -> ReviewerResult:
            del kwargs
            return ReviewerResult(
                findings=[_escalating_finding()],
                tokens_used=42,
                cached_tokens=7,
                tool_usage=ToolUsage(turns=1, tool_calls=2, bytes_served=9, files_read=["a.php"]),
            )

    class _Declined:
        name = "previous_comments"

        def review(self, **kwargs: object) -> ReviewerResult:
            del kwargs
            raise AssertionError("la puerta no debía dejar entrar a previous_comments")

    request = ReviewRequest(repo="r", pr_id=1, head_sha="abc", pipeline_id="personas")
    graph = build_graph(
        vcs=FakeVcs(),
        reviewers=[_Priced(), _Declined()],
        policy=PolicyEngine.from_file("tests/fixtures/autonomy.yaml"),
    ).compile(checkpointer=_memory_saver())
    process_request(graph, request)
    trace = read_trace(graph.checkpointer, request.thread_id)

    assert trace is not None
    by_name = {step.name: step for step in trace.reviewers}
    ran = by_name["correctness"]
    assert ran.executed is True
    assert ran.tokens == 42
    assert ran.cached_tokens == 7
    assert ran.readings is not None
    assert ran.readings.files_read == ["a.php"]
    assert "Naming" in ran.output
    assert ran.summary is not None
    assert ran.summary["kept"] == 1
    skipped = by_name["previous_comments"]
    assert skipped.executed is False
    assert skipped.tokens == 0
    assert skipped.output == ""
    reviewer = next(node for node in trace.nodes if node.name == "reviewer")
    assert reviewer.tokens == 42
    assert reviewer.cached_tokens == 7


def test_persona_estatica_sin_hallazgos_entra_por_source_status() -> None:
    """Standards limpia no está en admitted ni declined: solo escribe source_status."""
    values = {"source_status": {"standards": {"available": True}}, "findings": []}
    [step] = _personas_of(values, [TraceNode(name="reviewer", index=0)])
    assert step.name == "standards"
    assert step.executed is True
    assert step.tokens == 0
    assert step.summary is not None
    assert step.summary["returned"] == 0

    [abierta] = _personas_of(values, [])
    assert abierta.executed is None

    ruido = {
        "source_status": {
            "standards": {"available": True},
            "verify": {"available": True},
            "fix_dispatch": {"available": True},
            1: {"available": False},
        },
        "findings": [],
    }
    nombres = {step.name for step in _personas_of(ruido, [TraceNode(name="reviewer", index=0)])}
    assert nombres == {"standards"}


def test_el_verificador_guarda_sus_tokens_en_el_nodo() -> None:
    """El verificador gasta del presupuesto de la review y la ficha lo ve en `verify`."""

    class _Verifier:
        def verify(self, finding: Finding, **kwargs: object) -> VerificationResult:
            del kwargs
            self.last_tokens = 11
            self.last_tool_usage = ToolUsage(
                turns=1, tool_calls=2, bytes_served=9, files_read=["a.php"]
            )
            return VerificationResult(
                finding_id=finding.id, verdict=Verdict.UNPROVEN, reason="no cuadra"
            )

    finding = _escalating_finding().model_copy(update={"severity": Severity.P0})
    request = ReviewRequest(repo="r", pr_id=1, head_sha="abc", pipeline_id="verify-tokens")
    graph = build_graph(
        vcs=FakeVcs(),
        reviewers=[_CountingReviewer(finding)],
        policy=PolicyEngine.from_file("tests/fixtures/autonomy.yaml"),
        verifier=_Verifier(),
    ).compile(checkpointer=_memory_saver())
    process_request(graph, request)
    trace = read_trace(graph.checkpointer, request.thread_id)

    assert trace is not None
    verify = next(node for node in trace.nodes if node.name == "verify")
    assert verify.tokens == 11
    assert verify.readings is not None
    assert verify.readings.turns == 1
    assert verify.readings.files_read == ["a.php"]
    assert "no cuadra" in verify.output
    assert trace.tokens >= 11


def test_recorrido_de_un_hilo_completado() -> None:
    saver, request = _completed()
    trace = read_trace(saver, request.thread_id)

    assert trace is not None
    assert trace.review_key == trace.thread_id == request.thread_id
    assert trace.state == "completed"
    assert trace.next == []
    assert trace.pause_kind is None
    # Todo el grafo, en orden; `notify` es el ultimo nodo antes de `END`.
    assert [n.name for n in trace.nodes] == [
        *_PREFIX,
        "fix_dispatch",
        "publish",
        "fix_wait",
        "publish_fix",
        "notify_fix",
        "notify",
    ]
    assert [n.index for n in trace.nodes] == list(range(len(trace.nodes)))
    assert trace.updated_at is not None
    first = trace.nodes[0]
    assert first.entered_at is not None and first.closed_at is not None
    assert first.entered_at <= first.closed_at
    # `hitl` pausó y se reanudó: su ventana es espera, no trabajo.
    hitl = next(node for node in trace.nodes if node.name == "hitl")
    assert hitl.waited is True
    assert not any(node.waited for node in trace.nodes if node.name not in {"hitl", "fix_wait"})
    assert trace.nodes[-1].closed_at is not None


def test_recorrido_de_un_hilo_pausado_humano() -> None:
    saver, request = _paused_human()
    trace = read_trace(saver, request.thread_id)

    assert trace is not None
    assert trace.state == "paused"
    assert trace.pause_kind == "human"
    # El recorrido llega hasta `hitl`, el nodo que pauso y quedo pendiente.
    assert [n.name for n in trace.nodes] == _PREFIX
    assert trace.next == ["hitl"]
    # Sin reanudar, `hitl` no tiene cierre.
    assert trace.nodes[-1].closed_at is None
    assert trace.nodes[-1].waited is True


def test_recorrido_de_una_pausa_de_fix() -> None:
    request = ReviewRequest(repo="r", pr_id=2, head_sha="h", pipeline_id="fix")
    graph = _fix_graph(_FixVcs())
    process_request(graph, request)  # pausa humana
    process_request(
        graph, request.model_copy(update={"decision": _approve(request.review_key, "f1")})
    )  # aprueba -> despacha el fix -> pausa de fix

    trace = read_trace(graph.checkpointer, request.thread_id)
    assert trace is not None
    assert trace.state == "paused"
    assert trace.pause_kind == "fix"
    assert trace.next == ["fix_wait"]
    assert trace.nodes[-1].name == "fix_wait"


def test_recorrido_de_un_hilo_a_medias() -> None:
    saver, request = _in_progress()
    trace = read_trace(saver, request.thread_id)

    assert trace is not None
    assert trace.state == "in_progress"
    assert trace.next == ["publish"], "el nodo que fallo queda pendiente"
    assert trace.nodes[-1].name == "publish"
    assert trace.pause_kind is None


def test_recorrido_de_un_nodo_corriendo_ahora_es_en_curso() -> None:
    """Un nodo vivo (o uno cuyo worker murio a mitad) no deja `__error__`: no es completado.

    Lo estable es que el hilo **no** se lea como `completed` mientras un nodo corre
    y que quede algo pendiente. Cual es el nodo en curso no se fija: el checkpointer
    es historia y el volcado del checkpoint de la tarea viva es una carrera del
    saver (lo dice `TraceNode`: el nodo en curso lo sabe la marca de progreso del
    worker, no esta lectura). Fijar el nombre mediria el azar del instante.
    """
    from langgraph.graph import END, START, StateGraph

    saver = _memory_saver()
    thread_id = "r:1:abc:vivo"
    seen: list[ReviewTrace | None] = []

    def first(state: dict[str, object]) -> dict[str, object]:
        return {"x": 1}

    def running(state: dict[str, object]) -> dict[str, object]:
        seen.append(read_trace(saver, thread_id))
        return {"x": 2}

    builder: StateGraph[dict[str, object]] = StateGraph(dict[str, object])
    builder.add_node("scope", first)
    builder.add_node("reviewer", running)
    builder.add_edge(START, "scope")
    builder.add_edge("scope", "reviewer")
    builder.add_edge("reviewer", END)
    config = {"configurable": {"thread_id": thread_id}}
    builder.compile(checkpointer=saver).invoke({"x": 0}, config=config)

    trace = seen[0]
    assert trace is not None
    # Un nodo corriendo ahora no es un hilo completado.
    assert trace.state == "in_progress"
    assert trace.next, "el nodo vivo queda pendiente"
    assert set(trace.next) <= {"scope", "reviewer"}
    after = read_trace(saver, thread_id)
    assert after is not None and after.state == "completed" and after.next == []


def test_recorrido_de_un_hilo_inexistente_es_none() -> None:
    assert read_trace(_memory_saver(), "no:existe:1") is None


def test_recorrido_sin_saver_es_none() -> None:
    # Un proceso sin Postgres no inventa un recorrido vacio: no tiene datos.
    assert read_trace(None, "r:1:abc:1") is None


@pytest.mark.parametrize(
    "builder",
    [_completed, _paused_human, _in_progress],
    ids=["completado", "pausado", "a_medias"],
)
def test_recorrido_coincide_con_get_state_history(builder) -> None:
    """La reconstruccion del saver coincide con lo que calcula LangGraph.

    `get_state_history` da, por checkpoint de paso (`step >= 0`), el nodo que se
    ejecuto (`next`) y el estado final. El recorrido derivado debe clavar los mismos
    nodos en el mismo orden y el mismo punto de parada.
    """
    saver, request = builder()
    graph = _read_graph(saver)
    config = {"configurable": {"thread_id": request.thread_id}}
    snaps = list(graph.get_state_history(config))
    newest = snaps[0]
    channels = {write[1] for write in (list(saver.list(config))[0].pending_writes or [])}

    executed = [
        s.next[0]
        for s in reversed(snaps)
        if s.metadata.get("step", -1) >= 0 and s.next and s.next[0] != "__start__"
    ]
    if "__error__" in channels:
        expected_state = "in_progress"
    elif newest.interrupts:
        expected_state = "paused"
    else:
        expected_state = "completed"

    trace = read_trace(saver, request.thread_id)
    assert trace is not None
    assert [n.name for n in trace.nodes] == executed
    assert trace.state == expected_state
    assert trace.next == ([] if expected_state == "completed" else list(newest.next))


class _BrokenSaver:
    def list(self, config: object) -> list:
        del config
        raise RuntimeError("postgres caido")


def test_lectura_de_un_hilo_corrupto_no_lanza(caplog) -> None:
    """Una base caida se registra y devuelve `None`, nunca tumba al panel."""
    with caplog.at_level(logging.ERROR, logger="agent_review.trace"):
        assert read_trace(_BrokenSaver(), "r:1:abc:1") is None  # type: ignore[arg-type]
    assert any("historial" in r.message for r in caplog.records)


def test_checkpointer_de_lectura_sin_url_es_none() -> None:
    # Sin Postgres no hay saver de lectura; el panel debe distinguirlo de un
    # recorrido vacio (`read_trace` devuelve `None`, no un `ReviewTrace` vacio).
    assert build_reader_checkpointer("") is None


def test_checkpointer_de_lectura_no_crea_tablas() -> None:
    """El lector no hace DDL ni cierra el pool: `setup()` es del worker, no del panel."""
    calls: list[str] = []

    class _FakePool:
        def __init__(self, *args: object, **kwargs: object) -> None:
            del args, kwargs

        @staticmethod
        def check_connection(conn: object) -> None:
            del conn

        def wait(self, *, timeout: float) -> None:
            del timeout

        def close(self) -> None:
            calls.append("close")

    class _FakeSaver:
        def __init__(self, pool: object, *, serde: object = None) -> None:
            del pool, serde

        def setup(self) -> None:  # pragma: no cover - no debe llamarse
            calls.append("setup")

    # Se importan los modulos ANTES de parchear: `_internal` evalua
    # `ConnectionPool[...]` al importarse y un doble sin `__class_getitem__` lo rompe.
    import langgraph.checkpoint.postgres as pg_module
    import psycopg_pool

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(psycopg_pool, "ConnectionPool", _FakePool)
        mp.setattr(pg_module, "PostgresSaver", _FakeSaver)
        saver = build_reader_checkpointer("postgresql://x")

    assert saver is not None
    assert calls == [], f"el lector no debe llamar setup ni cerrar el pool: {calls}"


def test_el_estado_explica_una_fuente_estatica_ausente() -> None:
    from agent_review.domain.models import ToolingSourceStatus
    from agent_review.trace import notes_from_values

    lines = notes_from_values(
        {
            "source_status": {"standards": ToolingSourceStatus.MISSING},
            "published": True,
            "coverage": None,
        }
    )
    assert any("standards" in line and "missing" in line for line in lines)
    assert any("pull request" in line for line in lines)


def test_claude_sin_hallazgos_explica_que_no_escribio_en_el_pr() -> None:
    from agent_review.trace import notes_from_values

    lines = notes_from_values(
        {"silence_without_choice": True, "published": None, "merged": [], "findings": []}
    )
    assert any("comentario vacío" in line for line in lines)


def test_el_recorrido_no_viaja_por_el_estado() -> None:
    """Es un read model derivado: no entra en la allowlist del serde.

    Si `ReviewTrace` viajara por el estado del grafo, tendria que estar en
    `_STATE_TYPES` o el roundtrip avisaria hoy. Este test fija esa frontera: leer
    el recorrido no toca el estado de la review.
    """
    allowed = {name for _module, name in build_serde()._allowed_msgpack_modules or ()}
    assert "ReviewTrace" not in allowed
    assert "TraceNode" not in allowed
    assert "PersonaStep" not in allowed
    assert set(ReviewTrace.model_fields) == {
        "review_key",
        "thread_id",
        "state",
        "nodes",
        "next",
        "pause_kind",
        "updated_at",
        "started_at",
        "pr_url",
        "source_branch",
        "tokens",
        "token_limit",
        "findings",
        "tally",
        "retries",
        "reads",
        "shape",
        "reviewers",
    }
    assert "GraphShape" not in allowed
    assert "ReviewReads" not in allowed


def _tuple(
    ts: str, writes: list[tuple[str, str, object]], values: dict[str, object] | None = None
) -> CheckpointTuple:
    return CheckpointTuple(
        config={"configurable": {"thread_id": "t", "checkpoint_id": ts}},
        checkpoint={"ts": ts, "channel_values": values or {}},  # type: ignore[typeddict-item]
        metadata={},  # type: ignore[typeddict-item]
        parent_config=None,
        pending_writes=writes,
    )


def test_la_ventana_de_un_nodo_es_la_de_su_tarea() -> None:
    """Un nodo dura lo que hay entre su checkpoint y el siguiente (075 D4).

    `a` corre desde el checkpoint de las 10:00:04 y sus escrituras las aplica el
    de las 10:00:09; `b` corre de 10:00:09 a 10:00:10. Antes la ficha daba a cada
    nodo la ventana del anterior.
    """
    tuples = [
        _tuple("2026-12-12T10:00:10+00:00", []),
        _tuple("2026-12-12T10:00:09+00:00", [("tb", "x", 2)]),
        _tuple("2026-12-12T10:00:04+00:00", [("ta", "x", 1), ("ta", "branch:to:b", None)]),
        _tuple("2026-12-12T10:00:00+00:00", [("ts", "branch:to:a", None)]),
    ]
    trace = _build_trace("t", tuples)

    a, b = trace.nodes
    assert (a.name, b.name) == ("a", "b")
    assert a.entered_at is not None and a.closed_at is not None
    assert (a.closed_at - a.entered_at).total_seconds() == 5
    assert b.entered_at is not None and b.closed_at is not None
    assert (b.closed_at - b.entered_at).total_seconds() == 1
    assert trace.state == "completed"


def test_el_nodo_en_curso_no_tiene_cierre() -> None:
    tuples = [
        _tuple("2026-12-12T10:00:04+00:00", [], {"branch:to:b": None}),
        _tuple("2026-12-12T10:00:00+00:00", [("ta", "branch:to:b", None)]),
    ]
    trace = _build_trace("t", tuples)

    [b] = trace.nodes
    assert b.entered_at is not None
    assert b.closed_at is None
    assert trace.state == "in_progress"


def test_un_fan_out_de_doce_ramas_deja_un_solo_merge() -> None:
    """Doce `Send` son doce visitas; doce `branch:to:merge`, una (075 D4 y D12)."""
    personas = [f"p{n}" for n in range(12)]
    sends = [Send("reviewer", {"reviewer": name}) for name in personas]
    fan_out: list[tuple[str, str, object]] = []
    for name in personas:
        fan_out.append((f"t-{name}", "findings", []))
        fan_out.append((f"t-{name}", "tokens_spent", {name: 10}))
        fan_out.append((f"t-{name}", "branch:to:merge", None))
    tuples = [
        _tuple("2026-12-12T10:10:00.010+00:00", []),
        _tuple(
            "2026-12-12T10:10:00.008+00:00",
            [("tm", "merged", []), ("tm", "branch:to:__end__", None)],
            {"findings": []},
        ),
        _tuple("2026-12-12T10:00:01+00:00", fan_out),
        _tuple("2026-12-12T10:00:00+00:00", [("ts", "__pregel_tasks", send) for send in sends]),
    ]
    trace = _build_trace("t", tuples)

    names = [node.name for node in trace.nodes]
    assert names == ["reviewer"] * 12 + ["merge"]
    merge = trace.nodes[-1]
    assert merge.entered_at is not None and merge.closed_at is not None
    assert (merge.closed_at - merge.entered_at).total_seconds() < 0.01
    assert merge.summary == {"before": 0, "after": 0}
    assert trace.retries == 0


def test_los_reintentos_cuentan_las_vueltas_del_fix() -> None:
    nodes = [
        TraceNode(name=name, index=index)
        for index, name in enumerate(
            [
                "reviewer",
                "reviewer",
                "merge",
                "fix_dispatch",
                "publish",
                "fix_wait",
                "fix_dispatch",
                "publish",
                "fix_wait",
                "publish_fix",
            ]
        )
    ]
    # Una vuelta del bucle repite tres nodos y cuenta una vez.
    assert _retries({}, nodes) == 1
    assert _retries({"request": {"attempts": 2}}, nodes[:3]) == 2


def test_una_persona_declinada_que_corrio_se_ejecuto() -> None:
    """La evidencia manda sobre la puerta (075 D8)."""
    values = {
        "admitted_personas": {"correctness": "siempre"},
        "declined_personas": ["project_standards", "previous_comments"],
        "tokens_spent": {"correctness": 5, "project_standards": 302629},
        "findings": [],
    }
    closed = [TraceNode(name="reviewer", index=0)]
    steps = {step.name: step for step in _personas_of(values, closed)}

    assert steps["project_standards"].executed is True
    assert steps["project_standards"].declined is True
    assert steps["previous_comments"].executed is False
    assert steps["previous_comments"].declined is False
    assert steps["correctness"].declined is False


def test_todo_nodo_de_los_dos_grafos_tiene_rama_en_output_of() -> None:
    """Contrato (075 D2): un nodo nuevo sin rama falla aquí, no en la ficha."""
    from agent_review.graph.build import build_claude_graph

    llm = build_graph(
        vcs=FakeVcs(),
        reviewers=[_OneFinding()],
        policy=PolicyEngine.from_file("tests/fixtures/autonomy.yaml"),
    )
    claude = build_claude_graph(vcs=FakeVcs(), reviewers=[_OneFinding()])
    nodes = set(llm.nodes) | set(claude.nodes)
    assert nodes - OUTPUT_NODES == set()


def test_un_recorrido_completo_cuenta_lo_que_hizo_cada_nodo() -> None:
    """Dos personas con el mismo hallazgo, sin orquestador, sin Teams ni fixes."""

    def _same(finding_id: str) -> Finding:
        return _escalating_finding().model_copy(update={"id": finding_id})

    class _Capped:
        name = "correctness"

        def review(self, **kwargs: object) -> ReviewerResult:
            del kwargs
            return ReviewerResult(
                findings=[_same("w1")],
                tokens_used=5,
                findings_capped=(23, 10),
                residual_risks=["la caché no caduca"],
                testing_gaps=["sin test de la carrera"],
            )

    class _Twin:
        name = "otra"

        def review(self, **kwargs: object) -> ReviewerResult:
            del kwargs
            return ReviewerResult(findings=[_same("w2")], tokens_used=3)

    request = ReviewRequest(repo="r", pr_id=1, head_sha="abc", pipeline_id="cuenta")
    graph = build_graph(
        vcs=FakeVcs(),
        reviewers=[_Capped(), _Twin()],
        policy=PolicyEngine.from_file("tests/fixtures/autonomy.yaml"),
    ).compile(checkpointer=_memory_saver())
    process_request(graph, request)
    trace = read_trace(graph.checkpointer, request.thread_id)

    assert trace is not None
    out = {node.name: node.output for node in trace.nodes}
    assert out["depth"] == "Orquestador apagado: no decidió."
    assert out["select"] == "Orquestador apagado: no decidió."
    assert out["merge"].startswith("2 → 1")
    assert "- fuera: Naming (" in out["merge"]
    assert out["hitl"] == "No hizo falta decisión humana."
    assert out["fix_dispatch"] == "Sin fixes que despachar."
    assert out["notify"] == "Canal de Teams desactivado."
    assert out["notify_fix"] == "Canal de Teams desactivado."
    assert "[" in out["policy"], "la línea de policy trae su regla"
    for node in trace.nodes:
        assert all(not name.startswith(("__", "branch:")) for name in node.writes)
        assert node.output_truncated is None
    host = [node for node in trace.nodes if node.name == "reviewer"][-1]
    assert {"findings", "persona_clock"} <= set(host.writes)
    by_name = {step.name: step for step in trace.reviewers}
    capped = by_name["correctness"]
    assert capped.findings_capped == [23, 10]
    assert capped.notes == ["Riesgo: la caché no caduca", "Hueco de tests: sin test de la carrera"]
    assert capped.duration_s is not None and capped.duration_s >= 0
    assert by_name["otra"].findings_capped is None


def test_la_visita_de_seams_lleva_solo_lo_suyo() -> None:
    """`seams` corre en el paso del fan-out; su tarea se separa por `task_id` (D11)."""
    sends = [Send("reviewer", {"reviewer": "a"}), Send("reviewer", {"reviewer": "b"})]
    sends.append(Send("seams", {}))
    fan_out: list[tuple[str, str, object]] = [
        ("ta", "node_tokens", {"reviewer": 10}),
        ("ta", "persona_clock", {"a": 1.0}),
        ("ta", "branch:to:merge", None),
        ("tb", "node_tokens", {"reviewer": 20}),
        ("tb", "persona_clock", {"b": 1.0}),
        ("tb", "branch:to:merge", None),
        ("tc", "node_tokens", {"seams": 7}),
        ("tc", "persona_clock", {"seams": 1.0}),
        ("tc", "findings", [_escalating_finding()]),
        ("tc", "branch:to:merge", None),
    ]
    tuples = [
        _tuple("2026-12-12T10:00:03+00:00", []),
        _tuple("2026-12-12T10:00:02+00:00", [("tm", "merged", [])]),
        _tuple("2026-12-12T10:00:01+00:00", fan_out),
        _tuple("2026-12-12T10:00:00+00:00", [("ts", "__pregel_tasks", send) for send in sends]),
    ]
    trace = _build_trace("t", tuples)

    assert [node.name for node in trace.nodes] == ["reviewer", "reviewer", "seams", "merge"]
    seams = trace.nodes[2]
    assert seams.tokens == 7
    assert "Naming" in seams.output
    host = trace.nodes[1]
    assert host.tokens == 30
    assert "Naming" not in host.output


def test_una_salida_recortada_dice_cuanto_perdio() -> None:
    decisions = [
        {
            "finding_id": f"f{n:03d}",
            "action": "publish",
            "reason": "x" * 80,
            "matched_rule": "rule:1",
        }
        for n in range(67)
    ]
    text, lost = _safe_output("policy", {"decisions": [decisions]})
    assert text.endswith("…")
    assert lost is not None and lost > 0
    short, none = _safe_output("policy", {"decisions": [decisions[:1]]})
    assert none is None
    assert "rule:1" in short


def test_publish_cuenta_el_cupo_y_notify_lo_que_hizo() -> None:
    text, _ = _safe_output(
        "publish", {"published": [True], "quota_left_out": [57], "inlined_count": [3]}
    )
    assert text == "Comentario en el PR · 57 no entraron en el cupo · 3 en línea"
    sent, _ = _safe_output("notify", {"notified": [{"notify": "encolado"}]})
    assert sent == "Aviso encolado para el canal de Teams."
    lost, _ = _safe_output("notify", {"notified": [{"notify": "perdido"}]})
    assert "se perdió" in lost
    old, _ = _safe_output("notify", {})
    assert old == ""


def test_verify_dice_que_hizo_la_politica_y_que_dejo_el_tope() -> None:
    context = _Context(
        values={"decisions": [{"finding_id": "f1", "action": "drop", "severity": "P2"}]}
    )
    text, _ = _safe_output(
        "verify",
        {
            "verifications": [{"f1": {"finding_id": "f1", "verdict": "refuted", "reason": "no"}}],
            "verification_omitted": [["Otro título"]],
        },
        context,
    )
    assert "f1: refuted — no → drop como P2" in text
    assert "El tope dejó sin verificar: Otro título." in text


def test_una_pausa_sin_reanudar_espera() -> None:
    text, _ = _safe_output("hitl", {}, _Context(waited=True))
    assert text == "Esperando la decisión humana."
    wave, _ = _safe_output("fix_wait", {}, _Context(waited=True))
    assert wave == "Esperando la wave de fixes."


def test_un_nodo_en_curso_sin_escrituras_no_dice_que_no_hizo_nada() -> None:
    """Los textos de «no hizo nada» son de un paso cerrado (hallazgo de la revisión)."""
    tuples = [
        _tuple("2026-12-12T10:00:04+00:00", [], {"branch:to:hitl": None}),
        _tuple("2026-12-12T10:00:00+00:00", [("tp", "branch:to:hitl", None)]),
    ]
    [hitl] = _build_trace("t", tuples).nodes
    assert hitl.closed_at is None
    assert hitl.output == ""

    failed = [
        _tuple("2026-12-12T10:00:04+00:00", [("tf", "__error__", "boom")]),
        _tuple("2026-12-12T10:00:00+00:00", [("tp", "branch:to:fix_dispatch", None)]),
    ]
    [fix] = _build_trace("t", failed).nodes
    assert fix.output == ""


def test_grupos_el_reloj_es_el_mas_tardio_y_los_topes_se_suman() -> None:
    from agent_review.graph.build import _merge_capped, _merge_latest

    assert _merge_latest({"correctness": 300.0}, {"correctness": 20.0}) == {"correctness": 300.0}
    assert _merge_latest({"a": 1.0}, {"b": 2.0}) == {"a": 1.0, "b": 2.0}
    assert _merge_capped({"correctness": [23, 10]}, {"correctness": [12, 10]}) == {
        "correctness": [35, 20]
    }


def test_el_tope_de_seams_va_en_su_nodo() -> None:
    context = _Context(values={"findings_capped": {"seams": [14, 10]}})
    text, _ = _safe_output("seams", {"findings": [[]]}, context)
    assert text == "Sin hallazgos en las costuras entre grupos.\n14 → 10: 4 fuera por el tope de 10"


def test_un_aviso_perdido_no_sale_como_encolado() -> None:
    class _LostChat:
        def notify(self, **kwargs: object) -> bool:
            del kwargs
            return False

        def notify_decision_pending(self, **kwargs: object) -> None:
            del kwargs

        def withdraw_decision(self, **kwargs: object) -> None:
            del kwargs

    request = ReviewRequest(repo="r", pr_id=1, head_sha="abc", pipeline_id="perdido")
    graph = build_graph(
        vcs=FakeVcs(),
        reviewers=[_OneFinding()],
        policy=PolicyEngine.from_file("tests/fixtures/autonomy.yaml"),
        chat=_LostChat(),  # type: ignore[arg-type]
    ).compile(checkpointer=_memory_saver())
    process_request(graph, request)
    trace = read_trace(graph.checkpointer, request.thread_id)

    assert trace is not None
    notify = next(node for node in trace.nodes if node.name == "notify")
    assert notify.output == "La cola de avisos no respondió: el aviso a Teams se perdió."


def test_select_ensena_las_rechazadas_por_la_puerta() -> None:
    # 077 D1: la ficha de `select` dice qué propuso y la puerta no dejó salir.
    grouped = {
        "skill_roster": [{"correctness": "entra siempre", "testing": "hay código"}],
        "roster_rejected": [
            {"project_standards": "propuesta por select, declinada por la puerta: sin criterios"}
        ],
    }
    out = _prologue_output("select", grouped, _Context())
    assert out.splitlines() == [
        "Despacha:",
        "- correctness: entra siempre",
        "- testing: hay código",
        "Rechazadas por la puerta:",
        "- project_standards: propuesta por select, declinada por la puerta: sin criterios",
    ]
    assert "Rechazadas" not in _prologue_output(
        "select", {**grouped, "roster_rejected": [{}]}, _Context()
    )


def test_scope_da_el_motivo_de_las_que_no_entran() -> None:
    grouped = {
        "admitted_personas": [{"correctness": "entra siempre"}],
        "declined_personas": [["swift_ios", "adversarial"]],
        "declined_reasons": [{"swift_ios": "ningún fichero casa con sus patrones"}],
    }
    assert _scope_output(grouped).splitlines()[-3:] == [
        "No entran:",
        "- swift_ios: ningún fichero casa con sus patrones",
        "- adversarial: sin motivo",
    ]
    # Un hilo de antes, sin `declined_reasons`, sigue en una línea.
    old = {key: value for key, value in grouped.items() if key != "declined_reasons"}
    assert _scope_output(old).splitlines()[-1] == "No entran: swift_ios, adversarial"


def test_verify_dice_en_que_defecto_se_fundio_cada_hallazgo() -> None:
    # 096 D5: el fundido no tiene decisión propia; la ficha nombra al que queda.
    from types import SimpleNamespace

    from agent_review.trace import _verify_output

    grouped = {
        "verifications": [
            {
                name: {"finding_id": name, "verdict": "confirmed", "defect_ids": ["f1", "f2"]}
                for name in ("f1", "f2")
            }
        ]
    }
    context = SimpleNamespace(
        values={"decisions": [{"finding_id": "f1", "action": "report", "severity": "P1"}]}
    )
    lines = _verify_output(grouped, context).splitlines()  # type: ignore[arg-type]
    assert lines == [
        "- f1: confirmed → report como P1",
        "- f2: confirmed → mismo defecto que f1",
    ]
