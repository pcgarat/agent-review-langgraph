"""Reducción del diff sin modelo (060 D2).

Una función pura sobre el texto unificado. Un renombrado sin hunks sale del
efectivo. Un bloque movido deja el cuerpo en el destino y reduce la copia
borrada del origen a una marca. Un hunk que solo cambia espacios interiores
desaparece. El espacio al principio de la línea no se pliega: un dedentado se
queda.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from agent_review.scope import split_diff

_HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
_RENAME_FROM = re.compile(r"^rename from (.+)$", re.MULTILINE)
_RENAME_TO = re.compile(r"^rename to (.+)$", re.MULTILINE)
_INTERIOR = re.compile(r"[ \t]{2,}")


@dataclass(frozen=True)
class _Line:
    kind: str  # " ", "+", "-"
    text: str
    old: int | None = None
    new: int | None = None
    drop: bool = False
    marker: str = ""


@dataclass(frozen=True)
class _Run:
    path: str
    kind: str
    start: int
    lines: tuple[int, ...]  # indices into the file's line list


def reduce_diff(diff: str, *, min_lines: int = 8) -> tuple[str, list[str]]:
    """Diff efectivo y los motivos, en orden estable."""
    reductions: list[str] = []
    parts: list[str] = []
    removed: list[tuple[str, list[_Line]]] = []
    added: list[tuple[str, list[_Line]]] = []
    files: list[tuple[str, list[_Line], str]] = []
    for path, block in split_diff(diff):
        rename = _rename_only(block)
        if rename is not None:
            reductions.append(f"renombrado de {rename[0]} a {rename[1]}")
            continue
        lines = _parse_block(block)
        if not lines:
            continue
        _drop_whitespace_hunks(lines, reductions, path)
        files.append((path, lines, block))
        removed.append((path, lines))
        added.append((path, lines))
    _mark_moves(removed, added, min_lines=max(1, min_lines), reductions=reductions)
    for path, lines, _block in files:
        rendered = _render(path, lines)
        if rendered:
            parts.append(rendered)
    return "".join(parts), reductions


def _rename_only(block: str) -> tuple[str, str] | None:
    if "@@" in block:
        return None
    source = _RENAME_FROM.search(block)
    dest = _RENAME_TO.search(block)
    if source is None or dest is None:
        return None
    return source.group(1).strip(), dest.group(1).strip()


def _parse_block(block: str) -> list[_Line]:
    lines: list[_Line] = []
    old = new = 0
    in_hunk = False
    for raw in block.splitlines():
        hunk = _HUNK.match(raw)
        if hunk:
            old = int(hunk.group(1))
            new = int(hunk.group(3))
            in_hunk = True
            lines.append(_Line(kind="@", text=raw))
            continue
        header = raw.startswith(
            (
                "diff --git",
                "---",
                "+++",
                "index ",
                "rename ",
                "similarity ",
                "dissimilarity ",
                "new file",
                "deleted file",
            )
        )
        if not in_hunk or header:
            continue
        if raw.startswith("+"):
            lines.append(_Line(kind="+", text=raw[1:], new=new))
            new += 1
        elif raw.startswith("-"):
            lines.append(_Line(kind="-", text=raw[1:], old=old))
            old += 1
        elif raw.startswith("\\"):
            continue
        else:
            text = raw[1:] if raw.startswith(" ") else raw
            lines.append(_Line(kind=" ", text=text, old=old, new=new))
            old += 1
            new += 1
    return lines


def _fold(text: str) -> str:
    """Espacios interiores plegados. El principio de la línea se queda."""
    index = 0
    while index < len(text) and text[index] in " \t":
        index += 1
    return text[:index] + _INTERIOR.sub(" ", text[index:])


def _drop_whitespace_hunks(lines: list[_Line], reductions: list[str], path: str) -> None:
    """Un hunk cuyas líneas quitadas y añadidas casan salvo espacios interiores, fuera."""
    start = 0
    while start < len(lines):
        if lines[start].kind != "@":
            start += 1
            continue
        end = start + 1
        while end < len(lines) and lines[end].kind != "@":
            end += 1
        hunk = lines[start + 1 : end]
        removed = [line for line in hunk if line.kind == "-"]
        added = [line for line in hunk if line.kind == "+"]
        if (
            removed
            and len(removed) == len(added)
            and all(
                _fold(left.text) == _fold(right.text) and left.text != right.text
                for left, right in zip(removed, added, strict=True)
            )
        ):
            for index in range(start + 1, end):
                if lines[index].kind in "+-":
                    lines[index] = _Line(
                        kind=lines[index].kind,
                        text=lines[index].text,
                        old=lines[index].old,
                        new=lines[index].new,
                        drop=True,
                    )
            reductions.append(f"espacios interiores en {path}")
        start = end


def _runs(path: str, lines: list[_Line], kind: str) -> list[_Run]:
    found: list[_Run] = []
    index = 0
    while index < len(lines):
        line = lines[index]
        if line.kind != kind or line.drop or line.marker:
            index += 1
            continue
        start_index = index
        while (
            index < len(lines)
            and lines[index].kind == kind
            and not lines[index].drop
            and not lines[index].marker
        ):
            index += 1
        number = lines[start_index].old if kind == "-" else lines[start_index].new
        found.append(
            _Run(
                path=path,
                kind=kind,
                start=number or 0,
                lines=tuple(range(start_index, index)),
            )
        )
    return found


def _mark_moves(
    removed_files: list[tuple[str, list[_Line]]],
    added_files: list[tuple[str, list[_Line]]],
    *,
    min_lines: int,
    reductions: list[str],
) -> None:
    from difflib import SequenceMatcher

    removed_runs: list[tuple[list[_Line], _Run]] = []
    added_runs: list[tuple[list[_Line], _Run]] = []
    for path, lines in removed_files:
        removed_runs.extend((lines, run) for run in _runs(path, lines, "-"))
    for path, lines in added_files:
        added_runs.extend((lines, run) for run in _runs(path, lines, "+"))
    clear: list[tuple[int, list[_Line], _Run, int, list[_Line], _Run, int]] = []
    for r_lines, removed in removed_runs:
        r_norm = [_fold(r_lines[index].text) for index in removed.lines]
        for a_lines, added in added_runs:
            if removed.path == added.path:
                continue
            a_norm = [_fold(a_lines[index].text) for index in added.lines]
            matcher = SequenceMatcher(a=r_norm, b=a_norm, autojunk=False)
            for block in matcher.get_matching_blocks():
                if block.size >= min_lines:
                    clear.append((block.size, r_lines, removed, block.a, a_lines, added, block.b))
    clear.sort(
        key=lambda item: (-item[0], item[2].path, item[2].start, item[5].path, item[5].start)
    )
    used_removed: set[tuple[str, int]] = set()
    used_added: set[tuple[str, int]] = set()
    for size, r_lines, removed, r_at, a_lines, added, a_at in clear:
        r_ids = [(removed.path, removed.lines[r_at + offset]) for offset in range(size)]
        a_ids = [(added.path, added.lines[a_at + offset]) for offset in range(size)]
        if any(item in used_removed for item in r_ids) or any(item in used_added for item in a_ids):
            continue
        used_removed.update(r_ids)
        used_added.update(a_ids)
        src_line = r_lines[removed.lines[r_at]].old or 0
        dst_line = a_lines[added.lines[a_at]].new or 0
        note = f"movido de {removed.path}:{src_line} a {added.path}:{dst_line}"
        reductions.append(note)
        for offset, index in enumerate(removed.lines[r_at : r_at + size]):
            current = r_lines[index]
            r_lines[index] = _Line(
                kind="-",
                text=note if offset == 0 else current.text,
                old=current.old,
                new=current.new,
                drop=offset != 0,
                marker=note if offset == 0 else "",
            )


def _render(path: str, lines: list[_Line]) -> str:
    body = [line for line in lines if line.kind != "@" and not line.drop]
    if not any(line.kind in "+-" for line in body):
        return ""
    chunks: list[str] = []
    index = 0
    while index < len(body):
        hunk: list[_Line] = []
        while index < len(body):
            hunk.append(body[index])
            index += 1
            if index < len(body) and _gap(hunk[-1], body[index]):
                break
        chunks.append(_format_hunk(hunk))
    header = f"diff --git a/{path} b/{path}\n--- a/{path}\n+++ b/{path}\n"
    return header + "".join(chunks)


def _gap(left: _Line, right: _Line) -> bool:
    if left.kind == "+" or right.kind == "+":
        if left.new is None or right.new is None:
            return False
        return right.new > (left.new + (0 if left.kind == "-" else 1))
    if left.old is None or right.old is None:
        return False
    return right.old > left.old + 1


def _format_hunk(lines: list[_Line]) -> str:
    old_start = next((line.old for line in lines if line.old is not None), 1) or 1
    new_start = next((line.new for line in lines if line.new is not None), 1) or 1
    old_count = sum(1 for line in lines if line.kind != "+")
    new_count = sum(1 for line in lines if line.kind != "-")
    rendered = [f"@@ -{old_start},{old_count} +{new_start},{new_count} @@\n"]
    for line in lines:
        text = line.marker or line.text
        rendered.append(f"{line.kind}{text}\n")
    return "".join(rendered)
