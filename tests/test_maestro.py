"""El maestro (088 D8, AF33): pistas de una review claude frente a una llm."""

from __future__ import annotations

import importlib.util
import json
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import fakeredis
import pytest
from langgraph.checkpoint.memory import InMemorySaver
from test_graph import FakeVcs, StaticReviewer

from agent_review import maestro
from agent_review.domain.history import ReviewEnd, ReviewSummary
from agent_review.domain.models import (
    AutofixClass,
    Decision,
    Finding,
    FindingAction,
    Owner,
    PublicationMode,
    Severity,
)
from agent_review.graph.build import build_graph
from agent_review.history_store import InMemoryReviewHistory
from agent_review.maestro import (
    Comparacion,
    MaestroError,
    Vista,
    comparar,
    elegir,
    emparejar,
    hallazgos,
    render,
)
from agent_review.policy.engine import PolicyEngine

ROOT = Path(__file__).resolve().parents[1]
_NOW = datetime(2026, 12, 24, 12, 0, tzinfo=UTC)
_REPO = "acme/tienda"


def _summary(
    key: str, engine: str, *, sha: str = "a" * 40, minutes_ago: int = 0, pr_id: int = 7
) -> ReviewSummary:
    return ReviewSummary(
        review_key=key,
        repo=_REPO,
        pr_id=pr_id,
        head_sha=sha,
        finished_at=_NOW - timedelta(minutes=minutes_ago),
        end=ReviewEnd.COMPLETE,
        engine=engine,
    )


def _finding(
    fid: str,
    *,
    file: str = "src/pago.py",
    line: int = 10,
    title: str = "El reembolso no comprueba el importe",
    why: str = "Se puede devolver más de lo cobrado",
    severity: Severity = Severity.P1,
) -> Finding:
    return Finding(
        id=fid,
        title=title,
        severity=severity,
        file=file,
        line=line,
        why_it_matters=why,
        autofix_class=AutofixClass.GATED_AUTO,
        owner=Owner.DOWNSTREAM_RESOLVER,
        failure_scenario="importe mayor que el cobro",
        confidence=75,
        evidence=[f"{file}:{line} sin comprobación"],
    )


def _view(fid: str, **kwargs: Any) -> Vista:
    return Vista.of(_finding(fid, **kwargs))


# --- Elegir las dos reviews ---


def test_elige_la_claude_mas_reciente_y_la_llm_de_su_mismo_commit() -> None:
    otro = "b" * 40
    summaries = [
        _summary("k-claude-viejo", "claude", sha=otro, minutes_ago=30),
        _summary("k-claude", "claude", minutes_ago=5),
        _summary("k-llm-otro", "llm", sha=otro, minutes_ago=1),
        _summary("k-llm", "llm", minutes_ago=10),
    ]
    teacher, student = elegir(summaries, repo=_REPO, pr_id=7)
    assert (teacher.review_key, student.review_key) == ("k-claude", "k-llm")


def test_un_prefijo_de_commit_elige_ese_commit() -> None:
    otro = "b" * 40
    summaries = [
        _summary("k-claude", "claude", minutes_ago=1),
        _summary("k-llm", "llm", minutes_ago=1),
        _summary("k-claude-b", "claude", sha=otro, minutes_ago=9),
        _summary("k-llm-b", "llm", sha=otro, minutes_ago=9),
    ]
    teacher, student = elegir(summaries, repo=_REPO, pr_id=7, commit="bbbb")
    assert (teacher.review_key, student.review_key) == ("k-claude-b", "k-llm-b")


def test_sin_review_claude_lo_dice() -> None:
    with pytest.raises(MaestroError, match="no hay ninguna review claude de acme/tienda#7"):
        elegir([_summary("k-llm", "llm")], repo=_REPO, pr_id=7)


def test_sin_review_llm_lo_dice_y_avisa_de_las_entradas_sin_motor() -> None:
    summaries = [_summary("k-claude", "claude"), _summary("k-viejo", "")]
    with pytest.raises(MaestroError, match=r"ninguna review llm .*1 del historial no dicen"):
        elegir(summaries, repo=_REPO, pr_id=7)


def test_reviews_de_commits_distintos_no_se_comparan() -> None:
    summaries = [_summary("k-claude", "claude"), _summary("k-llm", "llm", sha="b" * 40)]
    with pytest.raises(MaestroError, match="no son del mismo commit: claude en aaaa.*llm en bbbb"):
        elegir(summaries, repo=_REPO, pr_id=7)


def test_las_claves_fijan_las_ejecuciones_y_se_comprueba_su_motor() -> None:
    summaries = [
        _summary("k-claude", "claude", minutes_ago=1),
        _summary("k-claude-2", "claude", minutes_ago=2),
        _summary("k-llm", "llm"),
    ]
    teacher, _ = elegir(summaries, repo=_REPO, pr_id=7, claude_key="k-claude-2")
    assert teacher.review_key == "k-claude-2"
    with pytest.raises(MaestroError, match="es del motor llm, no de claude"):
        elegir(summaries, repo=_REPO, pr_id=7, claude_key="k-llm")
    with pytest.raises(MaestroError, match="k-nada no está en el historial"):
        elegir(summaries, repo=_REPO, pr_id=7, llm_key="k-nada")


def test_las_claves_de_commits_distintos_fallan_con_el_motivo() -> None:
    summaries = [_summary("k-claude", "claude"), _summary("k-llm", "llm", sha="c" * 40)]
    with pytest.raises(MaestroError, match="no son del mismo commit"):
        elegir(summaries, repo=_REPO, pr_id=7, claude_key="k-claude", llm_key="k-llm")


# --- Leer los hallazgos ---


def _decision(fid: str, publication: PublicationMode) -> Decision:
    return Decision(
        finding_id=fid,
        action=FindingAction.REPORT,
        reason="r",
        matched_rule="rule:0",
        policy_version="v",
        publication=publication,
    )


def test_los_hallazgos_son_merged_sin_los_drop_de_la_politica() -> None:
    values = {
        "findings": [_finding("crudo")],
        "merged": [_finding("b", line=30), _finding("a", line=3), _finding("tirado")],
        "decisions": [
            _decision("a", PublicationMode.FULL),
            _decision("b", PublicationMode.SUMMARY),
            _decision("tirado", PublicationMode.DROP),
        ],
    }
    assert [v.id for v in hallazgos(values)] == ["a", "b"]


def test_sin_merged_caen_los_crudos_y_vale_el_diccionario_del_checkpoint() -> None:
    raw = _finding("x", file="./src/a.py").model_dump(mode="json")
    [view] = hallazgos(
        {"findings": [raw], "decisions": [{"finding_id": "y", "publication": "drop"}]}
    )
    assert (view.id, view.file, view.severity) == ("x", "src/a.py", "P1")


# --- Emparejar ---


def test_el_mismo_sitio_es_pareja_aunque_lo_redacten_distinto() -> None:
    claude = [_view("c1", line=10, title="Importe sin validar", why="devuelve de más")]
    llm = [_view("l1", line=13, title="Falta comprobar el reembolso", why="otro texto")]
    pairs, missed, noise = emparejar(claude, llm)
    assert [(p.claude.id, p.llm.id, p.distancia) for p in pairs] == [("c1", "l1", 3)]
    assert missed == [] and noise == []


def test_lejos_o_en_otro_fichero_son_pistas() -> None:
    claude = [_view("c1", line=10), _view("c2", file="src/otro.py", line=10)]
    llm = [_view("l1", line=40, title="Variable sin usar en el bucle"), _view("l2", line=11)]
    pairs, missed, noise = emparejar(claude, llm)
    assert [(p.claude.id, p.llm.id) for p in pairs] == [("c1", "l2")]
    assert [v.id for v in missed] == ["c2"]
    assert [v.id for v in noise] == ["l1"]


def test_el_mismo_titulo_empareja_a_cualquier_distancia_del_mismo_fichero() -> None:
    claude = [_view("c1", line=10, title="El reembolso no comprueba el importe")]
    llm = [_view("l1", line=90, title="el reembolso NO comprueba importe")]
    pairs, missed, noise = emparejar(claude, llm)
    assert len(pairs) == 1 and pairs[0].distancia == 80
    assert missed == [] and noise == []


def test_uno_a_uno_gana_el_que_mas_se_parece() -> None:
    claude = [
        _view("c1", line=10, title="Importe sin validar", why="se devuelve de más"),
        _view("c2", line=12, title="Token en el log", why="el token del cliente sale al log"),
    ]
    llm = [_view("l1", line=11, title="Token en log", why="el token del cliente se escribe")]
    pairs, missed, noise = emparejar(claude, llm)
    assert [(p.claude.id, p.llm.id) for p in pairs] == [("c2", "l1")]
    assert [v.id for v in missed] == ["c1"]
    assert noise == []


# --- La comparación entera, la salida y el script ---


def _history(*summaries: ReviewSummary) -> InMemoryReviewHistory:
    history = InMemoryReviewHistory()
    for summary in summaries:
        history.record(summary)
    return history


def _threads() -> dict[str, Mapping[str, Any]]:
    return {
        "k-claude": {"merged": [_finding("c1", line=10), _finding("c2", file="src/b.py")]},
        "k-llm:partial": {
            "merged": [_finding("l1", line=12), _finding("l9", file="src/c.py", line=4)],
        },
    }


def test_comparar_da_las_pistas_de_los_dos_lados() -> None:
    history = _history(_summary("k-claude", "claude"), _summary("k-llm", "llm"))
    result = comparar(history, _threads().get, repo=_REPO, pr_id=7)
    assert result.claude.hallazgos == 2 and result.llm.hallazgos == 2
    assert [(p.tipo, p.hallazgo.id) for p in result.pistas] == [
        ("no_visto", "c2"),
        ("ruido", "l9"),
    ]
    text = render(result)
    assert "Defectos que el llm no vio (1):" in text
    assert "[P1] src/b.py:10" in text and "(claude:c2)" in text
    assert "Ruido que publicó el llm (1):" in text and "(llm:l9)" in text


def test_un_hilo_podado_es_un_error_claro() -> None:
    history = _history(_summary("k-claude", "claude"), _summary("k-llm", "llm"))
    with pytest.raises(MaestroError, match="el hilo de k-llm ya no está en el checkpointer"):
        comparar(history, {"k-claude": {"merged": []}}.get, repo=_REPO, pr_id=7)


def test_sin_pistas_lo_dice() -> None:
    history = _history(_summary("k-claude", "claude"), _summary("k-llm", "llm"))
    threads = {"k-claude": {"merged": []}, "k-llm": {"merged": []}}
    assert "Sin pistas" in render(comparar(history, threads.get, repo=_REPO, pr_id=7))


def _eval_cli() -> Any:
    spec = importlib.util.spec_from_file_location("eval_cli_maestro", ROOT / "scripts" / "eval.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_el_script_saca_json_con_las_pistas(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    history = _history(_summary("k-claude", "claude"), _summary("k-llm", "llm"))
    monkeypatch.setattr(maestro, "open_sources", lambda *_a: (history, _threads().get))
    code = _eval_cli().main(["maestro", "--repo", _REPO, "--pr", "7", "--json"])
    assert code == 0
    data = json.loads(capsys.readouterr().out)
    assert data["head_sha"] == "a" * 40
    assert data["claude"]["review_key"] == "k-claude"
    assert [(p["tipo"], p["hallazgo"]["id"]) for p in data["pistas"]] == [
        ("no_visto", "c2"),
        ("ruido", "l9"),
    ]
    assert data["parejas"][0]["claude"]["id"] == "c1"


def test_el_script_sale_2_con_el_motivo(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    history = _history(_summary("k-claude", "claude"))
    monkeypatch.setattr(maestro, "open_sources", lambda *_a: (history, _threads().get))
    cli = _eval_cli()
    assert cli.main(["maestro", "--repo", _REPO, "--pr", "7"]) == 2
    assert "maestro: no hay ninguna review llm" in capsys.readouterr().err
    assert cli.main(["maestro", "--pr", "7"]) == 2
    assert "maestro pide --repo y --pr" in capsys.readouterr().err


# --- Fuentes reales, con dobles en memoria ---


def test_lee_los_hallazgos_del_checkpoint_de_una_review_llm_real(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """El grafo `llm` deja `merged` y `decisions` en el hilo; el maestro los lee."""
    saver = InMemorySaver()
    policy = PolicyEngine.from_file("tests/fixtures/autonomy.yaml")
    graph = build_graph(
        vcs=FakeVcs(),
        reviewers=[StaticReviewer("correctness", [_finding("l1", file="tests/FooTest.php")])],
        policy=policy,
    ).compile(checkpointer=saver)
    request = {"repo": _REPO, "pr_id": 7, "head_sha": "a" * 40, "pipeline_id": "p1"}
    graph.invoke(
        {"request": request, "findings": []},
        {"configurable": {"thread_id": f"{_REPO}:7:{'a' * 40}:p1"}},
    )
    client = fakeredis.FakeRedis(decode_responses=True)
    monkeypatch.setattr("agent_review.redis_utils.build_redis_client", lambda *_a, **_k: client)
    monkeypatch.setattr(
        "agent_review.checkpointer.build_reader_checkpointer", lambda *_a, **_k: saver
    )
    history, read_values = maestro.open_sources("redis://x", "postgresql://x")
    assert history.recent(repo=_REPO, pr_id=7) == []
    values = read_values(f"{_REPO}:7:{'a' * 40}:p1")
    assert values is not None
    assert [v.id for v in hallazgos(values)] == ["l1"]
    assert read_values("otro-hilo") is None


def test_redis_caido_no_se_lee_como_historial_vacio(monkeypatch: pytest.MonkeyPatch) -> None:
    import redis

    class _Down:
        def ping(self) -> None:
            raise redis.ConnectionError("rechazada")

    monkeypatch.setattr("agent_review.redis_utils.build_redis_client", lambda *_a, **_k: _Down())
    with pytest.raises(MaestroError, match="Redis y no responde"):
        maestro.open_sources("redis://x", "postgresql://x")


def test_la_comparacion_se_serializa_entera() -> None:
    history = _history(_summary("k-claude", "claude"), _summary("k-llm", "llm"))
    result: Comparacion = comparar(history, _threads().get, repo=_REPO, pr_id=7)
    assert json.loads(json.dumps(result.to_dict()))["llm"]["review_key"] == "k-llm"
