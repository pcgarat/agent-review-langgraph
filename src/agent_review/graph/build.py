from __future__ import annotations

import base64
import contextvars
import hashlib
import logging
import operator
import shlex
import subprocess
import time
from collections.abc import Callable, Collection, Mapping, Sequence
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass
from itertools import pairwise
from typing import Annotated, Any, Literal, TypedDict, TypeVar

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from langgraph.types import RetryPolicy, Send, interrupt
from pydantic import ValidationError

from agent_review.adapters.diff_parser import FileDiff, parse_unified_diff
from agent_review.adapters.tool_loop import LoopResult, citation_line, citation_path
from agent_review.diff_source import DiffSource, DiffUnreadable
from agent_review.domain.models import (
    CONFIRMED_WITHOUT_SCENARIO,
    PENDING_ACTIONS,
    SERIOUS_UNDECIDED,
    UNREAD_FAILED,
    UNREAD_NO_BUDGET,
    UNREAD_NO_VERIFIER,
    UNREAD_NOT_SELECTED,
    ApprovalRequest,
    ContextScope,
    Decision,
    DecisionOutcome,
    DiscardedFinding,
    FileClass,
    Finding,
    FindingAction,
    FindingReadings,
    FixResolutions,
    FixResult,
    FixStatus,
    FixWaitRequest,
    HitlDecision,
    Impact,
    PendingDecision,
    PublicationMode,
    ReviewComment,
    ReviewContext,
    ReviewCoverage,
    ReviewOutcome,
    ReviewRequest,
    Severity,
    SkipReason,
    ToolingSourceStatus,
    ToolUsage,
    Trigger,
    Verdict,
    Verification,
    VerificationResult,
    keeps_severity,
    no_verdict,
)
from agent_review.domain.scenario import has_three_parts
from agent_review.domain.tally import finding_tally
from agent_review.errors import NotFound, PermanentError, is_transient
from agent_review.fix.delivery import DeliveryFormatter, DiffFormatter
from agent_review.fix.node import apply_resolutions, build_wave, dispatch_fixes
from agent_review.gate import SURFACE_PATTERNS, admit, admitted_line, ci_change, depth_floor
from agent_review.graph.wrapper import CancelCheck, node_wrapper
from agent_review.group_diff import group_diff
from agent_review.group_plan import (
    assign_budget,
    assign_pages,
    cross_group_edges,
    diff_hash,
    groups_of,
    interface_diff,
    plan_pairs,
    prepare_auto,
    prompt_fingerprint,
    reanchor,
)
from agent_review.group_review_store import GroupKey, GroupReviewStore
from agent_review.node_prompts import orchestrator_guide_texts
from agent_review.orchestrator import (
    DATA_GATED,
    clipped_diff,
    complete_step,
    foreign_review_comments,
    load_solutions,
    match_learnings,
    normalize_depth,
    parse_depth,
    parse_intent,
    parse_reviewers,
    read_review_comments,
    roster,
)
from agent_review.policy.engine import PolicyEngine
from agent_review.ports.chat import ChatPort
from agent_review.ports.context import Reading, ReadingRegistry
from agent_review.ports.fixer import FixerPort
from agent_review.ports.grouper import GrouperPort, Grouping
from agent_review.ports.llm import FingerprintMismatch, LlmPort
from agent_review.ports.progress import ProgressPort
from agent_review.ports.reviewer import ReviewerPort
from agent_review.ports.vcs import PullRequestInfo, ReviewMarker, VcsPort
from agent_review.ports.verifier import VerifierPort
from agent_review.prompt_assembly import PromptCall
from agent_review.ranking import PUBLISH_QUOTA, Block, blocks, join_groups, quota, rank_key
from agent_review.reviewer_prompts import PERSONA_ROLES
from agent_review.scope import (
    assemble_review_context,
    classify,
    merge_file_classes,
    merge_ignore_patterns,
    prioritize_diff,
    split_diff,
)
from agent_review.verification.l0 import context_scope_for

logger = logging.getLogger(__name__)

# Tope de inline cuando la politica no trae `guards.max_inline_comments`.
DEFAULT_MAX_INLINE = 20


def max_inline_of(policy: PolicyEngine) -> int:
    """`guards.max_inline_comments` de la politica, el tope de los dos motores."""
    return int(policy.guards.get("max_inline_comments", DEFAULT_MAX_INLINE))


_SEVERITY_ORDER = {
    Severity.P0: 0,
    Severity.P1: 1,
    Severity.P2: 2,
    Severity.P3: 3,
}

# Escalera del merge (011 §5.3): el grupo conserva el veredicto más fuerte.
_VERIFICATION_RANK = {
    Verification.VERIFIED_EXECUTED: 4,
    Verification.VERIFIED_GROUNDED: 3,
    Verification.VERIFIED_STATIC: 2,
    Verification.REFUTED: 1,
    Verification.UNVERIFIED: 0,
}

# Texto de cabecera por estado de fuente estatica, para que "sin hallazgos" no
# se lea como "sin errores" cuando el analisis no llego a ejecutarse.
_SOURCE_NOTE = {
    ToolingSourceStatus.MISSING: (
        "Aviso: no se encontro la salida de la herramienta estatica; "
        "la review NO cubre ese analisis."
    ),
    ToolingSourceStatus.UNREADABLE: (
        "Aviso: la salida de la herramienta estatica no se pudo leer; "
        "la review NO cubre ese analisis."
    ),
}


class ReviewIntegrityError(RuntimeError):
    """El grafo produjo un estado incoherente (hallazgo sin decision)."""


class ReviewState(TypedDict, total=False):
    request: ReviewRequest
    diff: str
    # Contexto L1 (008 CX6): ficheros al head + docs del perfil. Lo escribe
    # `scope` una vez; el fan-out lo reenvia a cada persona.
    review_context: ReviewContext | None
    # Persona asignada a esta rama del fan-out (la escribe cada `Send`).
    reviewer: str
    # Las personas escriben aqui en paralelo; el reducer acumula.
    findings: Annotated[list[Finding], operator.add]
    # Hallazgos que una persona leyó y tiró antes del merge, con el filtro y el
    # motivo (034).
    discarded: Annotated[list[DiscardedFinding], operator.add]
    # Persona que produjo cada hallazgo (`_finding_id` -> nombre). Solo la usa el
    # merge para fusionar el mismo problema visto por dos personas con anclas
    # cercanas sin fusionar dos hallazgos de la misma persona en lineas distintas.
    finding_sources: Annotated[dict[str, str], _merge_sources]
    # Lo que el revisor leyó y lo que citó sin leer, por hallazgo (048 D6). Lo
    # escribe cada rama del fan-out; el merge une las del grupo bajo el id del
    # representante. El verificador lo recibe para contrastar.
    finding_readings: Annotated[dict[str, FindingReadings], _merge_readings]
    # Puerta de entrada (048 D2), escrita por `scope`. Rol → motivo de las personas
    # con modelo que entran, y las que tenían modelo y no entraron. Sin la clave
    # (un hilo de antes), `dispatch` manda a todas.
    admitted_personas: dict[str, str]
    declined_personas: list[str]
    # Motivo de cada declinada (077 D2): lo lee `select`. Un hilo de antes no lo tiene.
    declined_reasons: dict[str, str]
    # Orquestador (065). Sin `skill_roster`, `dispatch` usa la puerta. La política
    # no lee estos campos. `orchestrator_unread` son pasos cuya respuesta no se leyó.
    review_depth: str
    review_depth_reason: str
    review_intent: str
    skill_roster: dict[str, str]
    # Lo que `select` propuso y la puerta había declinado, con el motivo (077 D1).
    roster_rejected: dict[str, str]
    learnings_matches: list[str]
    orchestrator_unread: list[str]
    # Títulos que `requires_verification` mandaba al verificador y el tope dejó fuera.
    verification_omitted: list[str]
    # Personas distintas de cada bloque de anclas cercanas (`_finding_id` →
    # nombres), por `_block_personas` en el merge (073 D6). El verificador ordena
    # sus candidatos con ella.
    block_personas: dict[str, list[str]]
    requires_verification: Annotated[dict[str, bool], _merge_flags]
    # Hallazgos cuya cita no está en el diff, con el motivo de L0 (098 D4). Fuera de
    # `Finding`: el contrato no cambia. Al fundirse con uno anclado, manda el anclado.
    unanchored: Annotated[dict[str, str], _merge_sources]
    # Estado de las fuentes estaticas por reviewer. Sin reducer: se sustituye, y
    # cada rama solo escribe el suyo (el fan-out escribe dicts sobre claves
    # distintas). Las claves ausentes se tratan como PRESENT.
    source_status: Annotated[dict[str, ToolingSourceStatus], _merge_status]
    # Personas que se cortaron por presupuesto (017 B4). Reducer de union: cada rama
    # escribe la suya en paralelo y el merge no las pierde.
    budget_exhausted: Annotated[set[str], operator.or_]
    # Tokens confirmados por persona. Reducer de suma: el gasto total de la review.
    tokens_spent: Annotated[dict[str, int], _merge_tokens]
    # Tokens confirmados por nodo del grafo. El fan-out suma en la clave
    # `reviewer`. El fix escribe aquí y no en `tokens_spent`: su presupuesto es
    # otro contador. Cero no se escribe.
    node_tokens: Annotated[dict[str, int], _merge_tokens]
    # Caché del proveedor. El revisor la escribe por persona; verify, por nodo.
    # Un hilo anterior la tiene sumada en `reviewer` y no se puede repartir.
    cached_tokens: Annotated[dict[str, int], _merge_tokens]
    # Cortes de stream que reintentaron un lote. La misma clave que la caché.
    stream_cuts: Annotated[dict[str, int], _merge_tokens]
    # URL y rama de origen del PR, leídas en `scope`. Un hilo anterior no las tiene.
    pr_url: str
    source_branch: str
    # Nodos y aristas compilados al construir el grafo. `scope` los copia para
    # que la ficha pinte esa forma y no la del código de un despliegue posterior.
    graph_shape: dict[str, object]
    # Llamadas recortadas por el techo de salida, por persona (049 D8). El mismo
    # reducer: cada rama escribe la suya y un reintento suma. Cero no se escribe.
    output_capped: Annotated[dict[str, int], _merge_tokens]
    # Recorrido (075). Los escribe el nodo que tiene el dato y solo los lee la ficha.
    # Sello (epoch) en que cada rama del fan-out devolvió; el inicio es el
    # checkpoint del fan-out, el mismo para todas (D6).
    # Con el despacho por grupos una persona corre en varias ramas: manda la que
    # devolvió más tarde.
    persona_clock: Annotated[dict[str, float], _merge_latest]
    # Hallazgos que la persona tenía antes del tope y el tope, si llegó a él (D9).
    # Por grupos, cada par trae los suyos y se suman.
    findings_capped: Annotated[dict[str, list[int]], _merge_capped]
    # Duplicados que quitó el merge: `finding_id`, título y persona (D10).
    merge_dropped: list[dict[str, str]]
    # Qué hizo cada aviso: `enviado`, `apagado`, `nada que avisar` o `falló` (D10).
    notified: Annotated[dict[str, str], _merge_last]
    # Hallazgos que no entraron en el cupo del comentario (071), el `left_out` (D13).
    quota_left_out: int
    # Foto de los diales del panel (027). El worker la escribe al empezar la review.
    # Un hilo anterior no la tiene: se monta con `Settings`.
    dial_snapshot: dict[str, object]
    # Tope del contador compartido, escrito una vez por `scope`. El saldo del
    # `ReviewOutcome` se deriva de el (`tokens_spent`) sin consultar el puerto: el
    # hecho viaja en el estado y el `replay` sigue siendo determinista (017 B4).
    budget_total: int | None
    # Uso del bucle de herramientas por persona (014). Reducer de suma/union: un
    # reintento acumula turnos y une `files_read`.
    tool_usage: Annotated[dict[str, ToolUsage], _merge_tool_usage]
    # Riesgos y huecos de test que la hoja declara y que no son hallazgos (059).
    # Una entrada por persona. El reducer une ramas; no se publican en línea.
    persona_notes: Annotated[dict[str, dict[str, list[str]]], _merge_notes]
    # Cobertura de la review (012 C1): `scope` la crea con los ignorados y la clase
    # de cada fichero; cada persona que revisa por lotes anade lo que leyo y lo que
    # no. El reducer las combina: un fichero cuenta como revisado si alguien lo leyo.
    coverage: Annotated[ReviewCoverage | None, _merge_coverage]
    # Reparto por grupos (060). Ausentes: la review es la de hoy.
    diff_unavailable: str
    change_map: str
    groups: list[dict[str, object]]
    change_edges: list[list[str]]
    group_visits: Annotated[dict[str, list[str]], _merge_visits]
    split_threshold: int
    # Resultado del merge: sin reducer, se sustituye (no se acumula).
    merged: list[Finding]
    # Ids de hallazgos ya grounded tras el merge (009 V7): alguna persona del
    # grupo fusionado declaro `grounded=True` (p. ej. ToolingReviewer). Sin
    # reducer: el merge lo escribe entero. L2 no los vuelve a verificar.
    grounded_findings: list[str]
    # Veredictos del verificador adversarial (009 §5.6). Sin reducer: se
    # sustituye. El nodo lee lo ya verificado como `existing` (idempotencia V9).
    verifications: dict[str, VerificationResult]
    # Juicio de la politica sobre cada hallazgo mergeado. Sin reducer.
    # `pending_approvals` no vive aqui: es derivado de decisions.
    decisions: list[Decision]
    # HITL (Fase 2): decision humana. La escribe `hitl` al reanudar; sin ella, si
    # hay pendientes, el grafo pausa antes de publicar.
    human_decisions: HitlDecision | None
    # Lo escribe `publish` cuando esta pasada publico de verdad (no si se salto por
    # marcas). `notify` solo avisa en Teams si esta a True: el aviso va en su propio
    # nodo para que un fallo de Teams no repita `publish` y el reintento (que
    # continua desde el checkpoint) retome justo el aviso.
    published: bool
    inlined_count: int
    # Inline que el VCS rechazo con un error no transitorio (076): el hallazgo va
    # al resumen igual, y la ficha lo cuenta para que el fallo no sea mudo.
    inline_failed: int
    # Fase 3: resultado del fix por hallazgo. Reducer de merge por `finding_id`
    # (como `_merge_sources`): un fix no re-ejecutado conserva su resultado.
    fixes: Annotated[dict[str, FixResult], _merge_fixes]
    # Recetas de la verificacion (las fija `scope` desde el perfil). Viajan en el
    # estado para que `build_fix_wait` (a nivel de modulo, la usa el worker) arme el
    # `VerifyJob` de cada `PENDING` sin conocer el perfil ni la configuracion.
    fix_recipes: list[str]
    # Tope de intentos del fix (de `guards.max_fix_attempts`). Lo necesita el
    # enrutado de `fix_wait` para decidir si un `FAILED` merece otra wave.
    fix_max_attempts: int
    # Valor del `Command(resume=...)` de `fix_wait`: la wave resuelta por el worker
    # de fixes. Al reanudar, el nodo lo lee; una reentrega sin resolucion no lo toca.
    fix_resolution: FixResolutions | None
    # Motor claude (025). Solo lo escribe `build_claude_graph`. Con el, todo en
    # `dropped` (o un artefacto vacio) no escribe en el PR aunque la cobertura
    # sea parcial. El grafo `llm` no lo pone: una review parcial sigue comentando.
    silence_without_choice: bool
    # Motor claude (025). Solo lo escribe `stamp`. `build_approval` lo copia a la
    # `ApprovalRequest`: el worker reconstruye la pausa desde este estado, no
    # desde el valor del `interrupt`. Ausente, la tarjeta sigue siendo la de `llm`.
    pause_kind: str


def _merge_visits(
    left: dict[str, list[str]] | None, right: dict[str, list[str]] | None
) -> dict[str, list[str]]:
    merged: dict[str, list[str]] = {key: list(roles) for key, roles in (left or {}).items()}
    for key, roles in (right or {}).items():
        bucket = merged.setdefault(key, [])
        for role in roles:
            if role not in bucket:
                bucket.append(role)
    return merged


def _merge_coverage(
    left: ReviewCoverage | None, right: ReviewCoverage | None
) -> ReviewCoverage | None:
    if left is None:
        return right
    if right is None:
        return left
    return left.combine(right)


def _merge_sources(left: dict[str, str] | None, right: dict[str, str] | None) -> dict[str, str]:
    return {**(left or {}), **(right or {})}


def _merge_last(left: dict[str, Any] | None, right: dict[str, Any] | None) -> dict[str, Any]:
    """Une por clave y la escritura nueva gana: una rama reintentada se reescribe."""
    return {**(left or {}), **(right or {})}


def _merge_latest(
    left: dict[str, float] | None, right: dict[str, float] | None
) -> dict[str, float]:
    """Une por clave y se queda con el sello más tardío: la rama que cerró la persona."""
    merged = dict(left or {})
    for name, stamp in (right or {}).items():
        merged[name] = max(merged.get(name, stamp), stamp)
    return merged


def _merge_capped(
    left: dict[str, list[int]] | None, right: dict[str, list[int]] | None
) -> dict[str, list[int]]:
    """Suma `[antes, tope]` por persona: con grupos, cada par recorta lo suyo (075 D9).

    Una rama solo escribe al devolver, así que un reintento de la `RetryPolicy`
    no suma dos veces.
    """
    merged = {name: list(pair) for name, pair in (left or {}).items()}
    for name, pair in (right or {}).items():
        before, cap = merged.get(name, [0, 0])
        merged[name] = [before + pair[0], cap + pair[1]]
    return merged


def _merge_notes(
    left: dict[str, dict[str, list[str]]] | None,
    right: dict[str, dict[str, list[str]]] | None,
) -> dict[str, dict[str, list[str]]]:
    merged: dict[str, dict[str, list[str]]] = {**(left or {})}
    for role, body in (right or {}).items():
        previous = merged.get(role)
        if not previous:
            merged[role] = {
                "residual_risks": list(body.get("residual_risks") or []),
                "testing_gaps": list(body.get("testing_gaps") or []),
            }
            continue
        risks = [*(previous.get("residual_risks") or []), *(body.get("residual_risks") or [])]
        gaps = [*(previous.get("testing_gaps") or []), *(body.get("testing_gaps") or [])]
        merged[role] = {
            "residual_risks": list(dict.fromkeys(risks)),
            "testing_gaps": list(dict.fromkeys(gaps)),
        }
    return merged


def _merge_readings(
    left: dict[str, FindingReadings] | None, right: dict[str, FindingReadings] | None
) -> dict[str, FindingReadings]:
    return {**(left or {}), **(right or {})}


def _merge_flags(left: dict[str, bool] | None, right: dict[str, bool] | None) -> dict[str, bool]:
    return {**(left or {}), **(right or {})}


def _merge_status(
    left: dict[str, ToolingSourceStatus] | None,
    right: dict[str, ToolingSourceStatus] | None,
) -> dict[str, ToolingSourceStatus]:
    return {**(left or {}), **(right or {})}


_GRAPH_ENDS = frozenset({"__start__", "__end__"})


def graph_shape_of(graph: Any) -> dict[str, object]:
    """Nodos y aristas del grafo ya montado, sin `START` ni `END`.

    Las aristas condicionales salen de `branches` (el `Send` de `scope` y el
    retorno de `fix_wait`). El orden de los nodos es el de `add_node`.
    """
    nodes = [name for name in graph.nodes if name not in _GRAPH_ENDS]
    edges: list[list[str]] = []
    seen: set[tuple[str, str]] = set()

    def add(src: object, dst: object) -> None:
        if not isinstance(src, str) or not isinstance(dst, str):
            return
        if src in _GRAPH_ENDS or dst in _GRAPH_ENDS:
            return
        key = (src, dst)
        if key in seen:
            return
        seen.add(key)
        edges.append([src, dst])

    for src, dst in graph.edges:
        add(src, dst)
    for src, branches in graph.branches.items():
        for spec in branches.values():
            ends = getattr(spec, "ends", None) or {}
            for dst in ends.values():
                add(src, dst)
    return {"nodes": nodes, "edges": edges}


def _launch_facts(
    vcs: VcsPort, request: ReviewRequest, shape: Mapping[str, object]
) -> tuple[PullRequestInfo, dict[str, object]]:
    """El PR (URL, rama, título y cuerpo) y la forma del grafo que `scope` deja.

    `scope` es el único nodo que pide el PR (070 D5): el título y el cuerpo
    viajan en el estado para que la intención y las personas los lean.
    """
    pr = vcs.get_pull_request(request.repo, request.pr_id)
    raw_nodes = shape.get("nodes")
    nodes = (
        [item for item in raw_nodes if isinstance(item, str)] if isinstance(raw_nodes, list) else []
    )
    raw_edges = shape.get("edges")
    edges: list[list[str]] = []
    if isinstance(raw_edges, list):
        for edge in raw_edges:
            if (
                isinstance(edge, (list, tuple))
                and len(edge) == 2
                and isinstance(edge[0], str)
                and isinstance(edge[1], str)
            ):
                edges.append([edge[0], edge[1]])
    graph_shape: dict[str, object] = {"nodes": nodes, "edges": edges}
    return pr, graph_shape


def _fixer_tokens(fixer: object) -> int:
    """Contador acumulado del fixer, o 0 si el puerto no lo lleva."""
    value = getattr(fixer, "tokens_used", 0)
    return value if isinstance(value, int) and value > 0 else 0


# Lo que un trabajo de `_check_all` verifica: el nodo pasa los hallazgos de un sitio.
_Work = TypeVar("_Work")


@dataclass(frozen=True)
class _Checked:
    """Lo que deja la verificación de un sitio: sus veredictos y el gasto de la llamada."""

    results: tuple[VerificationResult, ...]
    tokens: int
    cached: int | None
    usage: ToolUsage | None


def _check_all(
    verifier: Any,
    jobs: Sequence[tuple[str, _Work, dict[str, Any]]],
    check: Callable[[Any, _Work, dict[str, Any]], _Checked],
    *,
    width: int,
) -> dict[str, _Checked]:
    """Verifica los sitios, hasta `width` a la vez (080 D3, 096 D3).

    Un trabajo es la clave del sitio, lo que se verifica y los argumentos de más.
    Cada rama usa su propia bifurcación del verificador (`fork`), porque el nodo lee
    `last_*` después de cada llamada, y corre en una copia del contexto del nodo,
    para que sus llamadas cuelguen de él en la traza y respeten el dial de LangSmith
    (ADR-0075). Sin `fork`, con `width` 1 o con un solo sitio, va en serie.

    Un error transitorio para el reparto: no sale ningún sitio más, se espera a los
    que están en curso y se relanza el del primero que falló.
    """
    fork = getattr(verifier, "fork", None)
    if width <= 1 or len(jobs) <= 1 or not callable(fork):
        return {key: check(verifier, work, extra) for key, work, extra in jobs}
    order = {key: index for index, (key, _work, _extra) in enumerate(jobs)}
    queue = list(jobs)
    done: dict[str, _Checked] = {}
    failed: dict[str, BaseException] = {}
    running: dict[Future[_Checked], str] = {}
    with ThreadPoolExecutor(max_workers=min(width, len(jobs))) as pool:

        def launch() -> None:
            key, work, extra = queue.pop(0)
            context = contextvars.copy_context()
            running[pool.submit(context.run, check, fork(), work, extra)] = key

        while queue and len(running) < width:
            launch()
        while running:
            finished, _pending = wait(running, return_when=FIRST_COMPLETED)
            for future in finished:
                key = running.pop(future)
                try:
                    done[key] = future.result()
                except BaseException as exc:
                    failed[key] = exc
            while queue and not failed and len(running) < width:
                launch()
    if failed:
        first = min(failed, key=order.__getitem__)
        raise failed[first]
    return done


def _retry_site(
    ask: Callable[[], list[VerificationResult]], retry: RetryPolicy
) -> list[VerificationResult]:
    """Un sitio del verificador, con los reintentos del nodo antes de rendirse (099).

    Si el corte de un sitio sube, el nodo se repite entero: vuelve a pagar los sitios que
    ya tenían veredicto y el presupuesto se acaba antes de juzgarlos todos. Si el fallo
    dura más que esto, sube y decide el nodo, como siempre.
    """
    for attempt in range(1, retry.max_attempts):
        try:
            return ask()
        except FingerprintMismatch:
            raise
        except Exception as exc:
            if not is_transient(exc):
                raise
            logger.warning("Verificador: corte del modelo, reintento %d: %s", attempt, exc)
            time.sleep(
                min(
                    retry.initial_interval * retry.backoff_factor ** (attempt - 1),
                    retry.max_interval,
                )
            )
    return ask()


def _call_tokens(port: object) -> int:
    """Tokens de la última llamada, si el puerto los dejó en `last_tokens`."""
    value = getattr(port, "last_tokens", 0)
    return value if isinstance(value, int) and value > 0 else 0


def _add_usage(left: ToolUsage, right: ToolUsage) -> ToolUsage:
    return ToolUsage(
        turns=left.turns + right.turns,
        tool_calls=left.tool_calls + right.tool_calls,
        bytes_served=left.bytes_served + right.bytes_served,
        files_read=list(dict.fromkeys([*left.files_read, *right.files_read])),
    )


def _merge_tokens(left: dict[str, int] | None, right: dict[str, int] | None) -> dict[str, int]:
    """Suma los tokens por persona: el fan-out escribe cada rama en su clave.

    Se suma y no se sustituye porque dos ramas pueden traer el mismo nombre (una
    persona reintentada); el gasto real es la suma de lo que gasto cada intento.
    """
    merged = dict(left or {})
    for name, tokens in (right or {}).items():
        merged[name] = merged.get(name, 0) + tokens
    return merged


def _merge_tool_usage(
    left: dict[str, ToolUsage] | None, right: dict[str, ToolUsage] | None
) -> dict[str, ToolUsage]:
    """Acumula el uso del bucle por persona (014): suma turnos/calls/bytes y une rutas.

    Un reintento de la persona no debe perder lo ya contado ni duplicar rutas en
    `files_read`: el reducer une con orden estable.
    """
    merged = dict(left or {})
    for name, usage in (right or {}).items():
        prev = merged.get(name)
        if prev is None:
            merged[name] = usage
            continue
        merged[name] = ToolUsage(
            turns=prev.turns + usage.turns,
            tool_calls=prev.tool_calls + usage.tool_calls,
            bytes_served=prev.bytes_served + usage.bytes_served,
            files_read=list(dict.fromkeys([*prev.files_read, *usage.files_read])),
        )
    return merged


def _merge_fixes(
    left: dict[str, FixResult] | None, right: dict[str, FixResult] | None
) -> dict[str, FixResult]:
    """Merge por `finding_id`: el resultado de un fix no re-ejecutado se conserva."""
    return {**(left or {}), **(right or {})}


def build_approval(state: ReviewState) -> ApprovalRequest | None:
    """Carga del HITL si hay decisiones pendientes; `None` si no las hay.

    Nivel de modulo (no dentro de `build_graph`) porque el worker tambien lo
    necesita: al pausar, es lo que guarda en el inbox y publica en el aviso (§4.4).
    """
    request = ReviewRequest.model_validate(state["request"])
    by_id = {d.finding_id: d for d in state.get("decisions", [])}
    pending: list[PendingDecision] = []
    for finding in _merged(state):
        decision = by_id.get(_finding_id(finding))
        if decision is None or decision.action.value not in PENDING_ACTIONS:
            continue
        pending.append(
            PendingDecision(
                finding_id=decision.finding_id,
                proposed_action=decision.action,
                reason=decision.reason,
                matched_rule=decision.matched_rule,
                policy_version=decision.policy_version,
                title=finding.title,
                file=finding.file,
                line=finding.line,
                severity=_effective_severity(finding, decision),
                # La tarjeta del canal explica el problema con esto; el render de
                # texto del PR (`render_pause_notice`) sigue usando `reason`.
                why_it_matters=" ".join(finding.why_it_matters.split()),
            )
        )
    if not pending:
        return None
    pause_kind: Literal["publication"] | None = None
    if state.get("pause_kind") == "publication":
        pause_kind = "publication"
    return ApprovalRequest(
        review_key=request.review_key,
        repo=request.repo,
        pr_id=request.pr_id,
        head_sha=request.head_sha,
        pending=pending,
        pause_kind=pause_kind,
        # La decision debe cubrir todos los pendientes (`build_decision`): la pista
        # publica todos (`--approve`). En la pausa de arreglo se cambia por
        # `--reject`/`--noted`; en la de publicación, por `--drop`.
        # Los ids pueden venir del LLM (espacios, parentesis...): se citan para que
        # la pista se pueda pegar tal cual en la shell.
        command_hint=(
            f"agent_review decide {shlex.quote(request.review_key)} --actor <tu-nombre> "
            + " ".join(f"--approve {shlex.quote(item.finding_id)}" for item in pending)
        ),
    )


def apply_hitl(state: ReviewState, resume_value: object) -> ReviewState:
    """Valida la decision humana y, si cubre los pendientes, la sella en el estado.

    Nivel de modulo (no dentro de `build_graph`) porque el worker la usa para saber
    si un `resume` dejo la pausa atras: sin la decision completa, el hilo sigue
    pausado. El nodo `hitl` la llama con el valor del `interrupt`; al re-lanzar tras
    una decision incompleta, la pausa se renueva (el `interrupt` vuelve a dispararse).
    """
    approval = build_approval(state)
    if approval is None:
        return {}
    try:
        decision = (
            resume_value
            if isinstance(resume_value, HitlDecision)
            else HitlDecision.model_validate(resume_value)
        )
    except ValidationError as exc:
        logger.warning(
            "Decision ilegible sobre %s (%d error(es)); se vuelve a pausar",
            approval.review_key,
            exc.error_count(),
        )
        return {}
    missing = [p.finding_id for p in approval.pending if decision.outcome_for(p.finding_id) is None]
    if missing:
        logger.warning(
            "Decision incompleta de %s sobre %s (faltan: %s); se vuelve a pausar",
            decision.actor,
            approval.review_key,
            ", ".join(sorted(missing)),
        )
        return {}
    return {"human_decisions": decision}


def build_pause(
    state: ReviewState,
) -> tuple[ApprovalRequest | None, FixWaitRequest | None]:
    """Pausas vigentes: `(human, fix)`. Como mucho una no nula (un hilo, una pausa).

    El canal (`worker._on_paused`) y el dispatch de la reanudacion (`process_request`)
    la usan para saber que espera la review y por que `kind` reanudar.
    """
    return build_approval(state), build_fix_wait(state)


def build_fix_wait(state: ReviewState) -> FixWaitRequest | None:
    """Wave de verificaciones pendientes, o `None` si no hay `PENDING`.

    Nivel de modulo porque el worker la necesita al pausar: es lo que registra en el
    inbox y lo que encola en la cola de fixes (§8 de la E7).
    """
    request = ReviewRequest.model_validate(state["request"])
    fixes = state.get("fixes", {})
    pending = [r for r in fixes.values() if r.status is FixStatus.PENDING and r.patch is not None]
    if not pending:
        return None
    recipes = state.get("fix_recipes") or []
    return build_wave(request, fixes, recipes=recipes, targets=[])


def render_pause_notice(approval: ApprovalRequest) -> str:
    """Cuerpo del aviso de pausa en el PR. **Sin** marca de dedupe (spec §4.5).

    Llevar el token de dedupe lo haria leer como review publicada y el `publish`
    tras decidir no publicaria nada. El aviso es informativo: que quedo pausada,
    por que, y como decidir.

    En `publication` no se copia la pista de CLI ni la regla que sello el
    hallazgo: la decision es la tarjeta, y ese texto no es para el canal.
    """
    if approval.pause_kind == "publication":
        lines = [
            f"Review pausada: {len(approval.pending)} hallazgo(s) esperan qué se publica.",
            "",
        ]
        for item in approval.pending:
            lines.append(
                f"- `{item.finding_id}` [{item.severity.value}] {item.title} "
                f"({item.file}:{item.line})"
            )
        lines.append("")
        lines.append("La decisión se toma en Teams.")
        return "\n".join(lines)
    lines = [
        f"Review pausada: {len(approval.pending)} hallazgo(s) esperan una decision humana.",
        "",
    ]
    for item in approval.pending:
        lines.append(
            f"- `{item.finding_id}` [{item.severity.value}] {item.proposed_action.value}: "
            f"{item.title} ({item.file}:{item.line})"
        )
        if item.reason.strip():
            lines.append(f"  _{item.reason.strip()}_")
    lines.append("")
    lines.append(f"Para decidir: `{approval.command_hint}`")
    return "\n".join(lines)


def _unavailable_sources(state: ReviewState) -> list[tuple[str, ToolingSourceStatus]]:
    return [
        (name, status)
        for name, status in sorted(state.get("source_status", {}).items())
        if not status.available
    ]


def _finding_id(finding: Finding) -> str:
    return finding.id or f"{finding.file}:{finding.line}:{finding.title}"


def _merge_key(finding: Finding) -> tuple[str, int, str]:
    """Criterio unico de dedupe. Debe coincidir en todo el grafo.

    La linea forma parte de la clave: PHPStan repite el mismo mensaje en lineas
    distintas de un fichero («Call to an undefined method…») y son hallazgos
    distintos. Solo se fusiona el mismo problema en el mismo sitio.
    """
    return (finding.file, finding.line, finding.title)


# Distancia maxima entre anclas para fusionar el mismo hallazgo visto por dos
# personas (p. ej. PHPStan en la linea del error y el LLM en la de la llamada).
_CROSS_PERSONA_NEAR_LINES = 5


def _merge_findings(
    findings: list[Finding],
    sources: dict[str, str],
    *,
    grounded_personas: frozenset[str] = frozenset(),
    files: Mapping[str, FileDiff],
    unanchored: Collection[str] = (),
) -> tuple[list[Finding], list[str]]:
    """Deduplica y conserva la evidencia mas rica de cada grupo.

    Dos reglas (B5; docs/adr/0014-criterio-de-merge-entre-personas.md):

    - Mismo `_merge_key` (fichero, linea, titulo): es el mismo hallazgo.
    - Mismo fichero y titulo con anclas a `_CROSS_PERSONA_NEAR_LINES` o menos, de
      personas **distintas**: es el mismo problema detectado dos veces. Dos
      hallazgos de la misma persona en lineas distintas nunca acaban en el mismo
      grupo, ni siquiera a traves de un tercero de otra persona.

    El resultado no depende del orden del fan-out: se agrupa en un orden canonico
    (linea, persona, id) y solo se compara dentro de cada (fichero, titulo).

    Devuelve `(merged, grounded_ids)`. Un grupo es grounded si participa **alguna**
    persona de `grounded_personas` (009 §5.1): el representante puede ser la copia
    del LLM y aun asi el id queda stamped, para que L2 no lo vuelva a pagar.
    """
    merged, grounded_ids, _groups = _merge_groups(
        findings,
        sources,
        grounded_personas=grounded_personas,
        files=files,
        unanchored=unanchored,
    )
    return merged, grounded_ids


def _representative(
    group: Sequence[Finding],
    *,
    files: Mapping[str, FileDiff] | None = None,
    unanchored: Collection[str] = (),
) -> Finding:
    """El hallazgo que queda de un grupo (ADR-0014). Lo usan `merge` y `verify` (096 D5).

    Con `files` va delante el que está en una línea añadida: es el único que puede salir en
    línea. `merge` no lo pasa: allí el grupo es del mismo sitio. Uno sin ancla solo
    representa a un grupo en el que nadie la tiene (098 D5).
    """

    def anchored(finding: Finding) -> bool:
        diff = (files or {}).get(finding.file)
        return diff is not None and finding.line in diff.added

    # La evidencia mas rica; a igualdad, el primero en orden canonico (el de `max`
    # estable).
    representative = max(
        group,
        key=lambda f: (_finding_id(f) not in unanchored, anchored(f), len(f.evidence)),
    )
    # 011 §5.3: el gate debe ver el veredicto mas fuerte del grupo.
    strongest = max(group, key=lambda f: _VERIFICATION_RANK[f.verification])
    update: dict[str, Any] = {}
    if strongest.verification is not representative.verification:
        update["verification"] = strongest.verification
        update["verification_evidence"] = list(strongest.verification_evidence)
        if strongest.failure_scenario:
            update["failure_scenario"] = strongest.failure_scenario
    # La copia con mas evidencia no puede tapar un tema protegido ni una
    # severidad mas grave: la politica y el bloqueo del fix leen el merge.
    severe = min(group, key=lambda f: _SEVERITY_ORDER[f.severity])
    if severe.severity is not representative.severity:
        update["severity"] = severe.severity
    protected = next(
        (member.protected_subject for member in group if member.protected_subject is not None),
        None,
    )
    if protected is not None and protected is not representative.protected_subject:
        update["protected_subject"] = protected
    return representative.model_copy(update=update) if update else representative


def _merge_groups(
    findings: list[Finding],
    sources: dict[str, str],
    *,
    grounded_personas: frozenset[str] = frozenset(),
    files: Mapping[str, FileDiff],
    unanchored: Collection[str] = (),
) -> tuple[list[Finding], list[str], list[list[Finding]]]:
    """`_merge_findings` y, además, el grupo de cada representante, en su orden.

    `files` es el diff de la review ya parseado y es obligatorio: estampa
    `context_scope` en cada representante que no sea grounded (070 D3). El cálculo
    es del código, no del modelo: lo que el modelo dijo se ignora y el valor de
    tooling se conserva. Sin el diff no se puede distinguir una línea añadida del
    PR de una de otro lote, así que no hay una rama «sin calcular».
    """

    def source_of(finding: Finding) -> str:
        return sources.get(_finding_id(finding), "")

    def joins(group: list[Finding], finding: Finding) -> bool:
        source = source_of(finding)
        if any(_merge_key(other) == _merge_key(finding) for other in group):
            return True
        if not source:
            return False
        near_other = False
        for other in group:
            other_source = source_of(other)
            if other_source == source:
                # Misma persona en otra linea: hallazgo distinto, nunca se fusiona.
                return False
            if other_source and abs(other.line - finding.line) <= _CROSS_PERSONA_NEAR_LINES:
                near_other = True
        return near_other

    buckets: dict[tuple[str, str], list[list[Finding]]] = {}
    groups: list[list[Finding]] = []
    for finding in sorted(
        findings, key=lambda f: (f.file, f.title, f.line, source_of(f), _finding_id(f))
    ):
        candidates = buckets.setdefault((finding.file, finding.title), [])
        group = next((g for g in candidates if joins(g, finding)), None)
        if group is None:
            group = []
            candidates.append(group)
            groups.append(group)
        group.append(finding)

    # Se conserva el orden de llegada para no reordenar la publicacion.
    position = {id(f): i for i, f in enumerate(findings)}
    groups.sort(key=lambda group: min(position[id(f)] for f in group))
    merged: list[Finding] = []
    grounded_ids: list[str] = []
    for group in groups:
        representative = _representative(group, unanchored=unanchored)
        update: dict[str, Any] = {}
        grounded = any(source_of(member) in grounded_personas for member in group)
        # 070 D3: el alcance es un hecho L0 del merge, no lo que dijo el modelo. Un
        # grupo grounded conserva el suyo: tooling ya lo calculó con su reancla.
        if not grounded:
            update["context_scope"] = context_scope_for(
                files, representative.file, representative.line
            )
        if update:
            representative = representative.model_copy(update=update)
        merged.append(representative)
        if grounded:
            grounded_ids.append(_finding_id(representative))
    return merged, grounded_ids, groups


def _stamp_branch(update: ReviewState, name: str) -> ReviewState:
    """Sella cuándo devolvió la rama `name` (075 D6). Sin persona no hay sello.

    El inicio no se guarda: es el checkpoint del fan-out, el mismo para todas las
    ramas. Así el reloj cubre los reintentos de la `RetryPolicy`, que vuelven a
    llamar a la función, y la espera al proveedor.
    """
    if not name:
        return update
    return {**update, "persona_clock": {name: time.time()}}


def _merge_dropped(
    merged: list[Finding], groups: list[list[Finding]], sources: Mapping[str, str]
) -> list[dict[str, str]]:
    """Los miembros de cada grupo que no son su representante (075 D10)."""
    dropped: list[dict[str, str]] = []
    for representative, group in zip(merged, groups, strict=True):
        kept = _finding_id(representative)
        skipped_head = False
        for member in group:
            member_id = _finding_id(member)
            if member_id == kept and not skipped_head:
                skipped_head = True
                continue
            dropped.append(
                {
                    "finding_id": member_id,
                    "title": member.title,
                    "persona": sources.get(member_id, ""),
                }
            )
    return dropped


def _group_readings(
    merged: list[Finding],
    groups: list[list[Finding]],
    readings: Mapping[str, FindingReadings],
) -> dict[str, FindingReadings]:
    """Une las lecturas de cada grupo bajo el id de su representante (048 D6)."""
    joined: dict[str, FindingReadings] = {}
    for representative, group in zip(merged, groups, strict=True):
        union = FindingReadings()
        found = False
        for member in group:
            member_readings = readings.get(_finding_id(member))
            if member_readings is not None:
                union = union.union(FindingReadings.model_validate(member_readings))
                found = True
        if found:
            joined[_finding_id(representative)] = union
    return joined


def _merged(state: ReviewState) -> list[Finding]:
    """Hallazgos tras el merge; si el nodo aun no corrio, cae a los crudos."""
    return state.get("merged") or state.get("findings", [])


def _block_personas(merged: Sequence[Finding], sources: Mapping[str, str]) -> dict[str, list[str]]:
    """Personas distintas de cada bloque, por `_finding_id` (073 D6).

    El verificador ordena sus candidatos con las personas del bloque; el merge las
    calcula una vez para que el nodo no repita la agrupación por hallazgo. Cada
    hallazgo lleva siempre su bloque, aunque sea de un solo miembro, para que el
    desempate «personas distintas del bloque» no dependa de que exista otro
    bloque en la review.
    """
    grouped = blocks(merged, sources)
    out: dict[str, list[str]] = {}
    for block in grouped:
        for finding in block.findings:
            out[_finding_id(finding)] = sorted(block.personas)
    return out


def _citations_served(
    evidence: list[str],
    files_read: list[str],
    diff_ranges: Mapping[str, Sequence[Sequence[int]]] | None = None,
) -> bool:
    """¿Toda la evidencia cita un fichero que el verificador sirvio? (009 V4).

    Las lineas del hunk que recibio con el hallazgo cuentan como servidas
    (048 D6): son una lectura `diff`, con sus rangos.
    """
    if not evidence:
        return False
    # El verificador solo publica rutas: se dan por leidas enteras, como antes.
    readings = [Reading(path=p) for p in files_read]
    for path, ranges in (diff_ranges or {}).items():
        spans = tuple((int(low), int(high)) for low, high in ranges)
        readings.append(Reading(path=path, kind="range", ranges=spans))
    served = LoopResult(readings=ReadingRegistry(readings))
    return all(served.cite_served(item) for item in evidence)


def _adjudicate(result: VerificationResult) -> VerificationResult:
    """Comprobaciones mecanicas del nodo: cita servida y escenario (009 §5.5).

    No depende de la buena voluntad del modelo. Un fallo cae a `UNPROVEN`, nunca
    a `REFUTED` ni a un `CONFIRMED` sin prueba.

    La prueba son las citas `ruta:linea`. El modelo suele añadir notas («diff:
    - … / + …», «grep: sin coincidencias»). Al confirmar, una nota ni prueba ni
    anula las citas buenas, y no pasa a la evidencia del hallazgo (088 AF38).
    Hace falta al menos una cita, y una sola a un fichero no servido sigue
    tumbando el veredicto. Al refutar no se perdona: refutar retira el hallazgo y
    pide toda la prueba.

    El escenario solo se le pide a un fallo (`impact`, 097 D6). Un `CONFIRMED` con
    citas servidas al que solo le falta el escenario lleva
    `confirmed_without_scenario`: la política no lo esconde con `hold` (096 D7).
    """
    if result.verdict is Verdict.UNPROVEN:
        return result

    cited = [item for item in result.evidence if citation_path(item)]
    if result.verdict is Verdict.CONFIRMED and cited and len(cited) < len(result.evidence):
        result = result.model_copy(update={"evidence": cited})
    if not _citations_served(result.evidence, result.files_read, result.diff_ranges):
        note = "cita no servida o ausente"
        reason = f"{result.reason}; {note}" if result.reason else note
        return result.model_copy(update={"verdict": Verdict.UNPROVEN, "reason": reason})

    if (
        result.verdict is Verdict.CONFIRMED
        and result.impact in (None, Impact.FAILURE)
        and result.trigger is Trigger.ASSUMED
    ):
        # 099: cierto, pero la entrada la pone quien verifica. No es un fallo del PR.
        result = result.model_copy(update={"impact": Impact.UNREACHED})

    # 097 D6: una duplicación no tiene entrada ni resultado incorrecto que contar.
    failure = result.impact in (None, Impact.FAILURE)
    if (
        result.verdict is Verdict.CONFIRMED
        and failure
        and not has_three_parts(result.failure_scenario)
    ):
        note = "CONFIRMED sin failure_scenario de tres partes"
        reason = f"{result.reason}; {note}" if result.reason else note
        return result.model_copy(
            update={
                "verdict": Verdict.UNPROVEN,
                "reason": reason,
                "failure_scenario": None,
                "confirmed_without_scenario": True,
            }
        )
    return result


def _apply_verdict(finding: Finding, result: VerificationResult) -> Finding:
    """Estampa el veredicto adjudicado en el Finding sin tocar `severity` (V5, V12).

    `model_copy` solo escribe los campos del mapeo 007: la severidad no entra en
    `update`, asi que L2 no puede cambiarla (el gate de 011 es el dueño).
    """
    if result.verdict is Verdict.CONFIRMED:
        return finding.model_copy(
            update={
                "verification": Verification.VERIFIED_GROUNDED,
                "verification_evidence": list(result.evidence),
                "failure_scenario": result.failure_scenario,
            }
        )
    if result.verdict is Verdict.REFUTED:
        return finding.model_copy(
            update={
                "verification": Verification.REFUTED,
                "verification_evidence": list(result.evidence),
            }
        )
    return finding.model_copy(
        update={
            "verification": Verification.UNVERIFIED,
            "verification_evidence": [],
        }
    )


def _retitle(
    findings: Sequence[Finding],
    verifications: Mapping[str, VerificationResult],
    *,
    grounded: Collection[str],
) -> list[Finding]:
    """Pone el título que corrigió el verificador en lo que confirmó (099, ADR-0097).

    La explicación y el arreglo del revisor defienden el título viejo, así que se van con
    él; el hallazgo original sigue en `findings`. Va después de fundir, y un título que ya
    lleva otro hallazgo de la misma línea no se pone: la política distingue los hallazgos
    por `_merge_key` y el segundo se quedaría sin decisión.
    """
    taken = {_merge_key(finding) for finding in findings}
    titled: list[Finding] = []
    for finding in findings:
        finding_id = _finding_id(finding)
        result = verifications.get(finding_id)
        if (
            result is not None
            and result.verdict is Verdict.CONFIRMED
            and result.title
            and result.reason
            and finding_id not in grounded
        ):
            renamed = finding.model_copy(
                update={
                    "title": result.title,
                    "why_it_matters": result.reason,
                    "suggested_fix": None,
                }
            )
            if _merge_key(renamed) not in taken:
                taken.add(_merge_key(renamed))
                finding = renamed
        titled.append(finding)
    return titled


# Respaldo del umbral L2 si la política no declara `severity_gate` (009 Q10 / V10).
# Con `severity_gate` en autonomy.yaml (VF15) el nodo lee `require_verified_for`.
_DEFAULT_REQUIRE_VERIFIED_FOR = frozenset({Severity.P0, Severity.P1})


def _parse_severities(raw: Sequence[str | Severity]) -> frozenset[Severity]:
    """Convierte etiquetas `P0`…`P3` (o `Severity`) en un conjunto; ignora vacíos."""
    out: set[Severity] = set()
    for item in raw:
        if isinstance(item, Severity):
            out.add(item)
            continue
        text = str(item).strip()
        if not text:
            continue
        out.add(Severity(text))
    return frozenset(out)


def _require_verified_for(
    policy: PolicyEngine,
    fallback: Sequence[str | Severity] | None,
) -> frozenset[Severity]:
    """Umbral de candidatos L2: clave del gate si existe; si no, el ajuste (V10)."""
    gate = policy.severity_gate
    if gate and "require_verified_for" in gate:
        declared = gate.get("require_verified_for") or []
        if isinstance(declared, (str, Severity)):
            declared = [declared]
        parsed = _parse_severities(list(declared))
        if parsed:
            return parsed
    if fallback is not None:
        parsed = _parse_severities(fallback)
        if parsed:
            return parsed
    return _DEFAULT_REQUIRE_VERIFIED_FOR


def _sites(findings: Sequence[Finding], *, unanchored: Collection[str] = ()) -> list[list[Finding]]:
    """Qué hallazgos van juntos al verificador: los del mismo sitio (096 D1).

    Es la cercanía. `_joined_sites` le suma lo que propone el agrupador. Los grupos, y
    los hallazgos de cada uno, salen en su orden de llegada. Las anclas cercanas se
    encadenan sin fin: un bloque de más de `_MAX_JOINED` se parte por líneas. Uno sin
    ancla va solo: su línea la dijo el modelo y no dice de quién está cerca (098 D5).
    """
    position = {id(finding): index for index, finding in enumerate(findings)}
    placed = [finding for finding in findings if _finding_id(finding) not in unanchored]
    sites = [
        sorted(part, key=lambda f: position[id(f)])
        for block in blocks(placed, {})
        for part in _split_block(block.findings)
    ]
    sites.extend([finding] for finding in findings if _finding_id(finding) in unanchored)
    return sorted(sites, key=lambda site: position[id(site[0])])


# Hallazgos que lleva como mucho un sitio (096 D12): uno enorme agotaría los turnos del
# verificador y se quedarían todos sin veredicto.
_MAX_JOINED = 15


def _split_block(findings: Sequence[Finding]) -> list[list[Finding]]:
    """Un grupo en tramos seguidos de `_MAX_JOINED` como mucho, de tamaño parecido."""
    ordered = sorted(findings, key=lambda f: (f.file, f.line, _finding_id(f)))
    parts = -(-len(ordered) // _MAX_JOINED)
    bounds = [len(ordered) * n // parts for n in range(parts + 1)]
    return [ordered[low:high] for low, high in pairwise(bounds)]


def _joined_sites(
    findings: Sequence[Finding],
    proposed: Sequence[Sequence[int]],
    *,
    unanchored: Collection[str] = (),
) -> list[list[Finding]]:
    """Los sitios de `_sites`, unidos por lo que propone el agrupador (096 D8, D12).

    `proposed` lleva posiciones de `findings`. Los grupos encadenan sitios enteros, así
    que la unión puede pasar de `_MAX_JOINED` aunque ninguno sea grande: se parte por los
    grupos (`_split_union`), no se deshace (098 D8, ADR-0095).
    """
    sites = _sites(findings, unanchored=unanchored)
    inside = [[index for index in group if 0 <= index < len(findings)] for group in proposed]
    groups = join_groups([group for group in inside if group])
    if not groups:
        return sites
    position = {id(finding): index for index, finding in enumerate(findings)}
    home = {position[id(finding)]: n for n, site in enumerate(sites) for finding in site}
    links = join_groups(
        [[home[index] for index in group] for group in groups] + [[n] for n in range(len(sites))]
    )
    joined: list[list[Finding]] = []
    for numbers in links:
        members = [finding for n in numbers for finding in sites[n]]
        if len(numbers) > 1 and len(members) > _MAX_JOINED:
            across = [
                group
                for group in groups
                if home[group[0]] in numbers and len({home[index] for index in group}) > 1
            ]
            parts = _split_union(findings, [sites[n] for n in numbers], across)
            logger.info(
                "Agrupador: una unión de %d hallazgos pasa de %d; queda en %d sitios",
                len(members),
                _MAX_JOINED,
                len(parts),
            )
            joined.extend(parts)
        else:
            joined.append(members)
    ordered = [sorted(site, key=lambda f: position[id(f)]) for site in joined]
    return sorted(ordered, key=lambda site: position[id(site[0])])


def _split_union(
    findings: Sequence[Finding],
    sites: Sequence[Sequence[Finding]],
    groups: Sequence[Sequence[int]],
) -> list[list[Finding]]:
    """Parte una unión demasiado grande: cada grupo, un sitio; el resto, por cercanía.

    `groups` son los que cruzan sitios. Uno que ya cabe entero en el suyo no se saca.
    """
    taken = {id(findings[index]) for group in groups for index in group}
    parts = [part for group in groups for part in _split_block([findings[i] for i in group])]
    for site in sites:
        left = [finding for finding in site if id(finding) not in taken]
        if left:
            parts.append(left)
    return parts


def _eligible(
    findings: Sequence[Finding],
    *,
    grounded: set[str],
    existing: Mapping[str, VerificationResult],
    threshold: frozenset[Severity],
    required: Mapping[str, bool] | None = None,
    block_personas: Mapping[str, Sequence[str]] | None = None,
) -> list[Finding]:
    """Los hallazgos que se pueden verificar, del más grave al menos.

    Entra quien está en el umbral o trae `requires_verification`. El orden es el de
    `rank_key` sin el escalón del veredicto (073 D6): severidad, personas distintas del
    bloque, confianza, fichero y línea.
    """
    asked = {finding_id for finding_id, flag in (required or {}).items() if flag}
    personas = block_personas or {}
    eligible = [
        finding
        for finding in findings
        if _finding_id(finding) not in grounded
        and _finding_id(finding) not in existing
        and (finding.severity in threshold or _finding_id(finding) in asked)
    ]
    eligible.sort(
        key=lambda finding: rank_key(
            finding,
            frozenset(personas.get(_finding_id(finding), ())),
            with_verdict=False,
        )
    )
    return eligible


def _admit(
    eligible: Sequence[Finding],
    sites: Sequence[Sequence[Finding]],
    *,
    max_findings: int,
    required: Mapping[str, bool] | None = None,
) -> tuple[list[list[Finding]], list[str]]:
    """Los sitios a verificar y los títulos que el tope dejó fuera pese a pedirlo (065 D14).

    El tope cuenta **sitios**, no hallazgos (096 D2): los de uno gastan uno y entran
    todos, para que un defecto visto por cuatro personas no deje fuera a otros tres.
    `eligible` va por gravedad, así que cada sitio entra por su mejor candidato. Lo que
    el tope deja fuera y la persona había pedido se nombra en el resumen.
    """
    admitted = [list(site) for site in sites[: max(0, max_findings)]]
    inside = {id(finding) for site in admitted for finding in site}
    omitted = [
        finding.title
        for finding in eligible
        if id(finding) not in inside and (required or {}).get(_finding_id(finding))
    ]
    return admitted, omitted


def _settle(
    site: Sequence[Finding], raws: Sequence[VerificationResult]
) -> tuple[VerificationResult, ...]:
    """Adjudica los veredictos de un sitio, uno por defecto (096 D3).

    Todos los hallazgos de un defecto acaban igual: si uno es de un tema protegido,
    la regla de la 065 vale para el defecto entero. Un id que el puerto no devolvió
    queda `unproven`.
    """
    by_id = {_finding_id(finding): finding for finding in site}
    raw_by_id = {raw.finding_id: raw for raw in raws}
    settled: list[VerificationResult] = []
    for finding_id, finding in by_id.items():
        raw = raw_by_id.get(finding_id) or VerificationResult(
            finding_id=finding_id,
            verdict=Verdict.UNPROVEN,
            reason=f"{UNREAD_FAILED}: el verificador no devolvió este hallazgo",
        )
        members = [by_id[member] for member in raw.defect_ids if member in by_id]
        guard = next((m for m in members if m.protected_subject is not None), finding)
        # Se adjudica con el `impact` del modelo: si no dijo `failure`, el contrato no le
        # pidió el escenario, y exigírselo aquí le quitaría el escalado a algo grave.
        result = _adjudicate(raw)
        if any(keeps_severity(member) for member in (*members, finding)):
            # 097 D4: lo grave se trata como un fallo, diga lo que diga el modelo.
            result = result.model_copy(update={"impact": None})
        settled.append(_downgrade_protected(guard, result))
    return tuple(settled)


def _fuse_defects(
    findings: Sequence[Finding],
    verifications: Mapping[str, VerificationResult],
    *,
    grounded: Collection[str],
    files: Mapping[str, FileDiff],
    unanchored: Collection[str] = (),
) -> tuple[list[Finding], list[list[Finding]]]:
    """Deja un hallazgo por defecto, con el veredicto ya estampado (096 D5).

    Solo junta lo que el verificador puso en el mismo defecto (`defect_ids`), nunca
    por cercanía. Un *grounded* no se funde (D6). El representante ocupa el sitio del
    primero de los suyos y lleva la confianza más alta del grupo: con la de una copia
    dudosa, el defecto saldría solo en el resumen. Devuelve también los grupos, en el orden
    de los hallazgos.
    """
    groups: dict[tuple[str, ...], list[Finding]] = {}
    for index, finding in enumerate(findings):
        finding_id = _finding_id(finding)
        result = verifications.get(finding_id)
        shared = tuple(sorted(result.defect_ids)) if result is not None else ()
        alone = len(shared) < 2 or finding_id not in shared or finding_id in grounded
        # La posición separa a los que van solos: dos iguales no se juntan aquí.
        groups.setdefault(("", str(index)) if alone else shared, []).append(finding)
    members = list(groups.values())
    fused: list[Finding] = []
    for group in members:
        kept = _representative(group, files=files, unanchored=unanchored)
        confidence = max(finding.confidence for finding in group)
        if confidence != kept.confidence:
            kept = kept.model_copy(update={"confidence": confidence})
        fused.append(kept)
    return fused, members


def _defect_personas(state: ReviewState) -> dict[str, frozenset[str]]:
    """Personas que vieron cada defecto fundido, por id de hallazgo.

    El orden del cupo cuenta personas distintas (071). Al fundir, las de los hallazgos
    que se van las conserva el que queda.
    """
    sources = state.get("finding_sources") or {}
    return {
        finding_id: frozenset(sources[member] for member in result.defect_ids if member in sources)
        for finding_id, result in (state.get("verifications") or {}).items()
        if len(result.defect_ids) > 1
    }


def _quoted_citation(item: str) -> bool:
    """`path:line` al inicio, con texto citado detrás. `nota:1` suelto no cuenta."""
    text = item.strip()
    path = citation_path(text)
    line = citation_line(text)
    if not path or line is None:
        return False
    rest = text[len(f"{path}:{line}") :].lstrip(":").strip()
    return bool(rest)


def _downgrade_protected(finding: Finding, result: VerificationResult) -> VerificationResult:
    """Un `refuted` de un tema protegido sin cita `file:line` pasa a `unproven` (065 D15).

    Va después de `_adjudicate`. Una coordenada servida, sin el texto que la cita,
    no refuta: `_adjudicate` la deja pasar y aquí no.
    """
    if result.verdict is not Verdict.REFUTED or finding.protected_subject is None:
        return result
    if any(_quoted_citation(item) for item in result.evidence):
        return result
    note = "tema protegido sin cita file:line"
    reason = f"{result.reason}; {note}" if result.reason else note
    return result.model_copy(update={"verdict": Verdict.UNPROVEN, "reason": reason})


def _group_required(
    merged: list[Finding],
    groups: list[list[Finding]],
    flags: Mapping[str, bool],
) -> dict[str, bool]:
    """Si alguien del grupo pidió verificación, la pide el representante."""
    joined: dict[str, bool] = {}
    for representative, group in zip(merged, groups, strict=True):
        if any(flags.get(_finding_id(member)) for member in group):
            joined[_finding_id(representative)] = True
    return joined


def _quote_for_anchor(finding: Finding) -> str:
    """Texto distintivo para diff-line: la parte citada, sin prefijo file:line."""
    raw = finding.evidence[0] if finding.evidence else finding.title
    head, _, rest = raw.partition(" ")
    # p.ej. "src/foo.py:10 $balance->frozen" -> "$balance->frozen"
    text = rest.strip() if rest and ":" in head else raw.strip()
    # El modelo suele citar `file:line -- código`. L0 casa igual por contención
    # inversa; `resolve_added_line` exige que la cita esté en la línea añadida.
    if text.startswith("--"):
        text = text[2:].strip()
    return text


def _standards_probe(vcs: VcsPort, request: ReviewRequest) -> Any:
    """`get_file` en `head` con caché por ruta, para la puerta (048 D2).

    `True` si existe, `False` solo si el VCS responde `NotFound` (un 404) y `None`
    con cualquier otro fallo (transitorio, permisos, adaptador): no se sabe y la
    persona entra. Con el orquestador la declinación es vinculante (077 D1), así que
    un 403 no puede pasar por «no está».
    """
    cache: dict[str, bool | None] = {}

    def probe(path: str) -> bool | None:
        if path not in cache:
            try:
                vcs.get_file(request.repo, path, ref=request.head_sha)
                cache[path] = True
            except NotFound:
                cache[path] = False
            except Exception:  # noqa: BLE001 - la puerta nunca tumba la review
                cache[path] = None
        return cache[path]

    return probe


def default_retry_policy() -> RetryPolicy:
    """Politica de reintento de nodo por defecto (fallos transitorios).

    Sustituye al `default_retry_on` de LangGraph, que **no** reintenta
    `RuntimeError` (de la que heredan las excepciones del repo), `TimeoutError` ni
    un `429`: con el default, ningun fallo de `twg` se reintentaria. Aplica
    solo a los nodos con efectos externos (`scope`, `reviewer`, `publish`, `notify`);
    `merge` y `policy` son puros y no la necesitan.
    """
    return RetryPolicy(
        max_attempts=3,
        initial_interval=0.5,
        backoff_factor=2.0,
        max_interval=8.0,
        retry_on=is_transient,
    )


def _roster_note(admitted: Mapping[str, str]) -> str:
    if not admitted:
        return "Puerta de entrada: nadie."
    lines = ["Puerta de entrada:"]
    lines.extend(f"- {role}: {reason}" for role, reason in admitted.items())
    return "\n".join(lines)


_DATA_GATED_NOTE = {
    "previous_comments": "si hay comentarios de review ajenos",
    "learnings": "si hay coincidencias en docs/solutions/",
}


def _select_note(
    admitted: Mapping[str, str],
    matches: Sequence[str],
    comments: Sequence[ReviewComment] | None,
    *,
    declined: Sequence[str] = (),
    declined_reasons: Mapping[str, str] | None = None,
    budget_total: int | None = None,
) -> str:
    """Cuaderno de `select`: la puerta, lo que declinó y por qué, y lo que cuesta (077 D2).

    Una propuesta fuera de la puerta no se despacha (077 D1): `select` tiene que
    saberlo antes de proponer. El tope es el de `LlmReviewer._limit_for` con las
    admitidas; si `select` deja fuera a alguna, el tope real sube.
    """
    lines = [_roster_note(admitted)]
    reasons = declined_reasons or {}
    # `previous_comments` y `learnings` no los acota la puerta sino su dato (077 D6):
    # `roster` los despacha si hay comentarios o coincidencias aunque la puerta los
    # declinara, así que no van en la lista de las que no salen.
    binding = [role for role in declined if role not in DATA_GATED]
    gated = [role for role in declined if role in DATA_GATED]
    if binding:
        lines.append("Declinadas por la puerta (no se despachan aunque las propongas):")
        lines.extend(f"- {role}: {reasons.get(role) or 'sin motivo'}" for role in binding)
    if gated:
        lines.append("Dependen de su dato (se despachan si lo hay y las propones):")
        lines.extend(f"- {role}: {_DATA_GATED_NOTE[role]}" for role in gated)
    lines.append("Presupuesto:")
    if budget_total is None:
        lines.append("- sin tope")
    else:
        peers = len(admitted)
        limit = 2 * budget_total // peers if peers else budget_total
        lines.append(
            f"- {budget_total} tokens en total, {peers} personas admitidas, "
            f"tope de {limit} por persona"
        )
    lines.append("Coincidencias en docs/solutions/:")
    if matches:
        lines.extend(f"- {item}" for item in matches)
    else:
        lines.append("- ninguna")
    if comments is None:
        lines.append("Comentarios de review: no se sabe.")
    elif comments:
        lines.append(f"Comentarios de review: {len(comments)}.")
    else:
        lines.append("Comentarios de review: no hay.")
    return "\n".join(lines)


def _budget_lines(state: ReviewState) -> list[str]:
    """Aviso de lo que quedó sin verificar en el resumen (073 D5/D7).

    Si las personas se quedaron sin saldo (`budget_exhausted`) o el verificador no
    pudo leer (sin saldo, fallo del modelo), lo dice con cuántos hallazgos
    quedaron sin verificar. Sin la línea, el lector no puede saberlo. Lo que el tope
    dejó fuera no tiene entrada en `verifications`: se cuenta por su decisión.
    """
    exhausted = sorted(state.get("budget_exhausted") or [])
    verifications = state.get("verifications") or {}
    unread_budget = 0
    unread_failed = 0
    unjudged = 0
    not_selected = sum(1 for decision in state.get("decisions") or [] if _left_by_cap(decision))
    for result in verifications.values():
        if result.verdict is not Verdict.UNPROVEN:
            continue
        reason = result.reason.strip()
        if reason == UNREAD_NO_BUDGET:
            unread_budget += 1
        elif no_verdict(reason):
            unjudged += 1
        elif reason == UNREAD_FAILED or reason.startswith(UNREAD_FAILED + ":"):
            unread_failed += 1
    if not (exhausted or unread_budget or unread_failed or unjudged or not_selected):
        return []
    parts: list[str] = []
    if exhausted:
        parts.append(f"las personas agotaron su presupuesto ({', '.join(exhausted)})")
    if unread_budget:
        parts.append(f"{_count(unread_budget)} sin verificar por presupuesto")
    if unread_failed:
        parts.append(f"{_count(unread_failed)} sin verificar por un fallo del verificador")
    if unjudged:
        parts.append(f"{_count(unjudged)} sin veredicto del verificador")
    if not_selected:
        parts.append(f"{_count(not_selected)} sin verificar: fuera del tope del verificador")
    return ["### Presupuesto", "", "- " + "; ".join(parts) + ".", ""]


def _left_by_cap(decision: Decision) -> bool:
    """¿El tope del verificador dejó fuera este hallazgo? Lo dice el motivo del gate."""
    return UNREAD_NOT_SELECTED in decision.severity_reason


def _count(total: int) -> str:
    return f"{total} hallazgo" if total == 1 else f"{total} hallazgos"


def _orchestrator_lines(state: ReviewState) -> list[str]:
    """Avisos del orquestador de lo que no se revisó (071 D2).

    La profundidad, la intención y el roster son cuaderno: siguen en el estado y
    no van al comentario. Lo que no se leyó y lo que el verificador no alcanzó sí
    van, porque dicen lo que la review no cubre.
    """
    if not state.get("review_depth"):
        return []
    lines: list[str] = []
    unread = state.get("orchestrator_unread") or []
    if unread:
        lines.extend([f"No se leyó: {', '.join(unread)}.", ""])
    omitted = state.get("verification_omitted") or []
    if omitted:
        lines.extend([f"El verificador no llegó, por el tope, a: {', '.join(omitted)}.", ""])
    return lines


def _confirmed_impact(result: VerificationResult | None) -> Impact | None:
    """La consecuencia que dio el verificador, solo si el hallazgo quedó confirmado."""
    if result is None or result.verdict is not Verdict.CONFIRMED:
        return None
    return result.impact


def _unverified_cause(
    verifications: Mapping[str, VerificationResult],
    finding: Finding,
    *,
    has_verifier: bool = True,
) -> str | None:
    """Motivo del `unproven` de un hallazgo, o `None` si no hay veredicto (073 D5).

    Sin verificador en la review, `hold` se comporta como `degrade` (la enmienda
    del 2026-12-12): no hubo quien pudiera leer nada. Sin entrada en
    `verifications` pudo dejarlo fuera el tope: se devuelve `UNREAD_NOT_SELECTED`,
    que `could_not_read` no reconoce, así que con `hold` se esconde (decisión 6)
    y el resumen lo cuenta aparte de «no pudo leer».
    """
    if not has_verifier:
        return UNREAD_NO_VERIFIER
    result = verifications.get(_finding_id(finding))
    if result is None:
        return UNREAD_NOT_SELECTED
    if result.verdict is not Verdict.UNPROVEN:
        return None
    if result.confirmed_without_scenario:
        return CONFIRMED_WITHOUT_SCENARIO
    if result.undecided and keeps_severity(finding):
        return SERIOUS_UNDECIDED
    return result.reason or None


def build_graph(
    *,
    vcs: VcsPort,
    reviewers: list[ReviewerPort],
    policy: PolicyEngine,
    chat: ChatPort | None = None,
    fixer: FixerPort | None = None,
    verifier: VerifierPort | None = None,
    delivery: DeliveryFormatter | None = None,
    fix_recipes: list[str] | None = None,
    scope_ignore: str = "",
    scope_classes: Mapping[str, list[str]] | None = None,
    context_doc_paths: Sequence[str] | None = None,
    context_docs: Mapping[str, Any] | None = None,
    scope_surfaces: Mapping[str, list[str]] | None = None,
    retry_policy: RetryPolicy | None = None,
    verification_enabled: bool = True,
    budget_total: int | None = None,
    progress: ProgressPort | None = None,
    cancel: CancelCheck | None = None,
    verifier_max_findings: int = 5,
    verifier_max_concurrent: int = 1,
    verifier_require_verified_for: Sequence[str] | None = None,
    orchestrator: LlmPort | None = None,
    orchestrator_guides: Mapping[str, str] | None = None,
    list_solutions: Callable[[str, str, str, str], Sequence[str]] | None = None,
    diff_strategy: str = "entero",
    batch_max_chars: int = 20_000,
    moved_min_lines: int = 8,
    group_max_batches: int = 4,
    map_max_chars: int = 8_000,
    large_review_max_chars: int = 200_000,
    diff_pages_per_review: int = 4,
    git_diff: Any = None,
    diff_denylist: tuple[str, ...] = (),
    group_store: GroupReviewStore | None = None,
    seams_llm: LlmPort | None = None,
    seams_model: str = "",
    grouper: GrouperPort | None = None,
    role_models: Mapping[str, str] | None = None,
    # Bloques del comentario además de los P0 (071). El worker no lo pasa; el
    # barrido del evaluador prueba otros valores (088 AF16).
    publish_quota: int = PUBLISH_QUOTA,
) -> StateGraph[ReviewState]:
    """Construye el grafo de review (Fase 3-E7).

    scope -> depth -> intent -> learnings_match -> select -> fan-out -> merge ->
    verify -> policy -> hitl -> fix_dispatch ->
    publish -> fix_wait -> publish_fix -> notify_fix -> notify. El grafo **no**
    recibe un `SandboxPort`: la verificacion ejecutable vive en el worker de
    fixes, detras del `interrupt` de `fix_wait`; la ruta de la review nunca
    espera al sandbox. `fix_dispatch` es un no-op sin hallazgos aprobados con
    accion `fix_*`. `verification_enabled=False` (sin sandbox ni runner) marca
    los candidatos `NOT_VERIFIABLE` en `fix_dispatch`, de modo que `fix_wait` no
    llega a pausar.

    `verifier` (009): segundo juicio adversarial entre `merge` y `policy`. Sin
    puerto el nodo es un paso directo (todo queda `unverified`, como hoy).
    Con puerto, solo verifica candidatos del umbral (no grounded, severidad en
    `require_verified_for`, tope `verifier_max_findings`); el umbral sale de
    `severity_gate` de la política si existe, si no de
    `verifier_require_verified_for` (por defecto P0/P1). `grouper` (096 D8) propone
    los repetidos que la cercanía no ve; sin él, un sitio son los hallazgos cercanos.

    `progress` (019 W10) es el puerto de progreso del worker: cada nodo se registra
    envuelto por `wrapper.node_wrapper` (el *seam* único, D2), que anota su frontera
    en Redis. Sin puerto, la envoltura solo deja pasar los argumentos: el grafo se
    comporta igual que sin ella (W2).

    `orchestrator_guides` (088 AF27) es la guía de `depth`, `intent` y `select`:
    el worker pasa la del dial `node_prompts` y el harness, la de la fábrica o
    la de una candidata. Un paso que falta o viene vacío usa la de fábrica
    (`src/agent_review/personas/<paso>.md`, ADR-0080). Se resuelve al construir
    el grafo: `_ask` no lee el disco.

    `cancel` (019 W4) es el chequeo de la marca de cancelación, aplicado en la misma
    frontera de nodo: se aborta **entre** nodos, nunca a mitad de uno. Llega como
    callable, igual que `progress`, para que el grafo no dependa de Redis.

    La puerta de entrada (048 D2) corre en `scope` sobre las personas de
    `reviewers` cuyo nombre es un rol de persona. `context_docs` es el bloque del
    perfil y `scope_surfaces`, los patrones que el perfil añade por rol. Las
    personas sin rol (la estática) no pasan por la puerta.
    """

    # Un solo *seam* de envoltura (019 D2): progreso y cancelación.
    def node(name: str, fn: Any) -> Any:
        return node_wrapper(name, fn, progress=progress, cancel=cancel)

    # Antes de definir los nodos: `reviewer` necesita saber cuantos intentos tiene.
    retry = retry_policy if retry_policy is not None else default_retry_policy()
    recipes = fix_recipes or []
    # Personas grounded (009 V7): el merge estampa sus hallazgos para que L2 no
    # los vuelva a verificar. Se resuelve una vez al construir el grafo.
    grounded_personas = frozenset(
        reviewer.name for reviewer in reviewers if getattr(reviewer, "grounded", False)
    )
    # Clases de fichero del perfil sumadas a las de por defecto (012 C5); se
    # resuelven una vez al construir el grafo, no en cada review.
    classes = merge_file_classes(scope_classes)
    doc_paths = list(context_doc_paths or ())
    # Personas con modelo que pasan por la puerta, en el orden del fan-out.
    gated = [reviewer.name for reviewer in reviewers if reviewer.name in PERSONA_ROLES]
    profile_docs = dict(context_docs or {})
    surfaces = {role: list(patterns) for role, patterns in (scope_surfaces or {}).items()}
    # Se rellena al terminar de cablear el grafo. `scope` lo lee al correr, no al definirse.
    shape: dict[str, object] = {"nodes": [], "edges": []}
    if not isinstance(vcs, DiffSource):
        vcs = DiffSource(vcs, git_diff=git_diff, denylist=diff_denylist)
    strategy = diff_strategy if diff_strategy in {"entero", "auto"} else "entero"
    models = dict(role_models or {})
    surface_patterns = {
        role: tuple(SURFACE_PATTERNS.get(role, ())) + tuple(surfaces.get(role, ()))
        for role in {*SURFACE_PATTERNS, *surfaces}
    }
    # La puerta solo la admite con DDL de riesgo, pero sin patrones `enters`
    # la trata como cualquier fichero de código y entra en cada grupo.
    surface_patterns["deployment_verification"] = tuple(
        dict.fromkeys(
            (
                *SURFACE_PATTERNS["data_migration"],
                *surface_patterns.get("deployment_verification", ()),
            )
        )
    )

    def scope(state: ReviewState) -> ReviewState:
        request = ReviewRequest.model_validate(state["request"])
        try:
            diff = vcs.get_diff(request.repo, request.pr_id)
        except DiffUnreadable as exc:
            pr, graph_shape = _launch_facts(vcs, request, shape)
            return {
                "request": request,
                "diff": "",
                "diff_unavailable": str(exc),
                "findings": [],
                "source_status": {},
                "fix_recipes": list(recipes),
                "fix_max_attempts": int(policy.guards.get("max_fix_attempts", 2) or 1),
                "budget_total": budget_total,
                "pr_url": pr.url or "",
                "source_branch": pr.source_branch or "",
                "graph_shape": graph_shape,
            }
        # Ruido fuera (lockfiles, generados, vendor) y el resto ordenado por
        # prioridad, sin recortar (012 C8): el unico tope de coste es el presupuesto
        # por review, y quien se corta por el lo declara en la cobertura.
        diff, coverage = prioritize_diff(diff, merge_ignore_patterns(scope_ignore), classes)
        # 008 CX6: ficheros al head + docs del perfil, una lectura por ruta.
        review_context = assemble_review_context(
            vcs,
            repo=request.repo,
            head_sha=request.head_sha,
            base_sha=request.base_sha,
            diff=diff,
            doc_paths=doc_paths,
        )
        change_map = ""
        grouped: list[dict[str, object]] = []
        change_edges: list[list[str]] = []
        if strategy == "auto":
            diff, coverage, change_map, grouped, change_edges = prepare_auto(
                diff,
                coverage,
                batch_chars=batch_max_chars,
                moved_min_lines=moved_min_lines,
                max_batches=group_max_batches,
                map_chars=map_max_chars,
                contents=dict(review_context.contents),
                orchestrator=orchestrator,
            )
        if isinstance(vcs, DiffSource):
            for path in vcs.omissions(request.repo, request.pr_id):
                coverage.file_class.setdefault(path, classify(path, classes))
                coverage.skipped.setdefault(path, SkipReason.DEFERRED)
            for path in vcs.redacted(request.repo, request.pr_id):
                coverage.file_class.setdefault(path, classify(path, classes))
                coverage.skipped[path] = SkipReason.IGNORED
        # Puerta de entrada (048 D2): sobre el diff ya filtrado, solo entre las
        # personas con modelo. El tope blando se reparte entre las que entran.
        gate = admit(
            gated,
            diff,
            coverage,
            context_docs=profile_docs,
            surfaces=surfaces,
            standards_probe=_standards_probe(vcs, request),
        )
        # Las recetas y targets se fijan aqui (una vez por review, del perfil) y
        # viajan en el estado: `build_fix_wait` los necesita para armar la wave sin
        # conocer la configuracion.
        pr, graph_shape = _launch_facts(vcs, request, shape)
        if gate.declined:
            logger.info(
                "Puerta: no entran %s",
                "; ".join(
                    f"{role} ({gate.declined_reasons.get(role, 'sin motivo')})"
                    for role in gate.declined
                ),
            )
        # 070 D5: el título y el cuerpo del PR viajan con el resto del contexto,
        # que ya llega a cada persona. `scope` es el único que pide el PR.
        review_context = review_context.model_copy(
            update={
                "llm_peers": len(gate.admitted),
                "pr_title": pr.title or "",
                "pr_description": pr.description or "",
            }
        )
        update: ReviewState = {
            "request": request,
            "diff": diff,
            "review_context": review_context,
            "findings": [],
            "source_status": {},
            "fix_recipes": list(recipes),
            "fix_max_attempts": int(policy.guards.get("max_fix_attempts", 2) or 1),
            "budget_total": budget_total,
            "coverage": coverage,
            "admitted_personas": dict(gate.admitted),
            "declined_personas": list(gate.declined),
            "declined_reasons": dict(gate.declined_reasons),
            "pr_url": pr.url or "",
            "source_branch": pr.source_branch or "",
            "graph_shape": graph_shape,
        }
        if grouped:
            update["change_map"] = change_map
            update["groups"] = grouped
            update["change_edges"] = change_edges
            update["split_threshold"] = large_review_max_chars
        return update

    def _dispatch_groups(state: ReviewState, request: ReviewRequest) -> list[Send]:
        roster_map = state.get("skill_roster")
        if isinstance(roster_map, dict):
            roles = [
                reviewer.name
                for reviewer in reviewers
                if reviewer.name in PERSONA_ROLES and reviewer.name in roster_map
            ]
        else:
            admitted = state.get("admitted_personas") or {}
            roles = [
                reviewer.name
                for reviewer in reviewers
                if reviewer.name in PERSONA_ROLES and reviewer.name in admitted
            ]
        groups = groups_of([item for item in state.get("groups") or [] if isinstance(item, dict)])
        coverage = state.get("coverage")
        classes_of = dict(coverage.file_class) if coverage is not None else {}
        depths = {
            str(item.get("id", "")): str(item.get("depth") or "full")
            for item in state.get("groups") or []
            if isinstance(item, dict)
        }
        pairs = plan_pairs(groups, roles, classes_of, depths, patterns=surface_patterns)
        launched = assign_budget(
            pairs,
            budget_total if budget_total is not None else 0,
            batch_chars=batch_max_chars,
        )
        assign_pages(launched, {role: diff_pages_per_review for role in roles})
        blocks = split_diff(state.get("diff") or "")
        preamble = (state.get("change_map") or "").strip()
        raw_ctx = state.get("review_context")
        if raw_ctx is not None:
            intent = ReviewContext.model_validate(raw_ctx).intent.strip()
            if intent:
                preamble = f"{preamble}\n\nIntención: {intent}".strip()
        sends: list[Send] = []
        full_diff = state.get("diff") or ""
        for pair in launched:
            sends.append(
                Send(
                    "reviewer",
                    {
                        "request": request,
                        "diff": group_diff(blocks, pair.paths),
                        "page_diff": full_diff,
                        "review_context": state.get("review_context"),
                        "reviewer": pair.role,
                        "pair": pair.as_dict(),
                        "change_map": _pair_preamble(preamble, pair),
                    },
                )
            )
        edge_pairs = [
            (str(item[0]), str(item[1]))
            for item in state.get("change_edges") or []
            if isinstance(item, list) and len(item) == 2
        ]
        if seams_llm is not None and len(groups) >= 2 and cross_group_edges(groups, edge_pairs):
            sends.append(
                Send(
                    "seams",
                    {
                        "request": request,
                        "diff": state.get("diff") or "",
                        "review_context": state.get("review_context"),
                        "change_map": preamble,
                        "groups": state.get("groups") or [],
                        "change_edges": state.get("change_edges") or [],
                        "coverage": coverage,
                    },
                )
            )
        if not sends:
            sends.append(
                Send(
                    "reviewer",
                    {"request": request, "diff": state.get("diff") or "", "reviewer": ""},
                )
            )
        return sends

    def dispatch(state: ReviewState) -> list[Send]:
        """Fan-out: una rama por persona del roster.

        `entero` comparte un diff. `auto`, cuando no cabe, manda el diff del
        grupo a cada par y el efectivo completo como índice de `read_diff`.
        `seams` lleva grupos, aristas y cobertura: el nodo solo ve su payload.

        Con `skill_roster` (orquestador encendido) manda ese mapa. Sin él, la
        puerta: las personas sin rol (la estática) entran siempre, y un hilo sin
        `admitted_personas` (de antes de 048) manda a todas. Si nadie entra, una
        rama vacía lleva al merge: el grafo no se queda sin camino a publicar.
        """
        request = ReviewRequest.model_validate(state["request"])
        if state.get("diff_unavailable"):
            return [Send("reviewer", {"request": request, "diff": "", "reviewer": ""})]
        if state.get("groups"):
            return _dispatch_groups(state, request)
        roster_map = state.get("skill_roster")
        if isinstance(roster_map, dict):
            names = [
                reviewer.name
                for reviewer in reviewers
                if reviewer.name not in PERSONA_ROLES or reviewer.name in roster_map
            ]
        else:
            admitted = state.get("admitted_personas")
            names = [
                reviewer.name
                for reviewer in reviewers
                if admitted is None
                or reviewer.name not in PERSONA_ROLES
                or reviewer.name in admitted
            ]
        payload = {
            "request": request,
            "diff": state["diff"],
            "review_context": state.get("review_context"),
        }
        return [Send("reviewer", {**payload, "reviewer": name}) for name in names or [""]]

    def _pair_key(state: ReviewState, role: str, text: str) -> GroupKey | None:
        if group_store is None:
            return None
        request = ReviewRequest.model_validate(state["request"])
        persona = next((item for item in reviewers if item.name == role), None)
        guide = str(getattr(persona, "_guide", "") or "")
        system = str(getattr(persona, "_system", "") or "")
        return GroupKey(
            repo=request.repo,
            pr_id=request.pr_id,
            diff_hash=diff_hash(text),
            persona=role,
            prompt_fingerprint=prompt_fingerprint(role, guide, system),
            model=models.get(role, ""),
        )

    def _stored_pair(state: ReviewState, pair: dict[str, object], role: str) -> ReviewState | None:
        key = _pair_key(state, role, state.get("diff") or "")
        if key is None or group_store is None:
            return None
        record = group_store.get(key)
        if record is None:
            return None
        findings: list[Finding] = []
        for item in record.findings:
            try:
                findings.append(Finding.model_validate(item))
            except ValidationError:
                continue
        kept, unanchored = reanchor(findings, state.get("diff") or "")
        update: ReviewState = {
            "findings": kept,
            "finding_sources": {_finding_id(item): role for item in kept},
        }
        if unanchored:
            update["unanchored"] = unanchored
        restored = _restored_skips(record.skipped)
        if restored:
            update["coverage"] = ReviewCoverage(skipped=restored)
        if record.budget_exhausted:
            update["budget_exhausted"] = {role}
        group_id = str(pair.get("group_id") or "")
        if group_id:
            update["group_visits"] = {group_id: [role]}
        return update

    def _remember_pair(
        state: ReviewState,
        pair: dict[str, object],
        role: str,
        findings: list[Finding],
        *,
        skipped: dict[str, str],
        budget_exhausted: bool,
    ) -> None:
        del pair
        key = _pair_key(state, role, state.get("diff") or "")
        if key is None or group_store is None:
            return
        group_store.put(
            key,
            [item.model_dump(mode="json") for item in findings],
            skipped=skipped,
            budget_exhausted=budget_exhausted,
        )

    def reviewer(state: ReviewState, runtime: Runtime[None]) -> ReviewState:
        """Una rama del fan-out, con su sello de fin (075 D6)."""
        return _stamp_branch(_branch(state, runtime), str(state.get("reviewer") or ""))

    def _branch(state: ReviewState, runtime: Runtime[None]) -> ReviewState:
        name = state["reviewer"]
        reviewer = next((r for r in reviewers if r.name == name), None)
        if reviewer is None:
            return {"findings": []}
        raw_pair = state.get("pair")
        pair = raw_pair if isinstance(raw_pair, dict) else None
        if pair is not None and hasattr(reviewer, "fork"):
            reviewer = reviewer.fork()
            reviewer._pair_budget = int(pair.get("quota") or 0)
            reviewer._diff_pages_per_review = int(pair.get("pages") or 0)
            reviewer._group_preamble = str(state.get("change_map") or "")
            reviewer._page_diff = str(state.get("page_diff") or "")
            paths = pair.get("paths")
            allowed = frozenset(str(path) for path in paths) if isinstance(paths, list) else None
            reviewer._allowed_files = allowed
        request = ReviewRequest.model_validate(state["request"])
        raw_ctx = state.get("review_context")
        context = ReviewContext.model_validate(raw_ctx) if raw_ctx is not None else None
        stored = _stored_pair(state, pair, name) if pair is not None else None
        if stored is not None:
            return stored
        try:
            result = reviewer.review(
                repo=request.repo,
                pr_id=request.pr_id,
                diff=state["diff"],
                head_sha=request.head_sha,
                review_key=request.review_key,
                context=context,
            )
        except Exception as exc:
            # Un fallo transitorio se relanza mientras queden intentos (lo reintenta
            # la `RetryPolicy`). En el ultimo, la persona degrada a 0 hallazgos: una
            # persona caida (p. ej. el LLM) no tumba la review ni se lleva por
            # delante los hallazgos de las demas.
            info = runtime.execution_info
            attempt = info.node_attempt if info is not None else 1
            if not is_transient(exc) or attempt < retry.max_attempts:
                raise
            logger.warning(
                "Persona %s sin hallazgos: fallo transitorio tras %d intento(s) (%s)",
                name,
                attempt,
                exc,
            )
            if not getattr(reviewer, "declares_coverage", False):
                return {"findings": []}
            # Quien declara cobertura y cae entera no leyo nada: se dice, para que
            # "sin hallazgos" no se lea como "revisado y limpio" (012).
            failed = {path: SkipReason.FAILED for path, _ in split_diff(state["diff"])}
            return {"findings": [], "coverage": ReviewCoverage(skipped=failed)}
        update: ReviewState = {
            "findings": result.findings,
            "finding_sources": {_finding_id(f): reviewer.name for f in result.findings},
        }
        if result.finding_readings:
            update["finding_readings"] = dict(result.finding_readings)
        if result.unanchored:
            update["unanchored"] = dict(result.unanchored)
        if result.discarded:
            update["discarded"] = list(result.discarded)
        if result.requires_verification:
            update["requires_verification"] = {
                key: True for key, flag in result.requires_verification.items() if flag
            }
        if result.coverage is not None:
            update["coverage"] = result.coverage
        if result.tooling_status is not None:
            update["source_status"] = {reviewer.name: result.tooling_status}
        if result.budget_exhausted:
            update["budget_exhausted"] = {reviewer.name}
        if result.tokens_used:
            update["tokens_spent"] = {reviewer.name: result.tokens_used}
            update["node_tokens"] = {"reviewer": result.tokens_used}
        if result.cached_tokens is not None:
            update["cached_tokens"] = {reviewer.name: result.cached_tokens}
        if result.stream_cuts:
            update["stream_cuts"] = {reviewer.name: result.stream_cuts}
        if result.output_capped:
            update["output_capped"] = {reviewer.name: result.output_capped}
        if result.findings_capped is not None:
            update["findings_capped"] = {reviewer.name: list(result.findings_capped)}
        if result.tool_usage is not None:
            update["tool_usage"] = {reviewer.name: result.tool_usage}
        if result.residual_risks or result.testing_gaps:
            update["persona_notes"] = {
                reviewer.name: {
                    "residual_risks": list(result.residual_risks),
                    "testing_gaps": list(result.testing_gaps),
                }
            }
        if pair is not None:
            group_id = str(pair.get("group_id") or "")
            if group_id:
                update["group_visits"] = {group_id: [reviewer.name]}
            _remember_pair(
                state,
                pair,
                reviewer.name,
                result.findings,
                skipped=_skip_values(result.coverage),
                budget_exhausted=bool(result.budget_exhausted),
            )
        return update

    def seams(state: ReviewState) -> ReviewState:
        """Pasada de costuras, con su sello de fin (075 D6 y D11)."""
        return _stamp_branch(_seams(state), "seams")

    def _seams(state: ReviewState) -> ReviewState:
        """Pasada de costuras. No corre si el dispatch no la manda."""
        if seams_llm is None:
            return {"findings": []}
        request = ReviewRequest.model_validate(state["request"])
        groups = groups_of([item for item in state.get("groups") or [] if isinstance(item, dict)])
        edge_pairs = [
            (str(item[0]), str(item[1]))
            for item in state.get("change_edges") or []
            if isinstance(item, list) and len(item) == 2
        ]
        coverage = state.get("coverage")
        classes_of = dict(coverage.file_class) if coverage is not None else {}
        blocks = split_diff(state.get("diff") or "")
        material = interface_diff(blocks, groups=groups, edges=edge_pairs, classes=classes_of)
        if not material.strip():
            return {"findings": []}
        guide = _seams_guide()
        key = GroupKey(
            repo=request.repo,
            pr_id=request.pr_id,
            diff_hash=diff_hash(material),
            persona="seams",
            prompt_fingerprint=prompt_fingerprint("seams", guide),
            model=seams_model,
        )
        if group_store is not None:
            record = group_store.get(key)
            if record is not None:
                loaded: list[Finding] = []
                for item in record.findings:
                    if not isinstance(item, dict):
                        continue
                    try:
                        loaded.append(Finding.model_validate(item))
                    except ValidationError:
                        continue
                kept, unanchored = reanchor(loaded, state.get("diff") or "")
                return {
                    "findings": kept,
                    "finding_sources": {_finding_id(item): "seams" for item in kept},
                    "group_visits": {"seams": ["seams"]},
                    "unanchored": unanchored,
                }
        from agent_review.adapters.llm_reviewer import LlmReviewer

        persona = LlmReviewer(llm=seams_llm, name="seams", guide=guide, max_findings=10)
        persona._group_preamble = str(state.get("change_map") or "")
        raw_ctx = state.get("review_context")
        context = ReviewContext.model_validate(raw_ctx) if raw_ctx is not None else None
        result = persona.review(
            repo=request.repo,
            pr_id=request.pr_id,
            diff=material,
            head_sha=request.head_sha,
            review_key=request.review_key,
            context=context,
        )
        if group_store is not None:
            group_store.put(key, [item.model_dump(mode="json") for item in result.findings])
        update: ReviewState = {
            "findings": result.findings,
            "finding_sources": {_finding_id(item): "seams" for item in result.findings},
            "group_visits": {"seams": ["seams"]},
        }
        if result.unanchored:
            update["unanchored"] = dict(result.unanchored)
        if result.discarded:
            update["discarded"] = list(result.discarded)
        if result.tokens_used:
            update["tokens_spent"] = {"seams": result.tokens_used}
            update["node_tokens"] = {"seams": result.tokens_used}
        if result.findings_capped is not None:
            update["findings_capped"] = {"seams": list(result.findings_capped)}
        return update

    def merge(state: ReviewState) -> ReviewState:
        """Deduplica (ver `_merge_findings`), estampa los grounded (009 V7) y une
        las lecturas de cada grupo bajo el id del representante (048 D6)."""
        merged, grounded_ids, groups = _merge_groups(
            state.get("findings", []),
            state.get("finding_sources", {}),
            grounded_personas=grounded_personas,
            files=parse_unified_diff(state.get("diff") or ""),
            unanchored=state.get("unanchored") or {},
        )
        deduped = len(state.get("findings", [])) - len(merged)
        if deduped:
            logger.info("Merge: %d hallazgos duplicados eliminados", deduped)
        update: ReviewState = {"merged": merged, "grounded_findings": grounded_ids}
        readings = _group_readings(merged, groups, state.get("finding_readings") or {})
        if readings:
            update["finding_readings"] = readings
        required = _group_required(merged, groups, state.get("requires_verification") or {})
        if required:
            update["requires_verification"] = required
        sources = state.get("finding_sources") or {}
        block_sources = {_finding_id(f): sources.get(_finding_id(f), "") for f in merged}
        block_personas = _block_personas(merged, block_sources)
        if block_personas:
            update["block_personas"] = block_personas
        update["merge_dropped"] = _merge_dropped(merged, groups, sources)
        return update

    def verify(state: ReviewState) -> ReviewState:
        """Segundo juicio adversarial (009). Sin puerto: paso directo.

        Una llamada por sitio del código, y los hallazgos que el verificador pone en un
        mismo defecto quedan en uno (096 D3, D5). Un sitio junta los hallazgos cercanos
        y los que el agrupador cree repetidos (D8). `verifications` conserva el veredicto
        de todos. Un puerto sin `verify_site` juzga uno a uno y no funde nada.

        Un hallazgo refutado **sigue** en `merged` (V6), con su marca. Lee
        `verifications` como `existing` para no re-verificar en un reintento (V9).
        Adjudica cita servida y escenario (§5.5) y estampa el mapeo 007 en el
        `Finding` sin tocar `severity`. Solo llama para candidatos del umbral
        (V7/V11): fuera de él, grounded o más allá del tope quedan `unverified`
        sin gastar una llamada.
        """
        existing = dict(state.get("verifications") or {})
        if verifier is None:
            return {"verifications": existing}
        spent = 0
        reads = ToolUsage()
        saw_reads = False
        cached = 0
        saw_cached = False

        request = ReviewRequest.model_validate(state["request"])
        grounded = set(state.get("grounded_findings") or [])
        diff = state.get("diff") or ""
        results = dict(existing)
        merged = _merged(state)
        threshold = _require_verified_for(policy, verifier_require_verified_for)
        # El mismo hallazgo dos veces en `merged`: un solo veredicto.
        distinct: dict[str, Finding] = {}
        for finding in merged:
            distinct.setdefault(_finding_id(finding), finding)
        eligible = _eligible(
            list(distinct.values()),
            grounded=grounded,
            existing=results,
            threshold=threshold,
            required=state.get("requires_verification"),
            block_personas=state.get("block_personas"),
        )
        by_site = callable(getattr(verifier, "verify_site", None))
        # Los grupos se calculan una vez: de ellos salen el tope y las llamadas.
        grouping = (
            grouper.group(eligible, review_key=request.review_key)
            if grouper is not None and by_site and verifier_max_findings > 0
            else Grouping()
        )
        spent += grouping.tokens
        if grouping.cached is not None:
            cached += grouping.cached
            saw_cached = True
        unanchored = state.get("unanchored") or {}
        near = _sites(eligible, unanchored=unanchored)
        joined = _joined_sites(eligible, grouping.groups, unanchored=unanchored)
        if len(joined) != len(near):
            logger.info("Agrupador: %d sitios quedan en %d", len(near), len(joined))
        # Lo que nadie ha podido situar no le quita el turno a lo anclado (098 D5).
        joined.sort(key=lambda site: all(_finding_id(f) in unanchored for f in site))
        admitted, omitted = _admit(
            eligible,
            joined,
            max_findings=verifier_max_findings,
            required=state.get("requires_verification"),
        )
        # Los sitios, y los hallazgos de cada uno, van en el orden de `merged`.
        place = {finding_id: index for index, finding_id in enumerate(distinct)}

        def by_place(finding: Finding) -> int:
            return place[_finding_id(finding)]

        sites = sorted(
            (sorted(site, key=by_place) for site in admitted), key=lambda site: by_place(site[0])
        )
        if not by_site:
            sites = [
                [finding] for finding in sorted((f for site in sites for f in site), key=by_place)
            ]
        seeds = state.get("finding_readings") or {}
        jobs: list[tuple[str, list[Finding], dict[str, Any]]] = []
        for site in sites:
            read = {
                finding_id: FindingReadings.model_validate(seeds[finding_id])
                for finding_id in map(_finding_id, site)
                if finding_id in seeds
            }
            # Solo se pasan si hay algo que contrastar: un verificador de antes de
            # 048 (o un doble de test) no tiene por qué aceptar el argumento.
            key = _finding_id(site[0])
            extra: dict[str, Any] = {}
            if read:
                extra["readings"] = read if by_site else read[key]
            jobs.append((key, site, extra))

        def check(port: Any, site: list[Finding], extra: dict[str, Any]) -> _Checked:
            arguments: dict[str, Any] = {
                "repo": request.repo,
                "head_sha": request.head_sha,
                "base_sha": request.base_sha,
                "diff": diff,
                "review_key": request.review_key,
                **extra,
            }

            def ask() -> list[VerificationResult]:
                if by_site:
                    return list(port.verify_site(site, **arguments))
                return [port.verify(site[0], **arguments)]

            try:
                raws = _retry_site(ask, retry)
            except FingerprintMismatch:
                # Un *replay* cuya grabación ya no casa no es un fallo del
                # verificador: es una medida inválida (ADR-0017). Tragárselo
                # dejaría el hallazgo `unverified` y puntuaría otra review.
                raise
            except Exception as exc:
                # Fallo permanente del modelo: unverified, nunca refuted (V5).
                if is_transient(exc):
                    raise
                failed = [_finding_id(finding) for finding in site]
                logger.exception(
                    "Verificador fallo en %s; el sitio queda unverified", ", ".join(failed)
                )
                raws = [
                    VerificationResult(
                        finding_id=finding_id,
                        verdict=Verdict.UNPROVEN,
                        reason=f"{UNREAD_FAILED}: {exc}",
                    )
                    for finding_id in failed
                ]
            measured = getattr(port, "last_cached", None)
            piece = getattr(port, "last_tool_usage", None)
            return _Checked(
                results=_settle(site, raws),
                tokens=_call_tokens(port),
                cached=measured if isinstance(measured, int) else None,
                usage=piece if isinstance(piece, ToolUsage) else None,
            )

        # Se lanzan por gravedad: si el presupuesto se acaba, lo que se queda sin leer es
        # lo leve (099: los `P3` también entran).
        by_gravity = sorted(
            jobs,
            key=lambda job: (
                all(_finding_id(finding) in unanchored for finding in job[1]),
                min(finding.severity.value for finding in job[1]),
            ),
        )
        checked = _check_all(verifier, by_gravity, check, width=verifier_max_concurrent)
        # Las sumas van en el orden de los sitios, no en el de llegada.
        for key, _site, _extra in jobs:
            outcome = checked[key]
            results.update((result.finding_id, result) for result in outcome.results)
            spent += outcome.tokens
            if outcome.cached is not None:
                cached += outcome.cached
                saw_cached = True
            if outcome.usage is not None:
                reads = _add_usage(reads, outcome.usage)
                saw_reads = True
        # Sin veredicto (fuera del umbral o del tope) o grounded: tal cual (V7/V11).
        stamped = [
            _apply_verdict(finding, results[_finding_id(finding)])
            if _finding_id(finding) in results and _finding_id(finding) not in grounded
            else finding
            for finding in merged
        ]
        fused, groups = _fuse_defects(
            stamped,
            results,
            grounded=grounded,
            files=parse_unified_diff(diff),
            unanchored=unanchored,
        )
        fused = _retitle(fused, results, grounded=grounded)
        update: ReviewState = {"verifications": results, "merged": fused}
        if len(fused) < len(stamped):
            logger.info("Verify: %d hallazgos fundidos en su defecto", len(stamped) - len(fused))
            update["merge_dropped"] = [
                *(state.get("merge_dropped") or []),
                *_merge_dropped(fused, groups, state.get("finding_sources") or {}),
            ]
        if omitted:
            update["verification_omitted"] = omitted
        if spent:
            update["node_tokens"] = {"verify": spent}
            # El verificador gasta de su propio contador (`budget:verify`, 073 D1):
            # no toca `tokens_spent`, que es el gasto contra el de la review.
        if saw_reads:
            update["tool_usage"] = {"verify": reads}
        if saw_cached:
            update["cached_tokens"] = {"verify": cached}
        return update

    def apply_policy(state: ReviewState) -> ReviewState:
        decisions: list[Decision] = []
        seen: set[tuple[str, int, str]] = set()
        verifications = state.get("verifications") or {}
        unanchored = state.get("unanchored") or {}
        for finding in _merged(state):
            key = _merge_key(finding)
            if key in seen:
                continue
            seen.add(key)
            result = policy.decide(
                finding,
                unverified_cause=_unverified_cause(
                    verifications, finding, has_verifier=verifier is not None
                ),
                impact=_confirmed_impact(verifications.get(_finding_id(finding))),
                unanchored=unanchored.get(_finding_id(finding)),
            )
            decisions.append(
                Decision(
                    finding_id=_finding_id(finding),
                    action=result.action,
                    reason=result.reason,
                    matched_rule=result.matched_rule,
                    policy_version=result.policy_version,
                    severity=result.severity,
                    severity_reason=result.severity_reason,
                    publication=result.publication,
                )
            )
        return {"decisions": decisions}

    def hitl(state: ReviewState) -> ReviewState:
        """Pausa durable si hay decisiones pendientes; si no, sigue a publish.

        `interrupt` no bloquea: el `invoke` retorna con el hilo pendiente y el
        worker no espera a nadie (ver docs/iniciativas/archivo/002-fase2-hitl/spec.md, §4.2).
        """
        if state.get("human_decisions") is not None:
            return {}
        approval = build_approval(state)
        if approval is None:
            return {}
        # Bucle de validacion: `build_decision` ya exige cubrir todos los
        # pendientes, pero un job forjado o antiguo podria no hacerlo. No se lanza:
        # LangGraph guarda el valor del resume en el checkpoint antes de ejecutar el
        # nodo y lo re-entregaria en cada reanudacion, dejando el hilo atascado.
        # Se vuelve a pausar y la siguiente decision responde al nuevo `interrupt`.
        while True:
            resume_value = interrupt(approval)
            update = apply_hitl(state, resume_value)
            if update:
                return update

    def fix_dispatch(state: ReviewState) -> ReviewState:
        """Fase 3-E7: despacha el fix de los aprobados con `fix_*`; no toca sandbox.

        Propone y valida localmente los candidatos y deja `PENDING` los
        verificables; **no** llama al sandbox. El `existing` del estado hace la
        funcion idempotente entre visitas: una resuelta se conserva y solo se
        re-propone un `FAILED` con intentos disponibles (otra wave). No-op sin
        candidatos: el grafo de Fase 2 queda igual.
        """
        request = ReviewRequest.model_validate(state["request"])
        before = _fixer_tokens(fixer)
        fixes = dispatch_fixes(
            request=request,
            findings=_merged(state),
            decisions=state.get("decisions", []),
            human=state.get("human_decisions"),
            vcs=vcs,
            fixer=fixer,
            policy=policy,
            recipes=recipes,
            targets=[],
            existing=state.get("fixes", {}),
            verification_enabled=verification_enabled,
        )
        if fixes:
            pending = sum(1 for r in fixes.values() if r.status is FixStatus.PENDING)
            logger.info(
                "Fase 3-E7: despachados %d fix(es), %d en verificacion en %s",
                len(fixes),
                pending,
                request.review_key,
            )
        spent = max(0, _fixer_tokens(fixer) - before)
        update: ReviewState = {"fixes": fixes} if fixes else {}
        if spent:
            # El fix tiene su propio contador: entra en el nodo, no en el presupuesto
            # de la review (`tokens_spent`).
            update["node_tokens"] = {"fix_dispatch": spent}
        return update

    def fix_wait(state: ReviewState) -> ReviewState:
        """Pausa durable esperando la wave; al reanudar, aplica la resolucion.

        No verifica: el `POST /verify` vive en el worker de fixes. La primera visita
        (los `PENDING` que dejo `fix_dispatch`) pausa con la wave. Al reanudar
        (el worker de reviews invoca con la wave), LangGraph vuelve a ejecutar el
        nodo desde el inicio y `interrupt` devuelve la wave resuelta **en la misma
        ejecucion**: se aplica aqui abajo. Una wave sin resolucion para algun
        `PENDING` lo deja `NOT_VERIFIABLE`, nunca colgado.

        `state["fix_resolution"]` permite inyectar la wave sin `Command` (lo usa el
        worker en F17 y los tests); si ya viene, no se vuelve a pausar.
        """
        fixes = state.get("fixes", {})
        resolutions = state.get("fix_resolution")
        if resolutions is None:
            wave = build_fix_wait(state)
            if wave is None:
                return {}
            resolutions = interrupt(wave)
        wave_value = (
            resolutions
            if isinstance(resolutions, FixResolutions)
            else FixResolutions.model_validate(resolutions)
        )
        request = ReviewRequest.model_validate(state["request"])
        applied = apply_resolutions(request=request, fixes=fixes, resolutions=wave_value)
        # Reset del valor: una re-pausa posterior espera otra wave (otro `Command`).
        update: ReviewState = {"fix_resolution": None}
        if applied:
            update["fixes"] = applied
        return update

    def publish_fix(state: ReviewState) -> ReviewState:
        """Publica el resultado del fix resuelto como comentario de seguimiento.

        **No** publica en el inline (esa pluma vive en `publish`); es un comentario
        general con marca de dedupe propia (`:fix`), una sola vez por review.
        """
        request = ReviewRequest.model_validate(state["request"])
        fixes = state.get("fixes", {})
        resolved = {k: v for k, v in fixes.items() if _is_terminal_fix(v.status)}
        if not resolved:
            return {}
        marker = _fix_token(request.dedupe_token)
        if _has_marker(_published_markers(vcs, request), marker):
            return {}
        body = _render_fix_followup(request, resolved, _merged(state), delivery=delivery)
        vcs.post_comment(request.repo, request.pr_id, body)
        return {}

    def notify_fix(state: ReviewState) -> ReviewState:
        """Aviso compacto en Teams del resultado del fix (Q3: nodo propio, breve)."""
        if chat is None:
            return {"notified": {"notify_fix": _NOTIFY_OFF}}
        fixes = state.get("fixes", {})
        resolved = {k: v for k, v in fixes.items() if _is_terminal_fix(v.status)}
        if not resolved:
            return {"notified": {"notify_fix": _NOTIFY_NOTHING}}
        request = ReviewRequest.model_validate(state["request"])
        try:
            pr = vcs.get_pull_request(request.repo, request.pr_id)
            queued = chat.notify(
                repo=request.repo,
                pr_id=request.pr_id,
                review_key=request.review_key,
                title=f"Fix de {request.repo}#{request.pr_id}",
                body=_render_fix_teams_body(resolved),
                link=pr.url or None,
            )
        except Exception as exc:
            if is_transient(exc):
                raise
            logger.exception(
                "No se pudo avisar el fix de %s#%s; la review ya esta publicada",
                request.repo,
                request.pr_id,
            )
            return {"notified": {"notify_fix": _NOTIFY_FAILED}}
        return {"notified": {"notify_fix": _notify_status(queued)}}

    def publish(state: ReviewState) -> ReviewState:
        return _publish_review(
            state,
            vcs=vcs,
            max_inline=max_inline_of(policy),
            delivery=delivery,
            publish_quota=publish_quota,
        )

    def notify(state: ReviewState) -> ReviewState:
        """Aviso en Teams de una review recien publicada. Nodo propio (B9).

        Un fallo transitorio lo reintenta la `RetryPolicy` del nodo y, si se agota,
        el reintento del job continua aqui (no repite `publish`). Un fallo no
        transitorio es un bug del canal: se registra y no tumba una review que ya
        esta publicada en el PR.
        """
        return _notify_review(state, vcs=vcs, chat=chat)

    orchestrator_on = orchestrator is not None
    step_guides = orchestrator_guide_texts(
        {step: {"guide": text} for step, text in (orchestrator_guides or {}).items()}
    )
    configured = tuple(reviewer.name for reviewer in reviewers if reviewer.name in PERSONA_ROLES)

    def _paths(state: ReviewState) -> tuple[str, tuple[str, ...]]:
        diff = state.get("diff") or ""
        return diff, tuple(path for path, _block in split_diff(diff))

    def _ask(step: str, state: ReviewState, *, notebook: str) -> tuple[str | None, int]:
        diff, paths = _paths(state)
        if orchestrator is None:
            return None, 0
        # 070 D5: la intención sale del título y del cuerpo del PR, no del diff
        # recortado. Un estado sin esas claves se lee como un PR sin cuerpo.
        raw_ctx = state.get("review_context")
        context = ReviewContext.model_validate(raw_ctx) if raw_ctx is not None else ReviewContext()
        request = ReviewRequest.model_validate(state["request"])
        reply = complete_step(
            orchestrator,
            step,
            PromptCall(
                guide=step_guides[step],
                repo=request.repo,
                pr_id=request.pr_id,
                pr_url=str(state.get("pr_url") or ""),
                intent=str(state.get("review_intent") or ""),
                pr_title=context.pr_title,
                pr_description=context.pr_description,
                files=paths,
                numbered_diff=clipped_diff(diff),
                notebook=notebook,
            ),
        )
        return reply.text, reply.tokens

    def depth(state: ReviewState) -> ReviewState:
        if not orchestrator_on:
            return {}
        unread = list(state.get("orchestrator_unread") or [])
        diff = state.get("diff") or ""
        # El suelo se calcula y no se discute: sin llamada, el mismo diff siempre sale
        # igual (099 D1, ADR-0096).
        floor = depth_floor(
            diff,
            state.get("coverage"),
            surfaces=surfaces,
            ignore=merge_ignore_patterns(scope_ignore),
        )
        if floor is not None:
            return {
                "review_depth": "full",
                "review_depth_reason": floor,
                "orchestrator_unread": unread,
            }
        admitted = dict(state.get("admitted_personas") or {})
        text, tokens = _ask("depth", state, notebook=_roster_note(admitted))
        parsed = parse_depth(text or "")
        if parsed is None:
            chosen, reason = "full", "no se leyó"
            unread.append("depth")
        else:
            chosen, reason = parsed
        if chosen == "lite" and (guard := ci_change(diff)) is not None:
            chosen, reason = (
                "focused",
                f"`{guard}` es de CI y no puede ser lite; el modelo: {reason}",
            )
        update: ReviewState = {
            "review_depth": chosen,
            "review_depth_reason": reason,
            "orchestrator_unread": unread,
        }
        if tokens:
            update["node_tokens"] = {"depth": tokens}
        if normalize_depth(chosen) != "full":
            picked = roster(chosen, admitted, with_model=configured, comments=None, learnings=())
            update["skill_roster"] = picked.dispatched
            context = _with_peers(state.get("review_context"), picked.dispatched)
            if context is not None:
                update["review_context"] = context
        return update

    def _with_peers(raw: object, dispatched: Mapping[str, str]) -> ReviewContext | None:
        """`review_context` con `llm_peers` = personas con modelo que salen (077 D3).

        `correctness` está siempre en el roster, pero sin modelo no sale su `Send`:
        por eso se cuenta contra `configured` y no `len(dispatched)`.
        """
        if raw is None:
            return None
        peers = sum(1 for role in dispatched if role in configured)
        return ReviewContext.model_validate(raw).model_copy(update={"llm_peers": peers})

    def after_depth(state: ReviewState) -> str | list[Send]:
        if not orchestrator_on or normalize_depth(state.get("review_depth") or "") == "full":
            return "intent"
        return dispatch(state)

    def intent_node(state: ReviewState) -> ReviewState:
        if not orchestrator_on:
            return {}
        text, tokens = _ask("intent", state, notebook="")
        parsed = parse_intent(text or "")
        unread = list(state.get("orchestrator_unread") or [])
        if parsed is None:
            parsed = ""
            unread.append("intent")
        update: ReviewState = {"review_intent": parsed, "orchestrator_unread": unread}
        raw = state.get("review_context")
        if raw is not None:
            update["review_context"] = ReviewContext.model_validate(raw).model_copy(
                update={"intent": parsed}
            )
        if tokens:
            update["node_tokens"] = {"intent": tokens}
        return update

    def learnings_match(state: ReviewState) -> ReviewState:
        if not orchestrator_on or list_solutions is None:
            return {}
        request = ReviewRequest.model_validate(state["request"])
        diff, paths = _paths(state)
        try:
            titles = list(list_solutions(request.repo, request.head_sha, request.base_sha, diff))
        except Exception as exc:
            if is_transient(exc):
                raise
            logger.info("learnings: no se pudo listar %s (%s)", "docs/solutions", exc)
            titles = []
        matched = match_learnings(paths, titles)
        excerpts = load_solutions(
            list_solutions, request.repo, request.head_sha, request.base_sha, diff, matched
        )
        update: ReviewState = {"learnings_matches": [path for path in matched if path in excerpts]}
        raw = state.get("review_context")
        if raw is not None and excerpts:
            update["review_context"] = ReviewContext.model_validate(raw).model_copy(
                update={"solutions": excerpts}
            )
        return update

    def select(state: ReviewState) -> ReviewState:
        if not orchestrator_on:
            return {}
        admitted = dict(state.get("admitted_personas") or {})
        matches = list(state.get("learnings_matches") or [])
        request = ReviewRequest.model_validate(state["request"])
        comments = foreign_review_comments(read_review_comments(vcs, request.repo, request.pr_id))
        note = _select_note(
            admitted,
            matches,
            comments,
            declined=list(state.get("declined_personas") or []),
            declined_reasons=state.get("declined_reasons"),
            budget_total=state.get("budget_total"),
        )
        text, tokens = _ask("select", state, notebook=note)
        proposed = parse_reviewers(text or "")
        unread = list(state.get("orchestrator_unread") or [])
        if proposed is None:
            unread.append("select")
        picked = roster(
            state.get("review_depth") or "full",
            admitted,
            proposed=proposed,
            with_model=configured,
            comments=comments,
            learnings=matches,
            declined_reasons=state.get("declined_reasons"),
        )
        update: ReviewState = {
            "skill_roster": picked.dispatched,
            "roster_rejected": picked.rejected,
            "orchestrator_unread": unread,
        }
        if picked.rejected:
            logger.info(
                "select: la puerta rechaza %s",
                "; ".join(f"{role} ({text})" for role, text in picked.rejected.items()),
            )
        context = _with_peers(state.get("review_context"), picked.dispatched)
        if context is not None:
            if comments:
                context = context.model_copy(update={"review_comments": tuple(comments)})
            update["review_context"] = context
        if tokens:
            update["node_tokens"] = {"select": tokens}
        return update

    graph = StateGraph(ReviewState)
    # Reintento de nodo (RetryPolicy) solo en los nodos que llaman a fuera: un
    # fallo transitorio de twg/LLM/Teams se recupera sin sacar el job de la cola.
    # `merge` y `policy` son deterministas y no lo llevan; `hitl` tampoco (un
    # reintento re-ejecutaria `interrupt` y duplicaria la pausa). `verify` si
    # (llamada al modelo, 009 V9). Cada funcion pasa por `node` (el *seam* de
    # 019): la firma y la `RetryPolicy` se preservan.
    graph.add_node("scope", node("scope", scope), retry_policy=retry)
    graph.add_node("depth", node("depth", depth), retry_policy=retry)
    graph.add_node("intent", node("intent", intent_node), retry_policy=retry)
    graph.add_node("learnings_match", node("learnings_match", learnings_match), retry_policy=retry)
    graph.add_node("select", node("select", select), retry_policy=retry)
    graph.add_node("reviewer", node("reviewer", reviewer), retry_policy=retry)
    graph.add_node("seams", node("seams", seams), retry_policy=retry)
    graph.add_node("merge", node("merge", merge))
    graph.add_node("verify", node("verify", verify), retry_policy=retry)
    graph.add_node("policy", node("policy", apply_policy))
    graph.add_node("hitl", node("hitl", hitl))
    graph.add_node("fix_dispatch", node("fix_dispatch", fix_dispatch), retry_policy=retry)
    graph.add_node("publish", node("publish", publish), retry_policy=retry)
    graph.add_node("fix_wait", node("fix_wait", fix_wait))
    graph.add_node("publish_fix", node("publish_fix", publish_fix), retry_policy=retry)
    graph.add_node("notify_fix", node("notify_fix", notify_fix), retry_policy=retry)
    graph.add_node("notify", node("notify", notify), retry_policy=retry)

    graph.add_edge(START, "scope")
    graph.add_edge("scope", "depth")
    graph.add_conditional_edges("depth", after_depth, ["intent", "reviewer", "seams"])
    graph.add_edge("intent", "learnings_match")
    graph.add_edge("learnings_match", "select")
    graph.add_conditional_edges("select", dispatch, ["reviewer", "seams"])
    graph.add_edge("reviewer", "merge")
    graph.add_edge("seams", "merge")
    graph.add_edge("merge", "verify")
    graph.add_edge("verify", "policy")
    graph.add_edge("policy", "hitl")
    graph.add_edge("hitl", "fix_dispatch")
    # `fix_dispatch` despacha y `publish` publica los hallazgos; despues la review
    # pausa en `fix_wait` esperando la wave. Al reanudar, vuelve a `fix_dispatch`:
    # si queda algun `FAILED`, re-propone (otra wave) y re-pausa; si ya son
    # terminales, `fix_wait` lo deja pasar a `publish_fix`. Con `PENDING` en la
    # primera visita, `fix_dispatch` sella la guarda para no repetir la propuesta.
    graph.add_edge("fix_dispatch", "publish")
    graph.add_edge("publish", "fix_wait")
    graph.add_conditional_edges(
        "fix_wait", _route_fix_wait, {"fix_dispatch": "fix_dispatch", "publish_fix": "publish_fix"}
    )
    graph.add_edge("publish_fix", "notify_fix")
    graph.add_edge("notify_fix", "notify")
    graph.add_edge("notify", END)
    shape.update(graph_shape_of(graph))

    return graph


_STAMP_REASON = "elegir si se publica"


def _stamp_reason(unanchored: str | None) -> str:
    """Motivo de la tarjeta: avisa de lo que no se ha podido situar en el diff (098 D7)."""
    return _STAMP_REASON if unanchored is None else f"{_STAMP_REASON}; sin ancla: {unanchored}"


def build_claude_graph(
    *,
    vcs: VcsPort,
    reviewers: list[ReviewerPort],
    chat: ChatPort | None = None,
    scope_ignore: str = "",
    scope_classes: Mapping[str, list[str]] | None = None,
    retry_policy: RetryPolicy | None = None,
    progress: ProgressPort | None = None,
    cancel: CancelCheck | None = None,
    max_inline: int = DEFAULT_MAX_INLINE,
) -> StateGraph[ReviewState]:
    """Grafo del motor `claude` (025).

    scope → reviewer → merge → stamp → hitl → publish → notify. El cargador del
    artefacto entra como una persona mas. No hay `verify`, ni `policy`, ni
    `fix_dispatch`. `max_inline` es `guards.max_inline_comments` de la politica
    publicada (076 D6): el sello no pasa por `PolicyEngine`, pero el tope es el
    mismo que en el motor `llm`.
    """
    if not reviewers:
        raise ValueError("el grafo claude necesita al menos la persona del artefacto")

    def node(name: str, fn: Any) -> Any:
        return node_wrapper(name, fn, progress=progress, cancel=cancel)

    retry = retry_policy if retry_policy is not None else default_retry_policy()
    classes = merge_file_classes(scope_classes)
    grounded_personas = frozenset(
        reviewer.name for reviewer in reviewers if getattr(reviewer, "grounded", False)
    )
    shape: dict[str, object] = {"nodes": [], "edges": []}

    def scope(state: ReviewState) -> ReviewState:
        request = ReviewRequest.model_validate(state["request"])
        diff = vcs.get_diff(request.repo, request.pr_id)
        diff, coverage = prioritize_diff(diff, merge_ignore_patterns(scope_ignore), classes)
        pr, graph_shape = _launch_facts(vcs, request, shape)
        return {
            "request": request,
            "diff": diff,
            "findings": [],
            "source_status": {},
            "coverage": coverage,
            "pr_url": pr.url or "",
            "source_branch": pr.source_branch or "",
            "graph_shape": graph_shape,
        }

    def dispatch(state: ReviewState) -> list[Send]:
        request = ReviewRequest.model_validate(state["request"])
        return [
            Send(
                "reviewer",
                {
                    "request": request,
                    "diff": state["diff"],
                    "reviewer": reviewer.name,
                },
            )
            for reviewer in reviewers
        ]

    def reviewer(state: ReviewState, runtime: Runtime[None]) -> ReviewState:
        """Una rama del fan-out, con su sello de fin (075 D6)."""
        return _stamp_branch(_branch(state, runtime), str(state.get("reviewer") or ""))

    def _branch(state: ReviewState, runtime: Runtime[None]) -> ReviewState:
        name = state["reviewer"]
        reviewer = next((r for r in reviewers if r.name == name), None)
        if reviewer is None:
            return {"findings": []}
        request = ReviewRequest.model_validate(state["request"])
        try:
            result = reviewer.review(
                repo=request.repo,
                pr_id=request.pr_id,
                diff=state["diff"],
                head_sha=request.head_sha,
                review_key=request.review_key,
            )
        except Exception as exc:
            info = runtime.execution_info
            attempt = info.node_attempt if info is not None else 1
            if not is_transient(exc) or attempt < retry.max_attempts:
                raise
            logger.warning(
                "Persona %s sin hallazgos: fallo transitorio tras %d intento(s) (%s)",
                name,
                attempt,
                exc,
            )
            return {"findings": []}
        update: ReviewState = {
            "findings": result.findings,
            "finding_sources": {_finding_id(f): reviewer.name for f in result.findings},
        }
        if result.coverage is not None:
            update["coverage"] = result.coverage
        if result.tooling_status is not None:
            update["source_status"] = {reviewer.name: result.tooling_status}
        if result.discarded:
            update["discarded"] = result.discarded
        if result.unanchored:
            update["unanchored"] = dict(result.unanchored)
        if result.tokens_used:
            update["tokens_spent"] = {reviewer.name: result.tokens_used}
            update["node_tokens"] = {"reviewer": result.tokens_used}
        if result.cached_tokens is not None:
            update["cached_tokens"] = {reviewer.name: result.cached_tokens}
        if result.stream_cuts:
            update["stream_cuts"] = {reviewer.name: result.stream_cuts}
        return update

    def merge(state: ReviewState) -> ReviewState:
        merged, grounded_ids = _merge_findings(
            state.get("findings", []),
            state.get("finding_sources", {}),
            grounded_personas=grounded_personas,
            files=parse_unified_diff(state.get("diff") or ""),
            unanchored=state.get("unanchored") or {},
        )
        return {"merged": merged, "grounded_findings": grounded_ids}

    def stamp(state: ReviewState) -> ReviewState:
        unanchored = state.get("unanchored") or {}
        decisions = [
            Decision(
                finding_id=_finding_id(finding),
                action=FindingAction.PUBLISH,
                reason=_stamp_reason(unanchored.get(_finding_id(finding))),
                matched_rule="claude",
                policy_version="claude",
                severity=finding.severity,
                publication=PublicationMode.FULL,
            )
            for finding in _merged(state)
        ]
        return {
            "decisions": decisions,
            "silence_without_choice": True,
            "pause_kind": "publication",
        }

    def hitl(state: ReviewState) -> ReviewState:
        if state.get("human_decisions") is not None:
            return {}
        approval = build_approval(state)
        if approval is None:
            return {}
        while True:
            resume_value = interrupt(approval)
            update = apply_hitl(state, resume_value)
            if update:
                return update

    def publish(state: ReviewState) -> ReviewState:
        return _publish_review(state, vcs=vcs, max_inline=max_inline, delivery=None)

    def notify(state: ReviewState) -> ReviewState:
        return _notify_review(state, vcs=vcs, chat=chat)

    graph = StateGraph(ReviewState)
    graph.add_node("scope", node("scope", scope), retry_policy=retry)
    graph.add_node("reviewer", node("reviewer", reviewer), retry_policy=retry)
    graph.add_node("merge", node("merge", merge))
    graph.add_node("stamp", node("stamp", stamp))
    graph.add_node("hitl", node("hitl", hitl))
    graph.add_node("publish", node("publish", publish), retry_policy=retry)
    graph.add_node("notify", node("notify", notify), retry_policy=retry)

    graph.add_edge(START, "scope")
    graph.add_conditional_edges("scope", dispatch, ["reviewer"])
    graph.add_edge("reviewer", "merge")
    graph.add_edge("merge", "stamp")
    graph.add_edge("stamp", "hitl")
    graph.add_edge("hitl", "publish")
    graph.add_edge("publish", "notify")
    graph.add_edge("notify", END)
    shape.update(graph_shape_of(graph))
    return graph


_SILENCE_BODY = "No se escribió en el PR: no había nada elegido para publicar."

# Lo que dejó cada aviso en `notified` (075 D10): la ficha lo cuenta tal cual.
# El adaptador encola el aviso para el bot: «encolado» no es «visto en Teams».
_NOTIFY_QUEUED = "encolado"
_NOTIFY_LOST = "perdido"
_NOTIFY_OFF = "apagado"
_NOTIFY_NOTHING = "nada que avisar"
_NOTIFY_FAILED = "falló"


def _notify_status(queued: bool | None) -> str:
    """`False` del puerto es un aviso que no salió del worker (075 D10)."""
    return _NOTIFY_LOST if queued is False else _NOTIFY_QUEUED


def _notify_silence(
    state: ReviewState,
    *,
    vcs: VcsPort,
    chat: ChatPort,
) -> ReviewState:
    """Aviso corto cuando el motor claude deja el PR en silencio."""
    request = ReviewRequest.model_validate(state["request"])
    try:
        pr = vcs.get_pull_request(request.repo, request.pr_id)
        queued = chat.notify(
            repo=request.repo,
            pr_id=request.pr_id,
            review_key=request.review_key,
            title=f"Review de {request.repo}#{request.pr_id}",
            body=_SILENCE_BODY,
            link=pr.url or None,
        )
    except Exception as exc:
        if is_transient(exc):
            raise
        logger.exception(
            "No se pudo avisar el silencio de %s#%s",
            request.repo,
            request.pr_id,
        )
        return {"notified": {"notify": _NOTIFY_FAILED}}
    return {"notified": {"notify": _notify_status(queued)}}


def _inline_failure_is_transient(exc: BaseException) -> bool:
    """Si un fallo de ancla o de inline debe repetir el nodo en vez de ir al resumen.

    El transitorio se relanza: no degrada el hallazgo ni publica la marca del
    resumen en ese intento. Los inline ya posteados llevan marca y el reintento
    los salta. Ademas de `is_transient`, un timeout, un corte de conexion o un
    `OSError` de transporte cuentan aunque no hereden de `TransientError`.
    `PermanentError` sigue al resumen. Un `AttributeError` no se reintenta.
    """
    if is_transient(exc):
        return True
    if isinstance(exc, PermanentError):
        return False
    return isinstance(exc, (TimeoutError, subprocess.TimeoutExpired, ConnectionError, OSError))


def _seams_guide() -> str:
    from pathlib import Path

    path = Path(__file__).resolve().parents[1] / "personas" / "seams.md"
    return path.read_text(encoding="utf-8")


@dataclass(frozen=True)
class PublicationPlan:
    """Lo que `publish` sacaría al PR, sin tocar el VCS (088 AF7).

    `publishable` es lo que deja pasar la política (y la decisión humana, si la
    hay); `inside` y `outside`, los bloques que entran en el cupo del comentario y
    los que no. El harness del gold set lo usa para puntuar lo publicado.
    """

    publishable: tuple[Finding, ...]
    inside: tuple[Block, ...]
    outside: tuple[Block, ...]

    @property
    def shown(self) -> tuple[Finding, ...]:
        """Los hallazgos de los bloques que entran: cabeza y resto."""
        return tuple(finding for block in self.inside for finding in block.findings)


def publication_plan(state: ReviewState, *, publish_quota: int = PUBLISH_QUOTA) -> PublicationPlan:
    """Política y cupo sobre `merged`, como en `publish`. Es pura.

    Un hallazgo sin decisión de política es un fallo de integridad, igual que al
    publicar.
    """
    findings = _merged(state)
    by_id = {d.finding_id: d for d in state.get("decisions", [])}
    human = state.get("human_decisions")
    # 011: los `drop` siguen en `merged` (metrica) pero no se publican.
    publishable: list[Finding] = []
    for finding in findings:
        decision = by_id.get(_finding_id(finding))
        if decision is None:
            raise ReviewIntegrityError(f"Hallazgo sin decision de politica: {_finding_id(finding)}")
        if decision.publication is PublicationMode.DROP:
            continue
        # 025: `dropped` no reescribe el sello. En publish es un DROP:
        # ni inline ni resumen. En el motor claude solo `approved` se publica:
        # `expired`, `rejected` y `noted` dejan el PR en silencio.
        if human is not None:
            outcome = human.outcome_for(_finding_id(finding))
            if outcome is DecisionOutcome.DROPPED:
                continue
            if state.get("silence_without_choice") and outcome is not DecisionOutcome.APPROVED:
                continue
        publishable.append(finding)
    # 071: el comentario publica un cupo de bloques. Lo que no entra sigue en
    # `merged`; el recuento lo dice. El reparto inline/resumen recorre solo las
    # cabezas, en el orden del cupo, así que el tope de inline es de las mejores.
    severities = {
        _finding_id(f): _effective_severity(f, by_id[_finding_id(f)]) for f in publishable
    }
    # Lo que solo puede ir al resumen no encabeza un bloque si un vecino puede ir
    # entero: el inline y el detalle son del que se sostiene.
    muted = frozenset(
        _finding_id(f) for f in publishable if _summary_only(f, by_id[_finding_id(f)], human)
    )
    inside, outside = quota(
        publishable,
        state.get("finding_sources") or {},
        severities=severities,
        muted=muted,
        limit=publish_quota,
        seen_by=_defect_personas(state),
    )
    return PublicationPlan(tuple(publishable), tuple(inside), tuple(outside))


def _publish_review(
    state: ReviewState,
    *,
    vcs: VcsPort,
    max_inline: int,
    delivery: DeliveryFormatter | None,
    publish_quota: int = PUBLISH_QUOTA,
) -> ReviewState:
    request = ReviewRequest.model_validate(state["request"])
    unavailable_diff = (state.get("diff_unavailable") or "").strip()
    if unavailable_diff:
        vcs.post_comment(
            request.repo,
            request.pr_id,
            "## Code review automática\n\n"
            "No se pudo leer el diff de este PR, así que no hay review.\n\n"
            f"{unavailable_diff}\n",
        )
        return {"published": True, "inlined_count": 0, "inline_failed": 0}
    findings = _merged(state)
    decisions = state.get("decisions", [])
    human = state.get("human_decisions")
    fixes = state.get("fixes", {})
    unavailable = _unavailable_sources(state)
    coverage = state.get("coverage")
    group_lines, group_cut, suggest = _group_summary(state, large_chars=_group_limit(state))
    partial = (coverage is not None and coverage.partial) or group_cut
    by_id = {d.finding_id: d for d in decisions}
    plan = publication_plan(state, publish_quota=publish_quota)
    publishable = list(plan.publishable)
    # Solo el grafo claude escribe el campo. Sin eleccion y sin fuente
    # estatica sin cubrir, no se comenta el PR aunque la cobertura sea parcial.
    if state.get("silence_without_choice") and not publishable and not unavailable:
        if not findings:
            logger.info(
                "PR %s#%s: sin hallazgos; no se escribe en el PR",
                request.repo,
                request.pr_id,
            )
        else:
            logger.info(
                "PR %s#%s: sin eleccion de publicacion; no se escribe en el PR",
                request.repo,
                request.pr_id,
            )
        return {}
    if not publishable and not unavailable and not partial:
        logger.info(
            "PR %s#%s: sin hallazgos publicables",
            request.repo,
            request.pr_id,
        )
        return {}

    complete = not unavailable and not partial
    published = _published_markers(vcs, request)
    # Solo se salta si ESTA ejecucion ya dejo su marca con la misma
    # completitud (o una completa, que no se degrada). Un reintento
    # degradado no repite el aviso; uno completo posterior si publica y
    # sustituye al degradado. La marca es de la ejecucion, no del commit:
    # un `pipeline_id` nuevo sobre el mismo `sha` es una review nueva.
    already_complete = _has_marker(published, _summary_token(request.dedupe_token, complete=True))
    already_same = _has_marker(published, _summary_token(request.dedupe_token, complete=complete))
    if already_complete or already_same:
        logger.info(
            "PR %s#%s: esta ejecucion (%s) ya publico una review (%s); no se re-publica",
            request.repo,
            request.pr_id,
            request.thread_id,
            "completa" if complete else "degradada",
        )
        # El comentario ya está. Devolver vacío dejaría `published` a falso y,
        # con `silence_without_choice`, el aviso diría que no se escribió nada.
        if state.get("silence_without_choice"):
            return {"published": True}
        return {}
    if unavailable:
        # La review NO esta completa: no se puede leer "sin hallazgos" como
        # "sin errores". Se publica igual, con el aviso por delante.
        logger.warning(
            "PR %s#%s: review incompleta, fuente estatica sin cubrir (%s)",
            request.repo,
            request.pr_id,
            ", ".join(f"{name}={status.value}" for name, status in unavailable),
        )
    if partial and coverage is not None:
        # Codigo o configuracion sin leer (012 C7): mismo trato que una fuente
        # estatica sin cubrir. Es informativo: no cambia ninguna accion (Q3).
        logger.warning(
            "PR %s#%s: review parcial, sin revisar: %s",
            request.repo,
            request.pr_id,
            ", ".join(f"{path}={reason.value}" for path, reason in coverage.skipped.items()),
        )

    # El cupo lo calcula `publication_plan` (071): el reparto inline/resumen
    # recorre solo las cabezas, en el orden del cupo.
    plan = publication_plan(state, publish_quota=publish_quota)
    publishable = list(plan.publishable)
    inside, outside = list(plan.inside), list(plan.outside)
    ordered = [block.head for block in inside]
    rest = {_finding_id(block.head): block.findings[1:] for block in inside}
    left_out = sum(len(block.findings) for block in outside)
    held = sum(
        1
        for f in findings
        if by_id[_finding_id(f)].matched_rule == "gate:hold"
        and not _left_by_cap(by_id[_finding_id(f)])
    )
    aside = sum(1 for f in findings if by_id[_finding_id(f)].matched_rule == "gate:impact")
    # 008 CX5: lineas anadidas del diff; una cita de contexto/borrada (L0
    # SUMMARY) va al resumen sin pedir ancla al VCS.
    diff_files = parse_unified_diff(state.get("diff") or "")
    unanchored = state.get("unanchored") or {}

    inlined: list[Finding] = []
    inline_failed = 0

    for finding in ordered:
        decision = by_id[_finding_id(finding)]
        if _summary_only(finding, decision, human):
            continue
        if len(inlined) >= max_inline:
            continue
        if _finding_id(finding) in unanchored:
            # Su línea la dijo el modelo y la cita no está ahí: solo al resumen (098 D6).
            continue
        file_diff = diff_files.get(finding.file)
        if file_diff is None or finding.line not in file_diff.added:
            continue
        quote = _quote_for_anchor(finding)
        try:
            anchor = vcs.resolve_inline_anchor(
                request.repo, request.pr_id, path=finding.file, text=quote
            )
        except Exception as exc:
            if _inline_failure_is_transient(exc):
                raise
            logger.exception("Fallo al resolver ancla %s:%s", finding.file, finding.line)
            anchor = None
        if anchor is None:
            continue
        body = _render_inline(
            finding,
            decision,
            token=request.dedupe_token,
            human=human,
            fix=fixes.get(_finding_id(finding)),
            delivery=delivery,
            rest=rest[_finding_id(finding)],
            rest_fixes=fixes,
        )
        if _has_marker(published, _inline_token(request.dedupe_token, _finding_id(finding))):
            # Ya esta publicado (p.ej. el resumen no llego a escribirse por un
            # fallo transitorio): no se repite el inline. La marca lleva el id
            # del hallazgo, asi que dos titulos iguales en ficheros distintos
            # no se confunden.
            inlined.append(finding)
            continue
        try:
            vcs.post_inline_comment(
                request.repo,
                request.pr_id,
                path=anchor.path,
                line=anchor.line,
                body=body,
                commit_id=request.head_sha,
                from_line=anchor.from_line,
            )
            published.append(ReviewMarker(id="", body=body))
            inlined.append(finding)
        except Exception as exc:
            if _inline_failure_is_transient(exc):
                raise
            logger.exception("Fallo al publicar inline %s:%s", finding.file, finding.line)
            inline_failed += 1

    summary = _render_summary(
        ordered,
        decisions,
        inlined=inlined,
        unavailable=unavailable,
        fixes=fixes,
        token=request.dedupe_token,
        complete=complete,
        human=human,
        coverage=coverage,
        rest=rest,
        left_out=left_out,
        held=held,
        aside=aside,
        admitted=admitted_line(_reviewed_personas(state)),
        notes=[
            *_orchestrator_lines(state),
            *_budget_lines(state),
            *group_lines,
        ],
    )
    if not _has_marker(published, _summary_token(request.dedupe_token, complete)):
        vcs.post_comment(request.repo, request.pr_id, summary)
    return {
        "published": True,
        "inlined_count": len(inlined),
        "inline_failed": inline_failed,
        "quota_left_out": left_out,
    }


def _summary_only(finding: Finding, decision: Decision, human: HitlDecision | None) -> bool:
    """¿Va solo al resumen, nunca en línea, sea cual sea el ancla?"""
    if human is not None and human.outcome_for(decision.finding_id) is DecisionOutcome.REJECTED:
        # Descartado por una persona: va al resumen, sin inline.
        return True
    if decision.publication is PublicationMode.SUMMARY:
        # 011 G10: refutado con on_refuted=summary; nunca inline.
        return True
    # 059: el ancla 50 que no es P0 es el cubo blando de la skill. Va al resumen.
    return finding.confidence == 50 and _effective_severity(finding, decision) is not Severity.P0


def _reviewed_personas(state: ReviewState) -> Mapping[str, str] | None:
    """Personas que corrieron: el roster del orquestador si lo hay; si no, la puerta.

    Es la misma elección que hace `dispatch`. Con `lite` o `focused`, la puerta
    deja pasar a personas que el roster no lanza: nombrarlas diría que revisaron.
    """
    roster_map = state.get("skill_roster")
    if isinstance(roster_map, dict):
        return roster_map
    return state.get("admitted_personas")


def _notify_review(
    state: ReviewState,
    *,
    vcs: VcsPort,
    chat: ChatPort | None,
) -> ReviewState:
    """Aviso en Teams de una review recien publicada. Nodo propio (B9).

    Un fallo transitorio lo reintenta la `RetryPolicy` del nodo y, si se agota,
    el reintento del job continua aqui (no repite `publish`). Un fallo no
    transitorio es un bug del canal: se registra y no tumba una review que ya
    esta publicada en el PR.
    """
    if chat is None:
        return {"notified": {"notify": _NOTIFY_OFF}}
    if not state.get("published"):
        if state.get("silence_without_choice"):
            return _notify_silence(state, vcs=vcs, chat=chat)
        return {"notified": {"notify": _NOTIFY_NOTHING}}
    request = ReviewRequest.model_validate(state["request"])
    try:
        pr = vcs.get_pull_request(request.repo, request.pr_id)
        body = (
            _render_publication_notice(state)
            if state.get("silence_without_choice")
            else _render_teams_body(
                _merged(state),
                state.get("decisions", []),
                inlined_count=state.get("inlined_count", 0),
            )
        )
        queued = chat.notify(
            repo=request.repo,
            pr_id=request.pr_id,
            review_key=request.review_key,
            title=f"Review de {request.repo}#{request.pr_id}",
            body=body,
            link=pr.url or None,
        )
    except Exception as exc:
        if is_transient(exc):
            raise
        logger.exception(
            "No se pudo avisar en Teams de %s#%s; la review ya esta publicada",
            request.repo,
            request.pr_id,
        )
        return {"notified": {"notify": _NOTIFY_FAILED}}
    return {"notified": {"notify": _notify_status(queued)}}


def _published_markers(vcs: VcsPort, request: ReviewRequest) -> list[ReviewMarker]:
    """Lo que el agente ya publico en este PR (marca leida como respaldo).

    Nunca aborta: si el VCS no responde, se publica (mejor un duplicado que una
    review perdida).
    """
    try:
        return vcs.list_review_markers(request.repo, request.pr_id)
    except Exception:
        logger.exception(
            "No se pudieron leer los comentarios del PR %s#%s; se publica igual",
            request.repo,
            request.pr_id,
        )
        return []


def _has_marker(markers: list[ReviewMarker], needle: str) -> bool:
    """¿Algun comentario publicado lleva esta marca?"""
    return any(needle in (marker.body or "") for marker in markers)


def _summary_token(token: str, complete: bool) -> str:
    suffix = ":ok" if complete else ":partial"
    return f"<!-- {token}{suffix} -->"


def _inline_token(token: str, finding_id: str) -> str:
    """Marca por hallazgo, corta a proposito.

    Bitbucket pinta los comentarios HTML en el cuerpo, asi que el id del hallazgo
    (que puede ser largo) se comprime a base32 para que el pie sea lo mas discreto
    posible sin perder la distincion entre dos hallazgos con el mismo titulo.
    """
    digest = base64.b32encode(hashlib.sha256(finding_id.encode()).digest()).decode()[:8].lower()
    return f"<!-- {token}:i:{digest} -->"


def _footer(token: str, *, complete: bool) -> str:
    """Marca de dedupe: identifica lo publicado y si la review fue completa.

    Bitbucket no oculta los comentarios HTML, asi que esta marca se ve; se
    mantiene deliberadamente en una sola linea al pie para minimizar el ruido.
    """
    return f"\n\n<!-- {token}{_token_suffix(complete=complete)} -->"


def _token_suffix(*, complete: bool) -> str:
    return ":ok" if complete else ":partial"


# Limite del log crudo que se publica en el inline: suficiente para diagnosticar,
# no para inundar el PR.
_MAX_TAIL_CHARS = 1500


def _tail(text: str, limit: int = _MAX_TAIL_CHARS) -> str:
    clean = text.strip()
    if len(clean) <= limit:
        return clean
    return "…\n" + clean[-limit:]


def _policy_line(decision: Decision) -> str | None:
    """Razon de la politica, solo si aporta (no la generica de relleno)."""
    reason = decision.reason.strip()
    if not reason or reason == "Regla de politica":
        return None
    return f"_Politica: {reason}_"


def _decision_line(human: HitlDecision | None, decision: Decision) -> str | None:
    """Linea de decision humana, solo si la hay para este hallazgo."""
    if human is None:
        return None
    outcome = human.outcome_for(decision.finding_id)
    if outcome is None:
        return None
    label = _OUTCOME_LABEL.get(outcome, outcome.value)
    return f"_Decision: {label} · {human.actor}_"


_OUTCOME_LABEL = {
    DecisionOutcome.APPROVED: "aprobado",
    DecisionOutcome.REJECTED: "descartado",
    DecisionOutcome.NOTED: "anotado",
    DecisionOutcome.EXPIRED: "sin decision (expirado)",
}


def _effective_severity(finding: Finding, decision: Decision | None) -> Severity:
    """Severidad publicada: la del gate si existe; si no, la del hallazgo."""
    if decision is not None and decision.severity is not None:
        return decision.severity
    return finding.severity


def _finding_labels(finding: Finding) -> str:
    """Etiquetas de hechos L0/L1 (008 D7): no tocan severidad ni accion."""
    tags: list[str] = []
    if finding.pre_existing:
        tags.append("preexistente")
    if finding.context_scope is ContextScope.OUTSIDE_DIFF:
        tags.append("fuera del diff")
    return " · ".join(f"_{tag}_" for tag in tags)


def _show_verification(finding: Finding, decision: Decision) -> bool:
    """¿Mostrar la linea de verificacion? (011 G13)."""
    if decision.severity_reason:
        return True
    if finding.verification is Verification.REFUTED:
        return True
    # Umbral del gate: la severidad *original* (antes de degradar).
    gate_threshold = {Severity.P0, Severity.P1}
    return finding.severity in gate_threshold


def _verification_line(finding: Finding, decision: Decision) -> str:
    """Linea de veredicto / degradacion para inline (011 G6/G13)."""
    parts: list[str] = [finding.verification.value]
    evidence = finding.verification_evidence
    if evidence:
        parts.append("; ".join(evidence[:2]))
    if decision.severity_reason:
        parts.append(decision.severity_reason)
    return "_Verificacion: " + " · ".join(parts) + "_"


def _verification_suffix(finding: Finding, decision: Decision) -> str:
    """Sufijo compacto para el resumen."""
    if decision.severity_reason and "degradado" in decision.severity_reason:
        effective = _effective_severity(finding, decision)
        return f" · degradado a {effective.value}"
    return f" · {finding.verification.value}"


def _render_inline(
    finding: Finding,
    decision: Decision,
    *,
    token: str = "",
    human: HitlDecision | None = None,
    fix: FixResult | None = None,
    delivery: DeliveryFormatter | None = None,
    rest: Sequence[Finding] = (),
    rest_fixes: Mapping[str, FixResult] | None = None,
) -> str:
    # La persona estatica propaga el mensaje crudo de la herramienta como titulo
    # (truncado a 100) y como `why_it_matters` (completo). Repetir ambos ensena
    # lo mismo dos veces; mostrar solo el titulo perderia el final del mensaje.
    # Cuando el titulo es el mensaje truncado, la cabecera usa el mensaje entero
    # y no hay cuerpo aparte.
    why = " ".join(finding.why_it_matters.split())
    title = " ".join(finding.title.split())
    title_is_truncation = bool(why) and why.lower().startswith(title.lower())
    header = why if title_is_truncation else title
    severity = _effective_severity(finding, decision)
    blocks = [f"**[{severity.value}] {header}**"]
    labels = _finding_labels(finding)
    if labels:
        blocks.append(labels)
    if why and not title_is_truncation:
        blocks.append(why)
    rest_line = _rest_line(rest)
    if rest_line:
        # 071 D7: el resto del bloque se nombra aquí; no tiene inline propio.
        blocks.append(f"_{rest_line}_")
    # 009 V12: el escenario del verificador (o el del proponente si L2 no corro)
    # viaja al inline; sin el, la direccion del fallo no se ve en el PR.
    if finding.failure_scenario:
        blocks.append(f"**Escenario:** {finding.failure_scenario.strip()}")
    if _show_verification(finding, decision):
        blocks.append(_verification_line(finding, decision))
    blocks.append(f"_Accion: {decision.action.value}_ · confianza {finding.confidence}")
    decision_line = _decision_line(human, decision)
    if decision_line:
        blocks.append(decision_line)
    policy = _policy_line(decision)
    if policy:
        blocks.append(policy)
    fix_block = _render_fix(fix, delivery=delivery)
    if fix_block:
        blocks.append(fix_block)
    elif finding.suggested_fix:
        # Sin fix ejecutado (aun), la pista libre de la persona es lo que hay.
        blocks.append(f"**Sugerencia:** {finding.suggested_fix}")
    blocks.extend(_rest_fix_blocks(rest, rest_fixes or {}))
    body = "\n\n".join(blocks)
    if not token:
        return body
    # Mismo id que la comprobacion de `publish`: con `finding.id` vacio, todos los
    # inlines compartian marca y el segundo se daba por publicado.
    return body + f"\n\n{_inline_token(token, _finding_id(finding))}"


def _rest_fix_blocks(rest: Sequence[Finding], fixes: Mapping[str, FixResult]) -> list[str]:
    """Fix verificado de un miembro del bloque que no es la cabeza (071 D7).

    El miembro no tiene inline propio, así que su parche va en el de la cabeza.
    Siempre como `diff`: un `suggestion` se aplicaría a las líneas de la cabeza.
    """
    out: list[str] = []
    formatter = DiffFormatter()
    for member in rest:
        fix = fixes.get(_finding_id(member))
        if fix is None or fix.status is not FixStatus.VERIFIED or fix.patch is None:
            continue
        rendered = formatter.render(
            fix.patch, checks=fix.checks, image_digest=fix.image_digest or ""
        )
        out.append(f"**Fix de la línea {member.line}** ({member.title}):\n\n{rendered}")
    return out


def _render_fix(fix: FixResult | None, *, delivery: DeliveryFormatter | None) -> str:
    """Bloque de fix para el inline: la sugerencia verificada o el fallo con log.

    Un `VERIFIED` usa el `DeliveryFormatter` (E6); cualquier otro estado explica
    por que no se entrega nada y con que check fallo, para que nadie aplique a
    ciegas. `None` significa "no habia fix que hacer" y no anade ruido.
    """
    if fix is None:
        return ""
    if fix.status is FixStatus.PENDING:
        # E7: el parche es valido y la verificacion esta despachada; el resultado
        # llega en un comentario de seguimiento. Se rotula para que nadie lo
        # confunda con un fix resuelto ni con un fallo.
        return "_Fix en verificacion (runner); se publicara como respuesta_"
    if fix.status is FixStatus.VERIFIED and fix.patch is not None and delivery is not None:
        return delivery.render(fix.patch, checks=fix.checks, image_digest=fix.image_digest or "")
    if fix.status in (FixStatus.SKIPPED, FixStatus.NOT_VERIFIABLE, FixStatus.BLOCKED):
        label = {
            FixStatus.SKIPPED: "sin arreglo automatico",
            FixStatus.NOT_VERIFIABLE: "no verificable",
            FixStatus.BLOCKED: "bloqueado por seguridad",
        }[fix.status]
        return f"_Fix {label}: {fix.reason}_" if fix.reason else f"_Fix {label}_"
    # FAILED / INVALID_PATCH: hay algo que contar y un check que fallo.
    lines = [f"_Fix no verificado ({fix.status.value}): {fix.reason}_"]
    failed = next((check for check in fix.checks if not check.ok), None)
    if failed is not None:
        tail = (failed.stderr_tail or failed.stdout_tail).strip()
        if tail:
            lines.append(f"```\n{_tail(tail)}\n```")
    return "\n\n".join(lines)


def _fix_reason_line(fix: FixResult | None) -> str:
    """Linea de estado del fix para el resumen (compacta)."""
    if fix is None:
        return ""
    icons = {
        FixStatus.PENDING: "en verificacion",
        FixStatus.VERIFIED: "sugerencia verificada",
        FixStatus.FAILED: "fix no verificado",
        FixStatus.INVALID_PATCH: "parche invalido",
        FixStatus.NOT_VERIFIABLE: "no verificable",
        FixStatus.SKIPPED: "sin arreglo automatico",
        FixStatus.BLOCKED: "bloqueado por seguridad",
    }
    label = icons.get(fix.status, fix.status.value)
    return f"Fix: {label}" + (f" · {fix.reason}" if fix.reason else "")


def _render_summary(
    findings: list[Finding],
    decisions: list[Decision],
    *,
    inlined: list[Finding] | None = None,
    unavailable: list[tuple[str, ToolingSourceStatus]] | None = None,
    fixes: dict[str, FixResult] | None = None,
    token: str = "",
    complete: bool = True,
    human: HitlDecision | None = None,
    coverage: ReviewCoverage | None = None,
    rest: Mapping[str, Sequence[Finding]] | None = None,
    left_out: int = 0,
    held: int = 0,
    aside: int = 0,
    admitted: str = "",
    notes: list[str] | None = None,
) -> str:
    """Comentario de resumen: recuento, quién entró, avisos y un bloque por viñeta.

    `findings` son las cabezas de los bloques que entran, en el orden del cupo
    (071 D8); `rest`, los demás miembros de cada bloque por id de la cabeza. Las
    notas de las personas, la profundidad, la intención y el roster no van aquí
    (071 D2): `notes` son solo los avisos de lo que no se revisó.
    """
    by_key = {d.finding_id: d for d in decisions}
    fixes = fixes or {}
    inlined = inlined or []
    rest = rest or {}
    lines: list[str] = []
    if unavailable:
        lines.extend(_render_incomplete_header(unavailable))
    if coverage is not None:
        lines.extend(_render_partial_header(coverage))
    lines.extend(
        [
            "## Code review automatica",
            "",
            _summary_count(
                findings,
                rest=rest,
                inlined=len(inlined),
                left_out=left_out,
                held=held,
                aside=aside,
            ),
            "",
        ]
    )
    if admitted:
        # 071 D3: solo los nombres de quien entró, sin motivos.
        lines.extend([admitted, ""])
    if notes:
        lines.extend(notes)
    if fixes:
        lines.extend(_render_fixes_section(fixes))
    for finding in findings:
        decision = by_key.get(_finding_id(finding))
        if decision is None:
            raise ReviewIntegrityError(f"Hallazgo sin decision de politica: {_finding_id(finding)}")
        marker = "inline" if finding in inlined else "resumen"
        labels = _finding_labels(finding)
        label_suffix = f" · {labels}" if labels else ""
        severity = _effective_severity(finding, decision)
        verif = (
            _verification_suffix(finding, decision) if _show_verification(finding, decision) else ""
        )
        rest_line = _rest_line(rest.get(_finding_id(finding), ()))
        rest_suffix = f" · {rest_line}" if rest_line else ""
        lines.append(
            f"- **[{severity.value}] {finding.title}** "
            f"(`{finding.file}:{finding.line}`) · {decision.action.value} · {marker}"
            f"{label_suffix}{verif}{rest_suffix}"
        )
        # El detalle ya vive en el inline; no se repite aqui salvo que sea
        # imprescindible (hallazgo que solo figura en el resumen).
        if finding not in inlined:
            lines.append(f"  {finding.why_it_matters.strip()}")
        decision_line = _decision_line(human, decision)
        if decision_line:
            lines.append(f"  {decision_line}")
        fix_line = _fix_reason_line(fixes.get(_finding_id(finding)))
        if fix_line:
            lines.append(f"  {fix_line}")
        for member in rest.get(_finding_id(finding), ()):
            member_fix = _fix_reason_line(fixes.get(_finding_id(member)))
            if member_fix:
                lines.append(f"  Línea {member.line}: {member_fix}")
        if human is not None and human.outcome_for(decision.finding_id) is DecisionOutcome.REJECTED:
            lines.append("  Descartado por una persona: no se anota inline.")
    summary = "\n".join(lines)
    return summary + _footer(token, complete=complete) if token else summary


def _summary_count(
    heads: Sequence[Finding],
    *,
    rest: Mapping[str, Sequence[Finding]],
    inlined: int,
    left_out: int,
    held: int,
    aside: int,
) -> str:
    """Recuento de la cabecera (071 D1, D9): una parte a cero no se escribe.

    `held` cuenta las decisiones `gate:hold`: el verificador leyó y no sostuvo
    el hallazgo. La cabecera lo dice como «retenido»; las líneas de presupuesto
    siguen diciendo «sin verificar», porque ahí el verificador no pudo leer. Lo que
    dejó fuera el tope tampoco cuenta aquí: va en esas líneas.
    `aside` cuenta las `gate:impact`: ciertos, pero no son un fallo (097 D3).
    """
    total = len(heads) + sum(len(rest.get(_finding_id(head), ())) for head in heads)
    parts: list[str] = []
    if total:
        bloques = "1 bloque" if len(heads) == 1 else f"{len(heads)} bloques"
        parts.append(f"{_count(total)} en {bloques}")
    else:
        parts.append("Sin hallazgos publicables")
    if inlined:
        parts.append(f"{inlined} en línea")
    if left_out:
        parts.append(f"{left_out} no entra" if left_out == 1 else f"{left_out} no entran")
    if held:
        parts.append("1 retenido" if held == 1 else f"{held} retenidos")
    if aside:
        parts.append(f"{aside} solo en la ficha")
    return " · ".join(parts)


def _rest_line(rest: Sequence[Finding]) -> str:
    """«y N más en las líneas …»: los demás miembros del bloque (071 D7)."""
    if not rest:
        return ""
    where = sorted({finding.line for finding in rest})
    lines = "la línea" if len(where) == 1 else "las líneas"
    return f"y {len(rest)} más en {lines} {', '.join(str(line) for line in where)}"


_NOTE_LINES = 8


def _render_persona_notes(
    notes: Mapping[str, Mapping[str, Sequence[str]]] | None,
) -> list[str]:
    """Riesgos y huecos de test que la hoja dejó fuera de los hallazgos (059)."""
    if not notes:
        return []
    lines = ["### Notas de las personas", ""]
    wrote = False
    for role in sorted(notes):
        body = notes[role] or {}
        risks = [item.strip() for item in body.get("residual_risks") or [] if item.strip()]
        gaps = [item.strip() for item in body.get("testing_gaps") or [] if item.strip()]
        if not risks and not gaps:
            continue
        wrote = True
        lines.append(f"**{role}**")
        lines.extend(_capped_notes(risks, "Riesgo"))
        lines.extend(_capped_notes(gaps, "Hueco de test"))
        lines.append("")
    return lines if wrote else []


def _capped_notes(items: list[str], label: str) -> list[str]:
    shown = items[:_NOTE_LINES]
    lines = [f"- {label}: {item}" for item in shown]
    extra = len(items) - len(shown)
    if extra:
        lines.append(f"- {label}: y {extra} más")
    return lines


def _render_fixes_section(fixes: dict[str, FixResult]) -> list[str]:
    """Seccion "Fixes" del resumen: recuento por estado (spec §5.5)."""
    counts: dict[FixStatus, int] = {}
    for result in fixes.values():
        counts[result.status] = counts.get(result.status, 0) + 1
    detail = ", ".join(f"{status.value}: {count}" for status, count in sorted(counts.items()))
    return ["### Fixes", "", detail, ""]


_SKIP_NOTE = {
    SkipReason.TOO_LARGE: "demasiado grande para un lote",
    SkipReason.BUDGET: "presupuesto agotado",
    SkipReason.FAILED: "fallo del modelo",
    SkipReason.DEFERRED: "queda fuera del grupo; se puede leer con read_diff",
}


def _pair_preamble(base: str, pair: Any) -> str:
    """Dice al par qué puede abrir y qué puede publicar (060 D4, D8)."""
    listed = ", ".join(f"`{path}`" for path in pair.listed_tests)
    if pair.pages <= 0:
        extra = "Este par no tiene páginas de read_diff."
    else:
        extra = "El diff de abajo es solo este grupo. read_diff abre el resto del PR"
        if listed:
            extra += f", incluidos los tests que no cupieron ({listed})"
        extra += ". Un hallazgo solo puede nombrar un fichero de este grupo."
    return f"{base}\n\n{extra}".strip()


def _skip_values(coverage: ReviewCoverage | None) -> dict[str, str]:
    if coverage is None:
        return {}
    return {
        path: reason.value
        for path, reason in coverage.skipped.items()
        if reason is not SkipReason.IGNORED
    }


def _restored_skips(skipped: dict[str, str]) -> dict[str, SkipReason]:
    restored: dict[str, SkipReason] = {}
    for path, value in skipped.items():
        try:
            reason = SkipReason(value)
        except ValueError:
            continue
        if reason is not SkipReason.IGNORED:
            restored[path] = reason
    return restored


def _note_mentions(note: str, path: str) -> bool:
    """El path es un token del texto, no un sufijo de otra ruta."""
    start = 0
    while True:
        index = note.find(path, start)
        if index < 0:
            return False
        before = note[index - 1] if index else " "
        after_at = index + len(path)
        after = note[after_at] if after_at < len(note) else " "
        if before in " \n" and after in " :\n":
            return True
        start = index + 1


def _group_limit(state: ReviewState) -> int:
    raw = state.get("split_threshold")
    return raw if isinstance(raw, int) and not isinstance(raw, bool) else 200_000


def _group_summary(state: ReviewState, *, large_chars: int) -> tuple[list[str], bool, bool]:
    """Tabla por grupo. El segundo valor dice si el presupuesto dejó grupos fuera."""
    raw_groups = [item for item in state.get("groups") or [] if isinstance(item, dict)]
    if not raw_groups:
        return [], False, False
    visits = state.get("group_visits") or {}
    coverage = state.get("coverage")
    notes = list(coverage.reductions) if coverage is not None else []
    lines = ["### Grupos", ""]
    cut = False
    names: list[str] = []
    for item in raw_groups:
        group_id = str(item.get("id") or "")
        raw_paths = item.get("paths")
        paths = (
            [str(path) for path in raw_paths if isinstance(path, str)]
            if isinstance(raw_paths, list)
            else []
        )
        depth = str(item.get("depth") or "full")
        raw_batches = item.get("batches")
        batches = raw_batches if isinstance(raw_batches, int) else 1
        people = visits.get(group_id) or []
        skipped_paths = (
            [path for path in paths if coverage.skipped.get(path) not in (None, SkipReason.IGNORED)]
            if coverage is not None
            else []
        )
        if not people:
            cut = True
            unread_label = f"Lotes sin revisar: {batches}"
        elif not skipped_paths:
            unread_label = "Lotes sin revisar: 0"
        elif len(skipped_paths) == len(paths):
            unread_label = f"Lotes sin revisar: {batches}"
        else:
            unread_label = f"Ficheros sin revisar: {len(skipped_paths)}"
        label = ", ".join(f"`{path}`" for path in paths[:6])
        if len(paths) > 6:
            label = f"{label} y {len(paths) - 6} más"
        who = ", ".join(people) if people else "nadie"
        own = [note for note in notes if any(_note_mentions(note, path) for path in paths)]
        reduced = f" Reducido: {'; '.join(own)}." if own else ""
        lines.append(f"- `{group_id}` {depth}: {who}. {unread_label}. {label}.{reduced}")
        names.append(label)
    if cut:
        lines.insert(0, "> **Review parcial:** el presupuesto no alcanzó para todos los grupos.")
        lines.insert(1, "")
    suggest = len(state.get("diff") or "") > large_chars
    if suggest:
        lines.extend(
            [
                "",
                "Este PR pasa el tamaño a partir del cual conviene partirlo. "
                "Los grupos de arriba son la partición.",
                "",
            ]
        )
    return lines, cut, suggest


_CLASS_NOTE = {
    FileClass.CONFIG: "de configuración",
    FileClass.CODE: "de código",
    FileClass.TEST: "de tests",
    FileClass.DOCS: "de documentación",
}


def _render_partial_header(coverage: ReviewCoverage) -> list[str]:
    """Cabecera de review parcial y lista plegable de tests/docs sin leer (012 §5.5).

    Lo ignorado (ruido) no se lista. Codigo o configuracion sin leer hacen la review
    parcial; tests y docs solo se mencionan, plegados.
    """
    unread = {
        path: reason
        for path, reason in coverage.skipped.items()
        if reason is not SkipReason.IGNORED
    }
    if not unread:
        return []
    by_class: dict[FileClass, list[str]] = {}
    for path, reason in unread.items():
        note = f"`{path}` ({_SKIP_NOTE.get(reason, reason.value)})"
        by_class.setdefault(coverage.class_of(path), []).append(note)
    lines: list[str] = []
    major = [c for c in (FileClass.CONFIG, FileClass.CODE) if c in by_class]
    if major:
        relevant = coverage.files_total - sum(
            1 for reason in coverage.skipped.values() if reason is SkipReason.IGNORED
        )
        detail = "; ".join(
            f"{len(by_class[c])} {_CLASS_NOTE[c]}: {', '.join(by_class[c])}" for c in major
        )
        lines += [
            f"> **Review parcial:** sin revisar {sum(len(by_class[c]) for c in major)} de "
            f"{relevant} ficheros relevantes. {detail}. Los hallazgos de abajo no cubren "
            "esos ficheros.",
            "",
        ]
    minor = [c for c in (FileClass.TEST, FileClass.DOCS) if c in by_class]
    if minor:
        items = "; ".join(f"{_CLASS_NOTE[c]}: {', '.join(by_class[c])}" for c in minor)
        lines += [
            "<details><summary>Sin revisar (no cambia el resultado)</summary>",
            "",
            items,
            "",
            "</details>",
            "",
        ]
    return lines


def _render_incomplete_header(
    unavailable: list[tuple[str, ToolingSourceStatus]],
) -> list[str]:
    detail = "; ".join(
        f"{name} ({status.value}): {_SOURCE_NOTE.get(status, 'salida no disponible')}"
        for name, status in unavailable
    )
    return [
        "> **Review incompleta:** falta la salida de una o mas herramientas "
        "estaticas declaradas por el perfil del repo. Esta review no cubre ese "
        f"analisis y su ausencia de hallazgos no equivale a un PR limpio. {detail}",
        "",
    ]


def _render_publication_notice(state: ReviewState) -> str:
    """Aviso del motor claude: cuenta lo publicado, no lo que sigue pendiente."""
    human = state.get("human_decisions")
    published = 0
    left_out = 0
    for finding in _merged(state):
        outcome = human.outcome_for(_finding_id(finding)) if human is not None else None
        if outcome is DecisionOutcome.APPROVED:
            published += 1
        else:
            left_out += 1
    return f"Se publicaron {published} hallazgo(s); {left_out} quedaron fuera."


def _render_teams_body(
    findings: list[Finding],
    decisions: list[Decision],
    *,
    inlined_count: int = 0,
) -> str:
    pending = [d for d in decisions if d.action.value in PENDING_ACTIONS]
    lines = [
        f"{len(findings)} hallazgos ({inlined_count} inline), {len(pending)} requieren decision."
    ]
    for finding in sorted(findings, key=lambda f: _SEVERITY_ORDER[f.severity])[:5]:
        lines.append(f"{finding.severity.value} · {finding.title} ({finding.file})")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Fase 3-E7: despacho del fix, wave de verificacion y comentario de seguimiento.
# ---------------------------------------------------------------------------

_TERMINAL_FIX = frozenset(
    {
        FixStatus.VERIFIED,
        FixStatus.FAILED,
        FixStatus.INVALID_PATCH,
        FixStatus.NOT_VERIFIABLE,
        FixStatus.SKIPPED,
        FixStatus.BLOCKED,
    }
)


def _is_terminal_fix(status: FixStatus) -> bool:
    """Un fix deja de esperar a la wave (`PENDING` no es terminal)."""
    return status in _TERMINAL_FIX


def _route_fix_wait(state: ReviewState) -> str:
    """Tras `fix_wait`, elige otra wave de reintento o el cierre de la publicacion.

    Se vuelve a `fix_dispatch` mientras quede algun `FAILED` con intentos
    disponibles (el tope viaja en `fix_max_attempts`); en cualquier otro caso se
    sigue a `publish_fix`, que publica lo terminal (o no hace nada, si no hay nada
    que publicar). El bucle siempre avanza: cada vuelta consume un intento.
    """
    fixes = state.get("fixes", {})
    max_attempts = int(state.get("fix_max_attempts", 2) or 1)
    for result in fixes.values():
        if result.status is FixStatus.FAILED and result.attempts < max_attempts:
            return "fix_dispatch"
    return "publish_fix"


def _fix_token(token: str) -> str:
    """Marca de dedupe del comentario de seguimiento del fix (propia de E7)."""
    return f"<!-- {token}:fix -->"


def _render_fix_followup(
    request: ReviewRequest,
    fixes: dict[str, FixResult],
    findings: list[Finding],
    *,
    delivery: DeliveryFormatter | None,
) -> str:
    """Comentario general con el resultado ya resuelto de los fixes de la review.

    No re-publica: lleva la marca `:fix` y el `publish_fix` la lee antes de escribir.
    """
    by_id = {_finding_id(finding): finding for finding in findings}
    header = "## Fix verificado" if _all_verified(fixes) else "## Resultado del fix"
    lines = [header, ""]
    for finding_id in sorted(fixes):
        result = fixes[finding_id]
        finding = by_id.get(finding_id)
        title = finding.title if finding is not None else finding_id
        lines.append(f"### `{finding_id}` · {title}")
        lines.append("")
        lines.append(_render_fix(result, delivery=delivery))
        lines.append("")
    body = "\n".join(lines).rstrip()
    return f"{body}\n\n{_fix_token(request.dedupe_token)}"


def _all_verified(fixes: dict[str, FixResult]) -> bool:
    return bool(fixes) and all(result.status is FixStatus.VERIFIED for result in fixes.values())


def _render_fix_teams_body(fixes: dict[str, FixResult]) -> str:
    counts: dict[FixStatus, int] = {}
    for result in fixes.values():
        counts[result.status] = counts.get(result.status, 0) + 1
    detail = ", ".join(f"{status.value}: {count}" for status, count in sorted(counts.items()))
    return f"{len(fixes)} fix(es) resuelto(s): {detail}"


def outcome_from_state(state: ReviewState, *, paused: bool = False) -> ReviewOutcome:
    """Construye el resultado. `paused` se pasa explicito al leer un hilo pausado.

    El `__interrupt__` no vive en los `values` del snapshot (LangGraph lo aparta en
    `snapshot.interrupts`), asi que la mera presencia en el estado no basta: quien
    lee un `get_state` de un hilo pausado lo sabe y lo declara.
    """
    return ReviewOutcome(
        request=ReviewRequest.model_validate(state["request"]),
        findings=_merged(state),
        decisions=state.get("decisions", []),
        unavailable_sources={
            name: status
            for name, status in state.get("source_status", {}).items()
            if not status.available
        },
        human_decisions=state.get("human_decisions"),
        paused=paused or bool(state.get("__interrupt__")),
        fixes=state.get("fixes", {}),
        budget_exhausted=sorted(state.get("budget_exhausted", set())),
        tokens_spent=dict(state.get("tokens_spent", {})),
        tokens_remaining=_remaining(state),
        coverage=state.get("coverage"),
        verifications=dict(state.get("verifications") or {}),
        tool_usage=dict(state.get("tool_usage") or {}),
        tally=finding_tally(state),
    )


def _remaining(state: ReviewState) -> int | None:
    """Saldo del contador compartido al cerrar, derivado del estado (017 B4).

    `None` si el grafo no sabe el tope (tests sin presupuesto): el hecho del gasto
    (`tokens_spent`) sigue viajando; el saldo es informativo y nunca se consulta al
    puerto durante el `replay`.
    """
    total = state.get("budget_total")
    if total is None:
        return None
    return max(0, total - sum(state.get("tokens_spent", {}).values()))
