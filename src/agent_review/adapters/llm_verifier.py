from __future__ import annotations

import copy
import dataclasses
import json
import logging
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from agent_review.adapters.citation_lines import complete_citations
from agent_review.adapters.diff_parser import parse_unified_diff
from agent_review.adapters.text_utils import shorten_title
from agent_review.adapters.tool_loop import (
    LoopResult,
    _with_protocol,
    citation_line,
    citation_path,
    run_tool_loop,
)
from agent_review.domain.models import (
    NO_VERDICT_AT_CAP,
    NO_VERDICT_FROM_MODEL,
    NO_VERDICT_REPEATED,
    NO_VERDICT_UNKNOWN,
    NO_VERDICT_UNNAMED,
    UNREAD_NO_BUDGET,
    Finding,
    FindingReadings,
    Impact,
    ToolUsage,
    Trigger,
    Verdict,
    VerificationResult,
    keeps_severity,
)
from agent_review.domain.scenario import has_three_parts
from agent_review.node_prompts import VERIFIER_INSTRUCTIONS, VERIFIER_SYSTEM
from agent_review.orchestrator import protected_subject_policy
from agent_review.output_budgets import VERIFIER_MAX_TOKENS
from agent_review.ports.budget import BudgetPort, reserve_tokens
from agent_review.ports.context import (
    ContextLimits,
    ContextReaderPort,
    ReadResult,
    ReadUnavailable,
    ToolError,
    reader_capabilities,
)
from agent_review.ports.llm import FingerprintMismatch, LlmPort
from agent_review.scope import split_diff
from agent_review.tokens import estimate_tokens

# Fabrica por review: (repo, head_sha, base_sha, diff) → lector anclado al commit.
logger = logging.getLogger(__name__)

OpenReader = Callable[[str, str, str, str], ContextReaderPort]

# El escenario de fallo obliga a recorrer la ruta (009 V3). El texto vive en
# `node_prompts`: de fábrica es el que refuta, no el que aprueba por defecto.
_VERDICTS = frozenset(v.value for v in Verdict)
# `unreached` no lo elige el modelo: sale de su `trigger` (099).
_IMPACTS = frozenset(v.value for v in Impact) - {Impact.UNREACHED.value}
_TRIGGERS = frozenset(v.value for v in Trigger)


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
        """Un sitio de un solo hallazgo: mismo contrato que `verify_site`."""
        return self.verify_site(
            [finding],
            repo=repo,
            head_sha=head_sha,
            base_sha=base_sha,
            diff=diff,
            review_key=review_key,
            readings=None if readings is None else {_finding_id(finding): readings},
        )[0]

    def verify_site(
        self,
        findings: Sequence[Finding],
        *,
        repo: str,
        head_sha: str,
        base_sha: str = "",
        diff: str = "",
        review_key: str = "",
        readings: Mapping[str, FindingReadings] | None = None,
    ) -> list[VerificationResult]:
        """Juzga de una vez los hallazgos de un sitio: un resultado por hallazgo (096 D3).

        Pueden ser de varios ficheros: el modelo recibe el *hunk* de cada uno. Los que
        junta en un defecto comparten veredicto y `defect_ids`; uno que la respuesta no
        nombra, o nombra en dos defectos, queda solo y `unproven` (D6).

        `readings` (048 D6): lo que cada revisor leyó y lo que citó sin leer. Una ruta
        de `unread_cited` que no existe en `head` (o está vetada) cierra su hallazgo en
        el acto con `unproven`; una que ahora no se pudo leer, no. Un `confirmed` sin
        haber leído esas rutas se rechaza mientras quede cupo; agotado, se guarda
        `unproven` y el motivo nombra la ruta.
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
        if not findings:
            return []
        seeds = {
            _finding_id(finding): (readings or {}).get(_finding_id(finding)) or FindingReadings()
            for finding in findings
        }
        unread = {
            finding_id: _keep_unread(list(seed.unread_cited), diff, reader)
            for finding_id, seed in seeds.items()
        }
        ranges = {file: _hunk_ranges(hunk) for file, hunk in _hunks(findings, diff).items() if hunk}

        results: dict[str, VerificationResult] = {}
        for finding_id, paths in unread.items():
            missing = next(
                (path for path in paths if _exists(reader, _cited_path(path)) is False), None
            )
            if missing is not None:
                results[finding_id] = VerificationResult(
                    finding_id=finding_id,
                    verdict=Verdict.UNPROVEN,
                    reason=f"la ruta citada `{missing}` no existe en head o no se puede leer",
                    diff_ranges=ranges,
                )
        asked = [finding for finding in findings if _finding_id(finding) not in results]
        if asked:

            def judge(pending: Sequence[Finding]) -> list[VerificationResult]:
                return self._judge(
                    pending,
                    reader,
                    diff=diff,
                    review_key=review_key,
                    seeds=seeds,
                    unread=unread,
                    ranges=ranges,
                )

            judged = judge(asked)
            # Los que se quedan sin veredicto, aparte y una vez (099): se publicarían
            # degradados sin que nadie los haya mirado.
            for batch in _ask_again(asked, judged):
                first = (self.last_tokens, self.last_cached, self.last_tool_usage)
                self.last_tokens, self.last_cached, self.last_tool_usage = 0, None, None
                again: list[VerificationResult] = []
                try:
                    again = judge(batch)
                except FingerprintMismatch:
                    raise
                except Exception:
                    # Los de la primera respuesta ya tienen veredicto: no se pierden por esto.
                    logger.exception("Verificador: la segunda pregunta falló; quedan sueltos")
                self._add_to_last(*first)
                named = {item.finding_id for item in again}
                judged = [item for item in judged if item.finding_id not in named] + again
            anchors = {_finding_id(finding): finding for finding in asked}
            for result in judged:
                # Los de un defecto comparten la evidencia: todos miran la línea del primero.
                head = anchors[result.defect_ids[0] if result.defect_ids else result.finding_id]
                evidence = complete_citations(
                    result.evidence,
                    read=result.files_read,
                    ranges=ranges,
                    text_of=lambda path: _text_of(reader, path),
                    file=head.file,
                    line=head.line,
                )
                results[result.finding_id] = result.model_copy(
                    update={"diff_ranges": ranges, "evidence": evidence}
                )
        return [results[_finding_id(finding)] for finding in findings]

    def _add_to_last(self, tokens: int, cached: int | None, usage: ToolUsage | None) -> None:
        """Suma a `last_*` lo de la llamada anterior: el nodo los lee una vez por sitio."""
        self.last_tokens += tokens
        if cached is not None:
            self.last_cached = cached + (self.last_cached or 0)
        if usage is not None:
            last = self.last_tool_usage or ToolUsage()
            self.last_tool_usage = ToolUsage(
                turns=usage.turns + last.turns,
                tool_calls=usage.tool_calls + last.tool_calls,
                bytes_served=usage.bytes_served + last.bytes_served,
                files_read=list(dict.fromkeys([*usage.files_read, *last.files_read])),
            )

    def _judge(
        self,
        findings: Sequence[Finding],
        reader: ContextReaderPort,
        *,
        diff: str,
        review_key: str,
        seeds: Mapping[str, FindingReadings],
        unread: Mapping[str, list[str]],
        ranges: Mapping[str, list[tuple[int, int]]],
    ) -> list[VerificationResult]:
        """La llamada al modelo y la traducción de su respuesta, sin el tramo del diff."""
        ids = [_finding_id(finding) for finding in findings]
        served = FindingReadings()
        for finding_id in ids:
            served = served.union(seeds[finding_id])
        cited = list(dict.fromkeys(path for finding_id in ids for path in unread[finding_id]))
        # 073 D2: sin turno con herramientas no hay llamada. El bucle cede el
        # primer turno al final forzado cuando `reserve` falla, y un veredicto
        # escrito sin poder leer gasta tokens y no informa. Se reserva y se
        # devuelve en el acto: solo se comprueba el saldo del primer turno. La
        # estimación lleva el mismo `system` efectivo que usará el bucle (con el
        # protocolo de herramientas pegado): si faltara, la comprobación pasaría
        # y el primer `reserve` del bucle fallaría, cayendo al turno final.
        turn_prompt = _build_prompt(findings, diff, self._instructions, served, cited)
        effective_system = _with_protocol(
            self._system,
            read_state=False,
            read_diff=False,
            capabilities=reader_capabilities(reader),
        )
        probe = estimate_tokens(effective_system, turn_prompt) + self._max_tokens
        if not reserve_tokens(self._budget, review_key, probe):
            return [
                VerificationResult(
                    finding_id=finding_id, verdict=Verdict.UNPROVEN, reason=UNREAD_NO_BUDGET
                )
                for finding_id in ids
            ]
        # 080 D3: la reserva no se suelta: es la del primer turno del bucle. Con
        # candidatos en paralelo, soltarla dejaba que otra rama la gastara y el
        # primer turno caía al final forzado, sin leer (D42). Si el bucle falla
        # antes de usarla, la devuelve él.
        asked: set[str] = set()

        def once(kind: str, complaint: str | None) -> list[str]:
            """La pega, la primera vez. Si el modelo insiste, decide el nodo."""
            if complaint is None or kind in asked:
                return []
            asked.add(kind)
            return [complaint]

        def accept(data: dict[str, Any], loop: LoopResult) -> str | None:
            defects = _defects(data, ids)
            # Todo junto: cada vuelta de más gasta uno de los pocos turnos.
            complaints = [
                *once("ids", _loose(defects, ids)),
                *once("impact", _without_impact(defects)),
                *once("trigger", _without_trigger(defects)),
                *once("scenario", _without_scenario(defects)),
            ]
            pending = list(
                dict.fromkeys(
                    path
                    for members, body in defects
                    if _raw_verdict(body) == Verdict.CONFIRMED.value
                    for finding_id in members
                    for path in _not_read(unread[finding_id], loop)
                )
            )
            if pending:
                # Las veces que haga falta: sin leerlas, el veredicto no vale (048 D6).
                complaints.append(
                    "para confirmar tienes que leer lo que el revisor cito sin leer: "
                    + ", ".join(pending)
                    + "."
                )
            else:
                complaints += once("proof", _unproved(defects, findings, loop, ranges, reader))
            return " ".join(complaints) or None

        # El último objeto final, aunque se devolviera para corregir. Si el bucle cierra
        # sin otro, vale este: pedir un `impact` no puede costar el veredicto.
        last_final: list[dict[str, Any]] = []

        def accept_or_keep(data: dict[str, Any], loop: LoopResult) -> str | None:
            last_final[:] = [data]
            return accept(data, loop)

        loop = run_tool_loop(
            self._llm,
            system=self._system,
            prompt=turn_prompt,
            reader=_WithDiff(reader, findings, diff),
            limits=self._limits,
            is_final=lambda data: _is_verdict(data, ids),
            budget=self._budget,
            review_key=review_key,
            max_tokens=self._max_tokens,
            accept_final=accept_or_keep,
            prepaid=probe if self._budget is not None and review_key else 0,
        )
        if loop.data is None and last_final:
            loop.data = last_final[0]
        self.last_tokens = loop.usage
        self.last_cached = loop.cached_tokens
        self.last_tool_usage = ToolUsage(
            turns=loop.turns,
            tool_calls=loop.tool_calls,
            bytes_served=loop.bytes_served,
            files_read=list(loop.readings.files_read()),
        )
        return [_require_read(result, unread, loop) for result in _to_results(ids, loop)]


class _WithDiff:
    """El lector del verificador: un fichero que el PR cambia llega con su diff.

    El prompt solo lleva el *hunk* de los ficheros de los hallazgos. Sin el de los
    demás, una causa que está en otro fichero del cambio parece código de siempre.
    """

    def __init__(self, inner: ContextReaderPort, findings: Sequence[Finding], diff: str) -> None:
        self._inner = inner
        own = {finding.file for finding in findings}
        self._pending = {
            path: block for path, block in (split_diff(diff) if diff else ()) if path not in own
        }

    def __getattr__(self, name: str) -> Any:
        if name == "_inner":
            raise AttributeError(name)
        return getattr(self._inner, name)

    def read_file(self, path: str, **kwargs: Any) -> ReadResult | None:
        served = self._inner.read_file(path, **kwargs)
        if served is None:
            return None
        block = self._pending.pop(path, None)
        if block is None:
            return served
        note = "[este PR cambia este fichero; su diff:]"
        return dataclasses.replace(served, content=f"{served.content}\n\n{note}\n{block}")


def _ask_again(
    asked: Sequence[Finding], judged: Sequence[VerificationResult]
) -> list[list[Finding]]:
    """Los hallazgos sin veredicto, en las llamadas en que se vuelven a preguntar (099).

    Si la respuesta juzgó alguno, los demás van juntos. Si no juzgó ninguno, el sitio era
    demasiado para una llamada: va en dos mitades, porque entero sería la misma pregunta.
    """
    without = (NO_VERDICT_UNNAMED, NO_VERDICT_REPEATED, NO_VERDICT_AT_CAP)
    pending = {item.finding_id for item in judged if item.reason in without}
    left = [finding for finding in asked if _finding_id(finding) in pending]
    if len(left) < len(asked):
        return [left] if left else []
    if len(left) < 2:
        return []
    half = (len(left) + 1) // 2
    return [left[:half], left[half:]]


def _loose(defects: Sequence[tuple[list[str], dict[str, Any]]], ids: Sequence[str]) -> str | None:
    """Ids que no van en un defecto y solo en uno (096 D6)."""
    loose = [
        finding_id
        for finding_id in ids
        if sum(finding_id in members for members, _body in defects) != 1
    ]
    if not loose:
        return None
    return "cada id va en un defecto y solo en uno. Revisa: " + ", ".join(loose) + "."


def _confirmed_failure(body: Mapping[str, Any]) -> bool:
    """Sin `impact` cuenta como fallo: así todo lo que falta se pide en la misma vuelta."""
    return _raw_verdict(body) == Verdict.CONFIRMED.value and _impact(body) in (
        None,
        Impact.FAILURE,
    )


def _without_impact(defects: Sequence[tuple[list[str], dict[str, Any]]]) -> str | None:
    """Confirmados que no dicen su consecuencia: sin ella cuentan como `failure` (097 D5)."""
    unclear = [
        finding_id
        for members, body in defects
        if _raw_verdict(body) == Verdict.CONFIRMED.value and _impact(body) is None
        for finding_id in members
    ]
    if not unclear:
        return None
    choices = ", ".join(value for value in Impact if value in _IMPACTS)
    return f"un confirmed lleva impact, uno de {choices}. Revisa: " + ", ".join(unclear) + "."


def _without_trigger(defects: Sequence[tuple[list[str], dict[str, Any]]]) -> str | None:
    """Fallos que no dicen quién da la entrada que los provoca (099)."""
    unclear = [
        finding_id
        for members, body in defects
        if _confirmed_failure(body) and _trigger(body) is None
        for finding_id in members
    ]
    if not unclear:
        return None
    return (
        f"un failure lleva trigger, uno de {', '.join(Trigger)}. Revisa: "
        + ", ".join(unclear)
        + "."
    )


def _without_scenario(defects: Sequence[tuple[list[str], dict[str, Any]]]) -> str | None:
    """Fallos cuyo escenario no trae las tres partes: se publicarían degradados (099)."""
    unclear = [
        finding_id
        for members, body in defects
        if _confirmed_failure(body)
        and _trigger(body) is not Trigger.ASSUMED
        and not has_three_parts(str(body.get("failure_scenario") or ""))
        for finding_id in members
    ]
    if not unclear:
        return None
    return (
        "failure_scenario lleva tres partes separadas por dos flechas, y la del medio un "
        "ruta:linea: entrada o estado -> ruta:linea -> resultado incorrecto. Revisa: "
        + ", ".join(unclear)
        + "."
    )


def _unproved(
    defects: Sequence[tuple[list[str], dict[str, Any]]],
    findings: Sequence[Finding],
    loop: LoopResult,
    ranges: Mapping[str, list[tuple[int, int]]],
    reader: ContextReaderPort,
) -> str | None:
    """Qué citas de un fallo confirmado no prueban nada, con el texto para corregirlas."""
    read = loop.readings.files_read()
    anchors = {_finding_id(finding): finding for finding in findings}
    bad: list[str] = []
    for members, body in defects:
        failure = _impact(body) in (None, Impact.FAILURE) or any(
            keeps_severity(anchors[member]) for member in members
        )
        if not members or _raw_verdict(body) != Verdict.CONFIRMED.value or not failure:
            continue
        raw = body.get("evidence")
        head = anchors[members[0]]
        evidence = complete_citations(
            [str(item) for item in raw] if isinstance(raw, list) else [],
            read=read,
            ranges=ranges,
            text_of=lambda path: _text_of(reader, path),
            file=head.file,
            line=head.line,
        )
        cited = [item for item in evidence if citation_path(item)]
        if not cited:
            bad.append(f"{members[0]} no trae ninguna cita ruta:linea")
        bad.extend(item[:80] for item in cited if not _proves(item, read, ranges))
    if not bad:
        return None
    return (
        "para confirmar, cada cita es ruta:linea de un fichero abierto con read_file; un grep "
        "no basta. Abre el fichero o quita la cita: " + "; ".join(bad) + "."
    )


def _proves(item: str, read: Sequence[str], ranges: Mapping[str, list[tuple[int, int]]]) -> bool:
    path, line = citation_path(item), citation_line(item)
    if path in read:
        return True
    return line is not None and any(low <= line <= high for low, high in ranges.get(path, ()))


def _require_read(
    result: VerificationResult,
    unread: Mapping[str, list[str]],
    loop: LoopResult,
) -> VerificationResult:
    """Un `confirmed` cuyo defecto cita algo que nadie leyó pasa a `unproven` (048 D6)."""
    if result.verdict is not Verdict.CONFIRMED:
        return result
    members = result.defect_ids or [result.finding_id]
    paths = list(dict.fromkeys(path for member in members for path in unread[member]))
    pending = _not_read(paths, loop)
    if not pending:
        return result
    note = "no leyó " + ", ".join(f"`{_cited_path(path)}`" for path in pending)
    note += ", que el revisor citó sin leer"
    reason = f"{result.reason}; {note}" if result.reason else note
    return result.model_copy(
        update={"verdict": Verdict.UNPROVEN, "reason": reason, "failure_scenario": None}
    )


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


def _raw_verdict(body: Mapping[str, Any]) -> str:
    return str(body.get("verdict", "")).strip().lower()


def _impact(body: Mapping[str, Any]) -> Impact | None:
    raw = str(body.get("impact") or "").strip().lower()
    return Impact(raw) if raw in _IMPACTS else None


def _trigger(body: Mapping[str, Any]) -> Trigger | None:
    raw = str(body.get("trigger") or "").strip().lower()
    return Trigger(raw) if raw in _TRIGGERS else None


def _title(body: Mapping[str, Any]) -> str | None:
    raw = body.get("title")
    return shorten_title(raw) or None if isinstance(raw, str) else None


def _text_of(reader: ContextReaderPort, path: str) -> str | None:
    """El fichero en `head`, o `None` si ahora no se puede leer. No gasta turno."""
    try:
        served = reader.read_file(path)
    except ToolError:
        return None
    return None if served is None else served.content


def _defects(data: Mapping[str, Any], ids: Sequence[str]) -> list[tuple[list[str], dict[str, Any]]]:
    """Los defectos de la respuesta, cada uno con los ids pedidos que nombra.

    Un id que no se pidió se ignora. Con un solo hallazgo no hay nada que repartir:
    vale un defecto sin `ids`, y también el veredicto suelto, sin la lista.
    """
    raw = data.get("defects")
    bodies = [item for item in raw if isinstance(item, dict)] if isinstance(raw, list) else []
    if len(ids) == 1:
        if not bodies and "verdict" in data:
            bodies = [dict(data)]
        if len(bodies) == 1:
            return [(list(ids), bodies[0])]
    found: list[tuple[list[str], dict[str, Any]]] = []
    for body in bodies:
        named = body.get("ids")
        texts = {str(item).strip() for item in named} if isinstance(named, list) else set()
        found.append(([finding_id for finding_id in ids if finding_id in texts], body))
    return found


def _is_verdict(data: dict[str, Any], ids: Sequence[str]) -> bool:
    """¿Es el objeto final del verificador y no una peticion de herramientas?"""
    return any(_raw_verdict(body) in _VERDICTS for _members, body in _defects(data, ids))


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
    findings: Sequence[Finding],
    diff: str,
    instructions: str,
    readings: FindingReadings,
    unread: Sequence[str],
) -> str:
    """Los hallazgos del sitio, el *hunk* de cada uno de sus ficheros y las lecturas unidas.

    `unread` son las rutas ya resueltas contra el diff (073 D3): si no, el modelo pide
    `worker/main.py` y el lector no lo sirve.
    """
    files = [path for path, _ in split_diff(diff)] if diff else []
    hunks = _hunks(findings, diff)
    hunk = "\n".join(block or f"(sin hunk de {file} en el diff)" for file, block in hunks.items())
    payload: dict[str, Any] = {
        "findings": [
            {
                "id": _finding_id(finding),
                "title": finding.title,
                "severity": finding.severity.value,
                "file": finding.file,
                "line": finding.line,
                "why_it_matters": finding.why_it_matters,
                "evidence": list(finding.evidence),
                "failure_scenario": finding.failure_scenario,
            }
            for finding in findings
        ],
        "diff_files": files,
        "hunk": hunk if any(hunks.values()) else "(sin hunk del fichero en el diff)",
        # 048 D6: lo que los revisores leyeron (`served`) y lo que citaron sin leer
        # (`unread_cited`). Para confirmar hay que leer las rutas de la segunda.
        "served": list(readings.served),
        "unread_cited": list(unread),
    }
    if unread:
        payload["unread_cited_note"] = (
            "El revisor cito estas rutas sin leerlas. Leelas antes de confirmar; "
            "un refuted no lo exige."
        )
    return (
        f"{instructions}\n\n"
        "Hallazgos a verificar:\n"
        f"{json.dumps(payload, ensure_ascii=False, indent=2)}"
    )


def _hunks(findings: Sequence[Finding], diff: str) -> dict[str, str]:
    """El *hunk* de cada fichero de los hallazgos, en su orden. Vacío si el diff no lo trae."""
    served: dict[str, str] = {}
    for path, block in split_diff(diff) if diff else ():
        served.setdefault(path, block)
    return {finding.file: served.get(finding.file, "") for finding in findings}


def _finding_id(finding: Finding) -> str:
    return finding.id or f"{finding.file}:{finding.line}:{finding.title}"


def _to_results(ids: Sequence[str], loop: LoopResult) -> list[VerificationResult]:
    """Un resultado por id. Lo que la respuesta no deja claro queda `unproven` y solo."""
    files_read = loop.readings.files_read()

    def unproven(finding_id: str, reason: str) -> VerificationResult:
        return VerificationResult(
            finding_id=finding_id,
            verdict=Verdict.UNPROVEN,
            files_read=files_read,
            reason=reason,
        )

    if loop.data is None:
        reason = (
            NO_VERDICT_AT_CAP
            if loop.final_forced or loop.turns or loop.tool_calls
            else NO_VERDICT_FROM_MODEL
        )
        return [unproven(finding_id, reason) for finding_id in ids]

    defects = _defects(loop.data, ids)
    times = {
        finding_id: sum(finding_id in members for members, _body in defects) for finding_id in ids
    }
    results: dict[str, VerificationResult] = {}
    for named, body in defects:
        members = [finding_id for finding_id in named if times[finding_id] == 1]
        raw = _raw_verdict(body)
        if raw not in _VERDICTS:
            for finding_id in members:
                results[finding_id] = unproven(finding_id, f"{NO_VERDICT_UNKNOWN}: {raw!r}")
            continue
        evidence = body.get("evidence")
        scenario = body.get("failure_scenario")
        for finding_id in members:
            results[finding_id] = VerificationResult(
                finding_id=finding_id,
                verdict=Verdict(raw),
                failure_scenario=(str(scenario).strip() or None) if scenario is not None else None,
                evidence=[str(item) for item in evidence] if isinstance(evidence, list) else [],
                files_read=files_read,
                reason=str(body.get("reason") or "").strip(),
                defect_ids=members if len(members) > 1 else [],
                impact=_impact(body) if raw == Verdict.CONFIRMED.value else None,
                trigger=_trigger(body) if raw == Verdict.CONFIRMED.value else None,
                title=_title(body) if raw == Verdict.CONFIRMED.value else None,
                undecided=raw == Verdict.UNPROVEN.value,
            )
    return [
        results.get(finding_id)
        or unproven(finding_id, NO_VERDICT_REPEATED if times[finding_id] else NO_VERDICT_UNNAMED)
        for finding_id in ids
    ]
