"""Regresiones de la revisión de la 096 y la 097.

Con `hold` de fábrica, un fallo del verificador que no habla del defecto lo escondía del
PR. Aquí se comprueba que lo que nadie ha juzgado se ve, y que fundir no lo degrada.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from context_fakes import APP, DIFF, build_fixture_reader

from agent_review.adapters.diff_parser import parse_unified_diff
from agent_review.adapters.llm_verifier import LlmVerifier
from agent_review.domain.models import (
    NO_VERDICT_REASONS,
    NO_VERDICT_UNKNOWN,
    NO_VERDICT_UNNAMED,
    UNREAD_NO_VERIFIER,
    UNREAD_NOT_SELECTED,
    AutofixClass,
    Finding,
    Impact,
    Owner,
    PublicationMode,
    Severity,
    Verdict,
    Verification,
    VerificationResult,
)
from agent_review.graph.build import _MAX_JOINED, _fuse_defects, _joined_sites, _sites
from agent_review.policy.engine import PolicyEngine
from agent_review.ports.context import ContextLimits
from agent_review.ports.llm import LlmReply


def _finding(name: str, *, line: int = 3, file: str = APP, **fields: Any) -> Finding:
    values: dict[str, Any] = {
        "id": name,
        "title": f"titulo {name}",
        "severity": Severity.P1,
        "file": file,
        "line": line,
        "why_it_matters": "falla",
        "autofix_class": AutofixClass.ADVISORY,
        "owner": Owner.HUMAN,
        "confidence": 75,
        "evidence": [f"{file}:{line} x"],
        "failure_scenario": f"entrada -> {file}:{line} -> malo",
    }
    return Finding(**{**values, **fields})


def _engine(on_unverified: str = "hold") -> PolicyEngine:
    return PolicyEngine(
        {
            "version": 1,
            "default_action": "escalate",
            "severity_gate": {
                "require_verified_for": ["P0", "P1", "P2"],
                "verified": ["verified_static", "verified_grounded", "verified_executed"],
                "on_unverified": on_unverified,
                "on_refuted": "drop",
            },
            "rules": [],
        },
        max_autonomy="fix_with_approval",
    )


# --- La política: lo que nadie ha juzgado ------------------------------------


@pytest.mark.parametrize("cause", [*sorted(NO_VERDICT_REASONS), f"{NO_VERDICT_UNKNOWN}: 'quizá'"])
def test_hold_no_esconde_lo_que_se_quedo_sin_veredicto(cause: str) -> None:
    result = _engine().decide(_finding("a", severity=Severity.P0), unverified_cause=cause)
    assert result.publication is PublicationMode.FULL
    assert result.severity is Severity.P1
    assert cause in result.severity_reason


@pytest.mark.parametrize("on_unverified", ["hold", "degrade"])
def test_sin_verificador_un_p2_se_queda_como_estaba(on_unverified: str) -> None:
    engine = _engine(on_unverified)
    p2 = engine.decide(_finding("a", severity=Severity.P2), unverified_cause=UNREAD_NO_VERIFIER)
    assert (p2.severity, p2.action.value) == (Severity.P2, "escalate")
    p1 = engine.decide(_finding("a"), unverified_cause=UNREAD_NO_VERIFIER)
    assert (p1.severity, p1.matched_rule) == (Severity.P2, "gate:degrade")


def test_el_motivo_dice_que_el_tope_lo_dejo_fuera_tambien_con_degrade() -> None:
    result = _engine("degrade").decide(_finding("a"), unverified_cause=UNREAD_NOT_SELECTED)
    assert result.publication is PublicationMode.FULL
    assert UNREAD_NOT_SELECTED in result.severity_reason


# --- Los sitios: tamaño máximo -----------------------------------------------


def test_un_sitio_de_cercania_enorme_se_parte_por_lineas() -> None:
    justo = [_finding(f"f{n:02}", line=n * 5 + 1) for n in range(_MAX_JOINED)]
    assert [len(site) for site in _sites(justo)] == [_MAX_JOINED]

    muchos = [_finding(f"f{n:02}", line=n * 5 + 1) for n in range(2 * _MAX_JOINED + 1)]
    sites = _joined_sites(muchos, ())
    assert [len(site) for site in sites] == [10, 10, 11]
    # Tramos seguidos: lo cercano sigue junto, y no falta ni sobra ninguno.
    assert [finding for site in sites for finding in site] == muchos


# --- La fusión: el representante ----------------------------------------------


def _fuse(*group: Finding) -> Finding:
    ids = [str(finding.id) for finding in group]
    verdicts = {
        name: VerificationResult(finding_id=name, verdict=Verdict.CONFIRMED, defect_ids=ids)
        for name in ids
    }
    [kept], [members] = _fuse_defects(group, verdicts, grounded=(), files=parse_unified_diff(DIFF))
    assert members == list(group)
    return kept


def test_al_fundir_queda_el_que_esta_en_una_linea_anadida() -> None:
    [added, *_rest] = parse_unified_diff(DIFF)[APP].added
    causa = _finding("causa", line=added, confidence=50)
    sintoma = _finding(
        "sintoma", line=900, confidence=100, evidence=["a.py:1 x", "a.py:2 y"], severity=Severity.P0
    )
    kept = _fuse(sintoma, causa)
    assert (kept.id, kept.line) == ("causa", added)
    # Lo mejor de cada copia: con confianza 50 saldría solo en el resumen.
    assert (kept.confidence, kept.severity) == (100, Severity.P0)


def test_al_fundir_fuera_del_diff_manda_la_evidencia() -> None:
    rico = _finding("rico", line=901, evidence=["a.py:1 x", "a.py:2 y"])
    assert _fuse(_finding("pobre", line=900), rico).id == "rico"


# --- El verificador: un cierre devuelto no se pierde --------------------------


class _Llm:
    def __init__(self, *replies: str) -> None:
        self.replies = list(replies)
        self.calls = 0

    def complete(self, **kwargs: Any) -> LlmReply:
        del kwargs
        reply = self.replies[min(self.calls, len(self.replies) - 1)]
        self.calls += 1
        return LlmReply(text=reply, prompt_tokens=10, completion_tokens=5)


def test_si_la_correccion_no_llega_vale_la_respuesta_devuelta(tmp_path: Path) -> None:
    sin_impacto = json.dumps(
        {
            "defects": [
                {
                    "ids": ["a"],
                    "verdict": "confirmed",
                    "failure_scenario": f"estado -> {APP}:3 -> bucle sin fin",
                    "evidence": [f"{APP}:3 needle = 1"],
                    "reason": "lo hace",
                }
            ]
        }
    )
    # Tras pedirle el `impact`, solo pide herramientas y el bucle cierra sin objeto final.
    herramientas = json.dumps({"tool_calls": [{"tool": "read_file", "path": APP}]})
    llm = _Llm(sin_impacto, herramientas)
    [result] = LlmVerifier(
        llm, build_fixture_reader(tmp_path), limits=ContextLimits(max_turns=2)
    ).verify_site([_finding("a")], repo="r", head_sha="abc", diff=DIFF)
    assert llm.calls > 1
    assert (result.verdict, result.impact) == (Verdict.CONFIRMED, None)
    assert result.reason == "lo hace"


def test_un_impacto_menor_no_quita_el_escalado_a_lo_grave() -> None:
    from agent_review.graph.build import _settle

    raw = VerificationResult(
        finding_id="a",
        verdict=Verdict.CONFIRMED,
        impact=Impact.INTENDED,
        evidence=[f"{APP}:3 needle"],
        files_read=[APP],
    )
    [grave] = _settle([_finding("a", severity=Severity.P0)], [raw])
    assert (grave.verdict, grave.impact) == (Verdict.CONFIRMED, None)
    verified = _finding("a", severity=Severity.P0).model_copy(
        update={"verification": Verification.VERIFIED_GROUNDED}
    )
    assert _engine().decide(verified, impact=grave.impact).action.value == "escalate"
    # Un fallo grave sin escenario sigue sin bastar (ADR-0089).
    [fallo] = _settle(
        [_finding("a", severity=Severity.P0)],
        [raw.model_copy(update={"impact": Impact.FAILURE})],
    )
    assert fallo.confirmed_without_scenario


@pytest.mark.parametrize(
    ("severity", "undecided", "reason", "publication"),
    [
        # El modelo contestó que no puede decidir: solo se publica lo grave (097 D14).
        (Severity.P0, True, "falta la configuración", PublicationMode.FULL),
        (Severity.P1, True, "falta la configuración", PublicationMode.DROP),
        # No contestó: nadie lo ha juzgado, sea cual sea la severidad.
        (Severity.P1, False, NO_VERDICT_UNNAMED, PublicationMode.FULL),
    ],
)
def test_no_decidir_y_no_contestar_no_son_lo_mismo(
    severity: Severity, undecided: bool, reason: str, publication: PublicationMode
) -> None:
    from agent_review.graph.build import _unverified_cause

    finding = _finding("a", severity=severity)
    result = VerificationResult(
        finding_id="a", verdict=Verdict.UNPROVEN, reason=reason, undecided=undecided
    )
    cause = _unverified_cause({"a": result}, finding)
    assert _engine().decide(finding, unverified_cause=cause).publication is publication


# --- 098: el descarte, después de la unión -------------------------------------


def test_al_fundir_manda_el_anclado_sobre_el_que_no_lo_esta() -> None:
    con = _finding("con", line=999, confidence=50)
    sin = _finding("sin", confidence=100, evidence=["uno", "dos", "tres"])
    ids = ["con", "sin"]
    verdicts = {
        name: VerificationResult(finding_id=name, verdict=Verdict.CONFIRMED, defect_ids=ids)
        for name in ids
    }
    [kept], _members = _fuse_defects(
        [sin, con], verdicts, grounded=(), files=parse_unified_diff(DIFF), unanchored={"sin"}
    )
    assert kept.id == "con"


@pytest.mark.parametrize("on_unverified", ["hold", "degrade"])
@pytest.mark.parametrize("severity", [Severity.P0, Severity.P1, Severity.P3])
def test_sin_ancla_y_sin_confirmar_no_se_publica(on_unverified: str, severity: Severity) -> None:
    result = _engine(on_unverified).decide(
        _finding("a", severity=severity),
        # Sin la regla, esta causa se publica degradada aunque el dial sea `hold`.
        unverified_cause=NO_VERDICT_UNNAMED,
        unanchored="la cita no aparece",
    )
    assert (result.publication, result.matched_rule) == (PublicationMode.DROP, "gate:unanchored")
    assert result.severity is severity
    assert "la cita no aparece" in result.severity_reason


def test_sin_ancla_pero_confirmado_se_publica() -> None:
    confirmado = _finding(
        "a", verification=Verification.VERIFIED_GROUNDED, verification_evidence=["leído"]
    )
    result = _engine().decide(confirmado, unanchored="la cita no aparece")
    assert result.publication is not PublicationMode.DROP
    refutado = _finding("a", verification=Verification.REFUTED, verification_evidence=["leído"])
    assert _engine().decide(refutado, unanchored="x").matched_rule == "gate:refuted"
