from __future__ import annotations

import unicodedata
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass

from agent_review.domain.models import Finding, Severity, Verification

# 071 D7 / 073 D6: dos anclas del mismo fichero a cinco líneas o menos forman un
# bloque. La agrupación es de pintado y de orden: no toca `merged`.
BLOCK_MAX_DISTANCE = 5

# 071 D4 / ADR-0077: bloques que entran en el comentario, sin contar los que
# encabeza un P0. Es una constante del publish, no un dial.
PUBLISH_QUOTA = 8

# 081 D1: dos títulos del mismo fichero son el mismo cuando, normalizados,
# dejan esta tupla y tiene al menos tres palabras. `no`, `sin` y `nunca` se
# conservan: niegan el hecho.
_TITLE_STOPWORDS = frozenset(
    {
        "el",
        "la",
        "los",
        "las",
        "un",
        "una",
        "unos",
        "unas",
        "de",
        "del",
        "al",
        "a",
        "en",
        "y",
        "o",
        "u",
        "e",
        "ni",
        "se",
        "su",
        "sus",
        "por",
        "para",
        "con",
        "que",
        "es",
        "son",
        "lo",
        "le",
        "les",
        "como",
        "mas",
        "si",
        "ya",
    }
)
_TITLE_MIN_WORDS = 3

_SEVERITY_RANK = {
    Severity.P0: 0,
    Severity.P1: 1,
    Severity.P2: 2,
    Severity.P3: 3,
}


@dataclass(frozen=True)
class Block:
    """Hallazgos de un mismo sitio: un fichero y anclas cercanas (071 D7).

    En el cupo, un bloque puede unir además sitios lejanos del mismo fichero
    que dicen el mismo título (081 D2). `blocks()` no hace esa unión.
    """

    findings: tuple[Finding, ...]
    personas: frozenset[str]

    @property
    def head(self) -> Finding:
        """El hallazgo que encabeza el bloque: el más grave, y el primero al empatar."""
        return self.findings[0]


def blocks(
    findings: Iterable[Finding],
    sources: Mapping[str, str],
    *,
    severities: Mapping[str, Severity] | None = None,
    muted: frozenset[str] = frozenset(),
    seen_by: Mapping[str, frozenset[str]] | None = None,
) -> list[Block]:
    """Agrupa por fichero las anclas a `BLOCK_MAX_DISTANCE` líneas o menos.

    No mira el título ni la persona: dos tesis distintas del mismo sitio son un
    bloque (071 D7). La cabeza es la más grave y, a igualdad, la de línea menor.
    Con `severities` (id → severidad efectiva) manda la del gate: `publish` la
    pasa para que un P1 degradado a P3 no encabece a un P2. Sin ella manda la de
    la persona, que es lo que necesita la 073 antes de la política. De cada
    bloque se conservan las personas distintas, que es la señal del orden
    (`rank_key`). `muted` son los ids que no se pueden publicar enteros (van
    solo al resumen): no encabezan un bloque si hay otro miembro que sí, para
    que el inline y el detalle sean del que se sostiene. `seen_by` (id → personas)
    suma las que vieron un hallazgo en el que `verify` fundió otros (096 D5).
    """
    severities = severities or {}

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
        _rebuild_block(group, sources, severities=severities, muted=muted, seen_by=seen_by or {})
        for group in groups
    ]


def join_groups(groups: Sequence[Sequence[int]]) -> tuple[tuple[int, ...], ...]:
    """Une los grupos que comparten algún miembro. Cada uno sale ordenado."""
    joined: list[set[int]] = []
    for group in groups:
        merged = set(group)
        apart: list[set[int]] = []
        for other in joined:
            if other & merged:
                merged |= other
            else:
                apart.append(other)
        joined = [*apart, merged]
    return tuple(sorted(tuple(sorted(group)) for group in joined))


def title_key(title: str) -> tuple[str, ...]:
    """Tupla de palabras con la que el cupo reconoce el mismo título (081 D1).

    Minúsculas, sin tildes, y cualquier cosa que no sea letra o dígito pasa a
    espacio. Se tira la lista cerrada de la spec. Dos títulos son el mismo
    cuando las tuplas coinciden y tienen al menos tres palabras.
    """
    folded: list[str] = []
    for char in unicodedata.normalize("NFD", title.lower()):
        if char == "\u0303" and folded and folded[-1] == "n":
            folded[-1] = "ñ"
            continue
        if unicodedata.category(char) != "Mn":
            folded.append(char)
    cleaned = "".join(char if char.isalnum() else " " for char in folded)
    return tuple(word for word in cleaned.split() if word not in _TITLE_STOPWORDS)


def _member_order(
    severities: Mapping[str, Severity],
    muted: frozenset[str],
) -> Callable[[Finding], tuple[int, int, int, str, str]]:
    def order(finding: Finding) -> tuple[int, int, int, str, str]:
        finding_id = _finding_id(finding)
        severity = severities.get(finding_id, finding.severity)
        return (
            1 if finding_id in muted else 0,
            _SEVERITY_RANK[severity],
            finding.line,
            finding.title,
            finding_id,
        )

    return order


def _rebuild_block(
    findings: Sequence[Finding],
    sources: Mapping[str, str],
    *,
    severities: Mapping[str, Severity],
    muted: frozenset[str],
    seen_by: Mapping[str, frozenset[str]],
) -> Block:
    ordered = tuple(sorted(findings, key=_member_order(severities, muted)))
    return Block(
        findings=ordered,
        personas=frozenset(
            persona
            for finding in ordered
            for persona in (
                sources.get(_finding_id(finding), ""),
                *seen_by.get(_finding_id(finding), ()),
            )
            if persona
        ),
    )


def _merge_same_title(
    grouped: Sequence[Block],
    sources: Mapping[str, str],
    *,
    severities: Mapping[str, Severity],
    muted: frozenset[str],
    seen_by: Mapping[str, frozenset[str]],
) -> list[Block]:
    """Une bloques del mismo fichero que comparten un título (081 D2).

    Parte de los bloques de cercanía y no los parte. La unión es transitiva.
    El recorrido va por fichero, línea menor e id de la cabeza, para que el
    orden de entrada no cambie el resultado.
    """
    if not grouped:
        return []
    parent = list(range(len(grouped)))

    def find(index: int) -> int:
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    def union(left: int, right: int) -> None:
        root_left, root_right = find(left), find(right)
        if root_left != root_right:
            parent[root_right] = root_left

    ordered_indices = sorted(
        range(len(grouped)),
        key=lambda index: (
            grouped[index].head.file,
            min(finding.line for finding in grouped[index].findings),
            _finding_id(grouped[index].head),
        ),
    )
    by_file: dict[str, list[int]] = {}
    for index in ordered_indices:
        by_file.setdefault(grouped[index].head.file, []).append(index)

    for indices in by_file.values():
        keyed: list[tuple[int, tuple[str, ...]]] = []
        for index in indices:
            seen: set[tuple[str, ...]] = set()
            for finding in grouped[index].findings:
                key = title_key(finding.title)
                if len(key) < _TITLE_MIN_WORDS or key in seen:
                    continue
                seen.add(key)
                keyed.append((index, key))
        for left_pos, (left_index, left_key) in enumerate(keyed):
            for right_index, right_key in keyed[left_pos + 1 :]:
                if left_index != right_index and left_key == right_key:
                    union(left_index, right_index)

    clusters: dict[int, list[int]] = {}
    for index in ordered_indices:
        clusters.setdefault(find(index), []).append(index)

    merged: list[Block] = []
    for members in clusters.values():
        findings = [finding for index in members for finding in grouped[index].findings]
        merged.append(
            _rebuild_block(findings, sources, severities=severities, muted=muted, seen_by=seen_by)
        )
    return merged


def rank_key(
    finding: Finding,
    block_personas: frozenset[str],
    *,
    with_verdict: bool,
    severity: Severity | None = None,
    verified: bool | None = None,
) -> tuple[int | str, ...]:
    """Clave del orden de candidatos del verificador y del cupo del comentario.

    Con `with_verdict` (cupo de la 071, decisión 8): lo que el verificador
    confirmó leyendo, después severidad efectiva, después las personas distintas
    del bloque y después la confianza. La 073 usa `with_verdict=False`: su
    veredicto es la salida de la operación, no una entrada. Fichero y línea
    desempatan para que dos corridas iguales ordenen igual. `verified` sustituye
    al veredicto del hallazgo: el cupo lo da por bloque.
    """
    effective = severity if severity is not None else finding.severity
    lead: tuple[int | str, ...] = ()
    if with_verdict:
        grounded = _verified_grounded(finding) if verified is None else verified
        lead = (0 if grounded else 1,)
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


def quota(
    findings: Sequence[Finding],
    sources: Mapping[str, str],
    *,
    severities: Mapping[str, Severity],
    muted: frozenset[str] = frozenset(),
    limit: int = PUBLISH_QUOTA,
    seen_by: Mapping[str, frozenset[str]] | None = None,
) -> tuple[list[Block], list[Block]]:
    """Bloques que entran en el comentario y bloques que no (071 D1, D7, D8).

    Agrupa los publicables con la severidad efectiva (y `muted`, ver `blocks`),
    une después los bloques del mismo fichero que comparten un título (081 D2),
    ordena cada bloque por su cabeza con `rank_key(with_verdict=True)` y se
    queda con todos los que
    encabeza un P0 y con los `limit` primeros del resto. Los que entran salen en
    el orden del cupo, que es el del reparto entre inline y resumen. El escalón
    del veredicto es del bloque: basta un miembro confirmado leyendo (D8). Es
    pura: las mismas entradas dan los mismos bloques en el mismo orden.
    """
    grouped = _merge_same_title(
        blocks(findings, sources, severities=severities, muted=muted, seen_by=seen_by),
        sources,
        severities=severities,
        muted=muted,
        seen_by=seen_by or {},
    )

    def severity(block: Block) -> Severity:
        return severities.get(_finding_id(block.head), block.head.severity)

    ranked = sorted(
        grouped,
        key=lambda block: rank_key(
            block.head,
            block.personas,
            with_verdict=True,
            severity=severity(block),
            verified=any(_verified_grounded(f) for f in block.findings),
        ),
    )
    inside: list[Block] = []
    outside: list[Block] = []
    free = limit
    for block in ranked:
        if severity(block) is Severity.P0:
            inside.append(block)
        elif free > 0:
            inside.append(block)
            free -= 1
        else:
            outside.append(block)
    return inside, outside
