"""Banco del gold set (067): configuración, compuertas y celda.

El matcher sigue en `harness`. Aquí solo se nombra la configuración, se
cuenta si `auto` partió, y se niega a publicar un recall cuando la medida
no vale.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass, replace
from pathlib import Path

import harness
from harness import Case, Report

from agent_review.group_plan import prepare_auto
from agent_review.node_prompts import role_body
from agent_review.policy.engine import PolicyEngine, load_policy
from agent_review.ports.llm import FingerprintMismatch
from agent_review.scope import (
    assemble_review_context,
    merge_file_classes,
    merge_ignore_patterns,
    prioritize_diff,
)
from agent_review.settings import Settings

ROLE = "correctness"
MISMO_CAMINO = "mismo camino"


@dataclass(frozen=True)
class EvalConfig:
    """Documento con el que se corre un caso. La fábrica es el `make eval` de hoy."""

    name: str = "fabrica"
    diff_strategy: str = "entero"
    batch_max_chars: int = 20_000
    tools: bool = False
    verifier: bool = False
    roster: tuple[str, ...] = (ROLE,)
    model_id: str = "deepseek-v4-flash-revisor"

    def recording_name(self) -> str:
        """Grabación de esta configuración. La fábrica no se reutiliza."""
        if self.name == "fabrica" and self.tools:
            return "recorded_tools.json"
        if self.name == "fabrica":
            return "recorded.json"
        return f"recorded-{self.name}.json"


def factory_config() -> EvalConfig:
    return EvalConfig()


def auto_config() -> EvalConfig:
    return EvalConfig(name="auto", diff_strategy="auto")


@dataclass(frozen=True)
class GateHit:
    code: str
    detail: str


def gate_hits(case: Case, report: Report, *, invalid: str = "") -> tuple[GateHit, ...]:
    """Compuertas de la guardia. El recall medio no las sustituye."""
    hits: list[GateHit] = []
    if invalid:
        hits.append(GateHit("invalida", invalid))
    if report.skipped.get("failed"):
        hits.append(GateHit("lote", "un lote quedó failed"))
    if report.counts.get("fp_labeled") or report.counts.get("fp_p0_p1"):
        hits.append(GateHit("trampa", "se publicó una trampa"))
    matched = set(report.matched)
    for label in case.expected:
        if label.severity == "P0" and label.id not in matched:
            hits.append(GateHit("p0", label.id))
    return tuple(hits)


@dataclass(frozen=True)
class Cell:
    case: str
    config: str
    groups: int
    path: str
    invalid: str = ""
    report: Report | None = None

    @property
    def measured(self) -> bool:
        return self.report is not None and not self.invalid


def planned_groups(case: Case, config: EvalConfig) -> int:
    """Grupos que armaría `scope` con esta configuración, sin llamar al modelo."""
    if config.diff_strategy != "auto":
        return 0
    vcs = harness.CaseVcs(case)
    raw = vcs.get_diff(case.repo, case.pr_id)
    diff, coverage = prioritize_diff(raw, merge_ignore_patterns(""), merge_file_classes(None))
    context = assemble_review_context(
        vcs,
        repo=case.repo,
        head_sha=case.head_sha,
        base_sha=case.base_sha,
        diff=diff,
    )
    _effective, _coverage, _mapa, groups, _edges = prepare_auto(
        diff,
        coverage,
        batch_chars=config.batch_max_chars,
        moved_min_lines=8,
        max_batches=4,
        map_chars=8_000,
        contents=dict(context.contents),
    )
    return len(groups)


def _path_label(config: EvalConfig, groups: int) -> str:
    if config.diff_strategy == "auto" and groups == 0:
        return MISMO_CAMINO
    return config.diff_strategy


def _policy() -> PolicyEngine:
    return load_policy(Settings().autonomy_policy)


def _guide() -> str:
    return role_body(Settings().node_prompts, ROLE)["guide"]


def _invalid_of(exc: BaseException) -> str | None:
    if isinstance(exc, FingerprintMismatch):
        return str(exc)
    cause = exc.__cause__
    if cause is not None and cause is not exc:
        found = _invalid_of(cause)
        if found is not None:
            return found
    return None


def measure_cell(
    case: Case,
    case_dir: Path,
    config: EvalConfig,
    *,
    recording_path: Path | None = None,
) -> Cell:
    """Una celda del banco. Sin grabación propia no abre la de la fábrica."""
    groups = planned_groups(case, config)
    path = _path_label(config, groups)
    base = Cell(case=case.name, config=config.name, groups=groups, path=path)
    if config.roster != (ROLE,):
        return replace(base, invalid="el roster no es correctness")
    rec_path = recording_path if recording_path is not None else case_dir / config.recording_name()
    if not rec_path.is_file():
        return replace(base, invalid=f"sin grabación {rec_path.name}")
    try:
        recording = harness.Recording.load(rec_path)
        llm = harness.ReplayLlm(recording, case, role=ROLE)
        run = harness.run_case(
            case,
            llm=llm,
            policy=_policy(),
            vcs=harness.CaseVcs(case),
            guide=_guide(),
            diff_strategy=config.diff_strategy,
            batch_max_chars=config.batch_max_chars,
        )
    except harness.IncompleteMeasurement as exc:
        return replace(base, invalid=str(exc))
    except Exception as exc:
        invalid = _invalid_of(exc)
        if invalid is None:
            raise
        return replace(base, invalid=invalid)
    if run.failed:
        paths = ", ".join(sorted(run.failed))
        return replace(base, groups=run.groups, invalid=f"lotes sin revisar ({paths})")
    report = harness.measure(
        case,
        run.published,
        mode="replay",
        tokens=run.tokens,
        coverage=harness.coverage_of(case, run.reviewed),
        usage=run.usage,
        operations=run.operations,
        skipped=run.skipped,
    )
    return replace(base, groups=run.groups, report=report)


def format_cell(cell: Cell) -> str:
    if cell.invalid:
        medida = f"medida inválida: {cell.invalid}"
    elif cell.report is not None:
        recall = cell.report.metrics.get("recall")
        medida = f"recall={recall}"
    else:
        medida = "sin informe"
    return f"{cell.case}  {cell.config}  grupos={cell.groups}  {cell.path}  {medida}"


def buscar(*, env: dict[str, str] | None = None) -> int:
    """La búsqueda no llama al proveedor.

    Sin clave, el error es la credencial. Con clave, tampoco: no hay un número
    de repeticiones con el que quedarse un ganador (pregunta abierta de la 067,
    cerrada al implementar como «no guarda un ganador solo»).
    """
    found = os.environ if env is None else env
    if not found.get("LLM_API_KEY"):
        print(
            "la búsqueda necesita LLM_API_KEY; no se llama al proveedor",
            file=sys.stderr,
        )
        return 2
    print(
        "la búsqueda no guarda un ganador sin un número de repeticiones; no se llama al proveedor",
        file=sys.stderr,
    )
    return 2
