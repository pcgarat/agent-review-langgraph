"""Pares persona × grupo, presupuesto y costuras (060 D6–D9)."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

from agent_review.change_map import build_change_map
from agent_review.diff_reduce import reduce_diff
from agent_review.domain.models import FileClass, Finding, ReviewCoverage, SkipReason
from agent_review.errors import is_transient
from agent_review.group_diff import Group, build_groups
from agent_review.ports.llm import LlmPort
from agent_review.scope import churn, class_matches, split_diff
from agent_review.verification.l0 import anchor_finding

DEPTH_WEIGHT = {"full": 3, "focused": 2, "lite": 1}

_DEPTH = re.compile(r'"depth"\s*:\s*"(full|focused|lite)"')
_WORD = re.compile(r"\b(full|focused|lite)\b")

# Roles cuya superficie es una clase, no un patrón. El churn no se recalcula.
_CLASS_ROLES: dict[str, frozenset[FileClass]] = {
    "security": frozenset({FileClass.CODE, FileClass.CONFIG}),
    "arch": frozenset({FileClass.CODE, FileClass.CONFIG}),
    "project_standards": frozenset({FileClass.CODE}),
    "learnings": frozenset({FileClass.CODE}),
    "testing": frozenset({FileClass.CODE, FileClass.TEST}),
    "performance": frozenset({FileClass.CODE, FileClass.CONFIG}),
    "reliability": frozenset({FileClass.CODE, FileClass.CONFIG}),
    "api_contract": frozenset({FileClass.CODE, FileClass.CONFIG}),
}


@dataclass
class Pair:
    role: str
    group_id: str
    paths: list[str]
    depth: str
    batches: int
    quota: int = 0
    pages: int = 0
    listed_tests: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, object]:
        return {
            "role": self.role,
            "group_id": self.group_id,
            "paths": list(self.paths),
            "depth": self.depth,
            "batches": self.batches,
            "quota": self.quota,
            "pages": self.pages,
            "listed_tests": list(self.listed_tests),
        }


def default_depth(kind: FileClass) -> str:
    if kind in {FileClass.TEST, FileClass.DOCS}:
        return "lite"
    return "full"


def parse_group_depth(text: str) -> str | None:
    """`full`, `focused` o `lite`. Varios valores a la vez no se leen."""
    match = _DEPTH.search(text)
    if match is not None:
        return str(match.group(1))
    words = [str(word) for word in _WORD.findall(text.lower())]
    if len(set(words)) == 1 and words:
        return words[0]
    return None


def enters(
    role: str,
    paths: list[str],
    classes: dict[str, FileClass],
    *,
    depth: str,
    patterns: tuple[str, ...] = (),
) -> bool:
    """¿Esta persona, ya admitida, entra en este grupo? (D6)."""
    if role == "previous_comments":
        return False
    if depth == "lite":
        return role == "correctness"
    if role == "correctness":
        return True
    kinds = {classes.get(path, FileClass.CODE) for path in paths}
    if role in _CLASS_ROLES:
        return bool(kinds & _CLASS_ROLES[role])
    if not patterns:
        return FileClass.CODE in kinds
    return any(class_matches(path, pattern) for path in paths for pattern in patterns)


def plan_pairs(
    groups: list[Group],
    roles: list[str],
    classes: dict[str, FileClass],
    depths: dict[str, str],
    *,
    patterns: dict[str, tuple[str, ...]] | None = None,
) -> list[Pair]:
    """Pares en el orden de `scope`: clase del grupo y, dentro, más churn primero."""
    extra = patterns or {}
    ordered = sorted(
        groups,
        key=lambda group: (
            {FileClass.CONFIG: 0, FileClass.CODE: 1, FileClass.TEST: 2, FileClass.DOCS: 3}[
                group.file_class
            ],
            -group.churn,
            group.paths[0] if group.paths else "",
        ),
    )
    pairs: list[Pair] = []
    for group in ordered:
        depth = depths.get(group.id) or default_depth(group.file_class)
        paths = group.diff_paths
        if not paths:
            continue
        for role in roles:
            if not enters(role, paths, classes, depth=depth, patterns=extra.get(role, ())):
                continue
            pairs.append(
                Pair(
                    role=role,
                    group_id=group.id,
                    paths=list(paths),
                    depth=depth,
                    batches=group.batches,
                    listed_tests=tuple(group.listed_tests),
                )
            )
    return pairs


def assign_budget(pairs: list[Pair], budget: int, *, batch_chars: int) -> list[Pair]:
    """Reparte el techo en el orden recibido. Cuota cero no sale.

    El coste estimado (lotes × profundidad × caracteres/4) decide qué prefijo
    cabe. Entre los que salen, el techo se reparte por ese peso. Lo que no se
    asigna no reabre un par posterior.
    """
    if budget <= 0 or not pairs:
        return []
    unit = max(1, batch_chars // 4)
    chosen: list[Pair] = []
    spent = 0
    for pair in pairs:
        cost = max(1, pair.batches * DEPTH_WEIGHT.get(pair.depth, 1) * unit)
        if chosen and spent + cost > budget:
            break
        chosen.append(pair)
        spent += cost
        if spent >= budget:
            break
    total = sum(pair.batches * DEPTH_WEIGHT.get(pair.depth, 1) for pair in chosen) or 1
    allocated = 0
    launched: list[Pair] = []
    for index, pair in enumerate(chosen):
        weight = pair.batches * DEPTH_WEIGHT.get(pair.depth, 1)
        quota = budget - allocated if index == len(chosen) - 1 else weight * budget // total
        if quota <= 0:
            continue
        pair.quota = quota
        allocated += quota
        launched.append(pair)
    return launched


def assign_pages(pairs: list[Pair], pages_for_role: dict[str, int]) -> None:
    """Parte el cupo de `read_diff` de cada persona entre sus pares. Lo no gastado no vuelve."""
    grouped: dict[str, list[Pair]] = {}
    for pair in pairs:
        grouped.setdefault(pair.role, []).append(pair)
    for role, items in grouped.items():
        pages = max(0, pages_for_role.get(role, 0))
        base, extra = divmod(pages, len(items))
        for index, pair in enumerate(items):
            pair.pages = base + (1 if index < extra else 0)


def prompt_fingerprint(*parts: str) -> str:
    return hashlib.sha256("\n".join(parts).encode()).hexdigest()[:16]


def diff_hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def cross_group_edges(groups: list[Group], edges: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """Aristas cuyos extremos caen en grupos distintos."""
    home = {path: group.id for group in groups for path in group.paths}
    found: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for source, target in edges:
        left = home.get(source)
        right = home.get(target)
        if left is None or right is None or left == right:
            continue
        key = (source, target)
        if key in seen:
            continue
        seen.add(key)
        found.append(key)
    return found


def interface_diff(
    blocks: list[tuple[str, str]],
    *,
    groups: list[Group],
    edges: list[tuple[str, str]],
    classes: dict[str, FileClass],
) -> str:
    """Hunks de interfaz: definición usada en otro grupo, configuración o migración."""
    linked = {source for source, _target in cross_group_edges(groups, edges)}
    wanted: list[str] = []
    for path, _block in blocks:
        kind = classes.get(path, FileClass.CODE)
        if path in linked or _is_interface(path, kind):
            wanted.append(path)
    from agent_review.group_diff import group_diff

    return group_diff(blocks, wanted)


def reanchor(findings: list[Finding], diff: str) -> tuple[list[Finding], dict[str, str]]:
    """Vuelve a anclar hallazgos guardados. Con ellos, el motivo de los que no anclan."""
    from agent_review.adapters.diff_parser import parse_unified_diff

    files = parse_unified_diff(diff)
    kept: list[Finding] = []
    unanchored: dict[str, str] = {}
    for finding in findings:
        if finding.file not in files:
            continue
        anchor = anchor_finding(
            files, file=finding.file, hint=finding.line, evidence=finding.evidence
        )
        if anchor.unanchored:
            unanchored[finding.id] = anchor.reason
        kept.append(finding.model_copy(update={"line": anchor.line or finding.line}))
    return kept, unanchored


def prepare_auto(
    diff: str,
    coverage: ReviewCoverage,
    *,
    batch_chars: int,
    moved_min_lines: int,
    max_batches: int,
    map_chars: int,
    contents: dict[str, str],
    orchestrator: LlmPort | None = None,
) -> tuple[str, ReviewCoverage, str, list[dict[str, object]], list[list[str]]]:
    """Diff efectivo y, si no cabe en un lote, mapa, grupos y aristas.

    Sin grupos, la review sigue el camino de la 059 sobre el efectivo.
    """
    from agent_review.adapters.diff_parser import parse_unified_diff

    effective, notes = reduce_diff(diff, min_lines=moved_min_lines)
    reductions = list(dict.fromkeys([*coverage.reductions, *notes]))
    blocks = split_diff(effective)
    if len(effective) <= batch_chars:
        updated = coverage.model_copy(update={"reductions": reductions})
        return effective, updated, "", [], []
    paths = [path for path, _block in blocks]
    parsed = parse_unified_diff(effective)
    added = {path: set(file.added) for path, file in parsed.items()}
    classes = {path: coverage.class_of(path) for path in paths}
    churns = {path: churn(block) for path, block in blocks}
    text, edges = build_change_map(
        paths=paths,
        classes=classes,
        churn=churns,
        added=added,
        contents=contents,
        max_chars=map_chars,
    )
    edge_pairs = [(edge.source, target) for edge in edges for target in edge.targets]
    groups = build_groups(
        blocks,
        classes,
        edge_pairs,
        batch_chars=batch_chars,
        max_batches=max_batches,
        contents=contents,
    )
    depths = _depths(groups, blocks, orchestrator=orchestrator, limit=batch_chars)
    skipped = dict(coverage.skipped)
    for group in groups:
        for path in group.listed_tests:
            skipped.setdefault(path, SkipReason.DEFERRED)
    updated = coverage.model_copy(update={"reductions": reductions, "skipped": skipped})
    payload = [
        _group_payload(group, depths.get(group.id, default_depth(group.file_class)))
        for group in groups
    ]
    flat_edges = [[source, target] for source, target in edge_pairs]
    return effective, updated, text, payload, flat_edges


def _as_list(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


def _as_int(value: object, default: int) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else default


def groups_of(payload: list[dict[str, object]]) -> list[Group]:
    found: list[Group] = []
    for raw in payload:
        paths = [str(path) for path in _as_list(raw.get("paths"))]
        listed = [str(path) for path in _as_list(raw.get("listed_tests"))]
        found.append(
            Group(
                id=str(raw.get("id", "")),
                paths=paths,
                file_class=FileClass(str(raw.get("file_class", "code"))),
                churn=_as_int(raw.get("churn"), 0),
                chars=_as_int(raw.get("chars"), 0),
                batches=_as_int(raw.get("batches"), 1),
                listed_tests=listed,
            )
        )
    return found


def _depths(
    groups: list[Group],
    blocks: list[tuple[str, str]],
    *,
    orchestrator: LlmPort | None,
    limit: int,
) -> dict[str, str]:
    from agent_review.group_diff import group_diff

    depths: dict[str, str] = {}
    for group in groups:
        chosen = default_depth(group.file_class)
        if orchestrator is not None and group.file_class in {FileClass.CODE, FileClass.CONFIG}:
            excerpt = _changed_lines(group_diff(blocks, group.diff_paths))
            if excerpt and len(excerpt) <= limit:
                try:
                    reply = orchestrator.complete(
                        system=(
                            "Elige la profundidad de este grupo: full, focused o lite. "
                            'Responde {"depth": "...", "reason": "..."}.'
                        ),
                        prompt=excerpt,
                        max_tokens=200,
                    )
                except Exception as exc:
                    if is_transient(exc):
                        raise
                    reply = None
                parsed = parse_group_depth(reply.text) if reply is not None else None
                if parsed is not None:
                    chosen = parsed
        depths[group.id] = chosen
    return depths


def _changed_lines(diff: str) -> str:
    kept = [
        line
        for line in diff.splitlines()
        if line.startswith(("+", "-")) and not line.startswith(("+++", "---"))
    ]
    return "\n".join(kept)


def _group_payload(group: Group, depth: str) -> dict[str, object]:
    return {
        "id": group.id,
        "paths": list(group.paths),
        "listed_tests": list(group.listed_tests),
        "file_class": group.file_class.value,
        "churn": group.churn,
        "chars": group.chars,
        "batches": group.batches,
        "depth": depth,
    }


def _is_interface(path: str, kind: FileClass) -> bool:
    if kind is FileClass.CONFIG:
        return True
    low = path.lower()
    name = low.rsplit("/", 1)[-1]
    if "/migrations/" in f"/{low}" or name.startswith("migration"):
        return True
    return low.endswith((".sql", ".proto", ".graphql", ".prisma")) or "schema" in name
