"""Barrido sin coste sobre la grabación completa (088 AF17, AF18).

Una variante que solo elige entre salidas ya grabadas se mide en *replay*, sin
llamar al modelo. El motor no vive en `harness.py`.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import harness
from harness import (
    COMPLETA_DEPTH,
    Case,
    CaseModels,
    FingerprintMismatch,
    IncompleteMeasurement,
    Recording,
    Run,
    Usage,
    load_case,
    match,
    orchestrator_step,
)

from agent_review.adapters.diff_parser import parse_unified_diff
from agent_review.domain.models import Finding, FindingReadings, VerificationResult
from agent_review.eval_jobs import COMPLETA_RECORDING, graph_settings
from agent_review.goldset import goldset_root
from agent_review.graph.build import _finding_id, _merge_groups
from agent_review.models_registry import ModelRegistry
from agent_review.ports.grouper import GrouperPort, Grouping
from agent_review.ports.llm import LlmPort, LlmReply
from agent_review.ports.verifier import VerifierPort
from agent_review.ranking import PUBLISH_QUOTA
from agent_review.reviewer_prompts import PERSONA_ROLES
from agent_review.settings import Settings

# Rejilla uno a uno (D16). Los valores de fábrica se saltan: ya salen en `fabrica`.
_MAX_FINDINGS = (1, 5, 10, 20, 50)
_UMBRALES = (("P0",), ("P0", "P1"), ("P0", "P1", "P2"), ("P0", "P1", "P2", "P3"))
_GATES = (
    ("on_unverified", "hold"),
    ("on_unverified", "degrade"),
    ("on_refuted", "summary"),
    ("on_refuted", "drop"),
)
_QUOTAS = (1, 4, 8, 12)
_INLINES = (0, 3, 10, 20)


class SweepInvalid(FingerprintMismatch):
    """La variante no se puede medir. El grafo no traga esta huella."""


@dataclass(frozen=True)
class Variant:
    """Un punto de la rejilla: un eje, un valor."""

    name: str
    axis: str
    roster: tuple[str, ...] | None = None
    depth: str | None = None
    verifier_max_findings: int | None = None
    umbral: tuple[str, ...] | None = None
    severity_gate: tuple[str, str] | None = None
    publish_quota: int | None = None
    max_inline: int | None = None


@dataclass
class SweepRow:
    """Una variante medida, o inválida con su motivo."""

    variant: str
    axis: str
    case: str
    invalid: str = ""
    report: dict[str, Any] = field(default_factory=dict)
    by_role: dict[str, dict[str, Any]] = field(default_factory=dict)
    unique: dict[str, dict[str, Any]] = field(default_factory=dict)
    calls: int = 0
    tokens: int = 0
    inlined: int = 0
    roster: tuple[str, ...] = ()


@dataclass
class _GroupIndex:
    groups: list[list[Finding]]
    sources: dict[str, str]
    verdicts: list[VerificationResult | None]
    # Lo que gastó la llamada de cada veredicto en la grabación completa, con todos sus
    # turnos. Los grupos de un sitio comparten llamada (096 D3): `calls` dice cuál.
    spend: list[Usage]
    files: Any
    calls: list[str] = field(default_factory=list)
    # Lo que juntó el agrupador grabado (096 D8), por id de hallazgo, y lo que gastó.
    joined: dict[str, int] = field(default_factory=dict)
    joined_spend: Usage = field(default_factory=Usage)


class SweepOrchestrator:
    """Fuerza `depth` `full` y, si hay roster, sirve esa selección (D18)."""

    def __init__(self, inner: LlmPort, roster: Sequence[str] | None) -> None:
        self._inner = inner
        self._roster = None if roster is None else tuple(roster)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)

    def complete(self, **kwargs: Any) -> LlmReply:
        reply = self._inner.complete(**kwargs)
        step = orchestrator_step(str(kwargs.get("system", "")), str(kwargs.get("prompt", "")))
        if step == "depth":
            return replace(reply, text=COMPLETA_DEPTH)
        if step == "select" and self._roster is not None:
            body = {
                "reviewers": [{"role": role, "reason": ""} for role in self._roster],
            }
            return replace(reply, text=json.dumps(body, ensure_ascii=False))
        return reply


class SweepModels:
    """`CaseModels` con el orquestador envuelto. El resto no cambia."""

    def __init__(self, inner: CaseModels, roster: Sequence[str] | None) -> None:
        self._inner = inner
        self._roster = roster
        self._orchestrator: SweepOrchestrator | None = None

    @property
    def roles(self) -> Mapping[str, str]:
        return self._inner.roles

    def model_for(self, role: str) -> str | None:
        return self._inner.model_for(role)

    def port_for(self, role: str) -> LlmPort | None:
        port = self._inner.port_for(role)
        if role != "orchestrator" or port is None:
            return port
        if self._orchestrator is None:
            self._orchestrator = SweepOrchestrator(port, self._roster)
        return self._orchestrator

    def usage(self) -> Usage:
        return self._inner.usage()

    def usage_by_role(self) -> dict[str, dict[str, int | None]]:
        return self._inner.usage_by_role()


class SpendVerifier:
    """Anota lo que gasta cada `verify` del verificador que envuelve.

    Un veredicto son varias llamadas: el verificador lee ficheros por turnos. Se
    mide la diferencia del puerto antes y después, con el grafo en serie.
    """

    def __init__(self, inner: VerifierPort, meter: Callable[[], Usage]) -> None:
        self._inner = inner
        self._meter = meter
        # Por la clave de la llamada, que es el id de su primer hallazgo.
        self.spend: dict[str, Usage] = {}
        self.call_of: dict[str, str] = {}

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)

    def verify(self, finding: Finding, **kwargs: Any) -> VerificationResult:
        return self._measured([finding], lambda: self._inner.verify(finding, **kwargs))

    def verify_site(self, findings: Sequence[Finding], **kwargs: Any) -> list[VerificationResult]:
        inner: Any = self._inner
        return self._measured(findings, lambda: inner.verify_site(findings, **kwargs))

    def _measured(self, findings: Sequence[Finding], call: Callable[[], Any]) -> Any:
        before = replace(self._meter())
        result = call()
        after = self._meter()
        key = _finding_id(findings[0])
        self.call_of.update((_finding_id(finding), key) for finding in findings)
        self.spend[key] = Usage(
            prompt=after.prompt - before.prompt,
            completion=after.completion - before.completion,
            reasoning=after.reasoning - before.reasoning,
            cached=None if after.cached is None else after.cached - (before.cached or 0),
            unmeasured_cache=after.unmeasured_cache,
            calls=after.calls - before.calls,
        )
        return result


class GroupRecorder:
    """Anota qué hallazgos junta el agrupador que envuelve."""

    def __init__(self, inner: GrouperPort) -> None:
        self._inner = inner
        self.joined: dict[str, int] = {}

    def group(self, findings: Sequence[Finding], *, review_key: str = "") -> Grouping:
        grouping = self._inner.group(findings, review_key=review_key)
        self.joined = {
            _finding_id(findings[position]): number
            for number, group in enumerate(grouping.groups)
            for position in group
        }
        return grouping


class SweepGrouper:
    """Repite los grupos del agrupador grabado, con los hallazgos de la variante.

    Otra variante tiene otros candidatos, y su llamada no casaría con la grabada. Un
    hallazgo que no estaba en la grabación va solo. El gasto es el grabado.
    """

    def __init__(self, index: _GroupIndex) -> None:
        self._index = index
        self.usage = Usage()

    def group(self, findings: Sequence[Finding], *, review_key: str = "") -> Grouping:
        del review_key
        if len(findings) > 1:
            self.usage.merge(self._index.joined_spend)
        members: dict[int, list[int]] = {}
        for position, finding in enumerate(findings if self._index.joined else ()):
            number = self._recorded(finding)
            if number is not None:
                members.setdefault(number, []).append(position)
        return Grouping(groups=tuple(tuple(group) for group in members.values() if len(group) > 1))

    def _recorded(self, finding: Finding) -> int | None:
        persona = _persona_of(finding, self._index.sources)
        numbers = {
            self._index.joined[_finding_id(member)]
            for match in _matching_groups(finding, persona, self._index)
            for member in self._index.groups[match]
            if _finding_id(member) in self._index.joined
        }
        return numbers.pop() if len(numbers) == 1 else None


class SweepVerifier:
    """Adjunta el `VerificationResult` grabado del mismo grupo de merge (D17)."""

    name = "sweep"

    def __init__(self, index: _GroupIndex) -> None:
        self._index = index
        self.usage = Usage()
        self.last_cached = None
        self.last_tool_usage = None

    def verify_site(
        self,
        findings: Sequence[Finding],
        *,
        readings: Mapping[str, FindingReadings] | None = None,
        **kwargs: Any,
    ) -> list[VerificationResult]:
        """Los veredictos grabados, con los defectos que la grabación juntó (096 D3).

        El gasto de la llamada se cuenta una vez, aunque la variante tenga menos
        hallazgos en el sitio: es una cota por arriba.
        """
        del readings, kwargs
        return self._replayed(findings, set())

    def _replayed(self, findings: Sequence[Finding], charged: set[str]) -> list[VerificationResult]:
        """Los veredictos de `findings`. `charged` son las llamadas ya cobradas del sitio."""
        # Primero se busca todo: si falta alguno, no se cobra nada.
        found = [(finding, self._recorded(finding)) for finding in findings]
        results: list[VerificationResult] = []
        for finding, chosen in found:
            call = self._index.calls[chosen] if self._index.calls else str(chosen)
            if call not in charged:
                charged.add(call)
                self.usage.merge(self._index.spend[chosen])
            recorded = self._index.verdicts[chosen]
            assert recorded is not None
            results.append(recorded.model_copy(update={"finding_id": _finding_id(finding)}))
        # Los `defect_ids` grabados son de otra corrida: se traducen a los de esta.
        members: dict[tuple[str, ...], list[str]] = {}
        for result in results:
            if result.defect_ids:
                members.setdefault(tuple(result.defect_ids), []).append(result.finding_id)
        return [
            result.model_copy(
                update={
                    "defect_ids": ids
                    if len(ids := members.get(tuple(result.defect_ids), [])) > 1
                    else []
                }
            )
            for result in results
        ]

    def verify(
        self,
        finding: Finding,
        *,
        repo: str,
        head_sha: str,
        base_sha: str = "",
        diff: str = "",
        review_key: str = "",
        readings: FindingReadings | None = None,
    ) -> VerificationResult:
        del repo, head_sha, base_sha, diff, review_key, readings
        return self.verify_site([finding])[0]

    def _recorded(self, finding: Finding) -> int:
        """El grupo grabado que casa con el hallazgo y tiene veredicto."""
        persona = _persona_of(finding, self._index.sources)
        matches = _matching_groups(finding, persona, self._index)
        if not matches:
            raise SweepInvalid(f"sin match de grupo de merge para {_finding_id(finding)}")
        if len(matches) > 1:
            raise SweepInvalid(f"grupo de merge ambiguo para {_finding_id(finding)}")
        chosen = matches[0]
        if self._index.verdicts[chosen] is None:
            raise SweepInvalid(
                f"el grupo de merge de {_finding_id(finding)} no tiene veredicto grabado"
            )
        return chosen


def sweep_case(
    case_dir: Path,
    *,
    settings: Settings | None = None,
) -> list[SweepRow]:
    """Barre un caso. Sin `recorded_completa.json`, una fila inválida y nada más."""
    case = load_case(case_dir)
    recording_path = case_dir / COMPLETA_RECORDING
    if not recording_path.is_file():
        return [
            SweepRow(
                variant="-",
                axis="-",
                case=case.name,
                invalid="sin completa",
            )
        ]
    recording = Recording.load(recording_path)
    try:
        harness.require_config(recording, harness.CONFIG_COMPLETA, name=recording_path.name)
    except FingerprintMismatch as exc:
        return [SweepRow(variant="-", axis="-", case=case.name, invalid=str(exc))]
    base = settings if settings is not None else graph_settings(case)
    registry = ModelRegistry.from_settings(base, gated=False)
    models = dict(registry.roles)
    try:
        index, completa_run, factory, door = _completa_index(case, base, models, recording)
    except (FingerprintMismatch, IncompleteMeasurement, SweepInvalid) as exc:
        return [SweepRow(variant="-", axis="-", case=case.name, invalid=str(exc))]
    unique = unique_recall(case, completa_run)
    rows: list[SweepRow] = []
    for variant in grid(factory, door, base):
        rows.append(_run_variant(case, base, models, recording, index, variant, unique))
    return rows


def sweep(
    cases: Sequence[Path] | None = None,
    *,
    settings: Settings | None = None,
) -> list[SweepRow]:
    """Barre los casos pedidos, o todo el gold set."""
    dirs = list(cases) if cases is not None else _gold_dirs()
    rows: list[SweepRow] = []
    for case_dir in dirs:
        rows.extend(sweep_case(case_dir, settings=settings))
    return rows


def grid(factory: Sequence[str], door: Sequence[str], settings: Settings) -> list[Variant]:
    """Rejilla uno a uno: fábrica, puerta, una persona cada vez, y el resto de ejes."""
    factory_set = tuple(role for role in PERSONA_ROLES if role in set(factory))
    door_set = tuple(role for role in PERSONA_ROLES if role in set(door))
    variants = [
        Variant(name="fabrica", axis="roster", roster=factory_set),
        Variant(name="puerta", axis="roster", roster=door_set),
    ]
    for role in factory_set:
        # `correctness` entra siempre; `arch` también, si la puerta lo admite:
        # `roster` lo reinserta aunque `select` no lo proponga.
        if role in {"correctness", "arch"}:
            continue
        left = tuple(item for item in factory_set if item != role)
        variants.append(Variant(name=f"sin:{role}", axis="roster", roster=left))
    factory_names = set(factory_set)
    for role in door_set:
        if role in factory_names:
            continue
        added = tuple(item for item in PERSONA_ROLES if item in factory_names | {role})
        variants.append(Variant(name=f"con:{role}", axis="roster", roster=added))
    factory_max = settings.verifier_max_findings
    for value in _MAX_FINDINGS:
        if value != factory_max:
            variants.append(
                Variant(
                    name=f"verifier_max_findings:{value}",
                    axis="verifier_max_findings",
                    verifier_max_findings=value,
                )
            )
    factory_umbral = tuple(
        settings.autonomy_policy.get("severity_gate", {}).get("require_verified_for")
        or settings.verifier_require_verified_for_list
    )
    for umbral in _UMBRALES:
        if umbral != factory_umbral:
            variants.append(
                Variant(
                    name=f"umbral:{','.join(umbral)}",
                    axis="umbral",
                    umbral=umbral,
                )
            )
    gate = settings.autonomy_policy.get("severity_gate") or {}
    for key, value in _GATES:
        if str(gate.get(key, "")) != value:
            variants.append(
                Variant(
                    name=f"severity_gate:{key}={value}",
                    axis="severity_gate",
                    severity_gate=(key, value),
                )
            )
    for quota in _QUOTAS:
        if quota != PUBLISH_QUOTA:
            variants.append(
                Variant(name=f"publish_quota:{quota}", axis="publish_quota", publish_quota=quota)
            )
    factory_inline = int(
        (settings.autonomy_policy.get("guards") or {}).get("max_inline_comments", 20)
    )
    for cap in _INLINES:
        if cap != factory_inline:
            variants.append(Variant(name=f"max_inline:{cap}", axis="max_inline", max_inline=cap))
    return variants


def unique_recall(case: Case, run: Run) -> dict[str, dict[str, Any]]:
    """Recall único y coste por persona (AF18), sobre la corrida que se pasa."""
    by_persona: dict[str, list[Finding]] = {}
    for finding in run.findings:
        persona = harness.persona_of(finding, run.sources)
        if persona:
            by_persona.setdefault(persona, []).append(finding)
    dispatched = set(run.roster or ()) | set(run.usage_by_role) | set(by_persona)
    dispatched -= {"orchestrator", "verifier", "seams", "grouper"}
    matched: dict[str, set[str]] = {}
    for persona in dispatched:
        matched[persona] = set(match(case, by_persona.get(persona, ())).expected)
    out: dict[str, dict[str, Any]] = {}
    labels = sum(1 for label in case.expected if label.subset != harness.SUBSET_TOOLING)
    for persona in sorted(dispatched):
        others: set[str] = set()
        for role, ids in matched.items():
            if role != persona:
                others |= ids
        unique_ids = matched[persona] - others
        usage = run.usage_by_role.get(persona, {})
        own = len(matched[persona])
        recall = None if not labels else own / labels
        out[persona] = {
            "recall": None if recall is None else round(recall, 4),
            "unique": len(unique_ids),
            "unique_ids": tuple(sorted(unique_ids)),
            "calls": int(usage.get("calls") or 0),
            "tokens": int(usage.get("prompt") or 0) + int(usage.get("completion") or 0),
        }
    return out


def format_table(rows: Sequence[SweepRow]) -> str:
    """Tabla de calidad y coste por variante, y recall único por persona."""
    lines = [
        "merged/policy/publicado = recall/precision/trampas/repetidos. "
        "unico = etiquetas que solo esa persona casó.",
        f"{'caso':<14} {'variante':<36} {'eje':<22} "
        f"{'merged R/P/T/Rep':<17} {'policy R/P/T/Rep':<17} {'publicado R/P/T/Rep':<19} "
        f"{'llam':>5} {'tokens':>8} {'inline':>6}",
    ]
    unique_lines = [
        "",
        f"{'caso':<14} {'persona':<24} {'recall':>7} {'unico':>6} {'llam':>5} {'tokens':>8}",
    ]
    seen_unique: set[str] = set()
    for row in rows:
        if row.invalid:
            lines.append(f"{row.case:<14} {row.variant:<36} {row.axis:<22} invalida: {row.invalid}")
            continue
        lines.append(
            f"{row.case:<14} {row.variant:<36} {row.axis:<22} "
            f"{_cell(row.report.get('merged')):<17} {_cell(row.report.get('policy')):<17} "
            f"{_cell(row.report.get('published')):<19} "
            f"{row.calls:>5} {row.tokens:>8} {row.inlined:>6}"
        )
        if row.case not in seen_unique and row.unique:
            seen_unique.add(row.case)
            for persona, data in row.unique.items():
                recall = data.get("recall")
                shown = "-" if recall is None else f"{recall:.2f}"
                unique_lines.append(
                    f"{row.case:<14} {persona:<24} {shown:>7} {int(data.get('unique') or 0):>6} "
                    f"{int(data.get('calls') or 0):>5} {int(data.get('tokens') or 0):>8}"
                )
    return "\n".join(lines + unique_lines)


def main(argv: Sequence[str] | None = None) -> int:
    """`make eval-barrido [CASE=]`. Sin red."""
    import argparse

    parser = argparse.ArgumentParser(description="Barrido del gold set (088 AF17)")
    parser.add_argument("--case", default=None, help="directorio o nombre de un caso")
    args = parser.parse_args(list(argv) if argv is not None else None)
    dirs = _resolve_cases(args.case)
    rows = sweep(dirs)
    print(format_table(rows))
    if args.case and rows and all(row.invalid for row in rows):
        return 2
    if any(row.invalid and row.variant != "-" for row in rows):
        return 2
    return 0


def _run_variant(
    case: Case,
    settings: Settings,
    models: Mapping[str, str | None],
    recording: Recording,
    index: _GroupIndex,
    variant: Variant,
    unique: Mapping[str, Mapping[str, Any]],
) -> SweepRow:
    if variant.depth in {"lite", "focused"}:
        return SweepRow(
            variant=variant.name,
            axis=variant.axis,
            case=case.name,
            invalid=f"depth {variant.depth}: el barrido de roster corre sobre full",
        )
    overlay = _overlay(settings, variant)
    quota = PUBLISH_QUOTA if variant.publish_quota is None else variant.publish_quota
    replay = CaseModels.replay(models, recording, case)
    wrapped = SweepModels(replay, variant.roster)
    verifier = SweepVerifier(index)
    try:
        run = harness.run_graph_case(
            case,
            settings=overlay,
            models=wrapped,  # type: ignore[arg-type]
            publish_quota=quota,
            verifier=verifier,
            wrap_grouper=lambda _inner: SweepGrouper(index),
        )
        report = harness._report_of(case, run, mode="replay", recording=recording)
    except (FingerprintMismatch, IncompleteMeasurement, SweepInvalid) as exc:
        return SweepRow(
            variant=variant.name,
            axis=variant.axis,
            case=case.name,
            invalid=_missing_reason(exc),
        )
    moments = {
        name: {
            "recall": point.get("recall"),
            "precision": point.get("precision"),
            "fp_labeled": point.get("fp_labeled"),
            "repeated": point.get("repeated"),
        }
        for name, point in report.moments.items()
    }
    calls = sum(int(item.get("calls") or 0) for item in run.usage_by_role.values())
    return SweepRow(
        variant=variant.name,
        axis=variant.axis,
        case=case.name,
        report=moments,
        by_role=report.by_role,
        unique=dict(unique),
        calls=calls,
        tokens=run.tokens,
        inlined=run.inlined,
        roster=tuple(run.roster or ()),
    )


def _completa_index(
    case: Case,
    settings: Settings,
    models: Mapping[str, str | None],
    recording: Recording,
) -> tuple[_GroupIndex, Run, tuple[str, ...], tuple[str, ...]]:
    replay = CaseModels.replay(models, recording, case)
    meters: list[SpendVerifier] = []

    def measured(inner: VerifierPort) -> VerifierPort:
        port = replay.port_for("verifier")
        meter = SpendVerifier(inner, lambda: getattr(port, "usage", Usage()))
        meters.append(meter)
        return meter  # type: ignore[return-value]

    recorders: list[GroupRecorder] = []

    def remembered(inner: GrouperPort | None) -> GrouperPort | None:
        if inner is None:
            return None
        recorders.append(GroupRecorder(inner))
        return recorders[-1]

    run = harness.run_graph_case(
        case,
        settings=settings,
        models=replay,
        completa=True,
        wrap_verifier=measured,
        wrap_grouper=remembered,
    )
    spent = meters[0].spend if meters else {}
    call_of = meters[0].call_of if meters else {}
    files = parse_unified_diff(case.diff)
    _merged, _grounded, groups = _merge_groups(
        list(run.findings),
        run.sources,
        files=files,
    )
    verdicts: list[VerificationResult | None] = []
    spend: list[Usage] = []
    calls: list[str] = []
    for group in groups:
        representative = max(group, key=lambda item: len(item.evidence))
        rid = _finding_id(representative)
        verdicts.append(run.verifications.get(rid))
        calls.append(call_of.get(rid, rid))
        spend.append(spent.get(calls[-1], Usage()))
    door = tuple(run.roster or ())
    index = _GroupIndex(
        groups=groups,
        sources=dict(run.sources),
        verdicts=verdicts,
        spend=spend,
        files=files,
        calls=calls,
        joined=recorders[0].joined if recorders else {},
        joined_spend=getattr(replay.port_for("grouper"), "usage", Usage()),
    )
    factory_models = SweepModels(CaseModels.replay(models, recording, case), roster=None)
    factory_run = harness.run_graph_case(
        case,
        settings=settings,
        models=factory_models,  # type: ignore[arg-type]
        verifier=SweepVerifier(index),
        wrap_grouper=lambda _inner: SweepGrouper(index),
    )
    factory = tuple(factory_run.roster or ()) or _factory_roster(recording)
    return index, run, factory, door


def _factory_roster(recording: Recording) -> tuple[str, ...]:
    for call in recording.order or ():
        if call.role != "orchestrator":
            continue
        try:
            body = json.loads(call.text)
        except json.JSONDecodeError:
            continue
        reviewers = body.get("reviewers") if isinstance(body, dict) else None
        if not isinstance(reviewers, list):
            continue
        roles = []
        for item in reviewers:
            if isinstance(item, dict) and item.get("role"):
                roles.append(str(item["role"]))
        if roles:
            return tuple(roles)
    return ("correctness",)


def _overlay(settings: Settings, variant: Variant) -> Settings:
    update: dict[str, Any] = {}
    if variant.verifier_max_findings is not None:
        update["verifier_max_findings"] = variant.verifier_max_findings
    policy = dict(settings.autonomy_policy)
    changed = False
    if variant.umbral is not None:
        gate = dict(policy.get("severity_gate") or {})
        gate["require_verified_for"] = list(variant.umbral)
        policy["severity_gate"] = gate
        changed = True
        update["verifier_require_verified_for"] = ",".join(variant.umbral)
    if variant.severity_gate is not None:
        key, value = variant.severity_gate
        gate = dict(policy.get("severity_gate") or {})
        gate[key] = value
        policy["severity_gate"] = gate
        changed = True
    if variant.max_inline is not None:
        guards = dict(policy.get("guards") or {})
        guards["max_inline_comments"] = variant.max_inline
        policy["guards"] = guards
        changed = True
    if changed:
        update["autonomy_policy"] = policy
    return settings.model_copy(update=update) if update else settings


def _matching_groups(finding: Finding, persona: str, index: _GroupIndex) -> list[int]:
    found: list[int] = []
    fid = _finding_id(finding)
    for number, group in enumerate(index.groups):
        combined = list(group) + [finding]
        sources = dict(index.sources)
        sources[fid] = persona
        _merged, _grounded, new_groups = _merge_groups(combined, sources, files=index.files)
        member_ids = {_finding_id(item) for item in group}
        for new_group in new_groups:
            ids = {_finding_id(item) for item in new_group}
            if fid in ids and ids & member_ids:
                found.append(number)
                break
    return found


def _persona_of(finding: Finding, sources: Mapping[str, str]) -> str:
    known = sources.get(_finding_id(finding))
    if known:
        return known
    return harness.persona_of(finding, sources)


def _missing_reason(exc: BaseException) -> str:
    text = str(exc)
    if "orchestrator" in text:
        return f"falta la llamada del orquestador: {text}"
    for role in PERSONA_ROLES:
        if f"rol {role!r}" in text or f"rol '{role}'" in text:
            return f"falta la llamada de {role}: {text}"
    return text


def _cell(point: object) -> str:
    if not isinstance(point, Mapping):
        return "-"
    recall, precision = point.get("recall"), point.get("precision")
    # Los repetidos no mueven la precisión, así que van al lado (092 D7).
    noise = f"{point.get('fp_labeled', 0)}/{point.get('repeated', 0)}"
    if recall is None:
        return f"-/-/{noise}"
    shown = 0 if precision is None else precision
    return f"{recall:.2f}/{shown:.2f}/{noise}"


def _gold_dirs() -> list[Path]:
    root = goldset_root()
    return sorted(path.parent for path in root.glob("*/labels.yaml"))


def _resolve_cases(raw: str | None) -> list[Path] | None:
    if not raw:
        return None
    path = Path(raw)
    if path.is_dir():
        return [path]
    named = goldset_root() / raw
    if named.is_dir():
        return [named]
    raise SystemExit(f"no existe el caso {raw}")


if __name__ == "__main__":
    sys.exit(main())
