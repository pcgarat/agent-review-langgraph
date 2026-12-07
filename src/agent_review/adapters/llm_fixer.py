from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from typing import Any

from agent_review.domain.models import Finding, FixResult, ProposedPatch
from agent_review.fix.patch import build_patch
from agent_review.node_prompts import FIXER_INSTRUCTIONS, FIXER_SYSTEM
from agent_review.outline import outline_text
from agent_review.ports.budget import BudgetPort, release_tokens, reserve_tokens
from agent_review.ports.llm import LlmPort, LlmReply

logger = logging.getLogger(__name__)

# Tope de la ventana entera (048 D7). Si no cabe, se cortan solo las líneas más
# largas, a la longitud justa para que quepa, y cada corte se anuncia.
_MAX_WINDOW_CHARS = 60_000
# Lo que ocupa el aviso « …[línea cortada: N caracteres]», con holgura.
_CUT_NOTICE_CHARS = 40
_MAX_OUTLINE_CHARS = 20_000
DEFAULT_WINDOW_LINES = 400
_MAX_TOKENS = 2048
_CHARS_PER_TOKEN = 4


def _estimate_tokens(text: str) -> int:
    return len(text) // _CHARS_PER_TOKEN


@dataclass(frozen=True)
class FixWindow:
    """Tramo del fichero que ve el corrector: `start`–`end`, 1-based e inclusivo."""

    start: int
    end: int
    text: str
    total_lines: int
    # Líneas (absolutas) que la ventana mostró cortadas: un parche que las toque
    # se escribiría sobre un texto que el modelo no vio entero.
    cut_lines: frozenset[int] = field(default_factory=frozenset)

    @property
    def whole_file(self) -> bool:
        return self.start <= 1 and self.end >= self.total_lines


def fix_window(source: str, line: int, window_lines: int = DEFAULT_WINDOW_LINES) -> FixWindow:
    """Ventana de `window_lines` líneas alrededor de `line`, numerada (048 D7).

    Cerca del principio o del final se desplaza en vez de encogerse. Cada línea
    lleva delante su número absoluto en el fichero, como `number_diff`.
    """
    lines = source.splitlines()
    total = len(lines)
    size = max(1, window_lines)
    if total <= size:
        start, end = 1, total
    else:
        anchor = min(max(1, line), total)
        start = max(1, anchor - size // 2)
        end = start + size - 1
        if end > total:
            end = total
            start = total - size + 1
    shown = lines[start - 1 : end]
    cap = _line_cap([len(text) for text in shown], _MAX_WINDOW_CHARS)
    numbered: list[str] = []
    cut: set[int] = set()
    for offset, text in enumerate(shown):
        if cap is not None and len(text) > cap:
            text = f"{text[:cap]} …[línea cortada: {len(text)} caracteres]"
            cut.add(start + offset)
        numbered.append(f"{start + offset:>6} {text}")
    return FixWindow(
        start=start,
        end=end,
        text="\n".join(numbered),
        total_lines=total,
        cut_lines=frozenset(cut),
    )


def _line_cap(lengths: list[int], limit: int) -> int | None:
    """Longitud máxima de línea para que la ventana quepa en `limit`; `None` si ya cabe.

    Es la mayor que cabe: solo se cortan las líneas más largas que ella, y una
    línea corta nunca se toca para hacer sitio a una larga.
    """
    if sum(lengths) <= limit:
        return None
    low, high = 0, max(lengths)
    while low < high:
        middle = (low + high + 1) // 2
        cost = sum(length if length <= middle else middle + _CUT_NOTICE_CHARS for length in lengths)
        if cost <= limit:
            low = middle
        else:
            high = middle - 1
    return low


class LlmFixer:
    """Fixer sobre el `LlmPort` existente (E2: LLM primero).

    Comparte el presupuesto de tokens con las personas: no se gasta en proponer un
    parche si la review ya agoto el presupuesto. Un fallo transitorio sube para que
    el nodo `fix` lo reintente; los agotados se registran y el fix queda `FAILED`.
    """

    def __init__(
        self,
        *,
        llm: LlmPort,
        max_tokens: int = _MAX_TOKENS,
        budget: BudgetPort | None = None,
        max_fix_lines: int = 30,
        system: str | None = None,
        instructions: str | None = None,
        window_lines: int = DEFAULT_WINDOW_LINES,
    ) -> None:
        self._llm = llm
        self._window_lines = max(1, window_lines)
        self._max_tokens = max_tokens
        self._system = FIXER_SYSTEM if system is None else system
        self._instructions = FIXER_INSTRUCTIONS if instructions is None else instructions
        # Contador **propio** del fix (017 B11): el adaptador se construye con la
        # clave `budget:fix`, distinta de la de la review. La aprobacion humana puede
        # tardar mas que el TTL de la review y una review cara no debe dejar sin fix
        # lo aprobado.
        self._budget = budget
        self._max_fix_lines = max_fix_lines
        self.last_estimated_tokens = 0
        self.last_usage: LlmReply | None = None
        self.tokens_used = 0

    def propose(
        self,
        finding: Finding,
        *,
        source: str,
        previous: FixResult | None,
        review_key: str = "",
    ) -> ProposedPatch:
        window = fix_window(source, finding.line, self._window_lines)
        prompt = self._prompt(finding, source, previous, window)
        estimated = _estimate_tokens(self._system) + _estimate_tokens(prompt) + self._max_tokens
        self.last_estimated_tokens = estimated
        if not reserve_tokens(self._budget, review_key, estimated):
            raise FixBudgetExceeded(
                f"el coste estimado ({estimated} tokens) no cabe en el presupuesto del fix"
            )
        try:
            reply = self._llm.complete(
                system=self._system,
                prompt=prompt,
                max_tokens=self._max_tokens,
                json_mode="json_object",
            )
        except Exception:
            # La reserva no llego a gastarse: se devuelve antes de subir (B8).
            release_tokens(self._budget, review_key, estimated)
            raise
        if self._budget is not None and review_key:
            self._budget.commit(review_key, estimated, reply.total_tokens)
        self.tokens_used += reply.total_tokens
        self.last_usage = reply
        return self._to_patch(reply.text, finding, source, window)

    def _prompt(
        self,
        finding: Finding,
        source: str,
        previous: FixResult | None,
        window: FixWindow | None = None,
    ) -> str:
        window = window or fix_window(source, finding.line, self._window_lines)
        parts = [
            self._instructions,
            f"FICHERO: {finding.file}",
            f"LINEA DEL HALLAZGO: {finding.line}",
            f"TITULO: {finding.title}",
            f"POR QUE IMPORTA: {finding.why_it_matters}",
        ]
        if finding.suggested_fix:
            parts.append(f"PISTA (de la persona que reviso): {finding.suggested_fix}")
        if previous is not None:
            parts.append(self._previous_context(previous))
        parts.append(
            f"VENTANA (lineas {window.start}-{window.end} de {window.total_lines}):\n{window.text}"
        )
        if not window.whole_file:
            index = outline_text(finding.file, source)
            if index:
                parts.append(f"OUTLINE (simbolos del fichero):\n{index[:_MAX_OUTLINE_CHARS]}")
        return "\n\n".join(parts)

    def _previous_context(self, previous: FixResult) -> str:
        """Salida real del intento anterior, acotada (spec §5.2)."""
        details: list[str] = ["INTENTO ANTERIOR FALLIDO:"]
        if previous.patch is not None:
            details.append(f"rango {previous.patch.start_line}-{previous.patch.end_line}")
        if previous.reason:
            details.append(f"motivo: {previous.reason}")
        for check in previous.checks:
            if check.ok:
                continue
            tail = (check.stderr_tail or check.stdout_tail).strip()
            if tail:
                details.append(f"{check.recipe} (exit {check.exit_code}):\n{tail}")
        return "\n".join(details)

    def _to_patch(
        self, raw: str, finding: Finding, source: str, window: FixWindow | None = None
    ) -> ProposedPatch:
        data = _parse_json(raw)
        if not isinstance(data, dict):
            raise FixNotProposed("el modelo no devolvio un objeto JSON")
        start = _as_int(data.get("start_line"))
        end = _as_int(data.get("end_line"))
        replacement = data.get("replacement")
        if start is None or start <= 0 or end is None or end < start:
            raise FixNotProposed("rango invalido o ausente en la respuesta del modelo")
        if end - start + 1 > self._max_fix_lines:
            raise FixNotProposed(
                f"el modelo propuso {end - start + 1} lineas "
                f"(> max_fix_lines={self._max_fix_lines})"
            )
        if not isinstance(replacement, str):
            raise FixNotProposed("falta el texto `replacement`")
        if start > len(source.splitlines()):
            raise FixNotProposed("el rango empieza mas alla del final del fichero")
        if window is not None and (start < window.start or end > window.end):
            raise FixNotProposed(
                f"el rango {start}-{end} cae fuera de la ventana {window.start}-{window.end}"
            )
        touched = sorted(n for n in (window.cut_lines if window else ()) if start <= n <= end)
        if touched:
            raise FixNotProposed(
                f"el rango {start}-{end} toca la línea {touched[0]}, que la ventana "
                "mostró cortada: el parche borraría lo que el modelo no vio"
            )
        return build_patch(
            finding, source=source, start_line=start, end_line=end, replacement=replacement
        )


class FixerError(RuntimeError):
    """Fallo del fixer (no transitorio salvo el heredado de `LlmPort`)."""


class FixNotProposed(FixerError):
    """El modelo no produjo un parche utilizable; se cuenta como intento."""


class FixBudgetExceeded(FixerError):
    """El presupuesto de tokens no permite proponer el parche."""


def _parse_json(raw: str) -> Any:
    text = raw.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    if not text:
        return None
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if 0 <= start < end:
            try:
                return json.loads(text[start : end + 1])
            except json.JSONDecodeError:
                return None
        return None


def _as_int(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    try:
        return int(str(value))
    except (TypeError, ValueError):
        return None


__all__ = [
    "FixBudgetExceeded",
    "FixNotProposed",
    "FixerError",
    "LlmFixer",
]
