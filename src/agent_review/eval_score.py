"""Puntúa una corrida del gold set con el matcher, fuera del grafo.

El harness vive en `tests/eval`, que la imagen copia pero no instala. Se
carga aquí, no al importar este módulo: un proceso que no mide no lo necesita.
"""

from __future__ import annotations

import hashlib
import logging
import sys
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from typing import Any

from agent_review.domain.models import Verification
from agent_review.eval_runs import (
    EvalRunStore,
    attribute,
    code_digest,
    git_commit,
)
from agent_review.goldset import goldset_root
from agent_review.node_prompts import role_body
from agent_review.settings import Settings

logger = logging.getLogger(__name__)

_ROLE = "correctness"


@dataclass(frozen=True)
class Scored:
    case_name: str
    config_name: str
    review_key: str = ""
    report: dict[str, Any] | None = None
    gates: tuple[dict[str, str], ...] = ()
    verdict: str = ""
    reason: str = ""
    invalid: str = ""
    groups: int | None = None
    path: str = ""
    attribution: tuple[dict[str, str], ...] = ()
    trace: dict[str, object] | None = None
    graph_shape: dict[str, Any] | None = None
    dial_snapshot: dict[str, Any] | None = None


def remember(
    store: EvalRunStore,
    *,
    mode: str,
    origin: str,
    command: str,
    config: Mapping[str, Any],
    guide_hash: str,
    scored: Sequence[Scored],
    codigo: str = "",
    commit: str = "",
    frozen: bool = True,
) -> str:
    """Abre la corrida y cierra todas las celdas. El CLI ya las tiene medidas."""
    run_id = store.open_run(
        mode=mode,
        origin=origin,
        command=command,
        config=config,
        guide_hash=guide_hash,
        cells=[(item.case_name, item.config_name, item.review_key) for item in scored],
        codigo=codigo or code_digest(),
        commit=commit or git_commit(),
        frozen=frozen,
    )
    try:
        for item in scored:
            store.close_cell(
                run_id,
                case_name=item.case_name,
                config_name=item.config_name,
                review_key=item.review_key,
                report=item.report,
                gates=item.gates,
                verdict=item.verdict,
                reason=item.reason,
                invalid=item.invalid,
                groups=item.groups,
                path=item.path,
                attribution=item.attribution,
                trace=item.trace,
                graph_shape=item.graph_shape,
                dial_snapshot=item.dial_snapshot,
            )
    except Exception:
        try:
            store.discard(run_id)
        except Exception:
            logger.exception("No se pudo descartar la corrida a medias %s", run_id)
        raise
    return run_id


def score_published(
    case: Any,
    findings: Sequence[Any],
    *,
    skipped: Mapping[str, str] | None = None,
    tools: bool = False,
    declined: Sequence[str] = (),
    roster: Mapping[str, str] | None = None,
    groups: int = 0,
    path: str = "",
    mode: str = "replay",
    baseline: Mapping[str, Any] | None = None,
    config_name: str = "",
    kept: Sequence[Any] | None = None,
    shown: Sequence[Any] | None = None,
    sources: Mapping[str, str] | None = None,
    usage_by_role: Mapping[str, Mapping[str, int | None]] | None = None,
) -> Scored:
    """Informe, compuertas y atribución de unos hallazgos ya publicados.

    `findings` es `merged`. Con `kept` (lo que deja pasar la política) y `shown`
    (lo que entra en el cupo), la atribución dice en qué nodo se perdió una
    etiqueta que `merged` sí casaba (088 AF9), y el informe lleva los tres puntos
    de medida y el reparto por rol, con `sources` y `usage_by_role` (AF8).
    """
    harness, banco = _modules()
    result = harness.match(case, findings)
    moments = (
        {"merged": findings, "policy": kept, "published": shown}
        if kept is not None and shown is not None
        else None
    )
    kept_ids = list(harness.match(case, kept).expected) if kept is not None else None
    shown_ids = list(harness.match(case, shown).expected) if shown is not None else None
    refuted = [
        label_id
        for label_id, finding in result.expected.items()
        if getattr(finding, "verification", None) is Verification.REFUTED
    ]
    report = harness.measure(
        case,
        findings,
        mode=mode,
        skipped=skipped or None,
        moments=moments,
        sources=sources,
        usage_by_role=usage_by_role,
    )
    hits = banco.gate_hits(case, report)
    verdict = reason = ""
    if baseline is not None:
        reference = _report_from(harness, baseline)
        verdict = harness.compare(report, reference).value
        # La referencia puede ser de antes de la 092: entonces no se compara, y se dice (D6).
        reason = harness.criterion_mismatch(report, reference)
    return Scored(
        case_name=case.name,
        config_name=config_name,
        report=asdict(report),
        gates=tuple({"code": hit.code, "detail": hit.detail} for hit in hits),
        verdict=verdict,
        reason=reason,
        groups=groups,
        path=path,
        attribution=tuple(
            attribute(
                labels=_labels(case),
                matched=list(result.expected),
                traps=list(result.must_not),
                # Todo lo que quedó sin atribuir, también lo repetido: puede ser
                # la pista de una etiqueta perdida señalada en otro sitio (092).
                unmatched=_views(result.unattributed),
                skipped=dict(skipped or {}),
                declined=declined,
                roster=roster,
                tools=tools,
                kept=kept_ids,
                shown=shown_ids,
                refuted=refuted,
                found_by={label_id: f.id for label_id, f in result.expected.items()},
            )
        ),
    )


def close_invalid(store: EvalRunStore, request: Any, reason: str) -> None:
    """Una celda de la DLQ no tiene recall."""
    if not getattr(request, "eval_run_id", ""):
        return
    try:
        store.close_cell(
            request.eval_run_id,
            case_name=request.goldset,
            config_name="publicada",
            review_key=request.review_key,
            invalid=reason,
        )
    except Exception:
        logger.exception("No se pudo cerrar la celda inválida de %s", request.review_key)


def close_live(
    store: EvalRunStore,
    request: Any,
    findings: Sequence[Any],
    values: Mapping[str, Any],
    *,
    settings: Settings,
    saver: Any = None,
    dial_snapshot: Mapping[str, Any] | None = None,
) -> None:
    """Puntúa el hilo terminado. Un fallo aquí no cambia el resultado de la review."""
    if not getattr(request, "eval_run_id", ""):
        return
    try:
        _close_live(
            store,
            request,
            findings,
            values,
            settings=settings,
            saver=saver,
            dial_snapshot=dial_snapshot,
        )
    except Exception as exc:
        logger.exception("No se pudo puntuar %s", request.review_key)
        close_invalid(store, request, str(exc))


def published_config(settings: Settings) -> tuple[dict[str, Any], str]:
    """Documento de la muestra y hash de la guía de `correctness`."""
    guide = role_body(settings.node_prompts, _ROLE).get("guide", "")
    digest = "sha256:" + hashlib.sha256(str(guide).encode()).hexdigest()
    verifier = settings.llm_model_verifier.strip()
    orchestrator = settings.llm_model_orchestrator.strip()
    return (
        {
            "name": "publicada",
            "diff_strategy": settings.llm_diff_strategy,
            "batch_max_chars": settings.llm_batch_max_chars,
            "tools": bool(settings.review_tools_roles_list),
            "verifier": bool(verifier) and verifier != "off",
            "orchestrator": bool(orchestrator) and orchestrator != "off",
            "model_id": settings.llm_model_correctness,
            "guide_sha256": digest,
        },
        digest,
    )


def _close_live(
    store: EvalRunStore,
    request: Any,
    findings: Sequence[Any],
    values: Mapping[str, Any],
    *,
    settings: Settings,
    saver: Any,
    dial_snapshot: Mapping[str, Any] | None,
) -> None:
    harness, _banco = _modules()
    case = harness.load_case(goldset_root() / request.goldset)
    config, guide = published_config(settings)
    store.freeze(
        request.eval_run_id,
        config=config,
        guide_hash=guide,
        codigo=code_digest(),
        commit=git_commit(),
    )
    skipped = _skipped(values.get("coverage"))
    roster = values.get("skill_roster") if "skill_roster" in values else None
    if not isinstance(roster, Mapping):
        roster = None
    declined = values.get("declined_personas") or []
    groups = len(values.get("groups") or [])
    path = ""
    if settings.llm_diff_strategy == "auto" and groups == 0:
        path = "mismo camino"
    elif settings.llm_diff_strategy:
        path = settings.llm_diff_strategy
    baseline = store.latest_guardia_report(case.name)
    scored = score_published(
        case,
        findings,
        skipped=skipped,
        tools=bool(settings.review_tools_roles_list),
        declined=list(declined) if isinstance(declined, list) else [],
        roster=roster,
        groups=groups,
        path=path,
        mode="live",
        baseline=baseline,
        # La persona de cada hallazgo, para el informe por rol (088 AF8). Sin
        # política ni cupo: un lanzamiento solo puntúa `merged`.
        sources=sources if isinstance(sources := values.get("finding_sources"), Mapping) else None,
    )
    shape = values.get("graph_shape")
    store.close_cell(
        request.eval_run_id,
        case_name=case.name,
        config_name="publicada",
        review_key=request.review_key,
        report=scored.report,
        gates=scored.gates,
        verdict=scored.verdict,
        reason=scored.reason,
        groups=scored.groups,
        path=scored.path,
        attribution=scored.attribution,
        trace=_trace(saver, request.thread_id),
        graph_shape=shape if isinstance(shape, Mapping) else None,
        dial_snapshot=_first_segment(dial_snapshot),
    )


def _labels(case: Any) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for label in case.expected:
        rows.append(_label(label, "expected"))
    for label in case.must_not_report:
        rows.append(_label(label, "must_not"))
    return rows


def _label(label: Any, kind: str) -> dict[str, object]:
    return {
        "id": label.id,
        "kind": kind,
        "difficulty": label.difficulty,
        "file": label.file,
        "line": label.line,
        "subset": label.subset,
        "match": list(label.match),
    }


def _views(findings: Sequence[Any]) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for finding in findings:
        title = getattr(finding, "title", "")
        why = getattr(finding, "why_it_matters", "")
        rows.append(
            {
                "id": finding.id,
                "file": finding.file,
                "line": finding.line,
                "text": f"{title} {why}",
            }
        )
    return rows


def _skipped(coverage: Any) -> dict[str, str]:
    raw = getattr(coverage, "skipped", None)
    if not isinstance(raw, Mapping):
        return {}
    reasons: dict[str, str] = {}
    for path, reason in raw.items():
        reasons[str(path)] = str(getattr(reason, "value", reason))
    return reasons


def _first_segment(snapshot: Mapping[str, Any] | None) -> dict[str, Any] | None:
    if not isinstance(snapshot, Mapping):
        return None
    segments = snapshot.get("segments")
    if isinstance(segments, list) and segments and isinstance(segments[0], Mapping):
        return dict(segments[0])
    return dict(snapshot)


def _trace(saver: Any, thread_id: str) -> dict[str, object] | None:
    if saver is None or not thread_id:
        return None
    from agent_review.trace import read_trace

    trace = read_trace(saver, thread_id)
    if trace is None:
        return None
    return {
        "state": trace.state,
        "nodes": [
            {
                "name": node.name,
                "tokens": node.tokens,
                "summary": node.summary,
                "output": node.output,
            }
            for node in trace.nodes
        ],
    }


def _report_from(harness: Any, data: Mapping[str, Any]) -> Any:
    payload = dict(data)
    for key in ("matched", "unmatched", "missing", "acceptable", "inverted", "repeated"):
        value = payload.get(key)
        if isinstance(value, list):
            payload[key] = tuple(value)
    return harness.Report(**payload)


def _modules() -> tuple[Any, Any]:
    root = goldset_root().parent
    folder = str(root)
    if folder not in sys.path:
        sys.path.insert(0, folder)
    import banco  # type: ignore[import-not-found]
    import harness  # type: ignore[import-not-found]

    return harness, banco
