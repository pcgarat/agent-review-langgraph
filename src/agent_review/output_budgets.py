"""Presupuestos de `max_tokens` que piden los adaptadores (056 D4).

Un solo sitio: los adaptadores lo importan y `GET /api/config` lo publica como
`output_budgets`. El escritorio no copia los números.
"""

from __future__ import annotations

PERSONA_MAX_TOKENS = 4096
TOOL_LOOP_MAX_TOKENS = 4096
VERIFIER_MAX_TOKENS = 4096
GROUPER_MAX_TOKENS = 8192
FIXER_MAX_TOKENS = 2048


def output_budgets() -> list[dict[str, int | str]]:
    return [
        {"caller": "persona", "max_tokens": PERSONA_MAX_TOKENS},
        {"caller": "bucle", "max_tokens": TOOL_LOOP_MAX_TOKENS},
        {"caller": "verificador", "max_tokens": VERIFIER_MAX_TOKENS},
        {"caller": "agrupador", "max_tokens": GROUPER_MAX_TOKENS},
        {"caller": "corrector", "max_tokens": FIXER_MAX_TOKENS},
    ]
