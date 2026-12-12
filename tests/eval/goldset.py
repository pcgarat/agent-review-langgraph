"""Descubrimiento del gold set sintético y diff estable entre sus árboles.

El diff no sale de `git`: el encabezado y los hunks los arma `difflib`, así el
`diff.patch` versionado no depende de la versión de git ni de `core.abbrev`.
"""

from __future__ import annotations

import difflib
from pathlib import Path

GOLD_DIR = Path(__file__).resolve().parent / "gold"

DIFFICULTIES = ("obvio", "local", "cruce", "sutil", "ajeno")
SIZES = ("S", "M", "L")


def diff_stats(diff: str) -> tuple[int, int]:
    """Ficheros tocados y líneas `+`/`-` de un diff, sin los encabezados."""
    files = sum(1 for line in diff.splitlines() if line.startswith("diff --git "))
    changed = 0
    for line in diff.splitlines():
        if line.startswith(("+++", "---")):
            continue
        if line.startswith(("+", "-")):
            changed += 1
    return files, changed


def band_ok(size: str, files: int, lines: int) -> bool:
    """S es un fichero corto, M una feature, L un PR de muchos ficheros."""
    if size == "S":
        return files == 1 and lines < 40
    if size == "M":
        return 4 <= files <= 6 and 60 <= lines <= 120
    if size == "L":
        return files >= 12 and lines >= 250
    return False


def discover(root: Path | None = None) -> list[Path]:
    """Directorios de caso, en orden de nombre. Cada uno trae `labels.yaml`."""
    base = root or GOLD_DIR
    return sorted(path.parent for path in base.glob("*/labels.yaml"))


def render_diff(base: Path, head: Path) -> str:
    """Diff unificado `diff --git` de `base` a `head`, con rutas POSIX ordenadas."""
    rels = sorted(set(_files(base)) | set(_files(head)))
    chunks: list[str] = []
    for rel in rels:
        old_path = base / rel
        new_path = head / rel
        old = old_path.read_text(encoding="utf-8") if old_path.is_file() else None
        new = new_path.read_text(encoding="utf-8") if new_path.is_file() else None
        if old == new:
            continue
        chunks.append(_file_diff(rel, old, new))
    return "".join(chunks)


def _files(root: Path) -> set[str]:
    if not root.is_dir():
        return set()
    found: set[str] = set()
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        if "__pycache__" in path.parts:
            continue
        found.add(path.relative_to(root).as_posix())
    return found


def _file_diff(rel: str, old: str | None, new: str | None) -> str:
    old_lines = _lines(old)
    new_lines = _lines(new)
    body = "".join(
        difflib.unified_diff(
            old_lines,
            new_lines,
            fromfile=f"a/{rel}",
            tofile=f"b/{rel}",
            n=3,
        )
    )
    header = f"diff --git a/{rel} b/{rel}\n"
    if old is None:
        header += "new file mode 100644\n"
    elif new is None:
        header += "deleted file mode 100644\n"
    return header + body


def _lines(text: str | None) -> list[str]:
    if text is None:
        return []
    if text == "":
        return []
    lines = text.splitlines(keepends=True)
    if lines and not lines[-1].endswith("\n"):
        lines[-1] += "\n"
    return lines
