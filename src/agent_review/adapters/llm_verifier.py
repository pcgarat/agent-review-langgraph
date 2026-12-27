from __future__ import annotations

import copy
import json
from collections.abc import Callable, Sequence
from typing import Any

from agent_review.adapters.diff_parser import parse_unified_diff
from agent_review.adapters.tool_loop import (
    LoopResult,
    _with_protocol,
    citation_path,
    run_tool_loop,
)
from agent_review.domain.models import (
    UNREAD_NO_BUDGET,
    Finding,
    FindingReadings,
    ToolUsage,
    Verdict,
    VerificationResult,
)
from agent_review.node_prompts import VERIFIER_INSTRUCTIONS, VERIFIER_SYSTEM
from agent_review.orchestrator import protected_subject_policy
from agent_review.output_budgets import VERIFIER_MAX_TOKENS
from agent_review.ports.budget import BudgetPort, reserve_tokens
from agent_review.ports.context import (
    ContextLimits,
    ContextReaderPort,
    ReadUnavailable,
    ToolError,
    reader_capabilities,
)
from agent_review.ports.llm import LlmPort
from agent_review.scope import split_diff
from agent_review.tokens import estimate_tokens

# Fabrica por review: (repo, head_sha, base_sha, diff) → lector anclado al commit.
OpenReader = Callable[[str, str, str, str], ContextReaderPort]

# El escenario de fallo obliga a recorrer la ruta (009 V3). El texto vive en
# `node_prompts`: de fábrica es el que refuta, no el que aprueba por defecto.
_VERDICTS = frozenset(v.value for v in Verdict)

# El bucle cerró sin el objeto final: el hallazgo queda sin juzgar.
NO_VERDICT_AT_CAP = "sin veredicto antes del tope"
NO_VERDICT_FROM_MODEL = "sin veredicto del modelo"
NO_VERDICT_REASONS = frozenset({NO_VERDICT_AT_CAP, NO_VERDICT_FROM_MODEL})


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
        self.last_cached: int | None = None

    def fork(self) -> LlmVerifier:
        """Otra instancia para verificar a la vez (080 D3).

        Comparte el modelo, el lector, los límites, el presupuesto y los textos; no
        comparte `last_*`, que el nodo lee justo después de cada `verify`.
        """
        clone = copy.copy(self)
        clone.last_tokens = 0
        clone.last_tool_usage = None
        clone.last_cached = None
        return clone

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
        self.last_cached = None
        readings = readings or FindingReadings()
        unread = _keep_unread(list(readings.unread_cited), diff, reader)
        hunk = _hunk_for(finding.file, diff) if diff else ""
        ranges = {finding.file: _hunk_ranges(hunk)} if hunk else {}
        missing = next(
            (path for path in unread if _exists(reader, _cited_path(path)) is False), None
        )
        if missing is not None:
            return VerificationResult(
                finding_id=_finding_id(finding),
                verdict=Verdict.UNPROVEN,
                reason=f"la ruta citada `{missing}` no existe en head o no se puede leer",
                diff_ranges=ranges,
            )
        # 073 D2: sin turno con herramientas no hay llamada. El bucle cede el
        # primer turno al final forzado cuando `reserve` falla, y un veredicto
        # escrito sin poder leer gasta tokens y no informa. Se reserva y se
        # devuelve en el acto: solo se comprueba el saldo del primer turno. La
        # estimación lleva el mismo `system` efectivo que usará el bucle (con el
        # protocolo de herramientas pegado): si faltara, la comprobación pasaría
        # y el primer `reserve` del bucle fallaría, cayendo al turno final.
        turn_prompt = _build_prompt(finding, diff, self._instructions, readings, unread)
        effective_system = _with_protocol(
            self._system,
            read_state=False,
            read_diff=False,
            capabilities=reader_capabilities(reader),
        )
        probe = estimate_tokens(effective_system, turn_prompt) + self._max_tokens
        if not reserve_tokens(self._budget, review_key, probe):
            return VerificationResult(
                finding_id=_finding_id(finding),
                verdict=Verdict.UNPROVEN,
                reason=UNREAD_NO_BUDGET,
                diff_ranges=ranges,
            )
        # 080 D3: la reserva no se suelta: es la del primer turno del bucle. Con
        # candidatos en paralelo, soltarla dejaba que otra rama la gastara y el
        # primer turno caía al final forzado, sin leer (D42). Si el bucle falla
        # antes de usarla, la devuelve él.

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
            prompt=turn_prompt,
            reader=reader,
            limits=self._limits,
            is_final=_is_verdict,
            budget=self._budget,
            review_key=review_key,
            max_tokens=self._max_tokens,
            accept_final=accept if unread else None,
            prepaid=probe if self._budget is not None and review_key else 0,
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
            note = "no leyó " + ", ".join(f"`{_cited_path(path)}`" for path in pending)
            note += ", que el revisor citó sin leer"
            reason = f"{result.reason}; {note}" if result.reason else note
            return result.model_copy(
                update={"verdict": Verdict.UNPROVEN, "reason": reason, "failure_scenario": None}
            )
        return result


def _keep_unread(citations: Sequence[str], diff: str, reader: ContextReaderPort) -> list[str]:
    """Citas de `unread_cited` que de verdad se pueden leer (073 D3).

    Cada cita se resuelve contra el diff conservando su `:línea`
    (`worker/main.py:12` → `src/.../worker/main.py:12`). Una que no casa con el
    diff se pregunta a `_exists`: si existe (o no se sabe) se conserva —es el
    llamador de otro fichero— y si no existe se ignora, así que no cierra el
    hallazgo. La que casa con el diff se conserva aunque `_exists` la niegue: la
    comprobación de existencia la hace el propio `verify`.
    """
    if not citations:
        return []
    diff_paths = [path for path, _ in split_diff(diff)] if diff else []
    kept: list[str] = []
    for citation in citations:
        path = citation_path(citation) or citation.strip()
        if not path:
            continue
        resolved = resolve_cited(path, diff_paths) if diff_paths else None
        if resolved is not None:
            kept.append(resolved + citation.strip()[len(path) :])
        elif _exists(reader, path) is not False:
            kept.append(citation.strip())
    return list(dict.fromkeys(kept))


def _is_verdict(data: dict[str, Any]) -> bool:
    """¿Es el objeto final del verificador y no una peticion de herramientas?"""
    if "tools" in data and "verdict" not in data:
        return False
    return str(data.get("verdict", "")).strip().lower() in _VERDICTS


def resolve_cited(citation: str, diff_paths: Sequence[str]) -> str | None:
    """Resuelve una cita abreviada contra las rutas del diff (073 D3).

    `worker/main.py` casan con `src/agent_review/worker/main.py` si es la única
    ruta del diff que acaba en `/worker/main.py`. Devuelve la ruta del diff igual o
    la única que acaba en `/<cita>`; `None` si no casa, si casan varias o si el
    texto no tiene forma de ruta de fichero (sin extensión, `/` inicial o con
    espacios). Pura: el llamador decide qué hacer con el `None`.
    """
    text = citation.strip()
    candidates = list(dict.fromkeys(path for path in diff_paths if path))
    if text in candidates:
        return text
    if not _looks_like_path(text):
        return None
    suffix = "/" + text.lstrip("./")
    matches = [path for path in candidates if path.endswith(suffix)]
    return matches[0] if len(matches) == 1 else None


def _looks_like_path(text: str) -> bool:
    """¿Tiene forma de ruta de fichero relativa con extensión?"""
    if not text or text.startswith("/") or any(ch.isspace() for ch in text):
        return False
    name = text.rsplit("/", 1)[-1]
    return "." in name and not name.startswith(".") and not name.endswith(".")


def _cited_path(citation: str) -> str:
    """Ruta de una cita `ruta:línea` (la cita entera si no la declara)."""
    return citation_path(citation) or citation.strip()


def _not_read(paths: list[str], loop: LoopResult) -> list[str]:
    read = set(loop.readings.files_read())
    return [path for path in paths if _cited_path(path) not in read]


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
    unread: Sequence[str] | None = None,
) -> str:
    files = [path for path, _ in split_diff(diff)] if diff else []
    hunk = _hunk_for(finding.file, diff) if diff else ""
    readings = readings or FindingReadings()
    # 073 D3: el prompt lleva las rutas ya resueltas contra el diff; si no, el
    # modelo pide `worker/main.py` y el lector no lo sirve.
    unresolved = list(readings.unread_cited)
    cited = list(unread) if unread is not None else unresolved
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
        "unread_cited": cited,
    }
    if cited:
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
            NO_VERDICT_AT_CAP
            if loop.final_forced or loop.turns or loop.tool_calls
            else NO_VERDICT_FROM_MODEL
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
