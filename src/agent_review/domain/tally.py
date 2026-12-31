"""Qué pasó con cada hallazgo de una review (098 D12, D13). Puro: solo lee el estado."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from typing import Any

from agent_review.domain.models import (
    Decision,
    DecisionOutcome,
    Finding,
    FindingTally,
    HitlDecision,
    PublicationMode,
)

_FATE_BY_RULE = {
    "gate:refuted": "refuted",
    "gate:impact": "minor",
    "gate:unanchored": "unanchored",
}


def finding_tally(values: Mapping[str, Any]) -> FindingTally:
    """Recuento de `merged` con las mismas reglas que `publication_plan`."""
    findings = [Finding.model_validate(item) for item in values.get("merged") or []]
    decisions = [Decision.model_validate(item) for item in values.get("decisions") or []]
    by_id = {decision.finding_id: decision for decision in decisions}
    raw = values.get("human_decisions")
    human = HitlDecision.model_validate(raw) if raw is not None else None
    fates: Counter[str] = Counter()
    severities: Counter[str] = Counter()
    for finding in findings:
        finding_id = finding.id or f"{finding.file}:{finding.line}:{finding.title}"
        decision = by_id.get(finding_id)
        fate = _fate(decision, finding_id, human, silent=bool(values.get("silence_without_choice")))
        if fate == "published":
            effective = decision.severity if decision is not None else None
            severities[(effective or finding.severity).value] += 1
            if not values.get("published"):
                fate = "pending"
        fates[fate] += 1
    left_out = min(int(values.get("quota_left_out") or 0), fates["published"])
    fates["published"] -= left_out
    return FindingTally(
        total=len(findings),
        left_out=left_out,
        by_severity=dict(sorted(severities.items())),
        **fates,
    )


def _fate(
    decision: Decision | None, finding_id: str, human: HitlDecision | None, *, silent: bool
) -> str:
    if decision is None:
        return "pending"
    if decision.publication is PublicationMode.DROP:
        return _FATE_BY_RULE.get(decision.matched_rule, "held")
    if human is None:
        return "pending" if silent else "published"
    outcome = human.outcome_for(finding_id)
    if outcome is DecisionOutcome.DROPPED or (silent and outcome is not DecisionOutcome.APPROVED):
        return "declined"
    return "published"
