from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from agent_review.domain.models import Finding, Severity, Verification

# 071 D7 / 073 D6: dos anclas del mismo fichero a cinco líneas o menos forman un
# bloque. La agrupación es de pintado y de orden: no toca `merged`.
BLOCK_MAX_DISTANCE = 5

_SEVERITY_RANK = {
    Severity.P0: 0,
    Severity.P1: 1,
    Severity.P2: 2,
    Severity.P3: 3,
}


@dataclass(frozen=True)
class Block:
    """Hallazgos de un mismo sitio: un fichero y anclas cercanas (071 D7)."""

    findings: tuple[Finding, ...]
    personas: frozenset[str]

    @property
    def head(self) -> Finding:
        """El hallazgo que encabeza el bloque: el más grave, y el primero al empatar."""
        return self.findings[0]


def blocks(findings: Iterable[Finding], sources: Mapping[str, str]) -> list[Block]:
    """Agrupa por fichero las anclas a `BLOCK_MAX_DISTANCE` líneas o menos.

    No mira el título ni la persona: dos tesis distintas del mismo sitio son un
    bloque (071 D7). La cabeza es la más grave y, a igualdad, la primera en el
    orden de entrada. De cada bloque se conservan las personas distintas, que es
    la señal del orden (`rank_key`).
    """
    ordered = sorted(findings, key=lambda f: (f.file, f.line, _finding_id(f)))
    groups: list[list[Finding]] = []
    for finding in ordered:
        if groups and groups[-1][0].file == finding.file:
            last = groups[-1][-1]
            if finding.line - last.line <= BLOCK_MAX_DISTANCE:
                groups[-1].append(finding)
                continue
        groups.append([finding])
    return [
        Block(
            findings=tuple(sorted(group, key=_order)),
            personas=frozenset(
                persona for f in group if (persona := sources.get(_finding_id(f), ""))
            ),
        )
        for group in groups
    ]


def rank_key(
    finding: Finding,
    block_personas: frozenset[str],
    *,
    with_verdict: bool,
    severity: Severity | None = None,
) -> tuple[int | str, ...]:
    """Clave del orden de candidatos del verificador y del cupo del comentario.

    Con `with_verdict` (cupo de la 071, decisión 8): lo que el verificador
    confirmó leyendo, después severidad efectiva, después las personas distintas
    del bloque y después la confianza. La 073 usa `with_verdict=False`: su
    veredicto es la salida de la operación, no una entrada. Fichero y línea
    desempatan para que dos corridas iguales ordenen igual.
    """
    effective = severity if severity is not None else finding.severity
    lead: tuple[int | str, ...] = ()
    if with_verdict:
        lead = (0 if _verified_grounded(finding) else 1,)
    return (
        *lead,
        _SEVERITY_RANK[effective],
        -len(block_personas),
        -finding.confidence,
        finding.file,
        finding.line,
        finding.title,
    )


def _verified_grounded(finding: Finding) -> bool:
    return finding.verification is Verification.VERIFIED_GROUNDED


def _order(finding: Finding) -> tuple[int, int, str, str]:
    return (_SEVERITY_RANK[finding.severity], finding.line, finding.title, _finding_id(finding))


def _finding_id(finding: Finding) -> str:
    return finding.id or f"{finding.file}:{finding.line}:{finding.title}"


def sorted_by_rank(
    findings: Sequence[Finding],
    sources: Mapping[str, str],
    *,
    with_verdict: bool = False,
    severities: Mapping[str, Severity] | None = None,
) -> list[Finding]:
    """Ordena hallazgos con `rank_key`, calculando los bloques una sola vez."""
    grouped = blocks(findings, sources)
    personas = {_finding_id(f): block.personas for block in grouped for f in block.findings}
    severities = severities or {}
    return sorted(
        findings,
        key=lambda f: rank_key(
            f,
            personas.get(_finding_id(f), frozenset()),
            with_verdict=with_verdict,
            severity=severities.get(_finding_id(f)),
        ),
    )
