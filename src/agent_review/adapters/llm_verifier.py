from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from agent_review.adapters.diff_parser import parse_unified_diff
from agent_review.adapters.tool_loop import LoopResult, citation_path, run_tool_loop
from agent_review.domain.models import (
    Finding,
    FindingReadings,
    ToolUsage,
    Verdict,
    VerificationResult,
)
from agent_review.node_prompts import VERIFIER_INSTRUCTIONS, VERIFIER_SYSTEM
from agent_review.orchestrator import protected_subject_policy
from agent_review.output_budgets import VERIFIER_MAX_TOKENS
from agent_review.ports.budget import BudgetPort
from agent_review.ports.context import (
    ContextLimits,
    ContextReaderPort,
    ReadUnavailable,
    ToolError,
)
from agent_review.ports.llm import LlmPort
from agent_review.scope import split_diff

# Fabrica por review: (repo, head_sha, base_sha, diff) → lector anclado al commit.
OpenReader = Callable[[str, str, str, str], ContextReaderPort]

# El escenario de fallo obliga a recorrer la ruta (009 V3). El texto vive en
# `node_prompts`: de fábrica es el que refuta, no el que aprueba por defecto.
_VERDICTS = frozenset(v.value for v in Verdict)


def _with_protected_policy(system: str) -> str:
    """La norma común del validador de la skill entra en el sistema (065 D9)."""
    if "<protected-subject-policy>" in system:
        return system
    return f"{system.rstrip()}\n\n{protected_subject_policy()}"


class LlmVerifier:
    """Verificador adversarial sobre el bucle *ReAct* de 016 (009 VF5).

    No reimplementa el bucle: aporta el objeto final (el veredicto) y el *prompt*
    que refuta. La adjudicacion mecanica (cita servida, escenario) la hace el
    nodo `verify` (VF6); aqui solo se traduce la respuesta del modelo a
    `VerificationResult`, o `UNPROVEN` si el bucle cierra sin veredicto.

    El lector puede ser fijo (tests con fixture) o una fabrica `open_reader`
    (worker: un lector por review anclado a repo/head/diff, VF8).
    """

    def __init__(
        self,
        llm: LlmPort,
        reader: ContextReaderPort | None = None,
        *,
        open_reader: OpenReader | None = None,
        limits: ContextLimits | None = None,
        budget: BudgetPort | None = None,
        name: str = "verifier",
        max_tokens: int = VERIFIER_MAX_TOKENS,
        system: str | None = None,
        instructions: str | None = None,
    ) -> None:
        if reader is None and open_reader is None:
            raise ValueError("LlmVerifier exige `reader` o `open_reader`")
        self.name = name
        self._llm = llm
        self._reader = reader
        self._open_reader = open_reader
        self._limits = limits or ContextLimits()
        self._budget = budget
        self._max_tokens = max_tokens
        self._system = _with_protected_policy(VERIFIER_SYSTEM if system is None else system)
        self._instructions = VERIFIER_INSTRUCTIONS if instructions is None else instructions
        # La última llamada. El nodo `verify` los suma; cero si no llegó al modelo.
        self.last_tokens = 0
        self.last_tool_usage: ToolUsage | None = None

    def verify(
        self,
        finding: Finding,
        *,
        repo: str,
        head_sha: str,
        base_sha: str = "",
        diff: str = "",
        review_key: str = "",
        readings: FindingReadings | None = None,
    ) -> VerificationResult:
        """`readings` (048 D6): lo que el revisor leyó y lo que citó sin leer.

        Una ruta de `unread_cited` que no existe en `head` (o está vetada) cierra
        en el acto con `unproven`; una que ahora no se pudo leer, no. Un
        `confirmed` sin haber leído esas rutas se rechaza mientras quede cupo;
        agotado, se guarda `unproven` y el motivo nombra la ruta.
        """
        if self._open_reader is not None:
            reader: ContextReaderPort = self._open_reader(repo, head_sha, base_sha, diff)
        else:
            fixed = self._reader
            if fixed is None:
                raise RuntimeError("LlmVerifier sin reader ni open_reader")
            reader = fixed
        self.last_tokens = 0
        self.last_tool_usage = None
        self.last_cached: int | None = None
        readings = readings or FindingReadings()
        unread = _unread_paths(readings)
        hunk = _hunk_for(finding.file, diff) if diff else ""
        ranges = {finding.file: _hunk_ranges(hunk)} if hunk else {}
        missing = next((path for path in unread if _exists(reader, path) is False), None)
        if missing is not None:
            return VerificationResult(
                finding_id=_finding_id(finding),
                verdict=Verdict.UNPROVEN,
                reason=f"la ruta citada `{missing}` no existe en head o no se puede leer",
                diff_ranges=ranges,
            )

        def accept(data: dict[str, Any], loop: LoopResult) -> str | None:
            if str(data.get("verdict", "")).strip().lower() != Verdict.CONFIRMED.value:
                return None
            pending = _not_read(unread, loop)
            if not pending:
                return None
            return (
                "para confirmar tienes que leer lo que el revisor cito sin leer: "
                + ", ".join(pending)
                + "."
            )

        loop = run_tool_loop(
            self._llm,
            system=self._system,
            prompt=_build_prompt(finding, diff, self._instructions, readings),
            reader=reader,
            limits=self._limits,
            is_final=_is_verdict,
            budget=self._budget,
            review_key=review_key,
            max_tokens=self._max_tokens,
            accept_final=accept if unread else None,
        )
        self.last_tokens = loop.usage
        self.last_cached = loop.cached_tokens
        self.last_tool_usage = ToolUsage(
            turns=loop.turns,
            tool_calls=loop.tool_calls,
            bytes_served=loop.bytes_served,
            files_read=list(loop.readings.files_read()),
        )
        result = _to_result(finding, loop).model_copy(update={"diff_ranges": ranges})
        pending = _not_read(unread, loop)
        if result.verdict is Verdict.CONFIRMED and pending:
            note = "no leyó " + ", ".join(f"`{path}`" for path in pending)
            note += ", que el revisor citó sin leer"
            reason = f"{result.reason}; {note}" if result.reason else note
            return result.model_copy(
                update={"verdict": Verdict.UNPROVEN, "reason": reason, "failure_scenario": None}
            )
        return result


def _is_verdict(data: dict[str, Any]) -> bool:
    """¿Es el objeto final del verificador y no una peticion de herramientas?"""
    if "tools" in data and "verdict" not in data:
        return False
    return str(data.get("verdict", "")).strip().lower() in _VERDICTS


def _unread_paths(readings: FindingReadings) -> list[str]:
    """Rutas distintas de `unread_cited`, en su orden."""
    paths = (citation_path(item) or item.strip() for item in readings.unread_cited)
    return list(dict.fromkeys(path for path in paths if path))


def _not_read(paths: list[str], loop: LoopResult) -> list[str]:
    read = set(loop.readings.files_read())
    return [path for path in paths if path not in read]


def _exists(reader: ContextReaderPort, path: str) -> bool | None:
    """¿Se puede leer `path` en `head`? `None` si ahora no se sabe.

    `False` es que no está, o que está vetada o es insegura: el verificador no la
    podría leer nunca. Un fallo de lectura (VCS caído, 5xx, timeout) es `None`: la
    ruta quizá exista, y cerrar el hallazgo por eso sería mentir en el motivo.
    """
    try:
        return reader.read_file(path, start=1, end=1) is not None
    except ReadUnavailable:
        return None
    except ToolError:
        return False


def _hunk_ranges(hunk: str) -> list[tuple[int, int]]:
    """Tramos de líneas del lado nuevo que trae el hunk (añadidas y contexto)."""
    lines: set[int] = set()
    for file_diff in parse_unified_diff(hunk).values():
        lines.update(file_diff.added)
        lines.update(file_diff.context)
    ranges: list[tuple[int, int]] = []
    for line in sorted(lines):
        if ranges and line == ranges[-1][1] + 1:
            ranges[-1] = (ranges[-1][0], line)
        else:
            ranges.append((line, line))
    return ranges


def _build_prompt(
    finding: Finding,
    diff: str,
    instructions: str = VERIFIER_INSTRUCTIONS,
    readings: FindingReadings | None = None,
) -> str:
    files = [path for path, _ in split_diff(diff)] if diff else []
    hunk = _hunk_for(finding.file, diff) if diff else ""
    readings = readings or FindingReadings()
    payload = {
        "finding": {
            "id": finding.id,
            "title": finding.title,
            "severity": finding.severity.value,
            "file": finding.file,
            "line": finding.line,
            "why_it_matters": finding.why_it_matters,
            "evidence": list(finding.evidence),
            "failure_scenario": finding.failure_scenario,
        },
        "diff_files": files,
        "hunk": hunk or "(sin hunk del fichero en el diff)",
        # 048 D6: lo que el revisor leyó (`served`) y lo que citó sin leer
        # (`unread_cited`). Para confirmar hay que leer las rutas de la segunda.
        "served": list(readings.served),
        "unread_cited": list(readings.unread_cited),
    }
    if readings.unread_cited:
        payload["unread_cited_note"] = (
            "El revisor cito estas rutas sin leerlas. Leelas antes de confirmar; "
            "un refuted no lo exige."
        )
    return (
        f"{instructions}\n\n"
        "Hallazgo a verificar:\n"
        f"{json.dumps(payload, ensure_ascii=False, indent=2)}"
    )


def _hunk_for(path: str, diff: str) -> str:
    for file_path, block in split_diff(diff):
        if file_path == path:
            return block
    return ""


def _finding_id(finding: Finding) -> str:
    return finding.id or f"{finding.file}:{finding.line}:{finding.title}"


def _to_result(finding: Finding, loop: LoopResult) -> VerificationResult:
    finding_id = _finding_id(finding)
    files_read = loop.readings.files_read()
    if loop.data is None:
        reason = (
            "sin veredicto antes del tope"
            if loop.final_forced or loop.turns or loop.tool_calls
            else "sin veredicto del modelo"
        )
        return VerificationResult(
            finding_id=finding_id,
            verdict=Verdict.UNPROVEN,
            files_read=files_read,
            reason=reason,
        )

    raw = str(loop.data.get("verdict", "")).strip().lower()
    try:
        verdict = Verdict(raw)
    except ValueError:
        return VerificationResult(
            finding_id=finding_id,
            verdict=Verdict.UNPROVEN,
            files_read=files_read,
            reason=f"veredicto desconocido: {raw!r}",
        )

    evidence_raw = loop.data.get("evidence") or []
    evidence = [str(item) for item in evidence_raw] if isinstance(evidence_raw, list) else []
    scenario = loop.data.get("failure_scenario")
    if scenario is not None:
        scenario = str(scenario).strip() or None
    reason = str(loop.data.get("reason", "")).strip()
    return VerificationResult(
        finding_id=finding_id,
        verdict=verdict,
        failure_scenario=scenario,
        evidence=evidence,
        files_read=files_read,
        reason=reason,
    )
