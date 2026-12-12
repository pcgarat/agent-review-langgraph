"""Puntuar hallazgos ya publicados no vuelve a llamar al modelo."""

from pathlib import Path

from agent_review.eval_runs import MemoryEvalRunStore
from agent_review.eval_score import close_invalid, score_published


def test_un_caso_sin_hallazgos_atribuye_al_revisor() -> None:
    import sys

    root = Path(__file__).resolve().parents[1] / "tests" / "eval"
    sys.path.insert(0, str(root))
    import harness

    case = harness.load_case(root / "gold" / "s-reembolso")
    scored = score_published(case, [], tools=False, config_name="fabrica")
    causes = {row["id"]: row["cause"] for row in scored.attribution}
    assert causes["corte-exclusivo"] == "revisor"
    assert "ruta-controlada" not in causes
    assert scored.report is not None
    assert scored.report["counts"]["fn"] == 1


def test_una_celda_de_la_dlq_no_tiene_recall() -> None:
    store = MemoryEvalRunStore()
    request = type(
        "Job",
        (),
        {
            "eval_run_id": "",
            "goldset": "s-reembolso",
            "review_key": "goldset/s-reembolso:1:h:gold-1",
        },
    )()
    run_id = store.open_run(
        mode="muestra",
        origin="escritorio",
        command="launch",
        config={"name": "publicada"},
        guide_hash="",
        cells=[("s-reembolso", "publicada", request.review_key)],
    )
    request.eval_run_id = run_id
    close_invalid(store, request, "el caso no carga")
    run = store.get(run_id)
    assert run is not None
    assert run.conclusion == "muestra"
    assert run.cells[0].report is None
    assert run.cells[0].invalid == "el caso no carga"
