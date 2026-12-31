"""La forma de un escenario de fallo: entrada/estado → `file:line` → resultado (009 V3)."""

from __future__ import annotations

import re

_ARROW = re.compile(r"\s*(?:→|->)\s*")
_FILE_LINE = re.compile(r"[^:\s]+:\d+")


def has_three_parts(scenario: str | None) -> bool:
    """¿El escenario traza entrada/estado → file:line → resultado?"""
    parts = [part for part in _ARROW.split((scenario or "").strip()) if part.strip()]
    return len(parts) >= 3 and bool(_FILE_LINE.search(parts[1]))
