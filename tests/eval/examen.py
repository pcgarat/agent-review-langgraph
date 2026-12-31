"""Examen de un nodo sobre la grabación completa (088 AF20–AF23).

Ese nodo va en vivo; el resto se reproduce. *k* pasadas de fábrica y de
candidata. El veredicto con ruido es una capa encima de las métricas:
`compare()` no cambia. `depth` se fija a `full` para casar la completa (D18).
El veredicto que cuenta es el conjunto: suma las etiquetas de todos los casos
medidos, pasada a pasada. El de cada caso es detalle.
"""

from __future__ import annotations

import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from statistics import mean
from typing import Any

import barrido
import harness
from candidata import Candidata, CandidataError, apply_candidata, load_candidata
from harness import (
    Case,
    CaseModels,
    FingerprintMismatch,
    IncompleteMeasurement,
    Recording,
    Run,
    Usage,
    UsageMeter,
    load_case,
    match,
)

from agent_review.domain.models import Finding, Verdict, VerificationResult
from agent_review.errors import is_transient
from agent_review.eval_jobs import COMPLETA_RECORDING, EXAM_NODES, graph_settings
from agent_review.goldset import goldset_root
from agent_review.graph.build import _finding_id
from agent_review.models_registry import ModelRegistry
from agent_review.ports.llm import LlmError, LlmPort, LlmReply, LlmTruncatedError
from agent_review.ports.verifier import VerifierPort
from agent_review.settings import Settings

K_DEFAULT = 3
NODOS = frozenset(EXAM_NODES)
LiveFactory = Callable[[str, Settings], LlmPort]
LiveVerifier = Callable[[Settings], VerifierPort]


@dataclass
class PassScore:
    """Métricas de una pasada, según el nodo.

    `counts` son los recuentos de los que salen las métricas: es lo que se suma
    entre casos. `calls` y `tokens` son los de la review entera, con lo
    reproducido; `live_calls` y `live_tokens`, solo lo que se pagó.
    """

    metrics: dict[str, float | None]
    counts: dict[str, int] = field(default_factory=dict)
    calls: int = 0
    tokens: int = 0
    live_calls: int = 0
    live_tokens: int = 0
    invalid: str = ""
    roster: tuple[str, ...] = ()


@dataclass
class ExamReport:
    """Veredicto de un examen: fábrica, candidata, ruido y conclusión.

    `labels` son las etiquetas esperadas del nodo. En el conjunto, `measured` y
    `excluded` dicen qué casos entraron.
    """

    case: str
    node: str
    candidata: str
    k: int
    verdict: str
    noise: dict[str, float] = field(default_factory=dict)
    factory: dict[str, float | None] = field(default_factory=dict)
    candidate: dict[str, float | None] = field(default_factory=dict)
    factory_passes: list[PassScore] = field(default_factory=list)
    candidate_passes: list[PassScore] = field(default_factory=list)
    sample: str = "ok"
    invalid: str = ""
    labels: int = 0
    measured: tuple[str, ...] = ()
    excluded: tuple[str, ...] = ()

    @property
    def passes(self) -> list[PassScore]:
        return [*self.factory_passes, *self.candidate_passes]


class LivePort(UsageMeter):
    """El puerto en vivo del nodo: cuenta lo que gasta y lo que no llegó a responder.

    El grafo degrada un fallo del proveedor a «sin hallazgos» o a la ruta por
    defecto, y no siempre lo deja en el estado: si otra persona leyó el mismo
    fichero, la cobertura sale entera. Por eso se mira aquí. Un fallo permanente
    queda en `_lost` hasta que ese mismo prompt responda. Uno transitorio lo
    reintenta el nodo desde el principio: solo cuenta si fue lo último que pasó.
    Una salida truncada no entra: la causa la configuración que se mide, no el
    proveedor.
    """

    def __init__(self, inner: LlmPort) -> None:
        super().__init__(inner)
        self._lost: dict[tuple[str, str], str] = {}
        self._transient = ""

    @property
    def failure(self) -> str:
        """Motivo del fallo que nadie recuperó, o vacío."""
        return next(iter(self._lost.values()), "") or self._transient

    def complete(self, **kwargs: Any) -> LlmReply:
        key = (str(kwargs.get("system", "")), str(kwargs.get("prompt", "")))
        try:
            reply = super().complete(**kwargs)
        except LlmTruncatedError:
            raise
        except Exception as exc:
            reason = str(exc) or type(exc).__name__
            if is_transient(exc):
                self._transient = reason
            else:
                self._lost[key] = reason
            raise
        self._lost.pop(key, None)
        self._transient = ""
        return reply


class RecordedCostPort:
    """Una persona que no corre: no encuentra nada y cuesta lo que costó en la completa.

    En el examen del orquestador `intent` va en vivo y entra en el prompt de cada
    persona, así que sus llamadas grabadas no casarían. El roster no depende de
    lo que encuentren: basta con saber quién salió y cuánto habría costado.
    """

    def __init__(self, recorded: Mapping[str, int | None]) -> None:
        self._recorded = recorded
        self.usage = Usage()

    def complete(self, **kwargs: Any) -> LlmReply:
        del kwargs
        cached = self._recorded.get("cached")
        self.usage = Usage(
            prompt=int(self._recorded.get("prompt") or 0),
            completion=int(self._recorded.get("completion") or 0),
            reasoning=int(self._recorded.get("reasoning") or 0),
            cached=cached,
            unmeasured_cache=cached is None,
            calls=int(self._recorded.get("calls") or 0),
        )
        return LlmReply(text='{"findings": []}')


def exam_case(
    case_dir: Path,
    *,
    node: str,
    candidata: Candidata | Path | str,
    k: int = K_DEFAULT,
    settings: Settings | None = None,
    live: LiveFactory | None = None,
    live_verifier: LiveVerifier | None = None,
) -> ExamReport:
    """*k* pasadas de fábrica y candidata sobre un caso. Sin completa, inválido."""
    if node not in NODOS:
        raise SystemExit(f"nodo desconocido: {node}")
    if k < 1:
        raise SystemExit("k tiene que ser al menos 1")
    case = load_case(case_dir)
    overlay_src = _candidata(candidata)
    base = settings if settings is not None else graph_settings(case)
    # Lo que no vale se dice aquí, antes de la primera pasada de pago.
    candidate_settings = apply_candidata(base, overlay_src)
    if ModelRegistry.from_settings(candidate_settings, gated=False).model_for(node) is None:
        raise CandidataError(f"el nodo {node} no tiene modelo: no hay nada que examinar")

    def invalid(reason: str) -> ExamReport:
        return ExamReport(
            case=case.name,
            node=node,
            candidata=overlay_src.name,
            k=k,
            verdict="invalida",
            invalid=reason,
        )

    recording_path = case_dir / COMPLETA_RECORDING
    if not recording_path.is_file():
        return invalid("sin completa")
    recording = Recording.load(recording_path)
    models = dict(ModelRegistry.from_settings(base, gated=False).roles)
    try:
        harness.require_config(recording, harness.CONFIG_COMPLETA, name=recording_path.name)
        index, completa_run, factory_roster, _door = barrido._completa_index(  # noqa: SLF001
            case, base, models, recording
        )
        useful = useful_roster(case, completa_run)
    except (FingerprintMismatch, IncompleteMeasurement, barrido.SweepInvalid, ValueError) as exc:
        return invalid(str(exc))
    live_factory = live if live is not None else _registry_live

    def passes(side: Settings) -> list[PassScore]:
        done: list[PassScore] = []
        for _ in range(k):
            done.append(
                _one_pass(
                    case,
                    recording,
                    models,
                    side,
                    node,
                    live_factory,
                    index,
                    factory_roster,
                    useful,
                    completa_run.usage_by_role,
                    live_verifier,
                )
            )
            if done[-1].invalid:
                break
        return done

    factory_passes = passes(base)
    # Una pasada inválida ya invalida el caso: no se pagan las que quedan.
    candidate_passes = [] if factory_passes[-1].invalid else passes(candidate_settings)
    return _judge(
        case.name,
        node,
        overlay_src.name,
        k,
        _labels(case, node),
        factory_passes,
        candidate_passes,
    )


def exam(
    *,
    node: str,
    candidata: Candidata | Path | str,
    cases: Sequence[Path] | None = None,
    k: int = K_DEFAULT,
    settings: Settings | None = None,
    live: LiveFactory | None = None,
    live_verifier: LiveVerifier | None = None,
) -> list[ExamReport]:
    dirs = list(cases) if cases is not None else _gold_dirs()
    return [
        exam_case(
            path,
            node=node,
            candidata=candidata,
            k=k,
            settings=settings,
            live=live,
            live_verifier=live_verifier,
        )
        for path in dirs
    ]


def aggregate(reports: Sequence[ExamReport]) -> ExamReport:
    """El veredicto conjunto: suma los recuentos de los casos medidos, pasada a pasada.

    Un caso inválido sale de los dos lados, así que fábrica y candidata se
    comparan siempre sobre los mismos casos. El mínimo de etiquetas de un rol
    (D5) se cuenta aquí, sumando los casos.
    """
    if not reports:
        raise ValueError("no hay informes que sumar")
    first = reports[0]
    measured = [item for item in reports if not item.invalid]
    names = tuple(item.case for item in measured)
    excluded = tuple(f"{item.case} ({item.invalid})" for item in reports if item.invalid)
    if not measured:
        return ExamReport(
            case="conjunto",
            node=first.node,
            candidata=first.candidata,
            k=first.k,
            verdict="invalida",
            invalid="ningún caso se pudo medir",
            excluded=excluded,
        )
    factory = zip(*(item.factory_passes for item in measured), strict=True)
    candidate = zip(*(item.candidate_passes for item in measured), strict=True)
    joint = _judge(
        "conjunto",
        first.node,
        first.candidata,
        first.k,
        sum(item.labels for item in measured),
        [_sum_pass(first.node, group) for group in factory],
        [_sum_pass(first.node, group) for group in candidate],
    )
    return replace(joint, measured=names, excluded=excluded)


def _sum_pass(node: str, passes: Sequence[PassScore]) -> PassScore:
    counts: dict[str, int] = {}
    for item in passes:
        for name, value in item.counts.items():
            counts[name] = counts.get(name, 0) + value
    return PassScore(
        metrics=_ratios(node, counts),
        counts=counts,
        calls=sum(item.calls for item in passes),
        tokens=sum(item.tokens for item in passes),
        live_calls=sum(item.live_calls for item in passes),
        live_tokens=sum(item.live_tokens for item in passes),
    )


def useful_roster(case: Case, run: Run) -> frozenset[str]:
    """Personas que en la completa casaron alguna etiqueta esperada (AF23)."""
    by_persona: dict[str, list[Any]] = {}
    for finding in run.findings:
        persona = harness.persona_of(finding, run.sources)
        if persona:
            by_persona.setdefault(persona, []).append(finding)
    useful: set[str] = set()
    for persona, findings in by_persona.items():
        if match(case, findings).expected:
            useful.add(persona)
    return frozenset(useful)


def verdict_with_noise(
    factory: Sequence[float],
    candidata: Sequence[float],
    *,
    higher_better: bool,
) -> tuple[str, float]:
    """Diferencia menor que el ruido de la fábrica → `no concluyente` (AF21)."""
    if not factory or not candidata:
        return "invalida", 0.0
    noise = max(factory) - min(factory) if len(factory) > 1 else 0.0
    delta = mean(candidata) - mean(factory)
    if abs(delta) < noise:
        return "no concluyente", noise
    if delta == 0:
        return "no concluyente", noise
    improved = delta > 0 if higher_better else delta < 0
    return ("mejora" if improved else "empeora"), noise


def format_report(report: ExamReport) -> str:
    if report.invalid:
        return (
            f"{report.case} {report.node} candidata={report.candidata}: invalida: {report.invalid}"
        )
    lines = [
        f"{report.case} nodo={report.node} candidata={report.candidata} "
        f"k={report.k} muestra={report.sample} etiquetas={report.labels} "
        f"veredicto={report.verdict}",
        f"  en vivo: fábrica {_live_cost(report.factory_passes)} · "
        f"candidata {_live_cost(report.candidate_passes)}",
        f"  review entera: fábrica {_whole_cost(report.factory_passes)} · "
        f"candidata {_whole_cost(report.candidate_passes)}",
    ]
    if report.measured:
        lines.append(f"  casos medidos: {', '.join(report.measured)}")
    if report.excluded:
        lines.append(f"  casos fuera: {'; '.join(report.excluded)}")
    for name, value in report.factory.items():
        other = report.candidate.get(name)
        noise = report.noise.get(name, 0.0)
        lines.append(f"  {name}: fábrica={_num(value)} candidata={_num(other)} ruido={noise:.4f}")
    return "\n".join(lines)


def _live_cost(passes: Sequence[PassScore]) -> str:
    return (
        f"llamadas={sum(item.live_calls for item in passes)} "
        f"tokens={sum(item.live_tokens for item in passes)}"
    )


def _whole_cost(passes: Sequence[PassScore]) -> str:
    return (
        f"llamadas={sum(item.calls for item in passes)} "
        f"tokens={sum(item.tokens for item in passes)}"
    )


def main(argv: Sequence[str] | None = None) -> int:
    """`make eval-examen NODO=… CANDIDATA=… [CASE=] [K=3]`. Gasta modelo."""
    import argparse

    parser = argparse.ArgumentParser(description="Examen de un nodo (088 AF20)")
    parser.add_argument("--nodo", required=True, help="persona, orchestrator, verifier o seams")
    parser.add_argument(
        "--candidata",
        required=True,
        help="nombre o ruta de tests/eval/candidatas/<nombre>.yaml",
    )
    parser.add_argument("--case", default=None, help="directorio o nombre de un caso")
    parser.add_argument("--k", type=int, default=K_DEFAULT, help="pasadas por lado (3)")
    args = parser.parse_args(list(argv) if argv is not None else None)
    try:
        candidata = _candidata(args.candidata)
        dirs = barrido._resolve_cases(args.case) or _gold_dirs()  # noqa: SLF001
        print(
            f"Examen de {args.nodo}: {args.k} pasadas de fábrica y {args.k} de "
            f"{candidata.name} sobre {len(dirs)} caso(s). Llama al modelo en ese nodo.",
            file=sys.stderr,
        )
        reports: list[ExamReport] = []
        for path in dirs:
            # Cada caso se escribe al terminar: lo pagado no se pierde si otro revienta.
            report = exam_case(path, node=args.nodo, candidata=candidata, k=args.k)
            reports.append(report)
            print(format_report(report), flush=True)
    except CandidataError as exc:
        print(f"candidata: {exc}", file=sys.stderr)
        return 2
    print(format_report(aggregate(reports)))
    if reports and all(item.invalid for item in reports):
        return 2
    return 0


def _one_pass(
    case: Case,
    recording: Recording,
    models: Mapping[str, str | None],
    settings: Settings,
    node: str,
    live: LiveFactory,
    index: barrido._GroupIndex,
    factory_roster: Sequence[str],
    useful: frozenset[str],
    recorded_usage: Mapping[str, Mapping[str, int | None]],
    live_verifier: LiveVerifier | None,
) -> PassScore:
    vivos: list[LivePort] = []

    def live_port(role: str) -> LlmPort:
        vivos.append(LivePort(live(role, settings)))
        return vivos[-1]

    def orchestrator_port(role: str) -> LlmPort:
        if role == node:
            return live_port(role)
        return RecordedCostPort(recorded_usage.get(role, {}))

    roster = None if node == "orchestrator" else factory_roster
    if node == "orchestrator":
        ports = CaseModels(models, orchestrator_port)
    else:
        ports = CaseModels.mixed(models, recording, case, live_port, live_roles={node})
    wrapped = barrido.SweepModels(ports, roster)
    verifier: VerifierPort | None
    if node == "verifier":
        verifier = None if live_verifier is None else live_verifier(settings)
    else:
        verifier = ExamVerifier(index)

    def paid() -> tuple[int, int]:
        meters = [item.usage for item in vivos]
        own = getattr(verifier, "usage", None)
        if node == "verifier" and isinstance(own, Usage):
            meters.append(own)
        return sum(item.calls for item in meters), sum(item.total for item in meters)

    def invalid(reason: str) -> PassScore:
        calls, tokens = paid()
        return PassScore(metrics={}, invalid=reason, live_calls=calls, live_tokens=tokens)

    try:
        run = harness.run_graph_case(
            case,
            settings=settings,
            models=wrapped,  # type: ignore[arg-type]
            verifier=verifier,
            wrap_grouper=lambda _inner: barrido.SweepGrouper(index),
        )
    except (FingerprintMismatch, IncompleteMeasurement, barrido.SweepInvalid) as exc:
        return invalid(str(exc))
    except LlmError as exc:
        return invalid(f"el modelo de {node} no respondió: {exc}")
    failure = _live_failure(run, node, vivos)
    if failure:
        return invalid(failure)
    try:
        counts = _counts(case, run, node, useful)
    except ValueError as exc:
        # Un hallazgo que casa un defecto y un señuelo a la vez (ADR-0025).
        return invalid(str(exc))
    live_calls, live_tokens = paid()
    return PassScore(
        metrics=_ratios(node, counts),
        counts=counts,
        calls=sum(int(item.get("calls") or 0) for item in run.usage_by_role.values()),
        tokens=run.tokens,
        live_calls=live_calls,
        live_tokens=live_tokens,
        roster=tuple(run.roster or ()),
    )


def _live_failure(run: Run, node: str, ports: Sequence[LivePort]) -> str:
    """Motivo por el que la pasada no es una medida, o vacío.

    Un fallo del proveedor no es «no encontró nada»: puntuarlo daría `empeora` o
    `mejora` según a qué lado le tocase.
    """
    if run.failed:
        return f"lotes sin revisar: {', '.join(sorted(run.failed))}"
    if node == "verifier":
        # El nodo repite la verificación entera tras un transitorio, con otros
        # prompts: aquí manda el motivo que deja en cada veredicto.
        fallidos = sum(harness.verifier_failed(item) for item in run.verifications.values())
        return f"el verificador falló en {fallidos} hallazgo(s)" if fallidos else ""
    reason = next((item.failure for item in ports if item.failure), "")
    return f"el modelo de {node} no respondió: {reason}" if reason else ""


def _counts(case: Case, run: Run, node: str, useful: frozenset[str]) -> dict[str, int]:
    """Recuentos de una pasada. Las métricas salen de aquí, también al sumar casos."""
    if node == "verifier":
        return _verifier_counts(case, run)
    if node == "orchestrator":
        dispatched = frozenset(run.roster or ())
        return {
            "useful": len(useful),
            "useful_dispatched": len(dispatched & useful),
            "dispatched": len(dispatched),
        }
    findings = run.published if node == "seams" else run.findings
    own = [item for item in findings if harness.persona_of(item, run.sources) == node]
    result = match(case, own)
    tp = sum(1 for label_id in result.expected if _subset_of(case, label_id) == node)
    return {
        "labels": _labels(case, node),
        "tp": tp,
        "fp": result.fp,
        "fp_labeled": len(result.must_not),
        "repeated": len(result.repeated),
    }


def _ratios(node: str, counts: Mapping[str, int]) -> dict[str, float | None]:
    def ratio(part: str, whole: int) -> float | None:
        return None if not whole else round(counts[part] / whole, 4)

    if node == "verifier":
        return {
            "traps_refuted": ratio("traps_refuted", counts["traps"]),
            "true_refuted": ratio("true_refuted", counts["truths"]),
            "traps": float(counts["traps"]),
            "truths": float(counts["truths"]),
        }
    if node == "orchestrator":
        return {
            "roster_recall": ratio("useful_dispatched", counts["useful"]),
            "dispatched": float(counts["dispatched"]),
        }
    labels = counts["labels"]
    return {
        "recall": ratio("tp", labels),
        "precision": ratio("tp", counts["tp"] + counts["fp"]) if labels else None,
        "fp_labeled": float(counts["fp_labeled"]),
        # Se enseña y no decide: `_directions` no lo trae (092 D7).
        "repeated": float(counts["repeated"]),
    }


def _verifier_counts(case: Case, run: Run) -> dict[str, int]:
    """Trampas refutadas y verdaderos refutados por error (AF22).

    Todo hallazgo que casa un defecto esperado es verdadero, también el segundo
    que lo cuenta: refutarlo es un error. Uno tolerable no puntúa: es cierto y
    no hacía falta. El resto es falso, como dice la spec. Cuentan también los que
    `verify` fundió en otro: una trampa fundida con un defecto real no está refutada.
    """
    counts = {"traps": 0, "traps_refuted": 0, "truths": 0, "true_refuted": 0}
    by_id = {_finding_id(finding): finding for finding in (*run.findings, *run.published)}
    for finding_id, result in run.verifications.items():
        finding = by_id.get(finding_id)
        if finding is None:
            continue
        kind = harness.label_kind(case, finding)
        if kind == harness.LBL_ACCEPTABLE:
            continue
        refuted = result.verdict is Verdict.REFUTED or str(finding.verification) == "refuted"
        total, wrong = (
            ("truths", "true_refuted")
            if kind == harness.LBL_EXPECTED
            else ("traps", "traps_refuted")
        )
        counts[total] += 1
        counts[wrong] += int(refuted)
    return counts


def _judge(
    name: str,
    node: str,
    candidata: str,
    k: int,
    labels: int,
    factory_passes: list[PassScore],
    candidate_passes: list[PassScore],
) -> ExamReport:
    bad = next((item.invalid for item in (*factory_passes, *candidate_passes) if item.invalid), "")
    if bad:
        return ExamReport(
            case=name,
            node=node,
            candidata=candidata,
            k=k,
            labels=labels,
            verdict="invalida",
            factory_passes=factory_passes,
            candidate_passes=candidate_passes,
            invalid=bad,
        )
    names = list(factory_passes[0].metrics)
    factory_avg: dict[str, float | None] = {}
    candidate_avg: dict[str, float | None] = {}
    noise: dict[str, float] = {}
    verdicts: list[str] = []
    directions = _directions(node)
    sample = _sample(node, labels)
    for metric in names:
        factory_vals = [
            float(item.metrics[metric])
            for item in factory_passes
            if item.metrics.get(metric) is not None
        ]
        candidate_vals = [
            float(item.metrics[metric])
            for item in candidate_passes
            if item.metrics.get(metric) is not None
        ]
        factory_avg[metric] = None if not factory_vals else round(mean(factory_vals), 4)
        candidate_avg[metric] = None if not candidate_vals else round(mean(candidate_vals), 4)
        if metric not in directions or not factory_vals or not candidate_vals:
            continue
        verdict, spread = verdict_with_noise(
            factory_vals, candidate_vals, higher_better=directions[metric]
        )
        noise[metric] = spread
        verdicts.append(verdict)
    if sample != "ok":
        conclusion = "muestra insuficiente"
    elif not verdicts:
        conclusion = "no concluyente"
    elif any(item == "empeora" for item in verdicts) and not any(
        item == "mejora" for item in verdicts
    ):
        conclusion = "empeora"
    elif any(item == "mejora" for item in verdicts) and not any(
        item == "empeora" for item in verdicts
    ):
        conclusion = "mejora"
    elif any(item == "no concluyente" for item in verdicts) and not any(
        item in {"mejora", "empeora"} for item in verdicts
    ):
        conclusion = "no concluyente"
    else:
        conclusion = "no concluyente"
    return ExamReport(
        case=name,
        node=node,
        candidata=candidata,
        k=k,
        labels=labels,
        verdict=conclusion,
        noise=noise,
        factory=factory_avg,
        candidate=candidate_avg,
        factory_passes=factory_passes,
        candidate_passes=candidate_passes,
        sample=sample,
    )


def _directions(node: str) -> dict[str, bool]:
    if node == "verifier":
        return {"traps_refuted": True, "true_refuted": False}
    if node == "orchestrator":
        return {"roster_recall": True, "dispatched": False}
    return {"recall": True, "precision": True}


def _labels(case: Case, node: str) -> int:
    """Etiquetas esperadas del nodo en el caso. El verificador y el orquestador no tienen."""
    return sum(1 for label in case.expected if label.subset == node)


def _sample(node: str, labels: int) -> str:
    if node in {"orchestrator", "verifier"}:
        return "ok"
    if labels == 0:
        return "sin etiquetas"
    return "ok" if labels >= harness.MIN_ROLE_LABELS else "insuficiente"


class ExamVerifier(barrido.SweepVerifier):
    """Como el barrido, pero un hallazgo nuevo queda `unproven` en vez de invalidar."""

    def verify_site(self, findings: Sequence[Finding], **kwargs: Any) -> list[VerificationResult]:
        """El sitio entero si está grabado; si no, uno a uno, sin fundir."""
        del kwargs
        # Compartido: dos hallazgos de una misma llamada grabada la pagan una vez.
        charged: set[str] = set()
        try:
            return self._replayed(findings, charged)
        except barrido.SweepInvalid:
            return [self._alone(finding, charged) for finding in findings]

    def _alone(self, finding: Finding, charged: set[str]) -> VerificationResult:
        try:
            return self._replayed([finding], charged)[0]
        except barrido.SweepInvalid:
            return VerificationResult(
                finding_id=_finding_id(finding),
                verdict=Verdict.UNPROVEN,
                reason="sin veredicto grabado para este hallazgo",
            )


def _registry_live(role: str, settings: Settings) -> LlmPort:
    registry = ModelRegistry.from_settings(settings, gated=False)
    port = registry.port_for(role)
    if port is None:
        raise SystemExit(f"el rol {role!r} no tiene modelo en el registro")
    return port


def _candidata(raw: Candidata | Path | str) -> Candidata:
    if isinstance(raw, Candidata):
        return raw
    path = Path(raw)
    if not path.is_file():
        named = Path(__file__).resolve().parent / "candidatas" / f"{raw}.yaml"
        path = named if named.is_file() else path
    return load_candidata(path)


def _subset_of(case: Case, label_id: str) -> str:
    for label in case.expected:
        if label.id == label_id:
            return label.subset
    return ""


def _gold_dirs() -> list[Path]:
    root = goldset_root()
    return sorted(path.parent for path in root.glob("*/labels.yaml"))


def _num(value: float | None) -> str:
    return "-" if value is None else f"{value:.4f}"


if __name__ == "__main__":
    sys.exit(main())
