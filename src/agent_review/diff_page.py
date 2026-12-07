"""Página de diff de un fichero del cambio (042 D3).

Parte el diff que la review ya tiene. No lee el repositorio y no entra en
`ContextReaderPort`. El corte es el del lote: por hunks completos, y solo se
parte un hunk que él solo no quepa. La línea que no entra entera no se sirve
y no entra en el `Reading`.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any

from agent_review.adapters.diff_parser import file_key, number_diff, parse_unified_diff
from agent_review.globs import normalize_path
from agent_review.ports.context import Reading, ReadingRegistry
from agent_review.scope import split_diff

_HUNK_HEADER = re.compile(
    r"^@@ -(?P<old_start>\d+)(?:,(?P<old_count>\d+))? "
    r"\+(?P<new_start>\d+)(?:,(?P<new_count>\d+))? @@"
)


@dataclass(frozen=True)
class DiffPage:
    """Una página ya numerada, con los tramos de línea nueva que entraron enteros."""

    number: int
    total: int
    numbered: str
    ranges: tuple[tuple[int, int], ...]
    cut: bool


def paginate_file(block: str, page_chars: int) -> tuple[DiffPage, ...]:
    """Páginas de un bloque de diff. Vacío si `page_chars` no da para nada."""
    if page_chars <= 0 or not block.strip():
        return ()
    header, hunks = _header_and_hunks(block)
    raw_pages: list[tuple[str, bool]] = []
    if not hunks:
        raw_pages.append((block, False) if _within(block, page_chars) else ("", True))
    else:
        current: list[str] = []

        def flush() -> None:
            if current:
                raw_pages.append((header + "".join(current), False))
                current.clear()

        for hunk in hunks:
            if _within(header + hunk, page_chars):
                if current and not _within(header + "".join(current) + hunk, page_chars):
                    flush()
                current.append(hunk)
                continue
            flush()
            slices = _slice_hunk(header, hunk, page_chars)
            raw_pages.extend(slices or [("", True)])
        flush()
    total = len(raw_pages)
    pages: list[DiffPage] = []
    for index, (raw, cut) in enumerate(raw_pages, start=1):
        numbered = number_diff(raw).rstrip("\n") if raw else ""
        pages.append(
            DiffPage(
                number=index,
                total=total,
                numbered=numbered,
                ranges=_new_ranges(raw),
                cut=cut,
            )
        )
    return tuple(pages)


def format_page(page: DiffPage) -> str:
    """Lo que ve el modelo: `página i/n`, si queda más, el diff y el corte."""
    lines = [
        f"página {page.number}/{page.total}",
        "queda más" if page.number < page.total else "no queda más",
    ]
    if page.numbered:
        lines.append(page.numbered)
    if page.cut:
        lines.append("corte: la linea que no entro entera no se sirve")
    return "\n".join(lines)


def resolve_diff_path(paths: Collection[str], path: str) -> tuple[str | None, str]:
    """La ruta del diff, o `(None, motivo)`.

    Misma resolución que un hallazgo (`file_key`): ruta exacta, sin `./`, o
    basename único. Una ruta ambigua no se confunde con una ausente.
    """
    raw = path.strip()
    if not raw:
        return None, "ruta fuera del diff"
    resolved = file_key(paths, raw)
    if resolved is not None:
        return resolved, ""
    if _basename_matches(paths, raw) > 1:
        return None, "ruta ambigua"
    return None, "ruta fuera del diff"


@dataclass(frozen=True)
class DiffPagesCheckpoint:
    """Cupos y páginas servidas de `DiffPages` en un instante."""

    review_used: int
    batch_used: int
    served: tuple[tuple[tuple[str, int], str], ...]


class DiffPages:
    """Cupo de `read_diff` de una review. El bucle no lo cuenta como lectura.

    El del lote se reinicia con `reset_batch`. El de la review vive hasta que
    el revisor construye otro al empezar la siguiente.
    """

    def __init__(
        self,
        diff: str,
        *,
        page_chars: int,
        per_batch: int,
        per_review: int,
        readings: ReadingRegistry,
    ) -> None:
        self._blocks = dict(split_diff(diff))
        self._page_chars = page_chars
        self._per_batch = per_batch
        self._per_review = per_review
        self._readings = readings
        self._review_used = 0
        self._batch_used = 0
        self._served: dict[tuple[str, int], str] = {}
        self._cache: dict[str, tuple[DiffPage, ...]] = {}

    def reset_batch(self) -> None:
        self._batch_used = 0
        self._served.clear()

    def checkpoint(self) -> DiffPagesCheckpoint:
        return DiffPagesCheckpoint(
            review_used=self._review_used,
            batch_used=self._batch_used,
            served=tuple(self._served.items()),
        )

    def restore(self, snapshot: DiffPagesCheckpoint) -> None:
        """Vuelve a `snapshot`. Las lecturas ya registradas se quedan."""
        self._review_used = snapshot.review_used
        self._batch_used = snapshot.batch_used
        self._served = dict(snapshot.served)

    def __call__(self, args: Mapping[str, Any]) -> str:
        path = str(args.get("path") or "").strip()
        resolved, reason = resolve_diff_path(self._blocks, path)
        if resolved is None:
            return _error(f"{reason}: {path or '?'}")
        page_number = _page_number(args.get("page"))
        if page_number is None:
            return _error("page tiene que ser un entero desde 1")
        pages = self._pages(resolved)
        if not pages or page_number > len(pages):
            return _error(f"página {page_number} no existe (hay {len(pages)})")
        key = (resolved, page_number)
        if key in self._served:
            return _result(f"ya servida: {resolved} página {page_number}, {self._served[key]}")
        if self._batch_used >= self._per_batch:
            return _error(f"cupo del lote agotado ({self._per_batch} por lote)")
        if self._review_used >= self._per_review:
            return _error(f"cupo de la review agotado ({self._per_review} por review)")
        page = pages[page_number - 1]
        label = _range_label(page.ranges)
        self._batch_used += 1
        self._review_used += 1
        self._served[key] = label
        self._readings.record(Reading(path=resolved, ref="head", kind="range", ranges=page.ranges))
        return _result(format_page(page))

    def _pages(self, path: str) -> tuple[DiffPage, ...]:
        cached = self._cache.get(path)
        if cached is None:
            cached = paginate_file(self._blocks[path], self._page_chars)
            self._cache[path] = cached
        return cached


def _error(message: str) -> str:
    return _result(f"ERROR: {message}")


def _result(body: str) -> str:
    return f"<tool_result>\n{body}\n</tool_result>"


def _page_number(value: object) -> int | None:
    if value is None or value == "":
        return 1
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value >= 1 else None
    text = str(value).strip()
    if not text.isdigit():
        return None
    number = int(text)
    return number if number >= 1 else None


def _basename_matches(paths: Collection[str], path: str) -> int:
    normalized = normalize_path(path)
    if path in paths or normalized in paths:
        return 1
    target = PurePosixPath(normalized).name
    return sum(1 for candidate in paths if PurePosixPath(candidate).name == target)


def _range_label(ranges: tuple[tuple[int, int], ...]) -> str:
    if not ranges:
        return "sin lineas nuevas"
    return ", ".join(f"{low}-{high}" if low != high else str(low) for low, high in ranges)


def _within(raw: str, page_chars: int) -> bool:
    if not raw:
        return True
    return len(number_diff(raw).rstrip("\n")) <= page_chars


def _header_and_hunks(block: str) -> tuple[str, list[str]]:
    lines = block.splitlines(keepends=True)
    first = next((index for index, line in enumerate(lines) if line.startswith("@@")), None)
    if first is None:
        return block, []
    header = "".join(lines[:first])
    hunks: list[str] = []
    for line in lines[first:]:
        if line.startswith("@@") or not hunks:
            hunks.append(line)
        else:
            hunks[-1] += line
    return header, hunks


def _slice_hunk(header: str, hunk: str, page_chars: int) -> list[tuple[str, bool]]:
    """Trozos de un hunk que no cabe entero. Cada uno lleva la cabecera del fichero."""
    lines = hunk.splitlines(keepends=True)
    starts = _hunk_starts(lines[0]) if lines else None
    if starts is None:
        return [("", True)]
    old, new = starts
    body = lines[1:]
    pages: list[tuple[str, bool]] = []
    index = 0
    while index < len(body):
        acc = ""
        old_count = 0
        new_count = 0
        start_old, start_new = old, new
        taken = 0
        while index < len(body):
            line = body[index]
            old_delta, new_delta = _deltas(line)
            candidate = (
                header
                + _hunk_line(start_old, old_count + old_delta, start_new, new_count + new_delta)
                + acc
                + line
            )
            if not _within(candidate, page_chars):
                break
            acc += line
            old_count += old_delta
            new_count += new_delta
            old += old_delta
            new += new_delta
            index += 1
            taken += 1
        if taken == 0:
            before = index
            while index < len(body):
                line = body[index]
                old_delta, new_delta = _deltas(line)
                alone = header + _hunk_line(old, old_delta, new, new_delta) + line
                if _within(alone, page_chars):
                    break
                old += old_delta
                new += new_delta
                index += 1
            if index == before:
                break
            pages.append(("", True))
            continue
        raw = header + _hunk_line(start_old, old_count, start_new, new_count) + acc
        # El hunk sigue: o la próxima línea no cupo en esta página, o se saltó
        # una que no cabía ni sola. En los dos casos el corte se anuncia.
        pages.append((raw, index < len(body)))
    return pages


def _hunk_starts(header_line: str) -> tuple[int, int] | None:
    match = _HUNK_HEADER.match(header_line.rstrip("\n"))
    if match is None:
        return None
    return int(match.group("old_start")), int(match.group("new_start"))


def _hunk_line(old_start: int, old_count: int, new_start: int, new_count: int) -> str:
    return f"@@ -{old_start},{old_count} +{new_start},{new_count} @@\n"


def _deltas(line: str) -> tuple[int, int]:
    if line.startswith(("+++", "---", "\\")):
        return 0, 0
    if line.startswith("+"):
        return 0, 1
    if line.startswith("-"):
        return 1, 0
    if line.startswith(" "):
        return 1, 1
    return 0, 0


def _new_ranges(raw: str) -> tuple[tuple[int, int], ...]:
    if not raw.strip():
        return ()
    parsed = parse_unified_diff(raw)
    if not parsed:
        return ()
    file_diff = next(iter(parsed.values()))
    return _merge(sorted({*file_diff.added, *file_diff.context}))


def _merge(lines: list[int]) -> tuple[tuple[int, int], ...]:
    if not lines:
        return ()
    ranges: list[tuple[int, int]] = []
    start = previous = lines[0]
    for number in lines[1:]:
        if number == previous + 1:
            previous = number
            continue
        ranges.append((start, previous))
        start = previous = number
    ranges.append((start, previous))
    return tuple(ranges)
