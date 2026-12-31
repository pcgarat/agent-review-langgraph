from __future__ import annotations

import re
from collections.abc import Callable, Iterator, Mapping, Sequence

from agent_review.adapters.tool_loop import citation_path
from agent_review.globs import normalize_path

# Un trozo más corto («return null;») sale en cualquier fichero: no prueba nada.
MIN_QUOTE_CHARS = 12

_PATH_LIKE = re.compile(r"[\w@.+/-]+\.\w+")
_ELISION = re.compile(r"\.\.\.|…|\n")
_SPACES = re.compile(r"\s+")
# Lo que separa la ruta de una cita sin comillas: `ruta -- texto`, `ruta (símbolo): texto`.
_SEPARATORS = (" -- ", " — ", ": ", ") ")

Ranges = Sequence[tuple[int, int]]


def complete_citations(
    evidence: Sequence[str],
    *,
    read: Sequence[str],
    ranges: Mapping[str, Ranges],
    text_of: Callable[[str], str | None],
    file: str,
    line: int,
) -> list[str]:
    """Pone la línea a las citas que traen la ruta y el texto, pero no el número (097 D7).

    `read` son los ficheros leídos y `ranges` los tramos del *hunk* recibido: solo se
    busca ahí. El texto tiene que estar tal cual, sin contar espacios; por parecido no
    vale. Si sale varias veces, gana la más cercana a `file:line`. Lo que no se
    encuentra se devuelve como vino, y `_adjudicate` lo juzga igual que antes.
    """
    files = list(dict.fromkeys([*read, *ranges]))
    indexed: dict[str, _Text | None] = {}

    def text(path: str) -> _Text | None:
        if path not in indexed:
            body = text_of(path)
            indexed[path] = None if body is None else _Text(body)
        return indexed[path]

    def completed(item: str) -> str:
        cited = citation_path(item)
        if cited:
            whole = _served_as(cited, files)
            return whole + item.strip()[len(cited) :] if whole else item
        path, rest = _cited_file(item, files)
        source = text(path) if path else None
        if source is None:
            return item
        allowed = None if path in read else ranges[path]
        for quote in _quotes(rest):
            found = source.lines_of(_pieces(quote), allowed)
            if found:
                near = min(found, key=lambda n: abs(n - line)) if path == file else found[0]
                return f"{path}:{near} {_SPACES.sub(' ', quote).strip()}"
        return item

    return [completed(item) for item in evidence]


class _Text:
    """Un fichero sin espacios, que sabe de qué línea salió cada carácter."""

    def __init__(self, body: str) -> None:
        chars: list[str] = []
        self._line: list[int] = []
        for number, row in enumerate(body.split("\n"), start=1):
            packed = _SPACES.sub("", row)
            chars.append(packed)
            self._line.extend([number] * len(packed))
        self._packed = "".join(chars)

    def lines_of(self, pieces: Sequence[str], allowed: Ranges | None) -> list[int]:
        """Líneas donde empieza la cita: sus trozos están todos y en ese orden."""
        if not pieces:
            return []
        lines: list[int] = []
        start = self._packed.find(pieces[0])
        while start >= 0:
            end = start + len(pieces[0])
            for piece in pieces[1:]:
                at = self._packed.find(piece, end)
                if at < 0:
                    return lines
                end = at + len(piece)
            first, last = self._line[start], self._line[end - 1]
            if allowed is None or any(low <= first and last <= high for low, high in allowed):
                lines.append(first)
            start = self._packed.find(pieces[0], start + 1)
        return lines


def _served_as(cited: str, files: Sequence[str]) -> str:
    """La ruta entera de una cita abreviada. Vacío si ya es entera o si hay duda."""
    if cited in files:
        return ""
    name = normalize_path(cited).lstrip("/")
    matches = [path for path in files if path == name or path.endswith(f"/{name}")]
    return matches[0] if name and len(matches) == 1 else ""


def _cited_file(item: str, files: Sequence[str]) -> tuple[str, str]:
    """El fichero que nombra la cita y lo que va detrás. Vacío si no es de los servidos."""
    for match in _PATH_LIKE.finditer(item):
        name = match.group(0).removeprefix("./")
        matches = [path for path in files if path == name or path.endswith(f"/{name}")]
        exact = [path for path in matches if path == name]
        if exact or len(matches) == 1:
            return (exact or matches)[0], item[match.end() :]
    return "", ""


def _quotes(rest: str) -> Iterator[str]:
    """Los textos que la cita puede estar citando, del más fiable al menos."""
    for mark in ("`", '"', "'"):
        first, last = rest.find(mark), rest.rfind(mark)
        if 0 <= first < last:
            yield rest[first + 1 : last]
    for separator in _SEPARATORS:
        _head, found, tail = rest.partition(separator)
        if found:
            yield tail


def _pieces(quote: str) -> list[str]:
    """Los trozos de la cita entre puntos suspensivos, sin espacios.

    Los cortos no se buscan, pero tampoco valen solos.
    """
    packed = (_SPACES.sub("", piece) for piece in _ELISION.split(quote.strip().lstrip("+")))
    return [piece for piece in packed if len(piece) >= MIN_QUOTE_CHARS]
