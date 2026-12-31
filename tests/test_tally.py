"""Recuento de hallazgos por destino (098 D12, D13)."""

from __future__ import annotations

from typing import Any

import pytest

from agent_review.domain.models import (
    AutofixClass,
    Decision,
    DecisionOutcome,
    Finding,
    FindingAction,
    FindingDecision,
    HitlDecision,
    Owner,
    PublicationMode,
    Severity,
)
from agent_review.domain.tally import finding_tally


def _finding(name: str) -> Finding:
    return Finding(
        id=name,
        title=name,
        severity=Severity.P1,
        file="a.py",
        line=1,
        why_it_matters="falla",
        autofix_class=AutofixClass.ADVISORY,
        owner=Owner.HUMAN,
        confidence=75,
        evidence=["a.py:1 x"],
        failure_scenario="entrada -> malo",
    )


def _decision(name: str, rule: str = "rule:0", **fields: Any) -> Decision:
    drop = rule.startswith("gate:")
    return Decision(
        finding_id=name,
        action=FindingAction.REPORT,
        reason="",
        matched_rule=rule,
        policy_version="1",
        publication=PublicationMode.DROP if drop else PublicationMode.FULL,
        **fields,
    )


def _state(rules: dict[str, str], **values: Any) -> dict[str, Any]:
    return {
        "merged": [_finding(name) for name in rules],
        "decisions": [_decision(name, rule) for name, rule in rules.items()],
        "published": True,
        **values,
    }


def _human(**outcomes: DecisionOutcome) -> HitlDecision:
    items = [FindingDecision(finding_id=name, outcome=value) for name, value in outcomes.items()]
    return HitlDecision(review_key="k", actor="ana", items=items)


def _parts(state: dict[str, Any]) -> dict[str, int]:
    dumped = finding_tally(state).model_dump(exclude={"by_severity"})
    total = dumped.pop("total")
    assert total == sum(dumped.values())
    return {name: value for name, value in dumped.items() if value}


def test_cada_regla_del_gate_tiene_su_destino() -> None:
    state = _state(
        {
            "a": "rule:0",
            "b": "gate:hold",
            "c": "gate:refuted",
            "d": "gate:impact",
            "e": "gate:unanchored",
            "f": "guard:0",
        },
        quota_left_out=1,
    )
    assert _parts(state) == {
        "published": 1,
        "left_out": 1,
        "held": 1,
        "refuted": 1,
        "minor": 1,
        "unanchored": 1,
    }


def test_la_severidad_es_la_efectiva_y_solo_de_lo_publicable() -> None:
    state = _state({"a": "rule:0", "b": "gate:hold"})
    state["decisions"][0] = _decision("a", severity=Severity.P2)
    assert finding_tally(state).by_severity == {"P2": 1}


def test_sin_publicar_o_sin_decidir_esta_pendiente() -> None:
    assert _parts(_state({"a": "rule:0", "b": "gate:hold"}, published=False)) == {
        "pending": 1,
        "held": 1,
    }
    assert _parts({"merged": [_finding("a")]}) == {"pending": 1}


@pytest.mark.parametrize("como_dict", [False, True])
def test_en_el_motor_claude_cuenta_lo_que_eligio_la_persona(como_dict: bool) -> None:
    human = _human(a=DecisionOutcome.APPROVED, b=DecisionOutcome.DROPPED, c=DecisionOutcome.EXPIRED)
    state = _state({"a": "stamp", "b": "stamp", "c": "stamp"}, silence_without_choice=True)
    assert _parts(state) == {"pending": 3}
    state["human_decisions"] = human
    if como_dict:
        state["merged"] = [item.model_dump() for item in state["merged"]]
        state["decisions"] = [item.model_dump() for item in state["decisions"]]
        state["human_decisions"] = human.model_dump()
    assert _parts(state) == {"published": 1, "declined": 2}


def test_en_el_motor_llm_rechazar_no_quita_del_comentario() -> None:
    state = _state({"a": "rule:0"}, human_decisions=_human(a=DecisionOutcome.REJECTED))
    assert _parts(state) == {"published": 1}
