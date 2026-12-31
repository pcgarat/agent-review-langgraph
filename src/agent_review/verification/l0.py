"""L0: anclaje estricto, cita contrastada, `pre_existing` y `context_scope` (008, 070, 098).

Puro y sin I/O: quien llama lee el fichero a `base_sha` si quiere el paso (b) de
`pre_existing` y pasa el contenido. `anchor_finding` lo invoca quien admite hallazgos
(CX5); el valor de `pre_existing` del modelo se ignora. L0 ancla y no descarta: un
hallazgo sin ancla sigue, y lo que se hace con él se decide después de la unión
(ADR-0094). `context_scope_for` lo invoca el merge, una vez por hallazgo y con el diff
entero de la review, no con el lote.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum

from agent_review.adapters.diff_parser import FileDiff, file_key
from agent_review.domain.models import ContextScope

logger = logging.getLogger(__name__)


class L0Disposition(StrEnum):
    """Dónde cae el hallazgo tras L0."""

    KEEP = "keep"  # anclado a una linea anadida
    SUMMARY = "summary"  # cita de contexto/borrada: al resumen, no inline
    UNANCHORED = "unanchored"  # la cita no está en el diff: decide el grafo


@dataclass(frozen=True)
class L0Result:
    disposition: L0Disposition
    line: int | None = None
    pre_existing: bool = False
    reason: str = ""


@dataclass(frozen=True)
class Anchor:
    """Fichero y línea de un hallazgo. Sin ancla, los que declaró el modelo.

    `line` es `None` si no hay ancla y el modelo tampoco dio una línea.
    """

    file: str
    line: int | None
    disposition: L0Disposition
    pre_existing: bool = False
    reason: str = ""

    @property
    def unanchored(self) -> bool:
        return self.disposition is L0Disposition.UNANCHORED


NOT_IN_DIFF = "el fichero no está en el diff"
CITE_MISSING = "la cita no aparece en el diff de ese fichero"
UNPLACED = "la línea no se pudo anclar"


def normalize_spaces(text: str) -> str:
    return " ".join(text.split())


# Letras y cifras que necesita una línea para servir de ancla por estar dentro de la
# cita. Sin este mínimo, un `)` suelto casa con casi cualquier cita de código (098 D1).
_MIN_ANCHOR_CHARS = 4


def _says_something(text: str) -> bool:
    return sum(char.isalnum() for char in text) >= _MIN_ANCHOR_CHARS


def _contains(cite: str, line: str) -> bool:
    """¿La línea está en la cita, entera y sin partir una palabra?"""
    if not _says_something(line):
        return False
    before = r"(?<!\w)" if line[0].isalnum() or line[0] == "_" else ""
    after = r"(?!\w)" if line[-1].isalnum() or line[-1] == "_" else ""
    return re.search(f"{before}{re.escape(line)}{after}", cite) is not None


def _match_grade(cite: str, line: str) -> int | None:
    """0 si son iguales, 1 si la línea contiene la cita, 2 si la cita contiene la línea."""
    if not cite or not line:
        return None
    if cite == line:
        return 0
    if cite in line:
        return 1
    return 2 if _contains(cite, line) else None


def _locate(cite: str, file_diff: FileDiff, hint: int | None) -> tuple[str, int] | None:
    """Lado y línea del diff que mejor casan con la cita, o `None` (098 D2).

    Manda el parecido; después el lado (añadida, contexto, borrada) y, a igualdad, la
    línea más cercana a la que se citó.
    """
    needle = normalize_spaces(cite)
    best: tuple[int, int, int, int] | None = None
    sides = (file_diff.added, file_diff.context, file_diff.removed)
    for order, lines in enumerate(sides):
        for line_no, text in lines.items():
            grade = _match_grade(needle, normalize_spaces(text))
            if grade is None:
                continue
            distance = abs(line_no - hint) if hint is not None else line_no
            candidate = (grade, order, distance, line_no)
            if best is None or candidate < best:
                best = candidate
    if best is None:
        return None
    return ("added", "context", "removed")[best[1]], best[3]


def is_pre_existing(
    cite: str,
    file_diff: FileDiff,
    *,
    base_content: str | None = None,
) -> bool:
    """¿El codigo citado es identico en la base? (D2).

    (a) es una línea de contexto o borrada del propio diff; (b) si hay `base_content`,
    es una línea de ese fichero. Sin base ni match en el diff → False. Una línea sin
    contenido (`)`) no dice nada: está en todas partes.
    """
    needle = normalize_spaces(cite)
    if not _says_something(needle):
        return False
    base = [*file_diff.context.values(), *file_diff.removed.values()]
    if base_content is not None:
        base.extend(base_content.splitlines())
    return any(needle == normalize_spaces(text) for text in base)


def context_scope_for(files: Mapping[str, FileDiff], path: str, line: int) -> ContextScope:
    """¿La línea citada está entre las añadidas del diff? (070 D3).

    Es un hecho L0, como `pre_existing`: lo calcula el merge con el diff de la
    review y no con el lote, así que un fichero de otro lote sigue `in_diff` si
    su línea está en el diff del PR. Una ruta que no está en el diff, o una
    línea que no es añadida, es `outside_diff`.
    """
    key = file_key(files, path)
    if key is not None and line in files[key].added:
        return ContextScope.IN_DIFF
    return ContextScope.OUTSIDE_DIFF


def evaluate_l0(
    file_diff: FileDiff,
    *,
    hint: int | None,
    cite: str | None,
    base_content: str | None = None,
) -> L0Result:
    """Aplica anclaje estricto, cita contrastada y `pre_existing` (008 §5.1).

    No recoloca a la añadida más cercana: una cita o `hint` sobre contexto/borrada va a
    SUMMARY; una cita que no existe en el fichero, UNANCHORED. Entre varias líneas que
    casan con la cita, `hint` elige la más próxima.
    """
    text = (cite or "").strip()
    if text:
        found = _locate(text, file_diff, hint)
        if found is None:
            return L0Result(
                disposition=L0Disposition.UNANCHORED,
                reason="cita inexistente en el fichero del diff",
            )
        side, line = found
        if side == "added":
            return L0Result(
                disposition=L0Disposition.KEEP,
                line=line,
                pre_existing=is_pre_existing(
                    file_diff.added[line], file_diff, base_content=base_content
                ),
                reason="cita en linea anadida",
            )
        where = "de contexto" if side == "context" else "borrada"
        return L0Result(
            disposition=L0Disposition.SUMMARY,
            line=line,
            pre_existing=True,
            reason=f"cita en linea {where}",
        )

    # Sin cita: el hint manda, sin recolocar a la anadida mas cercana. Tampoco hay ancla
    # de contenido, así que en una añadida no se inventa `pre_existing`.
    if hint is not None:
        if hint in file_diff.added:
            return L0Result(L0Disposition.KEEP, hint, False, "hint en linea anadida")
        if hint in file_diff.context:
            return L0Result(L0Disposition.SUMMARY, hint, True, "hint en linea de contexto")
        if hint in file_diff.removed:
            return L0Result(L0Disposition.SUMMARY, hint, True, "hint en linea borrada")
    return L0Result(
        disposition=L0Disposition.UNANCHORED,
        reason="sin cita ni hint anclable a una linea del diff",
    )


@dataclass(frozen=True)
class _Cite:
    """Una evidencia partida: ruta y línea si las trae, y los textos que se contrastan."""

    path: str | None
    line: int | None
    texts: tuple[str, ...]


_LOCATION = re.compile(r"^`?(?P<path>[^\s:`]+):(?P<line>\d+)(?:-\d+)?`?[.,:;)]*\s*")
_QUOTED = re.compile(r"`([^`]+)`")
_SEPARATOR = re.compile(r"^(?:--|—|–)\s+")


def _parse_cite(evidence: str) -> _Cite:
    text = evidence.strip()
    location = _LOCATION.match(text)
    if location is not None:
        text = text[location.end() :]
    text = _SEPARATOR.sub("", text).strip()
    # El modelo suele comentar la cita: «`código` y por qué». Se prueba lo entrecomillado
    # y también el texto entero.
    texts = dict.fromkeys(part.strip() for part in (*_QUOTED.findall(text), text.strip("`")))
    return _Cite(
        path=location.group("path") if location else None,
        line=int(location.group("line")) if location else None,
        texts=tuple(part for part in texts if part),
    )


def anchor_finding(
    files: Mapping[str, FileDiff], *, file: str, hint: int | None, evidence: Sequence[str]
) -> Anchor:
    """Ancla un hallazgo con la primera evidencia que esté en el diff (098 D1–D3).

    Se prueban todas, no solo la primera: la principal puede citar código que el PR no
    toca. Una evidencia de otro fichero solo sirve si el del hallazgo no está en el
    diff; entonces el hallazgo pasa a ese fichero. Si ninguna ancla, queda sin ancla con
    la línea que dio el modelo.
    """
    key = file_key(files, file)
    cites = [_parse_cite(item) for item in evidence if item.strip()]
    for cite in cites:
        target = _cited_file(files, cite, key)
        if target is None or (key is not None and target != key):
            continue
        near = cite.line if cite.line is not None else hint
        for text in cite.texts:
            result = evaluate_l0(files[target], hint=near, cite=text)
            if result.disposition is not L0Disposition.UNANCHORED:
                return _anchor(target, result)
    if key is None:
        return Anchor(file, _positive(hint), L0Disposition.UNANCHORED, reason=NOT_IN_DIFF)
    if any(cite.texts for cite in cites):
        return Anchor(key, _positive(hint), L0Disposition.UNANCHORED, reason=CITE_MISSING)
    # Ninguna evidencia trae texto que contrastar: manda la línea.
    near = hint if hint is not None else next((c.line for c in cites if c.line), None)
    result = evaluate_l0(files[key], hint=near, cite=None)
    if result.disposition is L0Disposition.UNANCHORED:
        return Anchor(key, _positive(near), L0Disposition.UNANCHORED, reason=UNPLACED)
    return _anchor(key, result)


def _cited_file(files: Mapping[str, FileDiff], cite: _Cite, key: str | None) -> str | None:
    """Fichero del diff del que habla la evidencia. Sin ruta, el del hallazgo."""
    if cite.path is None:
        return key
    named = file_key(files, cite.path)
    if named is None and key is not None and _same_name(cite.path, key):
        # Un nombre que se repite en el diff no dice cuál es: se toma el del hallazgo.
        return key
    return named


def _same_name(path: str, other: str) -> bool:
    return path.rpartition("/")[2] == other.rpartition("/")[2]


def _anchor(file: str, result: L0Result) -> Anchor:
    return Anchor(file, result.line, result.disposition, result.pre_existing, result.reason)


def _positive(line: int | None) -> int | None:
    return line if line is not None and line >= 1 else None
