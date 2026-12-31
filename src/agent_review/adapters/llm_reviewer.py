from __future__ import annotations

import functools
import json
import logging
import re
import time
from collections.abc import Callable, Collection, Sequence
from typing import Any

from pydantic import ValidationError

from agent_review.adapters.context_cache import CacheKey, CacheStats, CachingReader, GitCacheKey
from agent_review.adapters.context_workspace import ContextError, ContextUnavailable
from agent_review.adapters.diff_parser import (
    FileDiff,
    file_key,
    number_diff,
    parse_unified_diff,
)
from agent_review.adapters.text_utils import guess_protected_subject, shorten_title, slug
from agent_review.adapters.tool_loop import (
    LoopResult,
    ReviewToolsOptions,
    citation_line,
    citation_path,
    run_tool_loop,
    tool_protocol,
)
from agent_review.diff_page import DiffPages
from agent_review.domain.contracts import ContractError, validate_finding
from agent_review.domain.models import (
    DiscardedFinding,
    Finding,
    FindingReadings,
    ReviewComment,
    ReviewContext,
    ReviewCoverage,
    ReviewerResult,
    Severity,
    SkipReason,
    ToolUsage,
    Verification,
)
from agent_review.errors import is_transient
from agent_review.node_prompts import (
    REVIEWER_INSTRUCTIONS,
    REVIEWER_SYSTEM,
    assemble_persona_system,
    fill_max_findings,
)
from agent_review.notebook import render_notebook
from agent_review.orchestrator import persona_material
from agent_review.output_budgets import PERSONA_MAX_TOKENS
from agent_review.ports.budget import BudgetPort, release_tokens, reserve_tokens
from agent_review.ports.context import (
    ContextLimits,
    ContextReaderPort,
    ReadingRegistry,
    ReadResult,
    ToolError,
    reader_capabilities,
)
from agent_review.ports.llm import (
    FingerprintMismatch,
    LlmError,
    LlmPort,
    LlmReply,
    LlmTransientError,
    LlmTruncatedError,
)
from agent_review.ports.reasoning import (
    ReasoningEvent,
    ReasoningKind,
    ReasoningSink,
    emit_safely,
)
from agent_review.prompt_assembly import PromptCall, assemble_prompt, render
from agent_review.scope import split_diff
from agent_review.tokens import estimate_tokens
from agent_review.verification.l0 import anchor_finding

logger = logging.getLogger(__name__)

# Fabrica por lote (014 §5.3): (repo, head_sha, base_sha, diff) → lector. El `diff`
# alimenta el modo degradado VCS (016); los tests con FixtureContextReader lo ignoran.
ReviewerReaderFactory = Callable[[str, str, str, str], ContextReaderPort]

# Tamano de lote por defecto (`LLM_BATCH_MAX_CHARS`). Con razonamiento alto, un lote
# de 60 000 caracteres agota la salida del proveedor antes de responder (021 R12) y
# uno de 30 000 puede pasar del tope de duracion del stream (~3 min, R15).
DEFAULT_BATCH_MAX_CHARS = 20_000
# Tope del bloque L1 por lote (`LLM_CONTEXT_MAX_CHARS`, 008 CX8 / D12).
DEFAULT_CONTEXT_MAX_CHARS = 40_000
# Reintentos por lote ante un fallo transitorio (`LLM_BATCH_RETRIES`, 021 R14) y la
# espera base entre ellos (se dobla en cada intento).
DEFAULT_BATCH_RETRIES = 2
_RETRY_BASE_S = 5.0
# Profundidad de particion de un lote que el modelo no cierra: 1 -> dos trozos, 2 ->
# cuatro. Mas alla se acumulan llamadas sin cambiar lo que ve el modelo.
_MAX_SPLIT_DEPTH = 2
# Reintento de lote: ademas de espaciar, pide la respuesta ya. Un razonador que
# agoto la salida en pensamiento tiende a repetir el fallo con el mismo prompt.
_RETRY_HINT = (
    "IMPORTANTE: no gastes la salida razonando. Responde ya con el objeto JSON "
    'de hallazgos, aunque sea `{"findings": []}`.'
)
_SEVERITY_RANK = {Severity.P0: 0, Severity.P1: 1, Severity.P2: 2, Severity.P3: 3}
_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.MULTILINE)


def pack_l1_context(
    *,
    paths: Sequence[str],
    context: ReviewContext | None,
    max_chars: int,
) -> tuple[str, list[str]]:
    """Empaqueta ficheros del lote + docs bajo el tope L1 (008 CX8).

    Prioridad: ficheros del lote, luego docs del perfil. Lo que no cabe se omite
    (lista de rutas omitidas). El diff va aparte y nunca se recorta aqui.
    """
    if context is None or max_chars <= 0:
        return "", []
    parts: list[str] = []
    used = 0
    omitted: list[str] = []

    def try_add(label: str, path: str, body: str) -> None:
        nonlocal used
        chunk = f"\n{label} {path}:\n{body}"
        if used + len(chunk) > max_chars:
            omitted.append(path)
            return
        parts.append(chunk)
        used += len(chunk)

    for path in paths:
        body = context.contents.get(path)
        if body is None:
            continue
        try_add("FILE", path, body)
    for path, body in context.docs.items():
        try_add("DOC", path, body)
    return "".join(parts), omitted


def _usage_meta(reply: LlmReply, *, findings: int | None) -> dict[str, Any]:
    """Lo que el panel muestra al cerrar un lote (021 §5.2)."""
    return {
        "prompt_tokens": reply.prompt_tokens,
        "completion_tokens": reply.completion_tokens,
        "reasoning_tokens": reply.reasoning_tokens,
        "finish_reason": reply.finish_reason,
        "findings": findings if findings is not None else "salida ilegible",
    }


def _batches(
    blocks: list[tuple[str, str]], max_chars: int
) -> tuple[list[list[tuple[str, str]]], list[str]]:
    """Lotes en el orden recibido (ya priorizado por `scope`), sin cortar un hunk.

    Un fichero que cabe va entero (012 C2). Uno que no cabe se trocea por hunks
    completos, cada trozo con las cabeceras del fichero (021 R16); solo un hunk que
    por si solo no cabe va a `too_large` sin gastar llamada. Llenar en orden mantiene
    la prioridad: si el presupuesto se agota, lo que queda fuera es lo ultimo.
    """
    batches: list[list[tuple[str, str]]] = []
    too_large: list[str] = []
    current: list[tuple[str, str]] = []
    size = 0
    for path, block in blocks:
        pieces = [block] if len(block) <= max_chars else _split_block(block, max_chars)
        if pieces is None:
            too_large.append(path)
            continue
        for piece in pieces:
            if current and size + len(piece) > max_chars:
                batches.append(current)
                current, size = [], 0
            current.append((path, piece))
            size += len(piece)
    if current:
        batches.append(current)
    return batches, too_large


def count_batches(diff: str, max_chars: int) -> int:
    """Llamadas sin herramientas que haría el revisor con este diff (083 GE5).

    La misma partición que `review`: la estimación de gasto no se separa de lo que
    el grafo hace. Un lote que el modelo no cierra se parte y gasta más.
    """
    batches, _too_large = _batches(split_diff(diff), max_chars)
    return len(batches)


def _notebook_block(
    findings: Sequence[Finding],
    closed_paths: Sequence[str],
    *,
    missing: dict[str, SkipReason],
    pending: Sequence[tuple[list[tuple[str, str]], int]],
    current: Sequence[str],
    max_chars: int,
) -> str:
    """Cuaderno del lote: lo ya anclado y los ficheros que ya no están en juego.

    Un hallazgo entra salvo que su fichero esté en `missing`, aunque otro trozo
    de ese fichero siga pendiente. El fichero, en cambio, no se lista hasta que
    cierran todos sus trozos.
    """
    busy = set(current)
    for batch, _depth in pending:
        busy.update(path for path, _block in batch)
    files = list(
        dict.fromkeys(path for path in closed_paths if path not in missing and path not in busy)
    )
    kept = [finding for finding in findings if finding.file not in missing]
    return render_notebook(kept, files, max_chars)


def _split_block(block: str, max_chars: int) -> list[str] | None:
    """Trozos de hunks completos de un fichero, o `None` si un hunk no cabe solo."""
    lines = block.splitlines(keepends=True)
    first_hunk = next((i for i, line in enumerate(lines) if line.startswith("@@")), None)
    if first_hunk is None:
        return None
    header = "".join(lines[:first_hunk])
    hunks: list[str] = []
    for line in lines[first_hunk:]:
        if line.startswith("@@") or not hunks:
            hunks.append(line)
        else:
            hunks[-1] += line
    pieces: list[str] = []
    current = ""
    for hunk in hunks:
        if len(header) + len(hunk) > max_chars:
            return None
        if current and len(header) + len(current) + len(hunk) > max_chars:
            pieces.append(header + current)
            current = ""
        current += hunk
    if current:
        pieces.append(header + current)
    return pieces


class LlmReviewer:
    """Persona LLM: propone hallazgos y los valida contra el contrato.

    El modelo es un puerto inyectable (`LlmPort`); esta persona no conoce ningun
    proveedor. La salida se anca al diff igual que la persona estatica, de modo
    que una linea inventada por el modelo se descarta y nunca se publica. Un
    fallo permanente del modelo o un parseo invalido produce 0 hallazgos. Un
    fallo transitorio se propaga para que el nodo lo reintente; agotados los
    intentos, el nodo degrada a 0 hallazgos: jamas una review caida.
    """

    def __init__(
        self,
        *,
        llm: LlmPort,
        name: str = "correctness",
        max_findings: int = 10,
        max_tokens: int = PERSONA_MAX_TOKENS,
        budget: BudgetPort | None = None,
        budget_limit: int | None = None,
        budget_total: int | None = None,
        batch_max_chars: int = DEFAULT_BATCH_MAX_CHARS,
        context_max_chars: int = DEFAULT_CONTEXT_MAX_CHARS,
        reasoning_sink: ReasoningSink | None = None,
        batch_retries: int = DEFAULT_BATCH_RETRIES,
        sleep: Callable[[float], None] = time.sleep,
        reader_factory: ReviewerReaderFactory | None = None,
        tool_limits: ContextLimits | None = None,
        tool_options: ReviewToolsOptions | None = None,
        system: str | None = None,
        instructions: str | None = None,
        lens: str = "",
        guide: str | None = None,
        notebook_chars: int = 4_000,
        diff_page_chars: int = 8_000,
        diff_pages_per_batch: int = 1,
        diff_pages_per_review: int = 4,
    ) -> None:
        self.name = name
        self._llm = llm
        # Sistema = `system` publicado + lente (048 D5). El bucle añade el
        # protocolo de herramientas detrás.
        self._guide = guide.strip() if guide and guide.strip() else None
        self._pr_id = 0
        self._residual: list[str] = []
        self._gaps: list[str] = []
        # Con guía, el protocolo va en la capa y el bucle no lo repite. Sin guía,
        # el bucle lo añade detrás de system y lente.
        self._system = assemble_persona_system(REVIEWER_SYSTEM if system is None else system, lens)
        self._instructions = REVIEWER_INSTRUCTIONS if instructions is None else instructions
        self._max_findings = max_findings
        self._max_tokens = max_tokens
        self._batch_max_chars = batch_max_chars
        self._context_max_chars = max(0, context_max_chars)
        # Destino del razonamiento (021 R3): sin el, no se escucha al modelo y la
        # review es la de siempre.
        self._reasoning_sink = reasoning_sink
        self._last_error = ""
        # Reintento por lote (021 R14): un corte del proveedor repite *ese* lote, no
        # la persona entera; agotado, el lote sale `failed` y se sigue.
        self._batch_retries = max(0, batch_retries)
        self._sleep = sleep
        # Presupuesto **compartido** por review (017 B1/B6): el puerto se consulta por
        # `review_key` y el contador lo ven a la vez todas las personas. `budget_limit`
        # es el tope blando por persona (B10) que calcula el wiring; sin el, el puerto
        # es el unico tope (comportamiento compartido).
        self._budget = budget
        self._budget_limit = budget_limit
        # Con el total, el tope blando se reparte entre las personas que admitió la
        # puerta en esta review (048 D2), no entre las que tienen modelo.
        self._budget_total = budget_total
        self._mounted_limit = budget_limit
        # Opt-in del bucle de herramientas (014 H1/H4): sin fabrica, una llamada por
        # lote como en 008. Con fabrica, RH4 cablea `run_tool_loop` por lote.
        self._reader_factory = reader_factory
        self._tool_limits = tool_limits
        # Comportamiento del bucle (023 F1): topes y forma de servir van separados.
        # Con `None` rigen los defaults, que son los de hoy.
        self._tool_options = tool_options or ReviewToolsOptions()
        # Cuaderno (042 D2) y página de diff (042 D3). El cuaderno lo recibe
        # cualquier persona. La página solo se anuncia si hay bucle y el cupo
        # por lote es mayor que 0.
        self._notebook_chars = max(0, notebook_chars)
        self._diff_page_chars = max(0, diff_page_chars)
        self._diff_pages_per_batch = max(0, diff_pages_per_batch)
        self._diff_pages_per_review = max(0, diff_pages_per_review)
        self._pages: DiffPages | None = None
        # Tokens estimados de la ultima llamada: se expone para poder medir el
        # gasto real por review (C3) sin acoplar el puerto al proveedor. `last_usage`
        # lleva el gasto **real** que reporta el proveedor, que es la fuente de
        # verdad cuando esta disponible.
        self.last_estimated_tokens = 0
        self.last_usage: LlmReply | None = None
        # Se corto por presupuesto: los ficheros que falten no se revisaron (017 B4).
        # El **hecho** lo consume 012 para la cobertura; aqui solo se declara.
        self.budget_exhausted = False
        self.tokens_used = 0
        self.output_capped = 0
        self.cached_tokens: int | None = 0
        self.stream_cuts = 0
        self._context: ReviewContext | None = None
        # Ancla del lote al repo/commit/diff (014): el bucle abre el lector con ellos.
        self._repo = ""
        self._head_sha = ""
        self._base_sha = ""
        self._diff = ""
        # Ultimo bucle del lote (014): `served` y metricas para el ReviewerResult.
        self._last_loop: LoopResult | None = None
        # Registro de lecturas de **la review** (023 S1): sobrevive a los lotes y
        # se vacia al empezar cada una, porque el worker reutiliza la instancia.
        self._readings = ReadingRegistry()
        # Cache de E/S por review (023 C1, 066): `read_file` y las tres lecturas
        # git, y solo si el flag esta encendido.
        self._io_cache: dict[CacheKey, ReadResult | None] | None = None
        self._git_cache: dict[GitCacheKey, ReadResult | None] | None = None
        self._io_stats = CacheStats()
        self._tool_caps: frozenset[str] | None = None
        # Peticiones servidas por herramienta y modo en esta review (023 M1):
        # mide si el modelo usa la palanca (`outline`, `regex`), no si existe.
        self._operations: dict[str, int] = {}
        # Rutas de L1 omitidas por tope en esta review (cobertura / diagnostico).
        self.context_omitted: list[str] = []
        # Ficheros que fueron enteros en el bloque CONTEXT **del lote en curso**: el
        # modelo de ese lote los tenia delante, asi que una cita suya no es «sin
        # leer» (048 D6). Cada lote es una llamada aparte y no ve el CONTEXT de otro.
        self._l1_served: set[str] = set()
        # Par persona × grupo (060 D6). Vacío en la review entera. `fork` no
        # comparte estos campos: cada par tiene su diff, su cuota y sus tokens.
        self._pair_budget: int | None = None
        self._group_preamble = ""
        self._allowed_files: frozenset[str] | None = None
        # Diff que indexa `read_diff`. Vacío: el del prompt. En un par es el
        # efectivo de la review, para poder abrir otros grupos (060 D8).
        self._page_diff = ""
        self._fork_system = system
        self._fork_instructions = instructions
        self._fork_lens = lens

    def fork(self) -> LlmReviewer:
        """Otra instancia con la misma configuración y sin el estado de una review."""
        return LlmReviewer(
            llm=self._llm,
            name=self.name,
            max_findings=self._max_findings,
            max_tokens=self._max_tokens,
            budget=self._budget,
            budget_limit=self._mounted_limit,
            budget_total=self._budget_total,
            batch_max_chars=self._batch_max_chars,
            context_max_chars=self._context_max_chars,
            reasoning_sink=self._reasoning_sink,
            batch_retries=self._batch_retries,
            sleep=self._sleep,
            reader_factory=self._reader_factory,
            tool_limits=self._tool_limits,
            tool_options=self._tool_options,
            system=self._fork_system,
            instructions=self._fork_instructions,
            lens=self._fork_lens,
            guide=self._guide,
            notebook_chars=self._notebook_chars,
            diff_page_chars=self._diff_page_chars,
            diff_pages_per_batch=self._diff_pages_per_batch,
            diff_pages_per_review=self._diff_pages_per_review,
        )

    def _offers_read_diff(self) -> bool:
        """El protocolo anuncia `read_diff` solo si este par tiene páginas.

        El cupo por lote en cero ya lo apagaba. Un par al que el reparto dejó
        cero páginas de review no debe ofrecer una herramienta que falla al
        primer uso.
        """
        return (
            self._pages is not None
            and self._diff_pages_per_batch > 0
            and self._diff_pages_per_review > 0
        )

    # Revisa por lotes y declara lo que no lee (012): si la persona cae entera, el
    # nodo marca sus ficheros como `failed` en vez de callar.
    declares_coverage = True

    def _limit_for(self, context: ReviewContext | None) -> int | None:
        """Tope blando de esta review: `2 × total / admitidas` (017 B10, 048 D2).

        Sin total o sin el número de admitidas (un hilo de antes de 048), el del
        montaje, que reparte entre las personas con modelo.
        """
        peers = context.llm_peers if context is not None else 0
        if self._budget_total is None or peers <= 0:
            return self._mounted_limit
        return 2 * self._budget_total // peers

    @property
    def io_cache_hits(self) -> int:
        """Aciertos de la cache de E/S de esta review (023 C1)."""
        return self._io_stats.hits

    @property
    def io_cache_misses(self) -> int:
        """Lecturas que fueron al lector: E/S real de esta review (023 C1)."""
        return self._io_stats.misses

    @property
    def operation_counts(self) -> dict[str, int]:
        """Peticiones servidas por herramienta y modo en esta review (023 M1)."""
        return dict(self._operations)

    def review(
        self,
        *,
        repo: str,
        pr_id: int,
        diff: str,
        head_sha: str = "",
        review_key: str = "",
        context: ReviewContext | None = None,
    ) -> ReviewerResult:
        self._pr_id = pr_id
        self._context = context
        # El bucle de herramientas (014) necesita repo/head/base/diff para abrir el
        # lector; sin fabrica se guardan igual y `_call` sigue siendo una sola
        # `complete` por lote (comportamiento de 008).
        self._repo = repo
        self._head_sha = head_sha
        self._base_sha = context.base_sha if context is not None else ""
        self._diff = diff
        # El worker reutiliza la instancia entre reviews: los hechos del presupuesto
        # son **por review**, no acumulados en el objeto (017 B4).
        self.budget_exhausted = False
        self.tokens_used = 0
        self.output_capped = 0
        self.cached_tokens = 0
        self.stream_cuts = 0
        self.context_omitted = []
        self._residual = []
        self._gaps = []
        self._l1_served = set()
        self._budget_limit = (
            self._pair_budget if self._pair_budget is not None else self._limit_for(context)
        )
        self._last_loop = None
        # Una review no valida citas de la anterior (S1): el registro es por review.
        self._readings.clear()
        # La cache de E/S tambien es por review (C1): el contador se reinicia.
        self._io_cache = {} if self._tool_options.io_cache else None
        self._git_cache = {} if self._tool_options.io_cache else None
        self._tool_caps = None
        self._io_stats = CacheStats()
        self._operations = {}
        indexed = self._page_diff or diff
        self._pages = DiffPages(
            indexed,
            page_chars=self._diff_page_chars,
            per_batch=max(self._diff_pages_per_batch, 1),
            per_review=self._diff_pages_per_review,
            readings=self._readings,
        )
        if not diff.strip():
            return ReviewerResult()
        # `tooling_status` se deja en None: esta persona no depende de un artefacto
        # del CI, asi que su ausencia de hallazgos si es un analisis limpio. Lo que no
        # lee, en cambio, lo declara en la cobertura (012).
        batches, too_large = _batches(split_diff(diff), self._batch_max_chars)
        order = list(dict.fromkeys([*(p for b in batches for p, _ in b), *too_large]))
        # Un fichero troceado cuenta como revisado si lo fueron todos sus trozos; si
        # no, sale con el motivo del primero que falto (021 R16).
        missing: dict[str, SkipReason] = dict.fromkeys(too_large, SkipReason.TOO_LARGE)
        findings: list[Finding] = []
        anchored: list[Finding] = []
        closed_paths: list[str] = []
        finding_readings: dict[str, FindingReadings] = {}
        requires_verification: dict[str, bool] = {}
        unanchored: dict[str, str] = {}
        discarded: list[DiscardedFinding] = []
        tool_usage = ToolUsage() if self._reader_factory is not None else None
        total = len(batches)
        # Cola de lotes: un lote que el modelo no cierra se parte por la mitad y sus
        # trozos vuelven a la cola en su sitio (ver `_puede_partirse`).
        pending: list[tuple[list[tuple[str, str]], int]] = [(batch, 0) for batch in batches]
        index = 0
        while pending:
            batch, depth = pending.pop(0)
            index += 1
            paths = list(dict.fromkeys(path for path, _ in batch))
            if self.budget_exhausted:
                for path in paths:
                    missing.setdefault(path, SkipReason.BUDGET)
                continue
            text = "".join(block for _, block in batch)
            event = functools.partial(self._event, review_key, index, max(total, index))
            if self._pages is not None:
                self._pages.reset_batch()
            notebook = _notebook_block(
                anchored,
                closed_paths,
                missing=missing,
                pending=pending,
                current=paths,
                max_chars=self._notebook_chars,
            )
            reply = self._call_with_retries(text, review_key, paths, event, notebook)
            entries = None
            if reply is not None:
                entries = self._entries(reply.text)
                event(
                    "end",
                    meta=_usage_meta(reply, findings=None if entries is None else len(entries)),
                )
            if entries is None:
                if self._puede_partirse(batch, depth, reply):
                    half = len(batch) // 2
                    logger.warning(
                        "correctness: el lote no se cerro (%s); se parte en dos",
                        self._last_error or "cierre sin JSON",
                    )
                    event("error", text="lote partido en dos: el modelo no lo cerro")
                    pending[0:0] = [(batch[:half], depth + 1), (batch[half:], depth + 1)]
                    continue
                reason = SkipReason.BUDGET if self.budget_exhausted else SkipReason.FAILED
                if reply is None:
                    note = "sin presupuesto" if reason is SkipReason.BUDGET else self._last_error
                    event("error", text=note)
                for path in paths:
                    missing.setdefault(path, reason)
                continue
            files = parse_unified_diff(text)
            served = self._last_loop.readings if self._last_loop is not None else None
            kept: list[Finding] = []
            for entry in entries:
                finding = _to_finding(
                    entry,
                    files,
                    readings=served,
                    persona=self.name,
                    unanchored=unanchored,
                    discarded=discarded,
                )
                if finding is None:
                    continue
                if self.name == "previous_comments" and self._context is not None:
                    unproven = unproven_comment(
                        finding.evidence,
                        self._context.review_comments,
                        files,
                        readings=served,
                        l1_served=self._l1_served,
                    )
                    if unproven:
                        logger.info("%s: hallazgo descartado (%s)", self.name, unproven)
                        unanchored.pop(finding.id, None)
                        discarded.append(
                            DiscardedFinding(
                                stage="contract",
                                persona=self.name,
                                title=finding.title,
                                file=finding.file,
                                reason=unproven,
                            )
                        )
                        continue
                kept.append(finding)
                finding_readings[finding.id] = _finding_readings(
                    entry,
                    files,
                    finding.file,
                    readings=served,
                    l1_served=self._l1_served,
                )
                if entry.get("requires_verification") is True:
                    requires_verification[finding.id] = True
            if tool_usage is not None and self._last_loop is not None:
                tool_usage = _accumulate_usage(tool_usage, self._last_loop)
            if entries and not kept:
                logger.warning(
                    "correctness: el lote cerró con %d entradas y ninguna se pudo publicar",
                    len(entries),
                )
                event("error", text="el lote no dejó hallazgos publicables")
                # Sin los campos que lee el parser no se sabe qué encontró: el lote no
                # cuenta como revisado (ADR-0047). Si son hallazgos completos que caen
                # fuera del diff, el modelo sí lo leyó: queda el aviso (088 AF41).
                if not any(_is_complete(entry) for entry in entries):
                    for path in paths:
                        missing.setdefault(path, SkipReason.FAILED)
                    continue
            findings.extend(kept)
            anchored.extend(finding for finding in kept if finding.id not in unanchored)
            closed_paths.extend(paths)
            logger.info(
                "correctness: lote %d/%d revisado (%d ficheros)",
                index,
                max(total, index),
                len(paths),
            )
        reviewed = [path for path in order if path not in missing]
        skipped = {path: missing[path] for path in order if path in missing}
        capped = self._cap(findings, unanchored)
        reached = (
            (len(findings), self._max_findings)
            if self._max_findings > 0 and len(findings) >= self._max_findings
            else None
        )
        if self._allowed_files is not None:
            outside = [finding for finding in capped if finding.file not in self._allowed_files]
            if outside:
                logger.info(
                    "%s: %d hallazgos fuera del grupo; no se publican",
                    self.name,
                    len(outside),
                )
            capped = [finding for finding in capped if finding.file in self._allowed_files]
        kept_ids = {finding.id for finding in capped}
        return ReviewerResult(
            findings=capped,
            finding_readings={
                key: value
                for key, value in finding_readings.items()
                if key in kept_ids and (value.served or value.unread_cited)
            },
            requires_verification={key: True for key in requires_verification if key in kept_ids},
            unanchored={key: why for key, why in unanchored.items() if key in kept_ids},
            discarded=discarded,
            budget_exhausted=self.budget_exhausted,
            tokens_used=self.tokens_used,
            cached_tokens=self.cached_tokens,
            stream_cuts=self.stream_cuts,
            output_capped=self.output_capped,
            findings_capped=reached,
            residual_risks=list(self._residual),
            testing_gaps=list(self._gaps),
            coverage=ReviewCoverage(
                reviewed=reviewed,
                skipped=skipped,
                context_omitted=list(self.context_omitted),
            ),
            tool_usage=tool_usage,
        )

    def _call_with_retries(
        self,
        text: str,
        review_key: str,
        paths: list[str],
        event: Callable[..., None],
        notebook: str = "",
    ) -> LlmReply | None:
        """La llamada de un lote con su reintento propio (021 R14).

        Un fallo transitorio (corte del stream, 5xx, 429) repite el lote con espera
        creciente; agotados los reintentos, devuelve `None` como un fallo permanente
        y el lote sale `failed`. Cada intento reabre el lote en el panel.

        Un intento que falla devuelve el cupo de `read_diff` y sus páginas
        servidas: la conversación del reintento no las vio (042).
        """
        pages = self._pages
        for attempt in range(self._batch_retries + 1):
            event("start", meta={"files": paths})
            # El reintento cambia el prompt a proposito: con razonamiento, una
            # repeticion identica puede devolver el mismo contenido en blanco.
            attempt_text = text if attempt == 0 else f"{text}\n\n{_RETRY_HINT}"
            snapshot = pages.checkpoint() if pages is not None else None
            try:
                return self._call(
                    attempt_text,
                    review_key,
                    paths=paths,
                    on_reasoning=self._listener(event),
                    notebook=notebook,
                )
            except FingerprintMismatch:
                # Una grabacion caducada no es un corte: reintentarla solo repite el
                # aborto y acaba en «0 hallazgos» (D23).
                raise
            except Exception as exc:
                if pages is not None and snapshot is not None:
                    pages.restore(snapshot)
                if not is_transient(exc):
                    # Un error permanente no cambia por repetirlo (E0c), pero tampoco
                    # tumba la review: el lote sale `failed` y la review queda parcial
                    # (021 R14, 012 C7). Relanzarlo sube hasta el nodo `reviewer`, que
                    # tambien lo relanza (`graph/build.py:787`), y se pierden los
                    # hallazgos de los demas lotes.
                    self._last_error = self._last_error or f"fallo permanente del lote: {exc}"
                    logger.warning("correctness: %s; el lote sale failed", self._last_error)
                    return None
                if attempt < self._batch_retries:
                    self.stream_cuts += 1
                    retry = f"{attempt + 1}/{self._batch_retries}"
                    event(
                        "error",
                        text=f"corte del modelo, reintento {retry}: {exc}",
                        meta={"retry": attempt + 1},
                    )
                    logger.warning(
                        "correctness: lote con fallo transitorio (%s); reintento %d/%d",
                        exc,
                        attempt + 1,
                        self._batch_retries,
                    )
                    self._sleep(_RETRY_BASE_S * 2**attempt)
                    continue
                self._last_error = f"fallo transitorio tras {attempt + 1} intentos: {exc}"
                logger.warning("correctness: %s; el lote sale failed", self._last_error)
        return None

    def _event(
        self,
        review_key: str,
        batch: int,
        total: int,
        kind: ReasoningKind,
        *,
        text: str = "",
        meta: dict[str, Any] | None = None,
    ) -> None:
        body = dict(meta or {})
        body.setdefault("node", "reviewer")
        emit_safely(
            self._reasoning_sink,
            review_key,
            ReasoningEvent(
                kind=kind, role=self.name, batch=batch, total=total, text=text, meta=body
            ),
        )

    def _note_cached(self, cached: int | None) -> None:
        """Suma la caché. Un turno que no la reporta anula el total del paso."""
        if self.cached_tokens is None:
            return
        if cached is None:
            self.cached_tokens = None
            return
        self.cached_tokens += cached

    def _listener(self, event: Callable[..., None]) -> Callable[[str], None] | None:
        """El oyente del modelo, solo si alguien escucha (021 R2)."""
        if self._reasoning_sink is None:
            return None
        return lambda piece: event("reasoning", text=piece)

    def _cap(self, findings: list[Finding], unanchored: Collection[str] = ()) -> list[Finding]:
        """`max_findings` sobre el total de la persona, primero lo mas grave (012 §5.3).

        Uno sin ancla no le quita el sitio a uno anclado, por grave que diga ser (098 D4).
        """
        if len(findings) <= self._max_findings:
            return findings
        logger.info(
            "%s: tope de %d hallazgos alcanzado (%d fuera)",
            self.name,
            self._max_findings,
            len(findings) - self._max_findings,
        )
        ranked = sorted(findings, key=lambda f: (f.id in unanchored, _SEVERITY_RANK[f.severity]))
        return ranked[: self._max_findings]

    def _call(
        self,
        diff: str,
        review_key: str = "",
        *,
        paths: Sequence[str] | None = None,
        on_reasoning: Callable[[str], None] | None = None,
        notebook: str = "",
    ) -> LlmReply | None:
        """Una llamada por lote. `None` y `budget_exhausted` = sin presupuesto; `None`
        sin el = fallo permanente del modelo (el motivo queda en `_last_error`).

        Con `reader_factory` (014) delega en el bucle de herramientas: el presupuesto
        lo reserva el bucle turno a turno (sin doble reserva).
        """
        self._last_error = ""
        self._last_loop = None
        # El modelo ve el diff numerado (021 R13); el anclaje usa el original.
        # L1 (008 CX8): ficheros + docs bajo tope propio; el diff no se recorta.
        # Con herramientas, `PRECACHE_CONTEXT=off` deja el CONTEXT fuera del prompt:
        # el modelo lee lo que necesita (cuesta turnos) y el prompt base baja (C1).
        numbered = number_diff(diff)
        if self._group_preamble:
            numbered = f"{self._group_preamble.rstrip()}\n\n{numbered}"
        precache = self._reader_factory is None or self._tool_options.precache_context
        l1, omitted = (
            pack_l1_context(
                paths=list(paths or ()),
                context=self._context,
                max_chars=self._context_max_chars,
            )
            if precache
            else ("", [])
        )
        self._l1_served = (
            {path for path in paths or () if path in self._context.contents and path not in omitted}
            if l1 and self._context is not None
            else set()
        )
        if omitted:
            for path in omitted:
                if path not in self.context_omitted:
                    self.context_omitted.append(path)
            logger.info(
                "correctness: contexto L1 omitido por tope (%d chars): %s",
                self._context_max_chars,
                ", ".join(omitted),
            )
        # Los comentarios previos o las soluciones de `previous_comments` y
        # `learnings` los escribe otra gente: van con el material, antes de la
        # guía, para que la guía siga siendo lo último (ADR-0076).
        brief = persona_material(
            self.name,
            comments=self._context.review_comments if self._context is not None else (),
            solutions=self._context.solutions if self._context is not None else None,
        )
        if self._guide is None:
            filled = fill_max_findings(self._instructions, self._max_findings)
            prompt = f"{filled}\n\nDIFF:\n{numbered}"
            if l1:
                prompt = f"{prompt}\n\nCONTEXT:{l1}"
            if notebook:
                prompt = f"{prompt}\n\n{notebook}"
            if brief:
                prompt = f"{prompt}\n\n{brief}"
        else:
            tools = self._reader_factory is not None
            protocol = ""
            if tools:
                protocol = tool_protocol(
                    read_state=self._tool_options.read_state,
                    read_diff=self._offers_read_diff(),
                    capabilities=self._reader_capabilities(),
                ).strip()
            sections = assemble_prompt(
                self.name,
                PromptCall(
                    guide=self._guide,
                    repo=self._repo,
                    pr_id=self._pr_id,
                    intent=self._context.intent if self._context is not None else "",
                    pr_title=self._context.pr_title if self._context is not None else "",
                    pr_description=(
                        self._context.pr_description if self._context is not None else ""
                    ),
                    files=tuple(paths or ()),
                    numbered_diff=numbered,
                    context_l1=f"CONTEXT:{l1}" if l1 else "",
                    notebook="\n\n".join(part for part in (notebook, brief) if part),
                    tools=tools,
                    limits=self._tool_limits,
                    max_findings=self._max_findings,
                    protocol=protocol,
                ),
            )
            self._system = render(sections, "system")
            prompt = render(sections, "user")
        if self._reader_factory is not None:
            reply = self._call_with_tools(prompt, review_key, on_reasoning=on_reasoning)
        else:
            reply = self._call_once(prompt, review_key, on_reasoning=on_reasoning)
        if reply is not None and not reply.text.strip():
            # Un razonador que gasta la salida en pensamiento devuelve contenido en
            # blanco con `finish_reason=stop`: el lote no se reviso, aunque el
            # proveedor diga que si. Se trata como corte y se reintenta el lote; sin
            # esto, los ficheros salen `failed` sin que nada lo explique y un replay
            # de la grabacion aborta la medida (023 T0c).
            raise LlmTransientError(
                "el modelo devolvio una respuesta vacia (razonamiento sin contenido)"
            )
        # En el bucle el turno final se fuerza a JSON de hallazgos: prosa aqui no es
        # una review sin hallazgos, es un lote sin revisar. Se reintenta con el aviso
        # del reintento antes de dejar los ficheros en `failed`.
        if (
            reply is not None
            and self._reader_factory is not None
            and _findings_payload(reply.text) is None
        ):
            raise LlmTransientError("el modelo cerro el lote sin JSON de hallazgos")
        return reply

    def _puede_partirse(
        self, batch: list[tuple[str, str]], depth: int, reply: LlmReply | None
    ) -> bool:
        """¿Se puede partir el lote en dos y reintentarlo?

        Solo si el fallo es **del lote**: sin presupuesto agotado, con mas de un
        bloque y sin agotar la profundidad. Un razonador que devuelve contenido en
        blanco lo hace por el **contenido** del lote (los mismos ficheros fallan en
        corridas distintas), asi que la unica palanca que cambia el resultado es
        mandarle menos. Un lote de un solo bloque no se puede partir: esos ficheros
        salen `failed` y la review queda parcial (T0c), nunca limpia.
        """
        if self._reader_factory is None:
            # Sin herramientas la grabacion de 008 manda: partir un lote cambiaria el
            # numero de llamadas de un caso ya congelado y su replay por fingerprint.
            return False
        if reply is None and self.budget_exhausted:
            return False
        return depth < _MAX_SPLIT_DEPTH and len(batch) > 1

    def _reader_capabilities(self) -> frozenset[str]:
        """Las del lector de esta review. Sin runner, vacío: el protocolo no miente."""
        if self._tool_caps is not None:
            return self._tool_caps
        caps: frozenset[str] = frozenset()
        factory = self._reader_factory
        if factory is not None:
            try:
                reader = factory(self._repo, self._head_sha, self._base_sha, self._diff)
                caps = reader_capabilities(reader)
            except (ContextUnavailable, ContextError, ToolError, OSError):
                caps = frozenset()
        self._tool_caps = caps
        return caps

    def _call_with_tools(
        self,
        prompt: str,
        review_key: str,
        *,
        on_reasoning: Callable[[str], None] | None,
    ) -> LlmReply | None:
        """Bucle *ReAct* por lote (014 RH4): el presupuesto lo consume el bucle."""
        factory = self._reader_factory
        if factory is None:
            raise RuntimeError("LlmReviewer._call_with_tools sin reader_factory")
        limits = self._tool_limits or ContextLimits()
        # Estimacion de un turno: el tope blando (B10) corta antes de abrir el bucle.
        estimated = estimate_tokens(self._system, prompt) + self._max_tokens
        self.last_estimated_tokens = estimated
        if self._budget_limit is not None and self.tokens_used + estimated > self._budget_limit:
            logger.warning(
                "correctness: %d tokens gastados + %d estimados superan el tope de la "
                "persona %d; se omite el resto",
                self.tokens_used,
                estimated,
                self._budget_limit,
            )
            self.budget_exhausted = True
            return None
        # El presupuesto compartido lo reserva el bucle turno a turno (sin doble
        # reserva). Un `False` de `reserve` fuerza el turno final (016/017 B7).
        reader = factory(self._repo, self._head_sha, self._base_sha, self._diff)
        if self._io_cache is not None and self._git_cache is not None:
            reader = CachingReader(
                reader, cache=self._io_cache, git_cache=self._git_cache, stats=self._io_stats
            )
        try:
            loop = run_tool_loop(
                self._llm,
                system=self._system,
                prompt=prompt,
                reader=reader,
                limits=limits,
                options=self._tool_options,
                is_final=_is_findings,
                budget=self._budget,
                review_key=review_key,
                max_tokens=self._max_tokens,
                on_reasoning=on_reasoning,
                readings=self._readings,
                read_diff=self._pages if self._offers_read_diff() else None,
            )
        except FingerprintMismatch:
            # El replay no casa: es un fallo de medida, no una review limpia (D23).
            raise
        except Exception as exc:
            if is_transient(exc):
                raise
            self._last_error = f"el modelo fallo: {exc}"
            if isinstance(exc, LlmError):
                logger.warning("correctness: el modelo fallo (%s); lote no revisado", exc)
            else:
                logger.exception("correctness: error inesperado del modelo; lote no revisado")
            return None
        self._last_loop = loop
        self.tokens_used += loop.usage
        self._note_cached(loop.cached_tokens)
        self.output_capped += loop.output_capped
        for operation, count in loop.operations.items():
            self._operations[operation] = self._operations.get(operation, 0) + count
        # Preferir el objeto final parseado: el texto crudo puede traer prosa alrededor.
        text = (
            json.dumps(loop.data, ensure_ascii=False)
            if loop.data is not None
            else (loop.text or "")
        )
        # El `LlmReply` del lote lleva los contadores **separados** (024 E9): antes
        # ponia `prompt_tokens=0` y el total como *completion*, que es un gasto
        # mal atribuido aunque nadie lo leyera todavia.
        reply = LlmReply(
            text=text,
            prompt_tokens=loop.prompt_tokens,
            completion_tokens=loop.completion_tokens,
            reasoning_tokens=loop.reasoning_tokens,
            cached_tokens=loop.cached_tokens,
        )
        self.last_usage = reply
        return reply

    def _call_once(
        self,
        prompt: str,
        review_key: str,
        *,
        on_reasoning: Callable[[str], None] | None,
    ) -> LlmReply | None:
        """Una `complete` por lote (camino 008, sin herramientas)."""
        estimated = estimate_tokens(self._system, prompt) + self._max_tokens
        self.last_estimated_tokens = estimated
        # Tope blando por persona (B10), sobre lo **acumulado** entre lotes: acota lo
        # que una persona con muchos lotes puede comerse del presupuesto compartido.
        if self._budget_limit is not None and self.tokens_used + estimated > self._budget_limit:
            logger.warning(
                "correctness: %d tokens gastados + %d estimados superan el tope de la "
                "persona %d; se omite el resto",
                self.tokens_used,
                estimated,
                self._budget_limit,
            )
            self.budget_exhausted = True
            return None
        # Reserva en el contador compartido (B3/B7): un `False` corta igual que el
        # tope blando. Es lo que ven a la vez todas las ramas del fan-out.
        if not reserve_tokens(self._budget, review_key, estimated):
            logger.warning(
                "correctness: sin presupuesto compartido para esta review (%d tokens); "
                "se omite el resto",
                estimated,
            )
            self.budget_exhausted = True
            return None
        try:
            # `on_reasoning` solo viaja si alguien escucha: un puerto que no razona
            # (o un doble de test) no tiene por que aceptarlo.
            if on_reasoning is None:
                reply = self._llm.complete(
                    system=self._system,
                    prompt=prompt,
                    max_tokens=self._max_tokens,
                    json_mode="json_object",
                )
            else:
                reply = self._llm.complete(
                    system=self._system,
                    prompt=prompt,
                    max_tokens=self._max_tokens,
                    json_mode="json_object",
                    on_reasoning=on_reasoning,
                )
        except FingerprintMismatch:
            # El replay no casa: es un fallo de medida, no una review limpia (D23).
            # La reserva no llego a gastarse.
            release_tokens(self._budget, review_key, estimated)
            raise
        except Exception as exc:
            # La reserva no llego a gastarse: se devuelve antes de subir o degradar,
            # para que el reintento del nodo no reserve dos veces (B8).
            release_tokens(self._budget, review_key, estimated)
            # Un fallo transitorio (red, timeout, 5xx, 429) sube para que la
            # `RetryPolicy` del nodo `reviewer` lo reintente; si se agotan los
            # intentos, el nodo cierra con `FAILED`. Tragarlo aqui dejaba al
            # nodo sin nada que reintentar.
            if is_transient(exc):
                raise
            if isinstance(exc, LlmTruncatedError) and exc.capped_from is not None:
                self.output_capped += 1
            self._last_error = f"el modelo fallo: {exc}"
            if isinstance(exc, LlmError):
                logger.warning("correctness: el modelo fallo (%s); lote no revisado", exc)
            else:
                logger.exception("correctness: error inesperado del modelo; lote no revisado")
            return None
        # Ajuste con el gasto real: lo reservado de mas vuelve al contador comun.
        if self._budget is not None and review_key:
            self._budget.commit(review_key, estimated, reply.total_tokens)
        self.tokens_used += reply.total_tokens
        self._note_cached(reply.cached_tokens)
        if reply.capped_from is not None:
            self.output_capped += 1
        self.last_usage = reply
        return reply

    def _entries(self, raw: str) -> list[dict[str, Any]] | None:
        data = _parse_json(raw)
        risks, gaps = _note_lists(data)
        self._residual = _extend_notes(self._residual, risks)
        self._gaps = _extend_notes(self._gaps, gaps)
        entries = _findings_payload(raw)
        if entries is None:
            logger.warning("correctness: salida sin JSON de hallazgos; 0 hallazgos")
        return entries


_NOTE_LIMIT = 20
_NOTE_CHARS = 400


def _note_lists(data: object) -> tuple[list[str], list[str]]:
    """`residual_risks` y `testing_gaps` de la raíz. Un valor que no es lista se ignora."""
    if not isinstance(data, dict):
        return [], []
    return _note_lines(data.get("residual_risks")), _note_lines(data.get("testing_gaps"))


def _note_lines(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    lines: list[str] = []
    for item in value:
        if not isinstance(item, str) or not item.strip():
            continue
        lines.append(item.strip()[:_NOTE_CHARS])
        if len(lines) >= _NOTE_LIMIT:
            break
    return lines


def _extend_notes(current: list[str], extra: list[str]) -> list[str]:
    seen = set(current)
    for line in extra:
        if line in seen or len(current) >= _NOTE_LIMIT:
            continue
        current.append(line)
        seen.add(line)
    return current


def _findings_payload(raw: str) -> list[dict[str, Any]] | None:
    """Los hallazgos de una respuesta, o `None` si no hay JSON de hallazgos."""
    data = _parse_json(raw)
    if data is None:
        return None
    entries = data.get("findings") if isinstance(data, dict) else data
    if not isinstance(entries, list):
        return None
    return [entry for entry in entries if isinstance(entry, dict)]


def _parse_json(raw: str) -> Any:
    text = _FENCE.sub("", raw).strip()
    if not text:
        return None
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        # Ultimo intento: el modelo a veces rodea el JSON de prosa.
        start, end = text.find("{"), text.rfind("}")
        if 0 <= start < end:
            try:
                return json.loads(text[start : end + 1])
            except json.JSONDecodeError:
                return None
        return None


def _is_findings(data: dict[str, Any]) -> bool:
    """¿Es el objeto final del revisor (`findings`) y no una peticion de herramientas?"""
    if "tools" in data and "findings" not in data:
        return False
    return isinstance(data.get("findings"), list)


def _accumulate_usage(acc: ToolUsage, loop: LoopResult) -> ToolUsage:
    """Suma metricas del bucle entre lotes (014 H8).

    `files_read` cuenta solo cuerpos (`full`/`range`): un `outline` o un `grep` no
    es haber leido el fichero (023 S1).
    """
    return ToolUsage(
        turns=acc.turns + loop.turns,
        tool_calls=acc.tool_calls + loop.tool_calls,
        bytes_served=acc.bytes_served + loop.bytes_served,
        files_read=list(dict.fromkeys([*acc.files_read, *loop.readings.files_read()])),
    )


def _filter_served_evidence(
    evidence: list[str],
    readings: ReadingRegistry,
    files: dict[str, FileDiff],
) -> list[str]:
    """Quita citas `path:line` que el bucle no sirvio (014 H7, 023 S1).

    Una lectura de cuerpo de la misma `ref` que cubre la linea; `outline`, `grep`
    y las lecturas de `base` no prueban un hallazgo sobre `head`. Una cita a una
    linea de los hunks del diff (añadida o de contexto) sí está servida: el diff
    va en el prompt. Quitarla dejaba como primera cita la de un fichero leido
    fuera del diff, y L0 tiraba el hallazgo (088, deuda D47).
    """
    kept: list[str] = []
    for item in evidence:
        path = citation_path(item)
        line = citation_line(item)
        if path and not _in_diff_hunks(files, path, line) and not readings.serves(path, line=line):
            continue
        kept.append(item)
    return kept


_COMMENT_NUMBER = re.compile(r"\bcomentario\s+(\d+)", re.IGNORECASE)


def unproven_comment(
    evidence: Sequence[str],
    comments: Sequence[ReviewComment],
    files: dict[str, FileDiff],
    *,
    readings: ReadingRegistry | None,
    l1_served: Collection[str] = (),
) -> str:
    """Por qué no se puede decir que el comentario sigue pendiente, o vacío (098 D10).

    Hace falta una cita del código actual, servida en esta review, del fichero del
    comentario. El número sale de «Comentario N»; sin él vale cualquier fichero comentado.
    El cuerpo de una review no habla de un fichero: le basta cualquier cita servida.
    """
    if not comments:
        return ""
    numbers = {int(found) for item in evidence for found in _COMMENT_NUMBER.findall(item)}
    named = [comments[number - 1] for number in sorted(numbers) if 1 <= number <= len(comments)]
    paths = {comment.path for comment in named or comments}
    for item in evidence:
        path, line = citation_path(item), citation_line(item)
        if not path or line is None:
            continue
        path = file_key(files, path) or path
        if paths.isdisjoint({path, ""}):
            continue
        if _in_diff_hunks(files, path, line):
            if not anchor_finding(files, file=path, hint=line, evidence=[item]).unanchored:
                return ""
        elif path in l1_served or (readings is not None and readings.serves(path, line=line)):
            return ""
    return "no cita el código actual del fichero del comentario"


def _in_diff_hunks(files: dict[str, FileDiff], path: str, line: int | None) -> bool:
    """¿La cita apunta a una linea que el prompt ya llevaba en el diff?"""
    key = file_key(files, path)
    if key is None:
        return False
    if line is None:
        return True
    diff = files[key]
    return line in diff.added or line in diff.context


# Cita `ruta:línea` dentro de un texto libre (el `failure_scenario`). La ruta lleva
# un punto o una barra, para no leer «P0:1» ni una hora como una cita.
_FREE_CITATION = re.compile(r"(?<![\w/.-])(?P<path>[\w.-]*[./][\w./-]*\w):(?P<line>\d+)")


def _finding_readings(
    entry: dict[str, Any],
    files: dict[str, FileDiff],
    key: str,
    *,
    readings: ReadingRegistry | None,
    l1_served: set[str],
) -> FindingReadings:
    """Lo que el revisor leyó y lo que citó sin leer, de un hallazgo (048 D6).

    `served`: las lecturas que cubren las citas de la evidencia, o el fichero
    entero si estaba en CONTEXT. `unread_cited`: las citas `ruta:línea` del
    `failure_scenario` y de la evidencia que no estaban servidas. Una línea del
    hunk del propio hallazgo no cuenta como sin leer: el verificador la recibe.

    Cada cita se resuelve como en el anclaje (`file_key`): `build.py:41` es
    `src/pkg/build.py` si es el único con ese nombre en el diff, en lo leído o en
    CONTEXT. Un nombre sin `/` que no se resuelve se descarta: no se distingue de
    un `host:puerto` ni de un basename que el modelo abrevió, y como ruta de la
    raíz que no existe cerraría el hallazgo sin verificarlo.
    """
    evidence = [str(item).strip() for item in _as_list(entry.get("evidence")) if str(item).strip()]
    scenario = str(entry.get("failure_scenario") or "")
    cited = [(citation_path(item), citation_line(item)) for item in evidence if citation_path(item)]
    cited += [(match["path"], int(match["line"])) for match in _FREE_CITATION.finditer(scenario)]
    file_diff = files[key]
    visible = {*file_diff.added, *file_diff.context}
    known = [*files, *l1_served, *(reading.path for reading in readings or ())]
    served: list[str] = []
    unread: list[str] = []
    for raw, line in cited:
        path = _resolve_citation(raw, known)
        if path is None:
            continue
        if path == key and line in visible:
            continue
        label = _covering_reading(readings, path, line)
        if label is None and path in l1_served:
            label = path
        if label is None:
            unread.append(f"{path}:{line}" if line is not None else path)
        else:
            served.append(label)
    return FindingReadings(
        served=list(dict.fromkeys(served)), unread_cited=list(dict.fromkeys(unread))
    )


def _resolve_citation(path: str, known: Sequence[str]) -> str | None:
    """Ruta del repo a la que apunta una cita, o `None` si no es una ruta.

    `known` son las rutas del diff, de CONTEXT y de lo leído; contra ellas se
    resuelve con `file_key` (ruta exacta, sin `./`, o basename único). Lo que no
    se resuelve y no lleva `/` no se puede tomar por una ruta del repo.
    """
    resolved = file_key(set(known), path)
    if resolved is not None:
        return resolved
    normalized = path.removeprefix("./")
    return normalized if "/" in normalized else None


def _covering_reading(readings: ReadingRegistry | None, path: str, line: int | None) -> str | None:
    """`ruta` (lectura entera) o `ruta:inicio-fin` de la lectura que cubre la cita."""
    if readings is None or not readings.serves(path, line=line):
        return None
    for reading in readings:
        if reading.path != path or reading.ref != "head":
            continue
        if reading.kind == "full":
            return path
        if reading.kind == "range":
            for low, high in reading.ranges:
                if line is None or low <= line <= high:
                    return f"{path}:{low}-{high}"
    return path


def _persona_id(persona: str, raw: object) -> str:
    """El id que dio el modelo, con la persona delante si no la trae (088 AF5).

    Todo el estado va por id (`finding_sources`, veredictos, lecturas): si dos
    personas devuelven el mismo id, la segunda pisaba a la primera y el hallazgo
    se atribuía a quien no lo encontró. Vacío si el modelo no dio id.
    """
    text = str(raw or "").strip()
    if not text:
        return ""
    return text if text.startswith(f"{persona}-") else f"{persona}-{text}"


def _is_complete(entry: dict[str, Any]) -> bool:
    """`True` si la entrada trae los campos sin los que no hay hallazgo."""
    return all(str(entry.get(key, "")).strip() for key in ("title", "why_it_matters", "file"))


def _to_finding(
    entry: dict[str, Any],
    files: dict[str, FileDiff],
    *,
    readings: ReadingRegistry | None = None,
    persona: str,
    unanchored: dict[str, str] | None = None,
    discarded: list[DiscardedFinding] | None = None,
) -> Finding | None:
    """El hallazgo de una entrada del modelo, o `None` si no se puede admitir.

    Uno cuya cita no está en el diff se admite y su motivo va a `unanchored` (098 D4).
    `discarded` recibe lo que L0 no puede ni situar: sin fichero del diff o sin línea.
    """
    title = str(entry.get("title", "")).strip()
    why = str(entry.get("why_it_matters", "")).strip()
    path = str(entry.get("file", "")).strip()
    if not _is_complete(entry):
        return None
    evidence_in = [
        str(item).strip() for item in _as_list(entry.get("evidence")) if str(item).strip()
    ]
    if readings is not None:
        evidence_in = _filter_served_evidence(evidence_in, readings, files)
    # 008 CX5 / D2 / D13: L0 manda; el `pre_existing` del modelo se ignora.
    anchor = anchor_finding(files, file=path, hint=_as_int(entry.get("line")), evidence=evidence_in)
    key, line = anchor.file, anchor.line
    if key not in files or line is None:
        # El modelo inventó la ruta, o no dice dónde: no hay nada que comprobar.
        logger.info("%s: hallazgo descartado por L0 (%s)", persona, anchor.reason)
        if discarded is not None:
            discarded.append(
                DiscardedFinding(
                    stage="l0",
                    persona=persona,
                    title=shorten_title(title),
                    file=path,
                    reason=anchor.reason,
                )
            )
        return None
    file_diff = files[key]
    line_text = (
        file_diff.added.get(line)
        or file_diff.context.get(line)
        or file_diff.removed.get(line)
        or ""
    )
    evidence = evidence_in or [f"{key}:{line} {line_text.strip()}".strip()]
    subject = entry.get("protected_subject") or guess_protected_subject(f"{title} {why}")
    payload = {
        "id": _persona_id(persona, entry.get("id"))
        or f"{persona}-{slug(key)}-{line}-{slug(title)[:24]}",
        "title": shorten_title(title),
        "severity": _severity(entry.get("severity")),
        "file": key,
        "line": line,
        "why_it_matters": why,
        "autofix_class": str(entry.get("autofix_class") or "advisory"),
        "owner": str(entry.get("owner") or "downstream-resolver"),
        "confidence": _confidence(entry.get("confidence")),
        "evidence": evidence,
        "pre_existing": anchor.pre_existing,
        "suggested_fix": _as_text(entry.get("suggested_fix")),
        "protected_subject": subject,
        "failure_scenario": _as_text(entry.get("failure_scenario")),
        # El modelo propone hipotesis: no puede autopromoverse (007 §5.4). Lo que
        # devuelva en `verification`/`verification_evidence` se ignora.
        "verification": Verification.UNVERIFIED.value,
        # 070 D3: el alcance lo calcula el merge con el diff de la review. Lo que
        # diga el modelo aquí no se copia; el campo se rellena más tarde.
        "context_scope": None,
    }
    try:
        finding = validate_finding(payload)
    except (ContractError, ValidationError) as exc:
        logger.info("correctness: hallazgo descartado por el contrato (%s)", exc)
        return None
    if anchor.unanchored and unanchored is not None:
        unanchored[finding.id] = anchor.reason
    return finding


def _severity(value: object) -> str:
    text = str(value or "P3").upper()
    return text if text in {sev.value for sev in Severity} else "P3"


def _confidence(value: object) -> int:
    number = _as_int(value)
    return number if number in (0, 25, 50, 75, 100) else 50


def _as_int(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    try:
        return int(str(value))
    except (TypeError, ValueError):
        return None


def _as_list(value: object) -> list[Any]:
    if isinstance(value, list):
        return value
    if value is None:
        return []
    return [value]


def _as_text(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None
