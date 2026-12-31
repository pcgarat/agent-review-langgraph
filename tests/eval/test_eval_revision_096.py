"""Regresiones del examen en la revisión de la 096: gasto y trampas fundidas."""

from __future__ import annotations

from pathlib import Path

import barrido
import examen
import harness
import pytest

from agent_review.domain.models import (
    AutofixClass,
    Finding,
    Owner,
    Severity,
    Verdict,
    VerificationResult,
)

GOLD = Path(__file__).resolve().parent / "gold"


def _finding(name: str, line: int) -> Finding:
    return Finding(
        id=name,
        title=f"titulo {name}",
        severity=Severity.P1,
        file="a.py",
        line=line,
        why_it_matters="falla",
        autofix_class=AutofixClass.ADVISORY,
        owner=Owner.HUMAN,
        confidence=75,
        evidence=[f"a.py:{line} x"],
        failure_scenario=f"entrada -> a.py:{line} -> malo",
    )


def _index(*recorded: Finding) -> barrido._GroupIndex:
    ids = [str(finding.id) for finding in recorded]
    return barrido._GroupIndex(  # noqa: SLF001
        groups=[[finding] for finding in recorded],
        sources={},
        verdicts=[
            VerificationResult(finding_id=name, verdict=Verdict.REFUTED, defect_ids=ids)
            for name in ids
        ],
        spend=[harness.Usage(prompt=10, calls=2)] * len(ids),
        files={},
        calls=["llamada"] * len(ids),
    )


def test_un_hallazgo_nuevo_en_el_sitio_no_cobra_la_llamada_otra_vez() -> None:
    a, b, nuevo = _finding("a", 1), _finding("b", 40), _finding("nuevo", 80)
    verifier = examen.ExamVerifier(_index(a, b))
    results = verifier.verify_site([a, b, nuevo], repo="r", head_sha="h")
    assert [item.verdict for item in results] == [
        Verdict.REFUTED,
        Verdict.REFUTED,
        Verdict.UNPROVEN,
    ]
    assert (verifier.usage.calls, verifier.usage.prompt) == (2, 10)


def test_un_sitio_que_no_vale_no_cobra_nada_en_el_barrido() -> None:
    a, nuevo = _finding("a", 1), _finding("nuevo", 80)
    verifier = barrido.SweepVerifier(_index(a))
    with pytest.raises(barrido.SweepInvalid):
        verifier.verify_site([a, nuevo], repo="r", head_sha="h")
    assert verifier.usage.calls == 0


def test_una_trampa_fundida_con_un_defecto_cuenta_como_no_refutada(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    real, trampa, otra = _finding("real", 1), _finding("trampa", 3), _finding("otra", 90)
    monkeypatch.setattr(
        harness,
        "label_kind",
        lambda _case, finding: harness.LBL_EXPECTED if finding.id == "real" else None,
    )
    run = harness.Run(
        published=(real, otra),
        tokens=0,
        inlined=0,
        findings=(real, trampa, otra),
        verifications={
            "real": VerificationResult(finding_id="real", verdict=Verdict.CONFIRMED),
            "trampa": VerificationResult(finding_id="trampa", verdict=Verdict.CONFIRMED),
            "otra": VerificationResult(finding_id="otra", verdict=Verdict.REFUTED),
        },
    )
    counts = examen._verifier_counts(harness.load_case(GOLD / "s-reembolso"), run)  # noqa: SLF001
    assert counts == {"traps": 2, "traps_refuted": 1, "truths": 1, "true_refuted": 0}
