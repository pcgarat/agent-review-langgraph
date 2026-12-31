"""Harness offline de evaluacion: carga un caso, lo corre y mide la review.

Puro y sin red: no conoce el grafo ni el VCS; los recibe. Un *caso* es un
directorio versionado con `labels.yaml` (procedencia, `scope` y etiquetas),
`diff.patch` (el diff auditado) y, mas adelante, `recorded.json` (las respuestas
del modelo) y `expected_report.json` (el baseline congelado).
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
import threading
from collections import deque
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, field, replace
from enum import StrEnum
from pathlib import Path
from typing import Any

import yaml

from agent_review import eval_runs
from agent_review.adapters.budget_memory import InMemoryBudget
from agent_review.adapters.context_fixture import FixtureContextReader
from agent_review.adapters.diff_parser import parse_unified_diff, resolve_added_line
from agent_review.adapters.llm_reviewer import LlmReviewer, ReviewerReaderFactory
from agent_review.adapters.llm_verifier import LlmVerifier
from agent_review.domain.models import (
    NO_VERDICT_REASONS,
    PARTIAL_CLASSES,
    UNREAD_FAILED,
    Finding,
    Severity,
    SkipReason,
    ToolingSourceStatus,
    VerificationResult,
)

# Configuraciones de la medida (088 AF3): viven con la petición que las elige.
from agent_review.eval_jobs import (
    COMPLETA_RECORDING,  # noqa: F401
    CONFIG_COMPLETA,
    CONFIG_CORRECTNESS,
    CONFIG_GRAFO,
    CONFIGS,  # noqa: F401  (las leen los tests y el banco)
    GRAPH_RECORDING,  # noqa: F401
)
from agent_review.goldset import goldset_settings
from agent_review.graph.build import build_graph, publication_plan
from agent_review.models_config import REVIEW_ROLES
from agent_review.orchestrator import _CONTRACTS as ORCHESTRATOR_CONTRACTS
from agent_review.policy.engine import PolicyEngine
from agent_review.ports.context import DEFAULT_CONTEXT_DENYLIST, ContextLimits, is_denied
from agent_review.ports.grouper import GrouperPort, Grouping
from agent_review.ports.llm import (
    FingerprintMismatch,
    JsonMode,
    LlmContextWindowError,
    LlmError,
    LlmPort,
    LlmReply,
    LlmTransientError,
    LlmTruncatedError,
)
from agent_review.ports.reasoning import ReasoningEvent
from agent_review.ports.vcs import InlineAnchor, PullRequestInfo, ReviewMarker
from agent_review.ports.verifier import VerifierPort
from agent_review.profile import context_denylist, load_profile
from agent_review.ranking import PUBLISH_QUOTA
from agent_review.review_assembly import (
    graph_arguments,
    llm_grouper,
    llm_verifier,
    persona_reviewers,
    persona_roles,
    review_policy,
)
from agent_review.reviewer_prompts import PERSONA_ROLES
from agent_review.scope import changed_files, classify
from agent_review.settings import Settings

# Tres etiquetas (E9 de la spec): lo que debe salir, lo que no, y lo tolerable.
LBL_EXPECTED = "expected"
LBL_MUST_NOT = "must_not_report"
LBL_ACCEPTABLE = "acceptable"

_WHITESPACE = re.compile(r"\s+")

# Tolerancia de lineas al casar `file`/`line`: la misma que el merge entre
# personas (ADR-0014). Un ancla no tiene por que coincidir al caracter.
LINE_TOLERANCE = 5

# Versión del criterio con el que se cuenta (092 D6). La 1 sumaba como falso el
# segundo hallazgo de un mismo defecto; la 2 lo cuenta aparte (`repeated`). Se sube
# cuando los mismos hallazgos pasan a dar otras cifras.
CRITERION = 2


# Orden canonico de atribucion: severidad, luego linea, luego id (spec §5.2).
_SEVERITY_RANK = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}


def normalize(text: str) -> str:
    """Forma canonica para casar contenido: minusculas y espacios colapsados.

    Un `match` es una frase distintiva, no un literal: el modelo cambia el
    espaciado y las mayusculas entre corridas. No se quitan tildes ni
    puntuacion a proposito: eso ensancharia el matcher y decidiria el numero
    por accidente (riesgo de la spec §6).
    """
    return _WHITESPACE.sub(" ", text.lower()).strip()


@dataclass(frozen=True)
class Label:
    """Una etiqueta del caso.

    `match` son frases **conjuntivas** (todas deben aparecer). `file`/`line` son
    opcionales: cuando estan, exigen fichero y ±5 lineas (ADR-0014); cuando no,
    casa por contenido. `severity`/`subset` solo los usan los `expected`;
    `must_mention` captura un fallo descrito al reves (solo el caso A).
    """

    id: str
    match: tuple[str, ...]
    why: str = ""
    severity: str | None = None
    subset: str = "correctness"
    file: str | None = None
    line: int | None = None
    must_mention: tuple[str, ...] = ()
    # Vacío en los casos de juguete del matcher. El gold set lo rellena:
    # obvio, local, cruce, sutil o ajeno (ADR-0066, ADR-0069).
    difficulty: str = ""


@dataclass(frozen=True)
class Case:
    """Un caso del *gold set* con su procedencia y sus etiquetas."""

    name: str
    repo: str
    pr_id: int
    base_sha: str
    head_sha: str
    captured_at: str
    source: str
    scope: dict[str, Any]
    diff: str
    # S, M o L en el gold set. Vacío en los casos de juguete del matcher.
    size: str = ""
    expected: tuple[Label, ...] = ()
    must_not_report: tuple[Label, ...] = ()
    acceptable: tuple[Label, ...] = ()
    # Arboles del caso (Q4 de 014): `fixtures/head` y `fixtures/base` a los `sha`
    # declarados arriba. Sin ellos, el caso no se puede medir con herramientas ni
    # ensamblar L1 fiel; el replay del caso de juguete no los necesita.
    fixtures: Path | None = None
    base_fixtures: Path | None = None
    # Lo que el PR declara (070 D5), del bloque `pr:` de `labels.yaml`. Sin él, el
    # título es el nombre del caso y el cuerpo va vacío: como antes.
    pr_title: str = ""
    pr_description: str = ""

    def labels(self) -> tuple[Label, ...]:
        return (*self.expected, *self.must_not_report, *self.acceptable)


@dataclass(frozen=True)
class Report:
    """Informe de una corrida. Estable y serializable (claves ordenadas, 4 decimales).

    Los `id` de `matched`/`unmatched`/`missing` existen para que el fallo de CI
    diga **que** hallazgo se movio, no solo que un numero cambio. `usage` desglosa
    el gasto (023 M1): sin separar *prompt*, *completion* y razonamiento no se
    puede decidir que palanca del bucle se paga. `cache` es el uso de la cache del
    proveedor (`cached_tokens / prompt_tokens`, 024 §5.4) y `cache_by_batch` su
    desglose por lote; `None` es «no medido», nunca 0. `operations` cuenta las
    peticiones servidas por herramienta y modo, para saber si el modelo usa
    `outline` o `regex` en vez de suponerlo. `skipped` cuenta los ficheros que la
    review dejo fuera, por motivo: una omision por presupuesto tambien cuesta
    recall (criterio 12).
    """

    case: str
    mode: str
    fingerprints: dict[str, str] = field(default_factory=dict)
    counts: dict[str, int] = field(default_factory=dict)
    metrics: dict[str, float | None] = field(default_factory=dict)
    usage: dict[str, int | None] = field(default_factory=dict)
    cache: dict[str, float | int | None] = field(default_factory=dict)
    cache_by_batch: dict[str, dict[str, float | int | None]] = field(default_factory=dict)
    operations: dict[str, int] = field(default_factory=dict)
    skipped: dict[str, int] = field(default_factory=dict)
    matched: tuple[str, ...] = ()
    unmatched: tuple[str, ...] = ()
    missing: tuple[str, ...] = ()
    acceptable: tuple[str, ...] = ()
    inverted: tuple[str, ...] = ()
    # Los `id` de los hallazgos que repiten un defecto ya encontrado (092 D1).
    repeated: tuple[str, ...] = ()
    # Un informe guardado sin el campo es de la versión 1 (092 D6).
    criterion: int = 1
    # Tres puntos de medida (088 AF7): `merged` (lo que encontró el grafo),
    # `policy` (lo que deja pasar la política) y `published` (lo que entra en el
    # cupo del comentario). `counts` y `metrics` siguen siendo los de `merged`.
    moments: dict[str, dict[str, float | int | None]] = field(default_factory=dict)
    # Por rol (088 AF8): sus etiquetas (`subset`), llamadas y tokens y, en cada
    # punto de medida, lo que publicó esa persona. Un rol sin etiquetas en el
    # caso sale con `scored: false` y sin recall ni precision.
    by_role: dict[str, dict[str, Any]] = field(default_factory=dict)


def load_case(directory: str | Path) -> Case:
    """Carga un caso versionado desde su directorio.

    El `diff.patch` es obligatorio (sin diff no hay review que medir). Las
    etiquetas se validan al cargar (ADR-0025): una etiqueta mal anclada o un
    solapamiento `expected`/`must_not_report` falla aqui, no al medir.
    """
    base = Path(directory)
    data = _read_yaml(base / "labels.yaml")
    diff = (base / "diff.patch").read_text(encoding="utf-8")
    scope = data.get("scope") or {}
    pr = data.get("pr") or {}
    head_root = base / "fixtures" / "head"
    base_root = base / "fixtures" / "base"
    case = Case(
        name=str(data["case"]),
        repo=str(data["repo"]),
        pr_id=int(data["pr_id"]),
        base_sha=str(data["base_sha"]),
        head_sha=str(data["head_sha"]),
        captured_at=str(data["captured_at"]),
        source=str(data.get("source", "")),
        scope=dict(scope),
        diff=diff,
        size=str(data.get("size", "")),
        expected=tuple(_label(item) for item in data.get(LBL_EXPECTED) or []),
        must_not_report=tuple(_label(item) for item in data.get(LBL_MUST_NOT) or []),
        acceptable=tuple(_label(item) for item in data.get(LBL_ACCEPTABLE) or []),
        fixtures=head_root if head_root.is_dir() else None,
        base_fixtures=base_root if base_root.is_dir() else None,
        pr_title=str(pr.get("title") or "") if isinstance(pr, dict) else "",
        pr_description=str(pr.get("description") or "") if isinstance(pr, dict) else "",
    )
    _validate_labels(case)
    return case


def _validate_labels(case: Case) -> None:
    """Valida el anclaje de las etiquetas (ADR-0025).

    Reglas que se comprueban **al cargar**: `id` unico, `line` solo con `file`,
    toda etiqueta con fragmentos y ninguna pareja `expected`/`must_not_report`
    indistinguible (mismo anclaje y mismos fragmentos), que seria un hallazgo
    contado a la vez como acierto y como falso positivo.
    """
    seen: set[str] = set()
    for label in case.labels():
        if label.id in seen:
            raise ValueError(f"id de etiqueta repetido en el caso: {label.id!r}")
        seen.add(label.id)
        if label.line is not None and label.file is None:
            raise ValueError(
                f"la etiqueta {label.id!r} declara 'line' sin 'file': una linea de otro "
                "fichero no ancla nada"
            )
        if not label.match:
            raise ValueError(
                f"la etiqueta {label.id!r} no declara 'match': sin un fragmento "
                "discriminante no se puede distinguir de otro defecto"
            )
    for expected in case.expected:
        for must_not in case.must_not_report:
            if _indistinguishable(expected, must_not):
                raise ValueError(
                    f"las etiquetas {expected.id!r} (expected) y {must_not.id!r} "
                    "(must_not_report) son indistinguibles: mismo anclaje y mismos "
                    "fragmentos; un hallazgo contaria a la vez como acierto y como FP"
                )


def _indistinguishable(left: Label, right: Label) -> bool:
    """¿Dos etiquetas de distinta clase no se pueden separar al medir?"""
    if left.file != right.file:
        return False
    if (left.line is None) != (right.line is None):
        return False
    if left.line is not None and right.line is not None:
        assert left.line is not None and right.line is not None
        if abs(left.line - right.line) > LINE_TOLERANCE:
            return False
    return {normalize(fragment) for fragment in left.match} == {
        normalize(fragment) for fragment in right.match
    }


def _read_yaml(path: Path) -> dict[str, Any]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{path}: se esperaba un mapa YAML")
    return data


def _label(item: dict[str, Any]) -> Label:
    return Label(
        id=str(item["id"]),
        match=tuple(str(value) for value in item.get("match", [])),
        why=str(item.get("why", "")),
        severity=item.get("severity"),
        subset=str(item.get("subset", "correctness")),
        file=item.get("file"),
        line=item.get("line"),
        must_mention=tuple(str(value) for value in item.get("must_mention", [])),
        difficulty=str(item.get("difficulty", "")),
    )


@dataclass(frozen=True)
class MatchResult:
    """Atribucion de los hallazgos publicados contra las etiquetas del caso.

    Cada `expected`/`must_not_report` casa con **como mucho un** hallazgo: la
    atribucion es 1:1 para que un matcher laxo no cuente el mismo hallazgo dos
    veces. `acceptable` no participa en la atribucion (E9): se lista aparte.

    Lo que queda sin atribuir se reparte por la etiqueta que casa (092 D1, D2):
    `repeated` repite un defecto esperado y no es falso; `must_not_repeated` repite
    una trampa, con el `id` de su etiqueta, y si es falso; `acceptable_repeated`
    repite un tolerable. `unmatched` es solo lo que no casa nada.
    """

    expected: dict[str, Finding]
    must_not: dict[str, Finding]
    acceptable: dict[str, Finding]
    unmatched: tuple[Finding, ...]
    missing: tuple[str, ...]
    repeated: tuple[Finding, ...] = ()
    must_not_repeated: tuple[tuple[str, Finding], ...] = ()
    acceptable_repeated: tuple[Finding, ...] = ()

    @property
    def fp(self) -> int:
        """Falsos positivos: trampas, trampas repetidas y lo que no casa nada."""
        return len(self.must_not) + len(self.must_not_repeated) + len(self.unmatched)

    @property
    def unattributed(self) -> tuple[Finding, ...]:
        """Todo lo que la atribución 1:1 dejó sin etiqueta, repita o no."""
        traps = tuple(finding for _, finding in self.must_not_repeated)
        rest = (*self.repeated, *traps, *self.acceptable_repeated, *self.unmatched)
        return tuple(sorted(rest, key=_finding_order))


def match(case: Case, published: Sequence[Finding]) -> MatchResult:
    """Atribuye `published` contra las etiquetas del caso (1:1 determinista, ADR-0025).

    El orden no depende de como llegaron los hallazgos: ambos lados se ordenan en
    forma canonica (severidad, linea, id) y los pares (etiqueta, hallazgo) se
    asignan por numero de fragmentos casados. El empate lo rompe el orden
    declarado de la etiqueta y, despues, el orden canonico del hallazgo.

    Un hallazgo que casa a la vez un `expected` y un `must_not_report` es un caso
    ambiguo: no puede ser acierto y falso positivo en la misma medida, asi que
    **falla** en vez de dejar que `expected` gane por orden de atribucion.
    """
    _validate_labels(case)
    findings = sorted(published, key=_finding_order)
    _reject_overlap(case, findings)
    used: set[int] = set()
    expected = _attribute(case.expected, findings, used)
    must_not = _attribute(case.must_not_report, findings, used)
    acceptable = _attribute(case.acceptable, findings, used)
    repeated: list[Finding] = []
    must_not_repeated: list[tuple[str, Finding]] = []
    acceptable_repeated: list[Finding] = []
    unmatched: list[Finding] = []
    for finding in findings:
        if id(finding) in used:
            continue
        kind, label_id = _label_hit(case, finding)
        if kind == LBL_EXPECTED:
            repeated.append(finding)
        elif kind == LBL_MUST_NOT:
            must_not_repeated.append((label_id, finding))
        elif kind == LBL_ACCEPTABLE:
            acceptable_repeated.append(finding)
        else:
            unmatched.append(finding)
    missing = tuple(label.id for label in case.expected if label.id not in expected)
    return MatchResult(
        expected=expected,
        must_not=must_not,
        acceptable=acceptable,
        unmatched=tuple(unmatched),
        missing=missing,
        repeated=tuple(repeated),
        must_not_repeated=tuple(must_not_repeated),
        acceptable_repeated=tuple(acceptable_repeated),
    )


def label_kind(case: Case, finding: Finding) -> str | None:
    """Clase de las etiquetas que casa un hallazgo, sin atribución 1:1.

    `match` da cada etiqueta a un solo hallazgo, y un segundo hallazgo del mismo
    defecto queda sin atribuir. Para juzgar un veredicto eso no vale: el
    duplicado también es cierto. `None` es que no casa ninguna. Un hallazgo
    ambiguo falla igual que en `match` (ADR-0025).
    """
    _reject_overlap(case, (finding,))
    return _label_hit(case, finding)[0]


def _label_hit(case: Case, finding: Finding) -> tuple[str | None, str]:
    """Clase e `id` de la etiqueta que mejor casa un hallazgo; `(None, "")` si ninguna.

    La clase va en el orden declarado; dentro de ella gana la de más fragmentos,
    como en la atribución.
    """
    for kind, labels in (
        (LBL_EXPECTED, case.expected),
        (LBL_MUST_NOT, case.must_not_report),
        (LBL_ACCEPTABLE, case.acceptable),
    ):
        hits = [
            (-score, index)
            for index, label in enumerate(labels)
            if (score := _score(label, finding)) is not None
        ]
        if hits:
            return kind, labels[min(hits)[1]].id
    return None, ""


def _reject_overlap(case: Case, findings: Sequence[Finding]) -> None:
    """Un hallazgo que casa `expected` y `must_not_report` invalida la medida."""
    for finding in findings:
        hits_expected = [label.id for label in case.expected if _score(label, finding) is not None]
        hits_must_not = [
            label.id for label in case.must_not_report if _score(label, finding) is not None
        ]
        if hits_expected and hits_must_not:
            raise ValueError(
                f"el hallazgo {finding.id!r} casa a la vez las etiquetas "
                f"expected {hits_expected} y must_not_report {hits_must_not}: "
                "el caso es ambiguo (ADR-0025); separa el anclaje o los fragmentos"
            )


def _attribute(
    labels: tuple[Label, ...], findings: list[Finding], used: set[int]
) -> dict[str, Finding]:
    """Asigna cada etiqueta a su mejor hallazgo no consumido (ADR-0025).

    La puntuacion es el numero de fragmentos casados: la etiqueta mas especifica
    gana el hallazgo aunque este declarada despues. Un hallazgo se consume una
    sola vez para que un matcher laxo no lo cuente dos veces.
    """
    pairs: list[tuple[int, int, int]] = []
    for label_index, label in enumerate(labels):
        for finding_index, finding in enumerate(findings):
            score = _score(label, finding)
            if score is None or id(finding) in used:
                continue
            pairs.append((-score, label_index, finding_index))
    pairs.sort()
    result: dict[str, Finding] = {}
    for _, label_index, finding_index in pairs:
        label = labels[label_index]
        finding = findings[finding_index]
        if label.id in result or id(finding) in used:
            continue
        result[label.id] = finding
        used.add(id(finding))
    return result


def _score(label: Label, finding: Finding) -> int | None:
    """Fragmentos casados, o `None` si el hallazgo no casa la etiqueta (ADR-0025).

    `file`/`line` son el ancla primaria. Con `line` declarada basta **un**
    fragmento discriminante; sin linea (o sin fichero) el conjunto de fragmentos
    es la unica ancla y exige **todos**, como en 006.
    """
    if label.file is not None and finding.file != label.file:
        return None
    if label.line is not None and abs(finding.line - label.line) > LINE_TOLERANCE:
        return None
    text = normalize(f"{finding.title} {finding.why_it_matters}")
    hits = sum(1 for fragment in label.match if normalize(fragment) in text)
    if label.file is not None and label.line is not None:
        return hits or None
    return hits if hits == len(label.match) else None


def _finding_order(finding: Finding) -> tuple[int, int, str]:
    """Orden canonico de atribucion: severidad, linea, id (spec §5.2)."""
    return (_SEVERITY_RANK.get(str(finding.severity), 9), finding.line, finding.id)


# El subconjunto de tooling mide a la herramienta, no al LLM: queda fuera de la
# precision y el recall globales y se reporta aparte (E14 de la spec).
SUBSET_TOOLING = "tooling"


def measure(
    case: Case,
    published: Sequence[Finding],
    *,
    mode: str = "replay",
    tokens: int | None = None,
    coverage: float | None = None,
    fingerprints: Mapping[str, str] | None = None,
    usage: Mapping[str, int | None] | None = None,
    operations: Mapping[str, int] | None = None,
    skipped: Mapping[str, SkipReason] | None = None,
    cache_by_batch: Mapping[str, Mapping[str, float | int | None]] | None = None,
    moments: Mapping[str, Sequence[Finding]] | None = None,
    sources: Mapping[str, str] | None = None,
    usage_by_role: Mapping[str, Mapping[str, int | None]] | None = None,
) -> Report:
    """Traduce una corrida en el informe de seis metricas (E3, spec §5.4).

    `tokens` es el gasto del run (del `usage` del proveedor, E13) y `coverage` la
    fraccion de ficheros vistos por el `LlmReviewer` (E11); ambos llegan de fuera
    porque el harness puro no corre el grafo. Hasta que exista la instrumentacion,
    `coverage=None` (nunca 0: «no medido» no es «no visto»). `usage`, `operations`
    y `skipped` son la medida de coste de 023 M1: no entran en precision ni en
    recall, solo explican de donde sale el numero. `cache` (y su desglose por lote)
    es el uso de la cache del proveedor de 024 §5.4, con `None` cuando no se mide.
    """
    result = match(case, published)
    inverted = _inverted(case.expected, result.expected)
    all_tp = result.expected
    tooling_tp = [label for label, _ in all_tp.items() if _subset(label, case) == SUBSET_TOOLING]
    tp_global = len(all_tp) - len(tooling_tp)
    fps = _fps(result, case)
    fp_global = [item for item in fps if item[1] != SUBSET_TOOLING]
    expected_global = [label for label in case.expected if label.subset != SUBSET_TOOLING]

    counts = {
        "published": len(published),
        "tp": len(all_tp),
        "fp": len(fps),
        "acceptable": len(result.acceptable) + len(result.acceptable_repeated),
        # Repiten un defecto ya encontrado: ni acierto ni falso (092 D1).
        "repeated": len(result.repeated),
        # Trampas distintas; las que repiten una ya contada van aparte (092 D2).
        "fp_labeled": len(result.must_not),
        "fp_labeled_repeated": len(result.must_not_repeated),
        "fp_unknown": len(result.unmatched),
        "fn": len(result.missing),
        "fp_p0_p1": sum(1 for _, _, finding in fps if str(finding.severity) in ("P0", "P1")),
        # Los P0/P1 falsos que no son un señuelo anotado: el control de señuelo
        # dice por cuál de los dos motivos salta (085 D4).
        "fp_p0_p1_unknown": sum(
            1 for finding in result.unmatched if str(finding.severity) in ("P0", "P1")
        ),
        "tp_inverted": len(inverted),
    }
    metrics: dict[str, float | None] = {
        "precision": _ratio(tp_global, tp_global + len(fp_global)),
        "recall": _ratio(tp_global, len(expected_global)),
        "recall_by_subset": _recall_by_subset(case, all_tp),
        "severity_accuracy": _severity_accuracy(case, all_tp, len(all_tp)),
        "cost_per_tp_tokens": _cost(tokens, len(all_tp)),
        "coverage": round(coverage, 4) if coverage is not None else None,
    }
    return Report(
        case=case.name,
        mode=mode,
        fingerprints=dict(sorted((fingerprints or {}).items())),
        counts=counts,
        metrics=metrics,
        usage=dict(sorted((usage or {}).items())),
        cache=_cache_report(int((usage or {}).get("prompt") or 0), (usage or {}).get("cached")),
        cache_by_batch={
            index: dict(sorted(entry.items()))
            for index, entry in sorted((cache_by_batch or {}).items())
        },
        operations=dict(sorted((operations or {}).items())),
        skipped=dict(sorted(_skipped_by_reason(skipped).items())),
        matched=tuple(sorted(all_tp)),
        unmatched=tuple(sorted(finding.id for finding in result.unmatched)),
        missing=tuple(sorted(result.missing)),
        acceptable=tuple(sorted(result.acceptable)),
        inverted=tuple(sorted(inverted)),
        repeated=tuple(sorted(finding.id for finding in result.repeated)),
        criterion=CRITERION,
        moments={name: _moment(case, findings) for name, findings in (moments or {}).items()},
        by_role=_by_role(
            case,
            moments or {"merged": published},
            sources=sources or {},
            usage_by_role=usage_by_role or {},
        ),
    )


MOMENTS = eval_runs.MOMENTS


# Menos etiquetas esperadas que esto, sumando los casos de una corrida, y el rol
# sale `insuficiente`, sin veredicto (088 D5, AF8).
MIN_ROLE_LABELS = eval_runs.MIN_ROLE_LABELS


def persona_of(finding: Finding, sources: Mapping[str, str]) -> str:
    """La persona que publicó el hallazgo: `finding_sources` o, si falta, el prefijo del id.

    El id lleva la persona delante desde la 088 AF5 (`correctness-…`).
    """
    source = sources.get(finding.id)
    if source:
        return source
    head = finding.id.split("-", 1)[0]
    return head if head in REVIEW_ROLES else ""


def _by_role(
    case: Case,
    moments: Mapping[str, Sequence[Finding]],
    *,
    sources: Mapping[str, str],
    usage_by_role: Mapping[str, Mapping[str, int | None]],
) -> dict[str, dict[str, Any]]:
    """Lo de cada rol en el caso (088 AF8).

    Entra un rol si tiene etiquetas, si publicó algo en algún punto o si llamó al
    modelo (también `verifier`, `orchestrator` y `seams`, por su coste). `tp` son
    sus etiquetas (`subset`) que casó él; `tp_any`, cualquier etiqueta que casó él,
    que es lo que cuenta en su precision.
    """
    labels: dict[str, int] = {}
    for label in case.expected:
        if label.subset != SUBSET_TOOLING:
            labels[label.subset] = labels.get(label.subset, 0) + 1
    # El verificador y el orquestador no publican, pero su coste es del informe.
    roles = set(labels) | set(usage_by_role)
    for findings in moments.values():
        roles |= {persona_of(finding, sources) for finding in findings}
    roles.discard("")
    roles.discard(SUBSET_TOOLING)
    out: dict[str, dict[str, Any]] = {}
    for role in sorted(roles):
        count = labels.get(role, 0)
        usage = usage_by_role.get(role, {})
        entry: dict[str, Any] = {
            "labels": count,
            "scored": count > 0,
            "calls": int(usage.get("calls") or 0),
            "tokens": int(usage.get("prompt") or 0) + int(usage.get("completion") or 0),
        }
        for name, findings in moments.items():
            own = [finding for finding in findings if persona_of(finding, sources) == role]
            result = match(case, own)
            tp = sum(1 for label in result.expected if _subset(label, case) == role)
            tp_any = sum(1 for label in result.expected if _subset(label, case) != SUBSET_TOOLING)
            fp = result.fp
            entry[name] = {
                "findings": len(own),
                "tp": tp,
                "tp_any": tp_any,
                "fp": fp,
                "fp_labeled": len(result.must_not),
                # Lo que esta persona repite de sí misma (092 D4).
                "repeated": len(result.repeated),
                "recall": _ratio(tp, count) if count else None,
                "precision": _ratio(tp_any, tp_any + fp) if count else None,
            }
        out[role] = entry
    return out


def format_by_role(totals: Mapping[str, Mapping[str, Any]]) -> list[str]:
    """La tabla por rol de una corrida, para la consola (088 AF8).

    Recall/precision/trampas en cada punto de medida; `-` donde el rol no tiene
    etiquetas. Al final, el total de llamadas y tokens.
    """

    def cell(point: object) -> str:
        if not isinstance(point, Mapping):
            return "-"
        recall, precision = point.get("recall"), point.get("precision")
        if recall is None:
            return f"-/-/{point.get('fp_labeled', 0)}"
        traps = point.get("fp_labeled", 0)
        return f"{recall:.2f}/{precision if precision is not None else 0:.2f}/{traps}"

    lines = [
        f"{'rol':<24} {'etiq.':>5} {'muestra':<13} {'llamadas':>8} {'tokens':>9}  "
        f"{'merged R/P/T':<15} {'policy R/P/T':<15} {'publicado R/P/T':<15}"
    ]
    calls = tokens = 0
    for role, total in totals.items():
        calls += int(total.get("calls") or 0)
        tokens += int(total.get("tokens") or 0)
        lines.append(
            f"{role:<24} {total.get('labels', 0):>5} {total.get('sample', ''):<13} "
            f"{total.get('calls', 0):>8} {total.get('tokens', 0):>9}  "
            f"{cell(total.get('merged')):<15} {cell(total.get('policy')):<15} "
            f"{cell(total.get('published')):<15}"
        )
    lines.append(f"{'total':<24} {'':>5} {'':<13} {calls:>8} {tokens:>9}")
    return lines


def aggregate_by_role(reports: Sequence[Report]) -> dict[str, dict[str, Any]]:
    """El informe por rol de una corrida: la suma de sus casos (088 AF8).

    La suma es `eval_runs.aggregate_by_role`, la misma que sirve la API.
    """
    return eval_runs.aggregate_by_role(report.by_role for report in reports)


def _moment(case: Case, findings: Sequence[Finding]) -> dict[str, float | int | None]:
    """Recall, precision y trampas de un punto de medida (088 AF7).

    Mismas cuentas que la cabecera del informe: la persona estática no entra en
    recall ni en precision.
    """
    result = match(case, findings)
    tp = [label for label in result.expected if _subset(label, case) != SUBSET_TOOLING]
    fps = [item for item in _fps(result, case) if item[1] != SUBSET_TOOLING]
    expected = [label for label in case.expected if label.subset != SUBSET_TOOLING]
    return {
        "published": len(findings),
        "tp": len(result.expected),
        "fp": result.fp,
        "fp_labeled": len(result.must_not),
        "fp_labeled_repeated": len(result.must_not_repeated),
        "repeated": len(result.repeated),
        "fn": len(result.missing),
        "recall": _ratio(len(tp), len(expected)),
        "precision": _ratio(len(tp), len(tp) + len(fps)),
    }


def _skipped_by_reason(skipped: Mapping[str, SkipReason] | None) -> dict[str, int]:
    """Ficheros omitidos por motivo (023 M1): `budget`, `too_large`, `ignored`, `failed`.

    Se cuentan los ficheros, no los lotes: el presupuesto corta antes de agrupar,
    asi que una omision de `budget` es exactamente lo que el recall pierde.
    """
    counts: dict[str, int] = {}
    for reason in (skipped or {}).values():
        counts[str(reason)] = counts.get(str(reason), 0) + 1
    return counts


def _cache_report(prompt: int, cached: int | None) -> dict[str, float | int | None]:
    """Uso de la cache del proveedor: `cached_tokens / prompt_tokens` (024 §5.4).

    `ratio` es `None` cuando el proveedor no reporta (`cached` es `None`) **o**
    cuando no hubo prompt: «no medido» no es 0. El ratio se redondea a cuatro
    decimales para que el baseline sea comparable byte a byte.
    """
    ratio = None
    if cached is not None and prompt > 0:
        ratio = round(cached / prompt, 4)
    return {"cached": cached, "ratio": ratio}


def cache_by_batch(
    recording: Recording | None,
) -> dict[str, dict[str, float | int | None]]:
    """Uso de la cache por lote, leido de la grabacion (024 §5.4, criterio 7).

    Solo se puede agrupar con `order`: una grabacion heredada no dice a que lote
    pertenece cada llamada y no se le inventa (023 E0e). Los turnos sin lote (el
    verificador) no se agrupan. Un lote donde **algun** turno no reporta cache
    queda con `cached=None`: parcial no es medido.
    """
    if recording is None or recording.order is None:
        return {}
    batched = [call for call in recording.order if call.batch_index is not None]
    # Con varias personas (configuración `grafo`), el lote 0 de una no es el de
    # otra: la clave lleva el rol. Con una sola, la de siempre.
    by_role = len({call.role for call in batched}) > 1
    prompts: dict[tuple[str, int], int] = {}
    cached: dict[tuple[str, int], int | None] = {}
    for call in batched:
        assert call.batch_index is not None
        index = (call.role if by_role else "", call.batch_index)
        prompts[index] = prompts.get(index, 0) + call.prompt_tokens
        previous = cached.get(index, 0)
        if previous is None or call.cached_tokens is None:
            cached[index] = None
        else:
            cached[index] = previous + call.cached_tokens
    return {
        (f"{role}/{batch}" if role else str(batch)): _cache_report(
            prompts[(role, batch)], cached.get((role, batch))
        )
        for role, batch in sorted(prompts)
    }


def to_json(report: Report) -> str:
    """Serializa el informe de forma **determinista** (E6): claves ordenadas, 4 decimales.

    Dos corridas del mismo caso dan el mismo texto byte a byte, de modo que el
    baseline congelado en `expected_report.json` se puede comparar con un `==`.
    """
    return json.dumps(asdict(report), sort_keys=True, ensure_ascii=False, indent=2) + "\n"


def _subset(label_id: str, case: Case) -> str:
    for label in case.expected:
        if label.id == label_id:
            return label.subset
    return SUBSET_TOOLING


def _fps(result: MatchResult, case: Case) -> list[tuple[str, str, Finding]]:
    """Falsos positivos: `(id, subset, hallazgo)`. Un no etiquetado es `fp` (E5).

    Los `must_not_report` traen su subset (por defecto `correctness`), tambien
    cuando se repiten; un hallazgo sin etiqueta no puede declararse tooling, asi
    que cuenta como global. Un repetido de un `expected` no esta aqui (092 D1).
    """
    subsets = {label.id: label.subset for label in case.must_not_report}
    labeled = [
        (label_id, subsets.get(label_id, "correctness"), finding)
        for label_id, finding in (*result.must_not.items(), *result.must_not_repeated)
    ]
    unknown = [(finding.id, "correctness", finding) for finding in result.unmatched]
    return labeled + unknown


def _inverted(expected: Sequence[Label], matched: Mapping[str, Finding]) -> list[str]:
    """`expected` casados cuyo `must_mention` no se cumple (E16).

    Cuenta el hecho «descrito al reves» sin castigarlo: sigue siendo un `tp` y no
    mueve precision ni recall.
    """
    by_id = {label.id: label for label in expected}
    inverted: list[str] = []
    for label_id, finding in matched.items():
        label = by_id.get(label_id)
        if label is None or not label.must_mention:
            continue
        text = normalize(f"{finding.title} {finding.why_it_matters}")
        if not all(normalize(fragment) in text for fragment in label.must_mention):
            inverted.append(label_id)
    return inverted


def _recall_by_subset(case: Case, matched: Mapping[str, Finding]) -> dict[str, float]:
    """Recall por `subset` (incluye `tooling`, que se reporta aparte; E14)."""
    totals: dict[str, int] = {}
    hits: dict[str, int] = {}
    for label in case.expected:
        totals[label.subset] = totals.get(label.subset, 0) + 1
        if label.id in matched:
            hits[label.subset] = hits.get(label.subset, 0) + 1
    return {subset: _ratio(hits.get(subset, 0), total) for subset, total in sorted(totals.items())}


def _severity_accuracy(case: Case, matched: Mapping[str, Finding], tp: int) -> float | None:
    """Casados con la severidad del `expected` / `tp` (spec §5.4)."""
    by_id = {label.id: label for label in case.expected}
    correct = sum(
        1
        for label_id, finding in matched.items()
        if by_id[label_id].severity is not None
        and str(finding.severity) == by_id[label_id].severity
    )
    return _ratio(correct, tp)


def _cost(tokens: int | None, tp: int) -> float | None:
    """Coste por hallazgo verificado en tokens: `None` si no hay `tp` o no hay gasto."""
    if tokens is None or tp == 0:
        return None
    return round(tokens / tp, 4)


def _ratio(numerator: int, denominator: int) -> float | None:
    """Cociente redondeado a 4 decimales; `None` si el denominador es 0."""
    if denominator == 0:
        return None
    return round(numerator / denominator, 4)


class Verdict(StrEnum):
    """Resultado de comparar una corrida con el baseline (E6 de la spec)."""

    MEJORA = "mejora"
    EMPEORA = "empeora"
    NO_CONCLUYENTE = "no concluyente"


class _Trend(StrEnum):
    """Sentido del cambio de una metrica entre baseline y corrida."""

    MEJOR = "mejor"
    IGUAL = "igual"
    PEOR = "peor"
    DESCONOCIDO = "desconocido"


# Metricas donde subir es mejorar (spec §5.4). `fp_p0_p1` va aparte: menor es mejor.
_METRICS_HIGHER_BETTER = ("precision", "recall", "coverage")


def criterion_mismatch(current: Report, baseline: Report) -> str:
    """Por qué dos informes no se pueden comparar, o vacío si se puede (092 D6)."""
    if current.criterion == baseline.criterion:
        return ""
    return (
        "se midieron con criterios distintos "
        f"(versión {current.criterion} frente a {baseline.criterion})"
    )


def compare(current: Report, baseline: Report) -> Verdict:
    """Dominancia entre una corrida y el baseline (E6), sin poder hacer trampa.

    **Mejora** solo si ninguna metrica empeora (precision, recall y cobertura no
    bajan; los falsos `P0`/`P1` no suben) y al menos una mejora estrictamente.
    **Empeora** solo si ninguna mejora y al menos una empeora. El resto es **no
    concluyente**: subir el recall publicando ruido cae aqui, no en «mejora».
    Una metrica sin medir (`None`, p. ej. `coverage`) no cuenta como caida (E11).
    Dos informes de criterios distintos son no concluyentes: sus cifras no miden lo
    mismo (092 D6), y el motivo lo da `criterion_mismatch`. `repeated` no entra en
    el veredicto (092 D7).
    """
    if criterion_mismatch(current, baseline):
        return Verdict.NO_CONCLUYENTE
    trends = [
        _trend(baseline.metrics.get(name), current.metrics.get(name), higher_better=True)
        for name in _METRICS_HIGHER_BETTER
    ]
    trends.append(
        _trend(
            baseline.counts.get("fp_p0_p1"),
            current.counts.get("fp_p0_p1"),
            higher_better=False,
        )
    )
    if all(trend is not _Trend.PEOR for trend in trends) and any(
        trend is _Trend.MEJOR for trend in trends
    ):
        return Verdict.MEJORA
    if all(trend is not _Trend.MEJOR for trend in trends) and any(
        trend is _Trend.PEOR for trend in trends
    ):
        return Verdict.EMPEORA
    return Verdict.NO_CONCLUYENTE


def _trend(baseline: float | None, current: float | None, *, higher_better: bool) -> _Trend:
    """Compara una metrica. Un valor ausente en cualquiera de los dos es desconocido."""
    if baseline is None or current is None:
        return _Trend.DESCONOCIDO
    if current == baseline:
        return _Trend.IGUAL
    improves = current > baseline if higher_better else current < baseline
    return _Trend.MEJOR if improves else _Trend.PEOR


# ---------------------------------------------------------------------------
# Replay: puerto LLM con respuestas grabadas y fingerprint (E6).
# ---------------------------------------------------------------------------

# Lo que un caso mide cambia si cambia el prompt (rol + tope de hallazgos), el
# contrato de salida estructurada (`json_mode`, `response_schema`), el diff o el
# scope. El fingerprint los cubre: una grabacion vieja con un prompt o un esquema
# nuevos aborta en vez de medir el pasado en silencio (E4 de la spec).
_FINGERPRINT_VERSION = 2


def prompt_fingerprint(
    *,
    role: str,
    system: str,
    prompt: str,
    max_tokens: int,
    json_mode: JsonMode | None = None,
    response_schema: dict[str, Any] | None = None,
) -> str:
    """Huella estable de una llamada de un rol: rol + system + prompt + `max_tokens`
    + el contrato de salida (`json_mode` y `response_schema` canonico).

    El rol forma parte del fingerprint porque dos roles con el mismo diff y tope
    de hallazgos generan el mismo prompt (E4 de la spec): sin el, regrabar un rol
    invalidaria los demas o pasaria por valido sin serlo. El esquema entra porque
    cambiarlo cambia lo que el modelo devolveria: replay de la respuesta vieja
    mediria el pasado. El recorte (`capped_from`) no entra: la huella es el
    `max_tokens` que pidio el llamador, y una grabacion anterior tiene que seguir
    casando.
    """
    schema = json.dumps(response_schema, sort_keys=True) if response_schema is not None else ""
    mode = json_mode or ""
    digest = hashlib.sha256()
    for part in (_FINGERPRINT_VERSION, role, system, prompt, max_tokens, mode, schema):
        digest.update(str(part).encode("utf-8"))
        digest.update(b"\x00")
    return f"sha256:{digest.hexdigest()}"


def case_fingerprint(case: Case) -> str:
    """Huella del caso: diff + scope. Un caso distinto no casa la grabacion."""
    digest = hashlib.sha256()
    digest.update(case.name.encode("utf-8"))
    digest.update(b"\x00")
    digest.update(case.diff.encode("utf-8"))
    digest.update(b"\x00")
    digest.update(json.dumps(case.scope, sort_keys=True).encode("utf-8"))
    return f"sha256:{digest.hexdigest()}"


def fixture_reader_factory(
    case: Case, *, denylist: tuple[str, ...] = DEFAULT_CONTEXT_DENYLIST
) -> ReviewerReaderFactory | None:
    """Fabrica de lectura determinista sobre los fixtures del caso (014 H10).

    Con `fixtures/head` (y, si el caso lo trae, `fixtures/base`) devuelve un lector
    que sirve exactamente esos bytes turno a turno: el *replay* reproduce el
    *fingerprint* de cada turno (ADR-0017). Sin fixtures, `None`: el caso solo se
    puede correr en el camino de 008 (una llamada por lote).

    `denylist` es lo que el lector se niega a servir. El grafo de producción pasa
    el del perfil, como el worker (`context_denylist`).
    """
    if case.fixtures is None:
        return None

    def factory(repo: str, head_sha: str, base_sha: str, diff: str = "") -> FixtureContextReader:
        del repo, head_sha, base_sha, diff
        return FixtureContextReader(
            case.fixtures,
            base_root=case.base_fixtures,
            denylist=denylist,
        )

    return factory


def fixture_verifier(case: Case, llm: LlmPort) -> LlmVerifier:
    """Verificador L2 sobre los fixtures del caso (009 / 014 RH11).

    Es el escenario de **produccion**: con verificador, el nodo `verify` corre
    entre `merge` y `policy` y un hallazgo `REFUTED` sale `DROP` (no se publica).
    Usa el mismo lector determinista que el revisor, de modo que la comparacion
    con la base (`ref="base"`) y los ficheros del diff estan disponibles.
    """
    limits = ContextLimits(max_calls=8, max_bytes=60_000)

    def open_reader(repo: str, head_sha: str, base_sha: str, diff: str) -> FixtureContextReader:
        del repo, head_sha, base_sha, diff
        return FixtureContextReader(
            case.fixtures,
            base_root=case.base_fixtures,
            denylist=DEFAULT_CONTEXT_DENYLIST,
        )

    return LlmVerifier(llm, open_reader=open_reader, limits=limits)


@dataclass(frozen=True)
class RecordedCall:
    """Una llamada grabada con su sitio en la corrida (E0e de 023).

    El fingerprint no basta como clave: dos llamadas pueden compartir prompt
    (dos turnos con el mismo texto, un reintento) y antes se colapsaban en el
    `dict`. `call_id` las distingue y `seq` fija el orden global; `batch_index` y
    `turn` dicen a que lote y a que turno del bucle pertenece.
    """

    seq: int
    call_id: int
    fingerprint: str
    role: str
    batch_index: int | None
    turn: int | None
    text: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    reasoning_tokens: int = 0
    cached_tokens: int | None = None
    finish_reason: str = ""
    # `max_tokens` pedido cuando el techo recorto la salida. `None` no se
    # serializa: una grabacion sin recorte no gana la clave y no cambia de bytes.
    capped_from: int | None = None
    # Un intento que **fallo** tambien ocupa su sitio: sin el, el replay se salta
    # una llamada que en vivo ocurrio y aborta por fingerprint (T0c). Se guarda
    # el tipo y el mensaje, y `ReplayLlm` levanta el mismo error.
    error: str = ""

    def entry(self) -> dict[str, Any]:
        """La respuesta en el formato del indice heredado (`calls`)."""
        payload = {
            "role": self.role,
            "text": self.text,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "reasoning_tokens": self.reasoning_tokens,
            "cached_tokens": self.cached_tokens,
            "finish_reason": self.finish_reason,
            "error": self.error,
        }
        if self.capped_from is not None:
            payload["capped_from"] = self.capped_from
        return payload

    def to_json(self) -> dict[str, Any]:
        return {
            "seq": self.seq,
            "call_id": self.call_id,
            "fingerprint": self.fingerprint,
            "batch_index": self.batch_index,
            "turn": self.turn,
            **self.entry(),
        }


@dataclass
class Recording:
    """Respuestas grabadas de un caso, con su orden (E0e de 023).

    `order` es la verdad: la lista de llamadas en el orden en que ocurrieron.
    `calls` es un indice por fingerprint (la primera ocurrencia de cada prompt)
    que conserva a los consumidores que solo necesitan saber que se grabo y con
    que rol. Una grabacion anterior a E0e no trae `order`: se puede reproducir
    por fingerprint, pero **no** se puede medir por lote y no se le inventa uno.
    """

    case: str
    case_fingerprint: str
    calls: dict[str, dict[str, Any]]
    order: list[RecordedCall] | None = field(default_factory=list)
    # Configuración con la que se grabó (088 AF4). Una grabación anterior no la
    # declara: es de `correctness`, la única que había.
    config: str = CONFIG_CORRECTNESS

    @property
    def measurable_by_batch(self) -> bool:
        """¿La grabacion declara lote y turno de cada llamada?"""
        return self.order is not None

    @classmethod
    def load(cls, path: str | Path) -> Recording:
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Recording:
        """La grabacion ya leida: de un fichero o de una candidata en Postgres (083)."""
        raw_order = data.get("order")
        config = str(data.get("config") or CONFIG_CORRECTNESS)
        if raw_order is None:
            return cls(
                case=str(data["case"]),
                case_fingerprint=str(data["case_fingerprint"]),
                calls={str(key): dict(value) for key, value in data.get("calls", {}).items()},
                order=None,
                config=config,
            )
        recorded = [_recorded_call(raw) for raw in raw_order]
        calls: dict[str, dict[str, Any]] = {}
        for call in recorded:
            calls.setdefault(call.fingerprint, call.entry())
        return cls(
            case=str(data["case"]),
            case_fingerprint=str(data["case_fingerprint"]),
            calls=calls,
            order=recorded,
            config=config,
        )

    def dump(self) -> str:
        # `order` manda; `calls` se deriva de el para que el indice no discrepe.
        payload: dict[str, Any] = {
            "case": self.case,
            "case_fingerprint": self.case_fingerprint,
            "calls": self.calls,
        }
        # Solo se escribe si no es la de siempre: una grabación de `correctness`
        # no cambia de bytes.
        if self.config != CONFIG_CORRECTNESS:
            payload["config"] = self.config
        if self.order is not None:
            index: dict[str, int] = {}
            for call in self.order:
                index.setdefault(call.fingerprint, call.call_id)
            payload["calls"] = index
            payload["order"] = [call.to_json() for call in self.order]
        return json.dumps(payload, sort_keys=True, ensure_ascii=False, indent=2) + "\n"


def _recorded_call(raw: Mapping[str, Any]) -> RecordedCall:
    return RecordedCall(
        seq=int(raw.get("seq", 0)),
        call_id=int(raw.get("call_id", 0)),
        fingerprint=str(raw.get("fingerprint", "")),
        role=str(raw.get("role", "")),
        batch_index=None if raw.get("batch_index") is None else int(raw["batch_index"]),
        turn=None if raw.get("turn") is None else int(raw["turn"]),
        text=str(raw.get("text", "")),
        prompt_tokens=int(raw.get("prompt_tokens", 0)),
        completion_tokens=int(raw.get("completion_tokens", 0)),
        reasoning_tokens=int(raw.get("reasoning_tokens", 0)),
        cached_tokens=(int(raw["cached_tokens"]) if raw.get("cached_tokens") is not None else None),
        finish_reason=str(raw.get("finish_reason", "")),
        error=str(raw.get("error", "")),
        capped_from=(int(raw["capped_from"]) if raw.get("capped_from") is not None else None),
    )


@dataclass
class Usage:
    """Gasto real de una corrida, desglosado por concepto (023 M1, 024 E9).

    El proveedor reporta el `usage` por llamada y nadie lo suma: el informe solo
    tenia el total. `reasoning` va **dentro** de `completion` en el proveedor y se
    cuenta aparte porque es lo que se paga dos veces al reenviar contexto
    (espec 023 §1). `cached` es el prefijo que el proveedor sirvio de su cache y
    queda en `None` si **alguna** llamada no lo reporto: sumar las que si lo
    hicieron daria un numero incompleto con aspecto de medido (024 E3).
    """

    prompt: int = 0
    completion: int = 0
    reasoning: int = 0
    cached: int | None = None
    unmeasured_cache: bool = False
    # Llamadas al modelo (088 AF8): el coste por rol son llamadas y tokens.
    calls: int = 0

    @property
    def total(self) -> int:
        return self.prompt + self.completion

    def add(self, reply: LlmReply) -> None:
        self.calls += 1
        self.prompt += reply.prompt_tokens
        self.completion += reply.completion_tokens
        self.reasoning += reply.reasoning_tokens
        if reply.cached_tokens is None:
            self.unmeasured_cache = True
        else:
            self.cached = (self.cached or 0) + reply.cached_tokens

    def merge(self, other: Usage) -> None:
        """Suma el gasto de otro puerto: el de cada rol, en el grafo entero."""
        self.calls += other.calls
        self.prompt += other.prompt
        self.completion += other.completion
        self.reasoning += other.reasoning
        if other.unmeasured_cache:
            self.unmeasured_cache = True
        if other.cached is not None:
            self.cached = (self.cached or 0) + other.cached

    def as_dict(self) -> dict[str, int | None]:
        return {
            "prompt": self.prompt,
            "completion": self.completion,
            "reasoning": self.reasoning,
            "cached": None if self.unmeasured_cache else self.cached,
        }


class ReplayLlm:
    """`LlmPort` de *replay*: devuelve las respuestas grabadas y aborta si no casan.

    Es el mismo puerto que el modelo real (E7 de la spec): lo unico que cambia
    entre *replay* y real es esta clase. Se construye **para un rol** (el `name`
    de la persona), de modo que cada uno tiene sus propias respuestas grabadas y
    regrabar un rol no invalida los demas. Cada llamada se comprueba contra el
    fingerprint del prompt (que incluye el rol) y del caso; un prompt cambiado o
    un caso distinto lanza `FingerprintMismatch` en vez de devolver una respuesta
    ajena.
    """

    def __init__(self, recording: Recording, case: Case, *, role: str) -> None:
        self._recording = recording
        self._role = role
        self._used: set[str] = set()
        # Con `order`, cada llamada grabada se sirve una vez y en su orden: dos
        # turnos con el mismo prompt dejan de confundirse (E0e).
        self._pending: dict[str, deque[RecordedCall]] = {}
        for call in recording.order or ():
            if call.role == role:
                self._pending.setdefault(call.fingerprint, deque()).append(call)
        # Tokens de las respuestas servidas: es el gasto del run (E13). El `usage`
        # real lo reporta el proveedor y viaja en la grabacion; en replay se suma.
        self.total_tokens = 0
        self.usage = Usage()
        current = case_fingerprint(case)
        if recording.case_fingerprint != current:
            raise FingerprintMismatch(
                f"el caso no casa la grabacion: {recording.case_fingerprint} != {current}; "
                f"regraba con `make eval RECORD=1`"
            )

    def complete(
        self,
        *,
        system: str,
        prompt: str,
        max_tokens: int,
        json_mode: JsonMode | None = None,
        response_schema: dict[str, Any] | None = None,
        on_reasoning: Callable[[str], None] | None = None,
    ) -> LlmReply:
        # Una respuesta grabada no trae razonamiento: no hay nada que escuchar.
        del on_reasoning
        fingerprint = prompt_fingerprint(
            role=self._role,
            system=system,
            prompt=prompt,
            max_tokens=max_tokens,
            json_mode=json_mode,
            response_schema=response_schema,
        )
        entry = self._next_entry(fingerprint)
        reproducido = str(entry.get("error") or "")
        if reproducido:
            # El intento fallo en vivo y la grabacion lo conserva: se levanta el
            # mismo tipo de error para que el reintento del lote ocurra igual.
            # El recorte viaja en la entrada, no en el mensaje: una grabacion
            # vieja no tiene la clave y el error sale sin `capped_from`.
            raw_cap = entry.get("capped_from")
            raise _recorded_error(
                reproducido,
                capped_from=int(raw_cap) if raw_cap is not None else None,
            )
        reply = LlmReply(
            text=str(entry["text"]),
            prompt_tokens=int(entry.get("prompt_tokens", 0)),
            completion_tokens=int(entry.get("completion_tokens", 0)),
            reasoning_tokens=int(entry.get("reasoning_tokens", 0)),
            cached_tokens=(
                int(entry["cached_tokens"]) if entry.get("cached_tokens") is not None else None
            ),
            finish_reason=str(entry.get("finish_reason", "")),
            capped_from=(
                int(entry["capped_from"]) if entry.get("capped_from") is not None else None
            ),
        )
        self.total_tokens += reply.total_tokens
        self.usage.add(reply)
        return reply

    def _next_entry(self, fingerprint: str) -> Mapping[str, Any]:
        """La siguiente respuesta para ese prompt, o aborto si la grabacion no llega."""
        if self._recording.order is not None:
            queue = self._pending.get(fingerprint)
            if not queue:
                if fingerprint in self._recording.calls:
                    raise FingerprintMismatch(
                        f"el fingerprint {fingerprint} ya se consumio: la grabacion no "
                        f"cubre estos turnos; regraba con `make eval RECORD=1`"
                    )
                raise FingerprintMismatch(
                    f"el prompt del rol {self._role!r} no casa la grabacion "
                    f"(fingerprint {fingerprint}); regraba con `make eval RECORD=1`"
                )
            return queue.popleft().entry()
        entry = self._recording.calls.get(fingerprint)
        if entry is None:
            raise FingerprintMismatch(
                f"el prompt del rol {self._role!r} no casa la grabacion "
                f"(fingerprint {fingerprint}); regraba con `make eval RECORD=1`"
            )
        if fingerprint in self._used:
            raise FingerprintMismatch(
                f"el fingerprint {fingerprint} ya se consumio: la grabacion no cubre "
                f"esta llamada; regraba con `make eval RECORD=1`"
            )
        self._used.add(fingerprint)
        return entry


def record_call(
    recording: Recording,
    *,
    role: str,
    system: str,
    prompt: str,
    max_tokens: int,
    reply: LlmReply | None,
    json_mode: JsonMode | None = None,
    response_schema: dict[str, Any] | None = None,
    batch_index: int | None = None,
    turn: int | None = None,
    error: BaseException | None = None,
) -> str:
    """Guarda una llamada real en `recording` con su sitio en la corrida.

    Devuelve la huella del prompt. Lo usa `make eval RECORD=1` (E7): graba cada
    llamada a medida que ocurre, por rol, para que regrabar un rol no invalide
    los demas. `batch_index`/`turn` los aporta el `BatchTracker`; sin el (p. ej.
    el verificador) quedan `None`, que es «no se», no un cero. Una grabacion
    cargada de un fichero sin `order` no se puede ampliar: su orden no existe.

    Un intento que **fallo** tambien se graba (`error`): si no, el *replay* se
    salta una llamada que en vivo consumio un turno y aborta por fingerprint, con
    lo que la corrida entera se vuelve irreproducible (023 T0c).
    """
    fingerprint = prompt_fingerprint(
        role=role,
        system=system,
        prompt=prompt,
        max_tokens=max_tokens,
        json_mode=json_mode,
        response_schema=response_schema,
    )
    registro = f"{type(error).__name__}: {error}" if error is not None else ""
    capped_from = None if reply is None else reply.capped_from
    if capped_from is None and isinstance(error, LlmTruncatedError):
        capped_from = error.capped_from
    entry = {
        "role": role,
        "text": "" if reply is None else reply.text,
        "prompt_tokens": 0 if reply is None else reply.prompt_tokens,
        "completion_tokens": 0 if reply is None else reply.completion_tokens,
        "reasoning_tokens": 0 if reply is None else reply.reasoning_tokens,
        "cached_tokens": None if reply is None else reply.cached_tokens,
        "finish_reason": "" if reply is None else reply.finish_reason,
        "error": registro,
    }
    if capped_from is not None:
        entry["capped_from"] = capped_from
    # El indice conserva la primera ocurrencia del prompt; las repeticiones viven
    # en `order`, que es la verdad (E0e).
    if recording.order is None:
        raise ValueError(
            "la grabacion se cargo de un fichero sin `order`: no se puede ampliar "
            "sin inventar el orden de lo ya grabado; empieza una grabacion nueva"
        )
    # En el grafo de producción las personas graban a la vez (088 AF4): el id y
    # el sitio en `order` se toman juntos.
    with _RECORD_LOCK:
        _append_call(recording, fingerprint, entry, role, batch_index, turn, registro, capped_from)
    return fingerprint


_RECORD_LOCK = threading.Lock()


def _append_call(
    recording: Recording,
    fingerprint: str,
    entry: dict[str, Any],
    role: str,
    batch_index: int | None,
    turn: int | None,
    registro: str,
    capped_from: int | None,
) -> None:
    assert recording.order is not None  # lo comprueba `record_call`
    recording.calls.setdefault(fingerprint, entry)
    call_id = len(recording.order)
    recording.order.append(
        RecordedCall(
            seq=call_id + 1,
            call_id=call_id,
            fingerprint=fingerprint,
            role=role,
            batch_index=batch_index,
            turn=turn,
            text=entry["text"],
            prompt_tokens=entry["prompt_tokens"],
            completion_tokens=entry["completion_tokens"],
            reasoning_tokens=entry["reasoning_tokens"],
            cached_tokens=entry["cached_tokens"],
            finish_reason=entry["finish_reason"],
            error=registro,
            capped_from=capped_from,
        )
    )


_ERRORS: dict[str, type[LlmError]] = {
    "LlmError": LlmError,
    "LlmTransientError": LlmTransientError,
    "LlmTruncatedError": LlmTruncatedError,
    "LlmContextWindowError": LlmContextWindowError,
    "FingerprintMismatch": FingerprintMismatch,
}


def _recorded_error(raw: str, *, capped_from: int | None = None) -> LlmError:
    """El error de una llamada grabada, reconstruido por su tipo."""
    name, _, message = raw.partition(": ")
    kind = _ERRORS.get(name, LlmError)
    text = message or raw
    if kind is LlmTruncatedError:
        return LlmTruncatedError(text, capped_from=capped_from)
    return kind(text)


def fingerprints_by_role(recording: Recording) -> dict[str, str]:
    """Huellas de los prompts grabados, por rol, para el informe.

    Un rol con varias llamadas las une con `,` (ordenadas): el informe declara de
    que grabacion salio cada respuesta, de modo que un cambio de prompt se ve como
    un diff en el baseline congelado.
    """
    result: dict[str, list[str]] = {}
    for fingerprint, entry in recording.calls.items():
        result.setdefault(str(entry.get("role", "")), []).append(fingerprint)
    return {role: ",".join(sorted(values)) for role, values in sorted(result.items())}


@dataclass
class BatchTracker:
    """Etiqueta cada llamada grabada con su lote y su turno (E0e de 023).

    Es un `ReasoningSink`: el revisor ya emite un `start` por lote antes de cada
    intento (el mismo evento que consume el panel), asi que el lote no se
    adivina ni se deduce del prompt. Los turnos del bucle se cuentan desde ese
    `start`; un reintento del lote vuelve a emitirlo y reinicia el turno.
    """

    batch_index: int | None = None
    turn: int = 0

    def emit(self, review_key: str, event: ReasoningEvent) -> None:
        del review_key
        if event.kind != "start":
            return
        self.batch_index = event.batch - 1
        self.turn = 0

    def take(self) -> tuple[int | None, int | None]:
        """Lote y turno de la llamada que empieza; avanza el turno."""
        if self.batch_index is None:
            return None, None
        turn = self.turn
        self.turn += 1
        return self.batch_index, turn


class RecordingLlm:
    """`LlmPort` que envuelve al modelo real y graba cada respuesta (E7).

    Es el puerto de `make eval RECORD=1`: delega en el modelo real y guarda la
    respuesta bajo el fingerprint del prompt, de modo que la corrida en *replay*
    reproduzca exactamente lo mismo. `total_tokens` acumula el gasto del run.
    """

    def __init__(
        self,
        inner: LlmPort,
        recording: Recording,
        *,
        role: str,
        tracker: BatchTracker | None = None,
    ) -> None:
        self._inner = inner
        self._recording = recording
        self._role = role
        # El mismo tracker que escucha el `start` del lote etiqueta la grabacion
        # (E0e); se expone para que `run_case` no tenga que recibirlo aparte.
        self.tracker = tracker
        self.total_tokens = 0
        self.usage = Usage()

    def complete(
        self,
        *,
        system: str,
        prompt: str,
        max_tokens: int,
        json_mode: JsonMode | None = None,
        response_schema: dict[str, Any] | None = None,
        on_reasoning: Callable[[str], None] | None = None,
    ) -> LlmReply:
        # Solo se pasa si alguien escucha (021 R2): un puerto que no razona no tiene
        # por que aceptarlo.
        extra = {"on_reasoning": on_reasoning} if on_reasoning is not None else {}
        try:
            reply = self._inner.complete(
                system=system,
                prompt=prompt,
                max_tokens=max_tokens,
                json_mode=json_mode,
                response_schema=response_schema,
                **extra,
            )
        except LlmError as exc:
            # El turno fallido ocupa su sitio en la grabacion: sin su entrada, el
            # replay se salta la llamada y aborta por fingerprint (T0c).
            batch_index, turn = self.tracker.take() if self.tracker is not None else (None, None)
            record_call(
                self._recording,
                role=self._role,
                system=system,
                prompt=prompt,
                max_tokens=max_tokens,
                reply=None,
                json_mode=json_mode,
                response_schema=response_schema,
                batch_index=batch_index,
                turn=turn,
                error=exc,
            )
            raise
        batch_index, turn = self.tracker.take() if self.tracker is not None else (None, None)
        record_call(
            self._recording,
            role=self._role,
            system=system,
            prompt=prompt,
            max_tokens=max_tokens,
            reply=reply,
            json_mode=json_mode,
            response_schema=response_schema,
            batch_index=batch_index,
            turn=turn,
        )
        self.total_tokens += reply.total_tokens
        self.usage.add(reply)
        return reply


class UsageMeter:
    """Envuelve un `LlmPort` y acumula el gasto real de cada respuesta (023 M1).

    Lo usa `make eval LIVE=1`, que no graba nada y aun asi necesita el desglose de
    *prompt*/*completion*/razonamiento: el puerto del proveedor devuelve el `usage`
    por llamada y no acumula. Delega todo lo demas en el puerto envuelto.
    """

    def __init__(self, inner: LlmPort) -> None:
        self._inner = inner
        self.total_tokens = 0
        self.usage = Usage()

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)

    def complete(self, **kwargs: Any) -> LlmReply:
        reply = self._inner.complete(**kwargs)
        self.total_tokens += reply.total_tokens
        self.usage.add(reply)
        return reply


def require_config(recording: Recording, expected: str, *, name: str = "") -> None:
    """La grabación es de la configuración que se mide, o la medida no vale (088 AF4).

    Una grabación de `correctness` no tiene las llamadas del orquestador ni de
    las demás personas, y una de `grafo` no casa el prompt de un revisor solo.
    Se dice antes de la primera llamada, con el motivo, en vez de abortar por
    fingerprint a mitad del grafo.
    """
    if recording.config == expected:
        return
    which = f"la grabación {name}" if name else "la grabación"
    command = "make eval-completa" if expected == CONFIG_COMPLETA else "make eval RECORD=1"
    raise FingerprintMismatch(
        f"{which} es de la configuración {recording.config!r} y la medida es "
        f"{expected!r}: graba una propia con `{command}`"
    )


class CaseModels:
    """Los modelos del grafo en una medida: cada rol con su puerto envuelto (088 AF3).

    Cumple `review_assembly.RoleModels`. `models` dice qué rol tiene modelo (el
    registro de los diales) y `wrap` da el puerto de un rol: *replay*, grabación
    o en vivo. El puerto de cada rol se crea una vez y se guarda, para sumar su
    gasto al final. El registro de producción cachea por modelo y el puerto no
    sabe su rol; aquí cada rol tiene el suyo, y la grabación sabe quién llamó.
    """

    def __init__(self, models: Mapping[str, str | None], wrap: Callable[[str], LlmPort]) -> None:
        self._models = {role: model for role, model in models.items() if model}
        self._wrap = wrap
        self._lock = threading.Lock()
        self.ports: dict[str, LlmPort] = {}

    @classmethod
    def replay(
        cls, models: Mapping[str, str | None], recording: Recording, case: Case
    ) -> CaseModels:
        return cls(models, lambda role: ReplayLlm(recording, case, role=role))

    @classmethod
    def recording(
        cls,
        models: Mapping[str, str | None],
        recording: Recording,
        inner: Callable[[str], LlmPort],
    ) -> CaseModels:
        return cls(
            models,
            lambda role: RecordingLlm(inner(role), recording, role=role, tracker=BatchTracker()),
        )

    @classmethod
    def mixed(
        cls,
        models: Mapping[str, str | None],
        recording: Recording,
        case: Case,
        live: Callable[[str], LlmPort],
        *,
        live_roles: Collection[str],
    ) -> CaseModels:
        """Unos roles en vivo y el resto en *replay* (088, gancho del examen).

        El examen (AF20) pone en vivo el nodo que se mide; lo que tiene delante
        se reproduce. Aquí solo se elige el puerto: no hay *k* pasadas ni
        veredicto con ruido.
        """
        vivos = frozenset(live_roles)

        def wrap(role: str) -> LlmPort:
            if role in vivos:
                return live(role)
            return ReplayLlm(recording, case, role=role)

        return cls(models, wrap)

    @property
    def roles(self) -> Mapping[str, str]:
        return dict(self._models)

    def model_for(self, role: str) -> str | None:
        return self._models.get(role)

    def port_for(self, role: str) -> LlmPort | None:
        if role not in self._models:
            return None
        with self._lock:
            port = self.ports.get(role)
            if port is None:
                port = self._wrap(role)
                self.ports[role] = port
            return port

    def usage(self) -> Usage:
        total = Usage()
        for port in self.ports.values():
            usage = getattr(port, "usage", None)
            if isinstance(usage, Usage):
                total.merge(usage)
        return total

    def usage_by_role(self) -> dict[str, dict[str, int | None]]:
        """Gasto de cada rol que llamó al modelo. Un rol que no llamó no sale."""
        found: dict[str, dict[str, int | None]] = {}
        for role, port in sorted(self.ports.items()):
            usage = getattr(port, "usage", None)
            if isinstance(usage, Usage) and usage.total:
                found[role] = {**usage.as_dict(), "calls": usage.calls}
        return found


# ---------------------------------------------------------------------------
# Grabación completa (088 AF12): un modo del harness, no del producto.
# ---------------------------------------------------------------------------

# Sin tope de candidatos del verificador: el corte de `_admit`
# no deja fuera a nadie.
COMPLETA_SIN_TOPE = sys.maxsize
# Lo que la grabación completa pone en lugar de la respuesta de `depth` y de
# `select`. La respuesta real queda grabada; el grafo sigue con esta.
COMPLETA_DEPTH = json.dumps({"depth": "full", "reason": "grabación completa"})
COMPLETA_SELECT = json.dumps(
    {"reviewers": [{"role": role, "reason": ""} for role in PERSONA_ROLES if role != "arch"]},
    ensure_ascii=False,
)


def orchestrator_step(system: str, prompt: str) -> str | None:
    """Paso del orquestador de una llamada (`depth`, `intent` o `select`), por su contrato.

    Cada paso pega su contrato de salida en el prompt (`orchestrator._CONTRACTS`):
    es la única marca del paso que viaja en la llamada.
    """
    text = f"{system}\n{prompt}"
    for step, contract in ORCHESTRATOR_CONTRACTS.items():
        if contract in text:
            return step
    return None


class CompleteOrchestrator:
    """Orquestador de la grabación completa (088 D2, AF12).

    Envuelve al puerto del orquestador ya grabado o en *replay*: la llamada sale
    igual y su respuesta real se graba (o se reproduce) tal cual. Lo que recibe
    el grafo cambia en dos pasos. `depth` sale `full`, para que corran `intent` y
    `select` y no se acorte el roster. `select` propone todas las personas, y
    `orchestrator.roster` deja las que admite la puerta (más `correctness` y las
    que dependen de su dato, si lo hay): todas las que el grafo podría despachar.
    `intent` no cambia.
    """

    def __init__(self, inner: LlmPort) -> None:
        self._inner = inner

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)

    def complete(self, **kwargs: Any) -> LlmReply:
        reply = self._inner.complete(**kwargs)
        step = orchestrator_step(str(kwargs.get("system", "")), str(kwargs.get("prompt", "")))
        if step == "depth":
            return replace(reply, text=COMPLETA_DEPTH)
        if step == "select":
            return replace(reply, text=COMPLETA_SELECT)
        return reply


class VerifyAllPolicy(PolicyEngine):
    """La misma política, con todas las severidades en el umbral del verificador (AF12).

    `build_graph` lee el umbral de candidatos de `severity_gate` y, si no lo
    declara, de `verifier_require_verified_for`. Aquí la vista del umbral abarca
    P0–P3, así que entra todo candidato no grounded. `decide` no cambia: usa la
    puerta validada (`_gate`), no esta vista, y la política decide igual que en
    producción.
    """

    def __init__(self, inner: PolicyEngine) -> None:
        self.__dict__.update(inner.__dict__)

    @property
    def severity_gate(self) -> dict[str, Any]:
        gate = dict(self._severity_gate)
        gate["require_verified_for"] = [severity.value for severity in Severity]
        return gate


# ---------------------------------------------------------------------------
# Corrida del grafo real sobre el caso (E7/E9): el harness lo lee, no lo edita.
# ---------------------------------------------------------------------------


class CaseVcs:
    """`VcsPort` falso sobre un caso versionado: publica en memoria.

    Reproduce lo que el grafo publica sin tocar red. El `diff` sale del caso y el
    `scope` del grafo lo prioriza igual que en produccion (012). Los comentarios
    publicados quedan en `inlines` y `comments` para que el harness derive el
    conjunto publicado (E12).
    """

    def __init__(self, case: Case) -> None:
        self.case = case
        self.inlines: list[tuple[str, int, str]] = []
        self.comments: list[str] = []
        self._files = parse_unified_diff(case.diff)

    def get_pull_request(self, repo: str, pr_id: int) -> PullRequestInfo:
        return PullRequestInfo(
            repo=repo,
            pr_id=pr_id,
            title=self.case.pr_title or self.case.name,
            description=self.case.pr_description,
            source_branch="feature",
            destination_branch="main",
            author="author",
            head_sha=self.case.head_sha,
            url="https://example.test/pr",
        )

    def get_diff(self, repo: str, pr_id: int) -> str:
        del repo, pr_id
        return self.case.diff

    def get_file(self, repo: str, path: str, *, ref: str) -> str:
        del repo
        # Con fixtures versionados, el caso sirve el fichero a cada lado (008 L1 y
        # el lector de herramientas usan el mismo arbol). Sin ellos, vacio: el
        # replay del caso de juguete no ensambla contexto.
        root = self.case.fixtures
        if ref == self.case.base_sha and self.case.base_fixtures is not None:
            root = self.case.base_fixtures
        if root is None or is_denied(path, DEFAULT_CONTEXT_DENYLIST):
            return ""
        # Resolver la raiz: `root` puede llegar relativa (`--case tests/eval/gold/s-reembolso`)
        # y la contencion compara contra `Path.parents`, que son absolutos.
        base = Path(root).resolve()
        target = (base / path).resolve()
        if target != base and base not in target.parents:
            return ""
        if not target.is_file():
            return ""
        return target.read_text(encoding="utf-8", errors="replace")

    def list_review_markers(self, repo: str, pr_id: int) -> list[ReviewMarker]:
        del repo, pr_id
        return []

    def resolve_inline_anchor(
        self, repo: str, pr_id: int, *, path: str, text: str
    ) -> InlineAnchor | None:
        del repo, pr_id
        file_diff = self._files.get(path)
        if file_diff is None:
            return None
        line = resolve_added_line(file_diff.added, text)
        if line is None:
            return None
        return InlineAnchor(path=path, line=line)

    def post_inline_comment(
        self,
        repo: str,
        pr_id: int,
        *,
        path: str,
        line: int,
        body: str,
        commit_id: str,
        from_line=None,
    ) -> None:
        del repo, pr_id, commit_id, from_line
        self.inlines.append((path, line, body))

    def post_comment(self, repo: str, pr_id: int, body: str) -> None:
        del repo, pr_id
        self.comments.append(body)

    def post_task(self, repo: str, pr_id: int, body: str) -> None:
        del repo, pr_id, body


class IncompleteMeasurement(RuntimeError):
    """Una corrida en *replay* dejo lotes sin revisar: la medida no vale (R2c).

    Un `FAILED` significa que el lote no se reviso (grabacion corrupta, error de
    parseo, bug), no que la review encontrase menos. Confundirlos convierte un
    fallo en un numero de recall, que es el agujero que 023 T0c cierra. `BUDGET`
    no entra: es una omision legitima y se cuenta aparte (criterio 12).
    """


@dataclass(frozen=True)
class Run:
    """Resultado de una corrida del grafo: lo publicado y el gasto del run."""

    published: tuple[Finding, ...]
    tokens: int
    inlined: int
    reviewed: tuple[str, ...] = ()
    skipped: dict[str, SkipReason] = field(default_factory=dict)
    usage: dict[str, int] = field(default_factory=dict)
    operations: dict[str, int] = field(default_factory=dict)
    # Grupos que armó `auto`. Cero en `entero` y cuando el efectivo cabe en un lote.
    groups: int = 0
    # Gasto por rol (088 AF3). Vacío en `correctness`: hay un solo rol.
    usage_by_role: dict[str, dict[str, int | None]] = field(default_factory=dict)
    # Para la atribución del grafo de producción (088 AF3): las personas que
    # entraron (`skill_roster` del orquestador o, sin él, las que admitió la
    # puerta), las que la puerta declinó y si alguna persona que corrió lee
    # ficheros. En `correctness` quedan vacíos: los decide quien llama.
    roster: dict[str, str] | None = None
    declined: tuple[str, ...] = ()
    tools: bool = False
    # Lo que deja pasar la política y lo que entra en el cupo del comentario
    # (`publication_plan`, 088 AF7). `published` es `merged`.
    kept: tuple[Finding, ...] = ()
    shown: tuple[Finding, ...] = ()
    # `finding_sources` del estado: qué persona publicó cada hallazgo (088 AF8).
    sources: dict[str, str] = field(default_factory=dict)
    # Hallazgos antes del merge y veredictos del verificador (088 AF17): el
    # barrido adjunta el `VerificationResult` del mismo grupo de merge.
    findings: tuple[Finding, ...] = ()
    verifications: dict[str, VerificationResult] = field(default_factory=dict)

    @property
    def failed(self) -> dict[str, SkipReason]:
        """Ficheros cuyo lote no se reviso (no confundir con presupuesto agotado)."""
        return {
            path: reason for path, reason in self.skipped.items() if reason is SkipReason.FAILED
        }


def run_case(
    case: Case,
    *,
    llm: LlmPort,
    policy: PolicyEngine,
    vcs: CaseVcs,
    reader_factory: ReviewerReaderFactory | None = None,
    tool_limits: ContextLimits | None = None,
    verifier: VerifierPort | None = None,
    verifier_max_findings: int = 5,
    guide: str | None = None,
    diff_strategy: str = "entero",
    batch_max_chars: int = 20_000,
    budget_total: int | None = None,
    sleep: Callable[[float], None] | None = None,
) -> Run:
    """Corre el **grafo real** sobre el caso con las personas y el VCS inyectados.

    Lo unico que cambia entre *replay* y real es el `LlmPort` (E7 de la spec). El
    resultado se lee del estado del grafo y de lo que el `CaseVcs` registro: el
    harness no reconstruye el recorte ni la publicacion a mano.

    Con `reader_factory` (014 RH10) el revisor corre el bucle de herramientas por
    lote; sin el, una llamada por lote como en 008. La fabrica la construye el
    llamante (`scripts/eval.py` la deriva de `REVIEW_TOOLS_ROLES`): el harness no
    conoce `Settings`.

    Con `verifier` (009) el nodo `verify` corre el segundo juicio adversarial entre
    `merge` y `policy`: es el escenario de produccion, donde un `REFUTED` sale
    `DROP` y los P0/P1 no verificados degradan. Sin el, el nodo es paso directo y
    se mide la precision **cruda** del revisor (el baseline de 008).

    El revisor escucha por el `tracker` del grabador (`RecordingLlm`), que es lo
    que permite etiquetar cada llamada con lote y turno (023 E0e).

    `guide` es la hoja de la persona. `scripts/eval.py` pasa la de fábrica, la
    misma que monta el worker. Sin ella, el revisor sigue con el sistema corto
    y una grabación no reproduce lo que recibe el modelo en una review.
    """
    reviewer = LlmReviewer(
        llm=llm,
        name="correctness",
        max_findings=int(case.scope.get("review_max_findings", 10)),
        batch_max_chars=batch_max_chars,
        reader_factory=reader_factory,
        tool_limits=tool_limits,
        guide=guide,
        # El grabador trae su tracker (`RecordingLlm.tracker`): el mismo objeto
        # escucha el `start` y etiqueta la llamada, sin pasarlo por dos sitios.
        reasoning_sink=getattr(llm, "tracker", None),
        **({"sleep": sleep} if sleep is not None else {}),
    )
    graph = build_graph(
        vcs=vcs,
        reviewers=[reviewer],
        policy=policy,
        verifier=verifier,
        verifier_max_findings=verifier_max_findings,
        verification_enabled=False,
        diff_strategy=diff_strategy,
        batch_max_chars=batch_max_chars,
        budget_total=budget_total,
    ).compile()
    state = graph.invoke(
        {
            "request": {
                "repo": case.repo,
                "pr_id": case.pr_id,
                "head_sha": case.head_sha,
            },
            "findings": [],
        }
    )
    merged = tuple(state.get("merged", []))
    plan = publication_plan(state)
    coverage = state.get("coverage")
    usage = getattr(llm, "usage", None)
    tokens = usage.total if isinstance(usage, Usage) else int(getattr(llm, "total_tokens", 0))
    return Run(
        published=merged,
        tokens=int(tokens),
        inlined=len(vcs.inlines),
        reviewed=tuple(coverage.reviewed) if coverage is not None else (),
        skipped=dict(coverage.skipped) if coverage is not None else {},
        usage=usage.as_dict() if isinstance(usage, Usage) else {},
        # Peticiones servidas por herramienta y modo: el revisor las acumula por
        # review (023 M1); sin bucle de herramientas el mapa viene vacio.
        operations=reviewer.operation_counts,
        groups=len(state.get("groups") or []),
        kept=plan.publishable,
        shown=plan.shown,
        sources=dict(state.get("finding_sources") or {}),
    )


def evaluate(
    case: Case,
    *,
    llm: LlmPort,
    policy: PolicyEngine,
    mode: str = "replay",
    recording: Recording | None = None,
    coverage: float | None = None,
    reader_factory: ReviewerReaderFactory | None = None,
    tool_limits: ContextLimits | None = None,
    verifier: VerifierPort | None = None,
    verifier_max_findings: int = 5,
    guide: str | None = None,
    diff_strategy: str = "entero",
    batch_max_chars: int = 20_000,
    budget_total: int | None = None,
) -> Report:
    """Corre el grafo sobre el caso y devuelve el informe (E7/E9).

    Ata el runner (`run_case`), las metricas (`measure`) y las huellas de la
    grabacion para que el informe declare de donde salio cada respuesta.
    """
    report, _run = evaluate_detail(
        case,
        llm=llm,
        policy=policy,
        mode=mode,
        recording=recording,
        coverage=coverage,
        reader_factory=reader_factory,
        tool_limits=tool_limits,
        verifier=verifier,
        verifier_max_findings=verifier_max_findings,
        guide=guide,
        diff_strategy=diff_strategy,
        batch_max_chars=batch_max_chars,
        budget_total=budget_total,
    )
    return report


def evaluate_detail(
    case: Case,
    *,
    llm: LlmPort,
    policy: PolicyEngine,
    mode: str = "replay",
    recording: Recording | None = None,
    coverage: float | None = None,
    reader_factory: ReviewerReaderFactory | None = None,
    tool_limits: ContextLimits | None = None,
    verifier: VerifierPort | None = None,
    verifier_max_findings: int = 5,
    guide: str | None = None,
    diff_strategy: str = "entero",
    batch_max_chars: int = 20_000,
    budget_total: int | None = None,
    sleep: Callable[[float], None] | None = None,
) -> tuple[Report, Run]:
    """El informe y la corrida. La corrida trae los hallazgos y los ficheros omitidos."""
    if recording is not None and mode == "replay":
        require_config(recording, CONFIG_CORRECTNESS)
    run = run_case(
        case,
        llm=llm,
        policy=policy,
        vcs=CaseVcs(case),
        reader_factory=reader_factory,
        tool_limits=tool_limits,
        verifier=verifier,
        verifier_max_findings=verifier_max_findings,
        guide=guide,
        diff_strategy=diff_strategy,
        batch_max_chars=batch_max_chars,
        budget_total=budget_total,
        sleep=sleep,
    )
    return _report_of(case, run, mode=mode, recording=recording, coverage=coverage), run


class _NoTooling:
    """Fuente estática sin artefacto: el gold set no trae la salida del CI.

    El worker la busca en una ruta del disco; aquí no se mira el disco, para que
    la medida no cambie según lo que haya en la máquina. Sin salida, la persona
    estática no participa, como en una review sin artefacto.
    """

    def read(
        self, tool: str, *, repo: str, pr_id: int, head_sha: str
    ) -> tuple[ToolingSourceStatus, str | None]:
        del tool, repo, pr_id, head_sha
        return ToolingSourceStatus.MISSING, None


def skip_replay_waits(reviewers: Iterable[object], models: CaseModels) -> None:
    """Quita la espera entre reintentos a las personas que van en *replay*.

    Un 429 del proveedor queda grabado y su reintento también. Al reproducirlos no
    hay a quién esperar: la espera real solo alarga la medida, y el barrido la
    repite en cada variante. Una persona en vivo conserva la suya.
    """
    for reviewer in reviewers:
        if isinstance(reviewer, LlmReviewer) and isinstance(
            models.port_for(reviewer.name), ReplayLlm
        ):
            reviewer._sleep = lambda _seconds: None


def run_graph_case(
    case: Case,
    *,
    settings: Settings,
    models: CaseModels,
    vcs: CaseVcs | None = None,
    completa: bool = False,
    publish_quota: int = PUBLISH_QUOTA,
    verifier: VerifierPort | None = None,
    wrap_verifier: Callable[[VerifierPort], VerifierPort] | None = None,
    wrap_grouper: Callable[[GrouperPort | None], GrouperPort | None] | None = None,
) -> Run:
    """Corre el **grafo de producción** sobre el caso (088 AF3).

    Personas, verificador y argumentos de `build_graph` salen de
    `review_assembly`, lo mismo que monta el worker, con los puertos del caso:
    el VCS y el lector de sus fixtures, presupuestos en memoria y los modelos de
    `models`. La política es la de los diales bajo el techo `report`, como una
    review del gold set lanzada desde el escritorio. `settings` ya trae lo que
    el caso declara en su `scope` (lo aplica quien llama). Una candidata puede
    pasar `Settings` ya overlayados (guías, modelos, diales): el overlay del
    YAML es AF19; aquí solo se inyecta el objeto.

    `verifier` sustituye al puerto que se monta desde el modelo (088 AF17): el
    barrido adjunta veredictos grabados y no re-sirve `ReplayLlm` por huella.
    Sin él, el comportamiento no cambia. `wrap_verifier` envuelve el que se monta:
    el barrido mide así lo que gasta cada veredicto de la grabación completa.
    `wrap_grouper` hace lo mismo con el agrupador, y puede sustituirlo: una variante
    con otros candidatos no casaría con su llamada grabada.

    `publish_quota` es el cupo del comentario (088 AF16). Por defecto el de
    fábrica. El worker no lo pasa; el barrido sí. El mismo valor llega a
    `build_graph` y a `publication_plan`, para que lo publicado y el informe
    recorten igual.

    Sin `fixtures/head` no se corre: el grafo de producción lee el repo, y medirlo
    sin él mediría otro grafo. El lector niega lo que niega el del worker: el
    `context_denylist` del perfil.

    El grafo corre **en serie**: las personas comparten un presupuesto en el que
    reserva la primera que llega, y el verificador también. En paralelo, cuál se
    queda sin presupuesto dependería de los hilos y un *replay* no reproduciría
    la grabación. En serie reservan en el orden de los `Send`, que es fijo.

    Con `completa` (088 AF12) corre la grabación completa: `select` despacha
    todas las personas que admite la puerta (`CompleteOrchestrator`) y el
    verificador juzga todos los candidatos no grounded, sin tope
    (`COMPLETA_SIN_TOPE`), sin filtro de severidad (`VerifyAllPolicy`) y sin
    presupuesto. El presupuesto de las personas se queda: entra en la nota de
    `select` y en el reparto de `auto`, y cambiarlo movería esas llamadas. Si una
    persona se queda sin él, la grabación no está completa y no vale. Nada de
    esto llega al grafo de producción: son puertos y argumentos del harness.
    """
    profile = load_profile(settings)
    open_reader = fixture_reader_factory(case, denylist=context_denylist(profile))
    if open_reader is None:
        raise IncompleteMeasurement(
            f"el caso {case.name} no trae fixtures/head: el grafo de producción lee el repo "
            "del caso; mídelo con la configuración correctness"
        )
    # Un verificador a la vez: `_check_all` va en serie, en el orden de los candidatos.
    settings = settings.model_copy(update={"verifier_max_concurrent": 1})
    vcs = vcs if vcs is not None else CaseVcs(case)
    reader: Any = open_reader
    reviewers = persona_reviewers(
        settings,
        models=models,
        profile=profile,
        budget=InMemoryBudget(settings.llm_budget_tokens_per_pr),
        reader=lambda: reader,
        # El grabador trae su tracker: el mismo objeto escucha el `start` del lote
        # y etiqueta la llamada (023 E0e). Cada rol tiene el suyo.
        reasoning_sink_for=lambda role: getattr(models.port_for(role), "tracker", None),
        tooling_source=_NoTooling(),
    )
    skip_replay_waits(reviewers, models)
    # Verificador y agrupador gastan del mismo contador, como en el worker.
    verify_budget = None if completa else InMemoryBudget(settings.verifier_budget_tokens)
    if verifier is None:
        verifier_llm = models.port_for("verifier")
        verifier = (
            None
            if verifier_llm is None
            else llm_verifier(
                settings,
                llm=verifier_llm,
                open_reader=reader,
                budget=verify_budget,
            )
        )
    if wrap_verifier is not None and verifier is not None:
        verifier = wrap_verifier(verifier)
    grouper_llm = models.port_for("grouper")
    grouper: GrouperPort | None = (
        None
        if grouper_llm is None
        else llm_grouper(
            settings,
            llm=grouper_llm,
            budget=verify_budget,
        )
    )
    if wrap_grouper is not None:
        grouper = wrap_grouper(grouper)
    watch = None if grouper is None else _GroupWatch(grouper)
    arguments = graph_arguments(
        settings,
        models=models,
        profile=profile,
        vcs=vcs,
        reviewers=reviewers,
        verifier=verifier,
        grouper=watch,
        policy=review_policy(goldset_settings(settings)),
        verification_enabled=False,
    )
    arguments["publish_quota"] = publish_quota
    if completa:
        arguments = complete_arguments(arguments)
    graph = build_graph(**arguments).compile()
    state = graph.invoke(
        {
            "request": {
                "repo": case.repo,
                "pr_id": case.pr_id,
                "head_sha": case.head_sha,
            },
            "findings": [],
        },
        # Un hilo: las tareas de un paso corren por orden de envío (ver arriba).
        config={"max_concurrency": 1},
    )
    if completa:
        _require_complete(case, state, group_failures=0 if watch is None else watch.failed)
    coverage = state.get("coverage")
    plan = publication_plan(state, publish_quota=publish_quota)
    usage = models.usage()
    for port in (verifier, grouper):
        extra = getattr(port, "usage", None)
        if isinstance(extra, Usage):
            usage.merge(extra)
    roster = state.get("skill_roster")
    if not isinstance(roster, dict):
        roster = state.get("admitted_personas")
    tools_roles = set(settings.review_tools_roles_list) & set(persona_roles(models))
    operations: dict[str, int] = {}
    for reviewer in reviewers:
        for name, count in getattr(reviewer, "operation_counts", {}).items():
            operations[name] = operations.get(name, 0) + int(count)
    verifications = dict(state.get("verifications") or {})
    worded = reviewer_words(state.get("findings") or (), verifications)
    return Run(
        published=worded(state.get("merged", [])),
        tokens=usage.total,
        inlined=len(vcs.inlines),
        reviewed=tuple(coverage.reviewed) if coverage is not None else (),
        skipped=dict(coverage.skipped) if coverage is not None else {},
        usage=usage.as_dict(),
        operations=operations,
        groups=len(state.get("groups") or []),
        usage_by_role=_usage_by_role(models, verifier, grouper),
        roster=dict(roster) if isinstance(roster, dict) else None,
        declined=tuple(str(role) for role in state.get("declined_personas") or ()),
        tools=bool(tools_roles),
        kept=worded(plan.publishable),
        shown=worded(plan.shown),
        sources=dict(state.get("finding_sources") or {}),
        findings=tuple(state.get("findings") or ()),
        verifications=verifications,
    )


def reviewer_words(
    findings: Iterable[Finding], verifications: Mapping[str, VerificationResult]
) -> Callable[[Sequence[Finding]], tuple[Finding, ...]]:
    """Devuelve a cada hallazgo el título y el motivo que escribió la persona (099).

    El verificador puede corregir los dos (ADR-0097), y las etiquetas se escribieron sobre
    lo que cuentan las personas: con el texto nuevo, un defecto publicado contaría como
    perdido. El corregido sigue en `verifications`. El mismo hallazgo da siempre el mismo
    objeto, para poder comparar `published` con `shown`.
    """
    originals = {finding.id: finding for finding in findings if finding.id}
    done: dict[int, Finding] = {}

    def restore(finding: Finding) -> Finding:
        result = verifications.get(finding.id)
        original = originals.get(finding.id)
        if result is None or not result.title or original is None:
            return finding
        return done.setdefault(
            id(finding),
            finding.model_copy(
                update={"title": original.title, "why_it_matters": original.why_it_matters}
            ),
        )

    return lambda items: tuple(restore(finding) for finding in items)


def _usage_by_role(
    models: CaseModels, verifier: VerifierPort | None, grouper: GrouperPort | None
) -> dict[str, dict[str, int | None]]:
    found = models.usage_by_role()
    for role, port in (("verifier", verifier), ("grouper", grouper)):
        extra = getattr(port, "usage", None)
        if isinstance(extra, Usage) and extra.total:
            found[role] = {**extra.as_dict(), "calls": extra.calls}
    return found


def complete_arguments(arguments: Mapping[str, Any]) -> dict[str, Any]:
    """Los argumentos de `build_graph` de la grabación completa (088 AF12).

    Parte de los de producción y cambia tres: el orquestador va envuelto en
    `CompleteOrchestrator`, el tope del verificador desaparece y la política ve
    todas las severidades en el umbral. Lo demás, incluidos los textos de cada
    rol, queda igual: las personas reciben los mismos prompts que en `grafo`.
    """
    update = dict(arguments)
    orchestrator = update.get("orchestrator")
    if orchestrator is not None:
        update["orchestrator"] = CompleteOrchestrator(orchestrator)
    update["verifier_max_findings"] = COMPLETA_SIN_TOPE
    update["policy"] = VerifyAllPolicy(update["policy"])
    return update


class _GroupWatch:
    """Cuenta las pasadas del agrupador que fallaron. El nodo sigue sin ellas."""

    def __init__(self, inner: GrouperPort) -> None:
        self._inner = inner
        self.failed = 0

    def group(self, findings: Sequence[Finding], *, review_key: str = "") -> Grouping:
        grouping = self._inner.group(findings, review_key=review_key)
        self.failed += grouping.failed
        return grouping


def _require_complete(case: Case, state: Mapping[str, Any], *, group_failures: int = 0) -> None:
    """Una grabación completa con personas sin presupuesto o candidatos sin juzgar no vale.

    El barrido (D3) elige entre lo grabado: lo que falta aquí faltaría en cada
    variante, y una variante que lo necesitara saldría sin motivo claro.
    """
    exhausted = sorted(str(role) for role in state.get("budget_exhausted") or ())
    if exhausted:
        raise IncompleteMeasurement(
            f"el caso {case.name} agotó el presupuesto de {', '.join(exhausted)}: la "
            "grabación completa no tiene todas sus llamadas; sube `budget_tokens_per_pr` "
            "en el scope del caso"
        )
    if group_failures:
        raise IncompleteMeasurement(
            f"el agrupador falló en {group_failures} pasada(s) del caso {case.name}: cada "
            "variante heredaría sus repetidos sin juntar; regraba con `make eval-completa`"
        )
    omitted = list(state.get("verification_omitted") or ())
    if omitted:
        raise IncompleteMeasurement(
            f"el caso {case.name} dejó {len(omitted)} candidato(s) sin verificar: la "
            "grabación completa verifica todos"
        )
    unjudged = sorted(
        finding_id
        for finding_id, result in (state.get("verifications") or {}).items()
        if without_verdict(result)
    )
    if unjudged:
        raise IncompleteMeasurement(
            f"el verificador falló o cerró sin veredicto en {len(unjudged)} candidato(s) del "
            f"caso {case.name} ({', '.join(unjudged)}): cada variante heredaría ese hueco "
            "como si fuera un veredicto; regraba con `make eval-completa`"
        )


def verifier_failed(result: VerificationResult) -> bool:
    """El puerto del verificador lanzó: el nodo deja `unproven` con ese motivo."""
    return result.reason == UNREAD_FAILED or result.reason.startswith(UNREAD_FAILED + ":")


def without_verdict(result: VerificationResult) -> bool:
    """`unproven` sin que el modelo juzgara: el verificador falló o no llegó a cerrar."""
    return verifier_failed(result) or result.reason in NO_VERDICT_REASONS


def evaluate_graph_detail(
    case: Case,
    *,
    settings: Settings,
    models: CaseModels,
    mode: str = "replay",
    recording: Recording | None = None,
    config: str = CONFIG_GRAFO,
    publish_quota: int = PUBLISH_QUOTA,
) -> tuple[Report, Run]:
    """El informe y la corrida del grafo de producción (088 AF3).

    Mismas reglas que `evaluate_detail`: en *replay* un lote fallido no es una
    medida, y el informe declara las huellas de la grabación. `config` es
    `grafo` o `completa` (AF12): la grabación tiene que ser de la misma.
    `publish_quota` llega a `run_graph_case`; el valor por defecto no cambia
    la medida de fábrica.
    """
    if config not in (CONFIG_GRAFO, CONFIG_COMPLETA):
        raise ValueError(f"el grafo de producción no mide la configuración {config!r}")
    if recording is not None and mode == "replay":
        require_config(recording, config)
    run = run_graph_case(
        case,
        settings=settings,
        models=models,
        completa=config == CONFIG_COMPLETA,
        publish_quota=publish_quota,
    )
    return _report_of(case, run, mode=mode, recording=recording), run


def _report_of(
    case: Case,
    run: Run,
    *,
    mode: str,
    recording: Recording | None,
    coverage: float | None = None,
) -> Report:
    # En *replay* un lote fallido no es una medida: es un fallo del harness o de la
    # grabacion. Publicarlo como recall seria medir el pasado con un numero (R2c).
    if mode == "replay" and run.failed:
        paths = ", ".join(sorted(run.failed))
        raise IncompleteMeasurement(
            f"la corrida dejo lotes sin revisar ({paths}): no es una medida; "
            "revisa la grabacion o el harness, o corre en vivo"
        )
    fingerprints = fingerprints_by_role(recording) if recording is not None else {}
    return measure(
        case,
        run.published,
        mode=mode,
        tokens=run.tokens,
        coverage=coverage if coverage is not None else coverage_of(case, run.reviewed),
        fingerprints=fingerprints,
        usage=run.usage,
        operations=run.operations,
        skipped=run.skipped,
        cache_by_batch=cache_by_batch(recording),
        moments={"merged": run.published, "policy": run.kept, "published": run.shown},
        sources=run.sources,
        usage_by_role=run.usage_by_role,
    )


# ---------------------------------------------------------------------------
# Cobertura (E11 de la spec): lo que el `LlmReviewer` vio de verdad.
# ---------------------------------------------------------------------------


def coverage_of(case: Case, reviewed: Sequence[str]) -> float | None:
    """Ficheros de codigo y configuracion revisados / totales de esas clases (E11).

    `reviewed` sale de la `ReviewCoverage` del grafo (012): lo que alguna persona
    leyo de verdad. La clase la decide `scope.classify`, la misma que usa la review
    para priorizar y para marcarla parcial. `None` si el PR no trae ninguno (nada
    que cubrir no es cobertura 0).
    """
    relevant = {path for path in changed_files(case.diff) if classify(path) in PARTIAL_CLASSES}
    if not relevant:
        return None
    seen = {path for path in reviewed if path in relevant}
    return round(len(seen) / len(relevant), 4)
