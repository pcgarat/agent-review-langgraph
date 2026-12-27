"""Puntuar hallazgos ya publicados no vuelve a llamar al modelo."""

import importlib.util
from pathlib import Path

import pytest

from agent_review import eval_jobs
from agent_review.eval_runs import MemoryEvalRunStore
from agent_review.eval_score import Scored, close_invalid, remember, score_published
from agent_review.ports.llm import FingerprintMismatch

ROOT = Path(__file__).resolve().parents[1]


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


def test_una_etiqueta_refutada_y_tirada_por_la_politica_es_del_verificador() -> None:
    # 088 AF9: `merged` la casa; el verificador la refuta y la política la tira.
    import sys

    from agent_review.domain.models import (
        AutofixClass,
        Finding,
        Owner,
        Severity,
        Verification,
    )

    root = ROOT / "tests" / "eval"
    sys.path.insert(0, str(root))
    import harness

    case = harness.load_case(root / "gold" / "s-reembolso")
    hallazgo = Finding(
        id="correctness-1",
        title="El corte deja fuera el día del corte",
        severity=Severity.P1,
        file="reembolso.py",
        line=16,
        why_it_matters="corte",
        autofix_class=AutofixClass.ADVISORY,
        owner=Owner.HUMAN,
        failure_scenario="escenario",
        confidence=75,
        evidence=["reembolso.py:16 corte"],
        verification=Verification.REFUTED,
        verification_evidence=["reembolso.py:16 el corte entra"],
    )
    refutada = score_published(case, [hallazgo], kept=[], shown=[], config_name="grafo")
    rows = {row["id"]: row for row in refutada.attribution}
    assert rows["corte-exclusivo"]["cause"] == "verificador"
    assert rows["corte-exclusivo"]["detail"] == "verify: correctness-1"
    assert refutada.report is not None and refutada.report["metrics"]["recall"] == 1.0
    # La celda guarda los tres puntos y el reparto por rol (088 AF8).
    assert refutada.report["moments"]["policy"]["recall"] == 0.0
    assert refutada.report["by_role"]["correctness"]["merged"]["tp"] == 1
    assert refutada.report["by_role"]["correctness"]["published"]["tp"] == 0

    viva = hallazgo.model_copy(
        update={"verification": Verification.UNVERIFIED, "verification_evidence": []}
    )
    cupo = score_published(case, [viva], kept=[viva], shown=[], config_name="grafo")
    assert {row["id"]: row["cause"] for row in cupo.attribution}["corte-exclusivo"] == "cupo"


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


def test_remember_descarta_la_corrida_si_un_cierre_falla() -> None:
    class _Corta(MemoryEvalRunStore):
        def close_cell(
            self,
            run_id: str,
            *,
            case_name: str,
            config_name: str,
            **kwargs: object,
        ) -> None:
            if case_name == "dos":
                raise RuntimeError("corte")
            super().close_cell(run_id, case_name=case_name, config_name=config_name, **kwargs)

    store = _Corta()
    with pytest.raises(RuntimeError, match="corte"):
        remember(
            store,
            mode="replay",
            origin="cli",
            command="eval",
            config={"name": "fabrica"},
            guide_hash="",
            scored=(
                Scored("uno", "fabrica", report={"metrics": {"recall": 1}}),
                Scored("dos", "fabrica", report={"metrics": {"recall": 0}}),
            ),
        )
    assert store.list_runs() == []


def _eval_cli():
    spec = importlib.util.spec_from_file_location("eval_cli_revisado", ROOT / "scripts" / "eval.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_sin_base_el_cli_imprime_el_informe_y_sale_igual(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _eval_cli()
    monkeypatch.setattr(eval_jobs, "try_store", lambda *_args, **_kwargs: None)
    code = module.main(["report", "--case", str(ROOT / "tests" / "eval" / "gold" / "s-reembolso")])
    captured = capsys.readouterr()
    assert code == 0
    assert "s-reembolso" in captured.out
    assert "la corrida no se guardó: la base no responde" in captured.err


def test_un_fingerprint_guarda_la_corrida_invalida_y_sale_2(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _eval_cli()
    store = MemoryEvalRunStore()
    monkeypatch.setattr(eval_jobs, "try_store", lambda *_args, **_kwargs: store)

    def _rompe(*_args: object, **_kwargs: object) -> int:
        raise FingerprintMismatch("el prompt ya no casa")

    monkeypatch.setattr(eval_jobs, "_run_one", _rompe)
    code = module.main(["report", "--case", str(ROOT / "tests" / "eval" / "gold" / "l-nomina")])
    captured = capsys.readouterr()
    assert code == 2
    assert "medida invalida" in captured.err
    runs = store.list_runs()
    assert len(runs) == 1
    run = store.get(str(runs[0]["id"]))
    assert run is not None
    assert run.conclusion == "invalida"
    assert run.cells[0].report is None
    assert "prompt ya no casa" in run.cells[0].invalid


def test_cero_hallazgos_guardan_el_informe_y_el_lote() -> None:
    harness, banco = eval_jobs.load_modules()
    root = ROOT / "tests" / "eval"
    case = harness.load_case(root / "gold" / "s-reembolso")
    report = harness.measure(case, [], mode="replay")
    cell = banco.Cell(
        case=case.name,
        config="fabrica",
        groups=1,
        path="entero",
        report=report,
        published=(),
        skipped={"reembolso.py": "budget"},
    )
    scored = eval_jobs._scored_cell(banco, case, cell, tools=False)
    assert scored.invalid == ""
    assert scored.report is not None
    assert scored.report["case"] == case.name
    causes = {row["id"]: row["cause"] for row in scored.attribution}
    assert causes["corte-exclusivo"] == "lote"


def test_un_repetido_sigue_siendo_pista_de_una_etiqueta_perdida() -> None:
    # 092 HR3: un hallazgo que repite un defecto puede nombrar además otro, perdido,
    # lejos de su sitio. Sale de `unmatched`, pero la causa sigue siendo `ancla`.
    import sys
    from dataclasses import replace

    from agent_review.domain.models import AutofixClass, Finding, Owner, Severity

    root = ROOT / "tests" / "eval"
    sys.path.insert(0, str(root))
    import harness

    def hallazgo(fid: str, title: str) -> Finding:
        return Finding(
            id=fid,
            title=title,
            severity=Severity.P2,
            file="a.py",
            line=10,
            why_it_matters="x",
            autofix_class=AutofixClass.ADVISORY,
            owner=Owner.HUMAN,
            failure_scenario="escenario",
            confidence=75,
            evidence=["a.py:10 x"],
        )

    case = replace(
        harness.load_case(root / "gold" / "s-reembolso"),
        expected=(
            harness.Label(id="A", match=("mark_done",), file="a.py", line=10),
            harness.Label(id="B", match=("heartbeat",), file="a.py", line=90),
        ),
        must_not_report=(),
        acceptable=(),
    )
    scored = score_published(
        case, [hallazgo("f1", "mark_done"), hallazgo("f2", "mark_done y heartbeat")]
    )
    assert scored.report is not None
    assert scored.report["repeated"] == ("f2",) and scored.report["unmatched"] == ()
    assert {row["id"]: row["cause"] for row in scored.attribution} == {"A": "acierto", "B": "ancla"}


def test_una_review_en_vivo_dice_que_la_referencia_es_de_otro_criterio() -> None:
    # 092 D6: hasta volver a medir, la última guardia es de la versión 1.
    harness, _banco = eval_jobs.load_modules()
    case = harness.load_case(ROOT / "tests" / "eval" / "gold" / "s-reembolso")
    actual = score_published(case, [], mode="live").report
    assert actual is not None
    vieja = {key: value for key, value in actual.items() if key not in ("criterion", "repeated")}

    distinta = score_published(case, [], mode="live", baseline=vieja)
    assert distinta.verdict == "no concluyente"
    assert "criterios distintos" in distinta.reason
    igual = score_published(case, [], mode="live", baseline=actual)
    assert igual.verdict == "no concluyente" and igual.reason == ""

    store = MemoryEvalRunStore()
    run_id = remember(
        store,
        mode="muestra",
        origin="cli",
        command="launch",
        config={"name": "publicada"},
        guide_hash="",
        scored=[distinta],
    )
    run = store.get(run_id)
    assert run is not None and run.cells[0].reason == distinta.reason
