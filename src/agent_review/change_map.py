"""Mapa del cambio, sin modelo (060 D3).

Por fichero: clase, churn y símbolos de `outline_text` cuyo rango corta una
línea añadida. Una arista sale de un símbolo cuya línea de definición cambia
y aparece, como palabra, en otro fichero del diff. El nombre tiene al menos
4 caracteres y como mucho 30 aciertos. Si el texto no cabe, se cede lo de
menos riesgo y se dice.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from agent_review.domain.models import FileClass
from agent_review.outline import outline_text

_SYMBOL = re.compile(r"^\s*(\d+)-(\d+)\s+(.*?)\s*$")
_IDENT = re.compile(
    r"(?:async\s+def|def|class|function|func|fn|interface|type|struct)\s+([A-Za-z_][\w]*)"
)
_MIN_NAME = 4
_MAX_HITS = 30


@dataclass(frozen=True)
class Symbol:
    name: str
    start: int
    end: int


@dataclass(frozen=True)
class Edge:
    symbol: str
    source: str
    targets: tuple[str, ...]


def parse_outline(path: str, text: str) -> list[Symbol]:
    index = outline_text(path, text)
    if not index:
        return []
    found: list[Symbol] = []
    for line in index.splitlines():
        match = _SYMBOL.match(line)
        if match is None:
            continue
        found.append(
            Symbol(
                name=_identifier(match.group(3)),
                start=int(match.group(1)),
                end=int(match.group(2)),
            )
        )
    return found


def build_change_map(
    *,
    paths: list[str],
    classes: dict[str, FileClass],
    churn: dict[str, int],
    added: dict[str, set[int]],
    contents: dict[str, str],
    max_chars: int,
) -> tuple[str, list[Edge]]:
    """Texto del mapa y las aristas que de verdad unen ficheros."""
    symbols: dict[str, list[Symbol]] = {}
    for path in paths:
        text = contents.get(path)
        if text is None:
            continue
        touched = added.get(path) or set()
        symbols[path] = [
            item
            for item in parse_outline(path, text)
            if any(item.start <= line <= item.end for line in touched)
        ]
    edges: list[Edge] = []
    for path in paths:
        for symbol in symbols.get(path, ()):
            if symbol.start not in (added.get(path) or set()):
                continue
            if len(symbol.name) < _MIN_NAME:
                continue
            hits = _hits(symbol.name, contents, skip=path)
            if not hits or len(hits) > _MAX_HITS:
                continue
            edges.append(Edge(symbol=symbol.name, source=path, targets=tuple(hits)))
    text = _render(paths, classes, churn, symbols, edges)
    if max_chars > 0 and len(text) > max_chars:
        text = _shrink(paths, classes, churn, symbols, edges, max_chars)
    return text, edges


def _identifier(label: str) -> str:
    match = _IDENT.search(label)
    if match is not None:
        return match.group(1)
    token = label.strip().split()[-1] if label.strip() else ""
    return token.split("(")[0]


def _hits(name: str, contents: dict[str, str], *, skip: str) -> list[str]:
    pattern = re.compile(rf"\b{re.escape(name)}\b")
    return sorted(path for path, text in contents.items() if path != skip and pattern.search(text))


def _render(
    paths: list[str],
    classes: dict[str, FileClass],
    churn: dict[str, int],
    symbols: dict[str, list[Symbol]],
    edges: list[Edge],
    *,
    dropped: str = "",
) -> str:
    lines = ["# mapa"]
    for path in paths:
        names = ", ".join(f"{item.name} {item.start}-{item.end}" for item in symbols.get(path, ()))
        kind = classes.get(path, FileClass.CODE).value
        extra = f" símbolos: {names}" if names else ""
        lines.append(f"- {path} [{kind}] churn={churn.get(path, 0)}{extra}")
    if edges:
        lines.append("# aristas")
        for edge in edges:
            lines.append(f"- {edge.symbol}: {edge.source} -> {', '.join(edge.targets)}")
    if dropped:
        lines.append(f"# cedido: {dropped}")
    return "\n".join(lines) + "\n"


def _shrink(
    paths: list[str],
    classes: dict[str, FileClass],
    churn: dict[str, int],
    symbols: dict[str, list[Symbol]],
    edges: list[Edge],
    max_chars: int,
) -> str:
    """Quita primero docs, luego tests, luego aristas, luego símbolos de poco churn."""
    kept_symbols = {path: list(items) for path, items in symbols.items()}
    kept_edges = list(edges)
    notes: list[str] = []

    def fit(note: str) -> str | None:
        text = _render(paths, classes, churn, kept_symbols, kept_edges, dropped=note)
        return text if len(text) <= max_chars else None

    drop_first = (
        (FileClass.DOCS, "símbolos de documentación"),
        (FileClass.TEST, "símbolos de tests"),
    )
    for kind, label in drop_first:
        victims = [path for path in paths if classes.get(path) is kind and kept_symbols.get(path)]
        if victims:
            for path in victims:
                kept_symbols[path] = []
            notes.append(label)
            ready = fit(", ".join(notes))
            if ready is not None:
                return ready
    ranked = sorted(
        (path for path in paths if kept_symbols.get(path)),
        key=lambda path: (churn.get(path, 0), path),
    )
    for path in ranked:
        kept_symbols[path] = []
        notes.append(f"símbolos de {path}")
        ready = fit(", ".join(notes))
        if ready is not None:
            return ready
    # Las aristas se ceden las últimas: seams las usa para elegir hunks, y un
    # mapa que solo dice «cedido: aristas» deja esa pasada sin motivo.
    if kept_edges:
        kept_edges = []
        notes.append("aristas")
        ready = fit(", ".join(notes))
        if ready is not None:
            return ready
    note = "# cedido: el mapa no cupo\n"
    body = _render(paths, classes, churn, {}, [], dropped="")
    return (note + body)[:max_chars]
