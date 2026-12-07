"""Cuaderno de lotes ya cerrados (042 D2).

Lo arma el código, no el modelo: una línea por hallazgo ya anclado y los
ficheros cuya tanda cerró. No lleva el diff de esos lotes ni lo que L0 tiró.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

from agent_review.domain.models import Finding, Severity

_HEADER = "CUADERNO (lotes anteriores de esta persona):"
_RANK = {Severity.P0: 0, Severity.P1: 1, Severity.P2: 2, Severity.P3: 3}


def render_notebook(
    findings: Sequence[Finding],
    files: Sequence[str],
    max_chars: int,
) -> str:
    """El bloque del prompt, o `""` si el dial es 0 o ni la cabecera cabe.

    Los hallazgos van de más grave a menos y, a igual gravedad, en el orden en
    que se anclaron. Lo que no cabe se cae por el final. La lista de ficheros
    cede antes: si no entra entera, se corta y termina en `… y N más`.
    """
    if max_chars <= 0 or len(_HEADER) > max_chars or (not findings and not files):
        return ""
    lines = [
        f"- [{finding.severity.value}] {finding.file}:{finding.line} {finding.title}"
        for finding in sorted(findings, key=lambda finding: _RANK[finding.severity])
    ]

    def assemble(kept: int, file_line: str) -> str:
        parts = [_HEADER, *lines[:kept]]
        dropped = len(lines) - kept
        if file_line:
            parts.append(file_line)
        if dropped:
            parts.append(f"… {dropped} hallazgos no caben")
        return "\n".join(parts)

    kept = len(lines)
    while kept >= 0 and len(assemble(kept, "")) > max_chars:
        kept -= 1
    if kept < 0:
        return ""
    text = assemble(kept, _fit_files(files, lambda line: len(assemble(kept, line)) <= max_chars))
    return "" if text == _HEADER else text


def _fit_files(files: Sequence[str], fits: Callable[[str], bool]) -> str:
    """La línea de ficheros que cabe, o `""` si la lista cede entera."""
    if not files:
        return ""
    prefix = "Ficheros ya revisados: "
    full = prefix + ", ".join(files)
    if fits(full):
        return full
    for keep in range(len(files) - 1, 0, -1):
        dropped = len(files) - keep
        line = f"{prefix}{', '.join(files[:keep])} … y {dropped} más"
        if fits(line):
            return line
    return ""
