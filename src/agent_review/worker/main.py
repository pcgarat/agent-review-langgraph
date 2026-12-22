from __future__ import annotations

import fcntl
import json
import logging
import threading
import time
import traceback
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, NamedTuple, cast

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command, RetryPolicy

from agent_review import tracing
from agent_review.adapters.agent_mode import AgentModeRejected, adapt_agent_mode
from agent_review.adapters.claude_artifact import ClaudeArtifactReviewer, ClaudeArtifactStore
from agent_review.adapters.claude_client import HttpClaudeRunner
from agent_review.adapters.context_factory import build_reader_factory
from agent_review.adapters.github_vcs import GithubVcsAdapter
from agent_review.adapters.llm_fixer import LlmFixer
from agent_review.adapters.llm_reviewer import LlmReviewer
from agent_review.adapters.llm_verifier import LlmVerifier
from agent_review.adapters.null_reviewer import NullReviewer
from agent_review.adapters.tool_loop import ReviewToolsOptions
from agent_review.adapters.tooling_reviewer import ToolingReviewer
from agent_review.adapters.tooling_source import FileToolingOutputSource
from agent_review.adapters.tooling_source import (
    validate_tooling_template as validate_tooling_template_source,
)
from agent_review.adapters.twg_vcs import TwgVcsAdapter, check_twg
from agent_review.chat_outbox import OutboxChatAdapter, RedisChatOutbox
from agent_review.checkpointer import (
    build_checkpointer,
    latest_checkpoints,
    paused_thread_ids,
    paused_thread_kinds,
    prune_completed_threads,
    prune_fix_threads,
)
from agent_review.domain.history import ReviewSummary
from agent_review.domain.models import (
    ApprovalRequest,
    DecisionOutcome,
    FindingDecision,
    FixJob,
    FixResolution,
    FixResolutions,
    FixWaitRequest,
    HitlDecision,
    PendingDecision,
    ReviewOutcome,
    ReviewRequest,
    SkipReason,
)
from agent_review.domain.paused import PausedReview, PauseKind
from agent_review.domain.pending import InMemoryPendingStore
from agent_review.errors import Cancelled, PermanentError, is_transient
from agent_review.fix.delivery import DeliveryFormatter, DiffFormatter, SuggestionFormatter
from agent_review.goldset import GoldsetError, bind_goldset_job, goldset_settings, vcs_for
from agent_review.graph.build import (
    ReviewState,
    build_claude_graph,
    build_graph,
    build_pause,
    max_inline_of,
    outcome_from_state,
)
from agent_review.group_review_store import GroupReviewStore
from agent_review.history_store import ReviewHistory
from agent_review.idempotency import IdempotencyStore, RedisIdempotencyStore
from agent_review.models_config import REVIEW_ROLES, ModelsConfigError
from agent_review.models_registry import ModelRegistry, RegistryProvider
from agent_review.node_prompts import role_body
from agent_review.paused_store import InMemoryPausedStore, PausedStore, RedisPausedStore
from agent_review.pending_store import PendingStore, RedisPendingStore
from agent_review.policy.engine import PolicyEngine, load_policy
from agent_review.ports.budget import BudgetPort
from agent_review.ports.chat import ChatPort
from agent_review.ports.claude import (
    ClaudeCeiling,
    ClaudeClusterLimited,
    ClaudeInvalidOutput,
    ClaudeQuotaExceeded,
    ClaudeRunner,
    ClaudeSessionRejected,
)
from agent_review.ports.context import ContextLimits, ContextReaderPort
from agent_review.ports.fixer import FixerPort
from agent_review.ports.progress import ProgressPort
from agent_review.ports.progress import clear as clear_progress
from agent_review.ports.progress import finish_node as finish_progress
from agent_review.ports.progress import start_node as start_progress
from agent_review.ports.reasoning import ReasoningSink
from agent_review.ports.reviewer import ReviewerPort
from agent_review.ports.tooling import ToolingOutputSource
from agent_review.ports.vcs import VcsPort
from agent_review.ports.verifier import VerifierPort
from agent_review.profile import (
    context_denylist,
    context_doc_paths,
    context_docs,
    expected_tools,
    fix_recipes,
    load_profile,
    scope_classes,
    scope_surfaces,
)
from agent_review.queue import (
    FixQueue,
    InMemoryReviewQueue,
    RedisReviewQueue,
    ReviewQueue,
    start_inflight_heartbeat,
)
from agent_review.review_meta_store import (
    InMemoryReviewMetaStore,
    RedisReviewMetaStore,
    ReviewMetaStore,
)
from agent_review.settings import (
    CLUSTER_MODELS,
    Settings,
    get_settings,
    integration_present,
    integrations_status,
    is_missing,
    is_production,
    require_production_secrets,
)
from agent_review.worker.cancel import CancellationPort, build_cancellation

logger = logging.getLogger(__name__)

# Grafo de review ya compilado (lo que consume el worker).
ReviewGraph = CompiledStateGraph[ReviewState]

# Roles que el worker construye como personas de revision. `fixer` no esta aqui:
# no es una persona del fan-out, es el FixerPort de `fix_dispatch`.
LLM_REVIEW_ROLES = REVIEW_ROLES

# Fichero de latido que refleja que el worker sigue vivo (healthcheck de compose).
HEARTBEAT_PATH = "/tmp/reviews-worker-heartbeat"


def build_pending(settings: Settings) -> PendingStore:
    """Registro de ingesta: que artefactos han llegado por review.

    Con Redis configurado se devuelve siempre el store de Redis, aunque ahora
    no responda: un fallo tiene que subir, no quedar en una memoria de proceso
    que nadie más ve. Sin `redis_url` (tests) el registro es en memoria y no
    se cachea entre llamadas.
    """
    tools = expected_tools(settings)
    if settings.redis_url.strip():
        return RedisPendingStore(
            url=settings.redis_url,
            expected_tools=tools,
            ttl_ready_s=settings.ingest_ttl_ready_s,
            ttl_pending_s=settings.ingest_ttl_pending_s,
        )
    return InMemoryPendingStore(expected_tools=tools)


def build_queue(settings: Settings) -> ReviewQueue:
    queue = RedisReviewQueue(url=settings.redis_url)
    if queue.available():
        return queue
    logger.warning("Redis no disponible en worker; cola en memoria (solo util en tests)")
    return InMemoryReviewQueue()


def build_fix_queue(settings: Settings) -> FixQueue:
    """Cola de waves de fix (E7): la consume el worker de fixes, no este."""
    from agent_review.queue import InMemoryFixQueue, RedisFixQueue

    queue = RedisFixQueue(url=settings.redis_url)
    if queue.available():
        return queue
    logger.warning("Redis no disponible en worker; cola de fixes en memoria")
    return InMemoryFixQueue()


def build_paused(
    settings: Settings, *, decision_ttl_s: Callable[[], float] | None = None
) -> PausedStore:
    """Inbox de reviews pausadas: lo escribe el worker al pausar, lo lee el canal.

    `decision_ttl_s` lee el TTL publicado en cada pausa (dial, 040 D9). Sin él,
    el de `settings`.
    """
    ttl: Callable[[], float] | float = (
        decision_ttl_s if decision_ttl_s is not None else settings.decision_ttl_s
    )
    store = RedisPausedStore(url=settings.redis_url, ttl_s=ttl)
    if store.available():
        return store
    logger.warning("Redis no disponible en worker; inbox de pausas en memoria")
    return InMemoryPausedStore(ttl_s=ttl)


def validate_tooling_template(settings: Settings) -> None:
    """Valida la plantilla del artefacto en el arranque, no en la primera review.

    La ruta la publica el CI "por convencion": si la plantilla es irresoluble o
    incompatible con los placeholders, conviene fallar al arrancar (D2) en vez de
    descubrirlo cuando el primer PR necesita leer su salida.
    """
    validate_tooling_template_source(
        template=settings.tooling_output_template, root=settings.tooling_output_root
    )


def validate_models(registry: ModelRegistry) -> None:
    """Contrasta los modelos de los diales contra el catálogo del proveedor.

    Un dial con typo o un modelo retirado se descubre aquí, no en la primera
    review. Sin ningún dial con modelo no hay nada que sondear. Una credencial
    rechazada (401/403) solo avisa (037 AR11): el mismo worker sirve al motor
    `claude`. Un proveedor inalcanzable no bloquea el arranque.
    """
    if not registry.roles:
        logger.info("Sin modelos en los diales; no sondeo el registro")
        return
    problems = registry.probe()
    if not problems:
        return
    # Solo es fatal lo que no depende de la red (un modelo que el proveedor no
    # lista, una credencial rechazada); lo decide `probe` en `Problem.fatal`. Un
    # proveedor que no responde se registra como aviso.
    unresolved = [p for p in problems if p.fatal]
    if unresolved:
        raise RuntimeError("Registro de modelos invalido: " + "; ".join(str(p) for p in unresolved))
    for problem in problems:
        logger.warning("Registro de modelos: %s", problem)


def build_registry(settings: Settings, *, gated: bool = True) -> ModelRegistry:
    """Registro de modelos de unos `Settings` (dial `models_registry`, 040 D7).

    El bucle no lo usa directamente: pide el registro a `RegistryProvider`, que lo
    rehace cuando cambia lo publicado. Con `gated=False` no mira el interruptor
    `llm_reviewer_enabled`, que es un dial y se aplica en cada review (040 D9).
    """
    registry = ModelRegistry.from_settings(settings, gated=gated)
    if registry.config.models:
        logger.info(
            "Modelos por rol: %s",
            ", ".join(f"{role}={model}" for role, model in sorted(registry.roles.items()))
            or "sin modelo en los diales",
        )
    return registry


def build_budget(
    settings: Settings,
    *,
    key_prefix: str | None = None,
    total: int | None = None,
    client: Any = None,
) -> BudgetPort:
    """Contador de presupuesto por review (017 B2/B6).

    Con URL de Redis configurada se usa el adaptador atomico; sin ella (o sin Redis),
    el contador en memoria. El fix y el verificador usan una clave distinta de la
    review (B11, 073 D1), asi que el prefijo y el total son parametros: sin `total`
    manda `llm_budget_tokens_per_pr`.
    """
    from agent_review.adapters.budget_memory import InMemoryBudget
    from agent_review.adapters.budget_redis import KEY_PREFIX, RedisBudget

    total = settings.llm_budget_tokens_per_pr if total is None else total
    if not settings.redis_url.strip():
        return InMemoryBudget(total)
    return RedisBudget(
        url=settings.redis_url,
        total=total,
        key_prefix=key_prefix or KEY_PREFIX,
        client=client,
    )


def llm_roles(settings: Settings, registry: ModelRegistry) -> list[str]:
    """Roles LLM que de verdad van a revisar: los que tienen modelo bindeado."""
    return [role for role in LLM_REVIEW_ROLES if registry.port_for(role) is not None]


def build_reviewers(
    settings: Settings,
    *,
    tooling_source: ToolingOutputSource | None = None,
    registry: ModelRegistry | None = None,
    budget: BudgetPort | None = None,
    vcs: VcsPort | None = None,
    degraded: bool = False,
) -> list[ReviewerPort]:
    """Personas a partir del perfil del repo y de la configuracion.

    Fase 1: la persona estatica arranca por defecto; las personas LLM son opt-in
    para no gastar tokens hasta validar el publish E2E. Cada persona LLM usa el
    modelo que su **rol** tenga bindeado en el registro: `correctness` y `security`
    pueden correr en modelos distintos. Si el CI dejó la salida de la herramienta
    estática, entra en la review. Si no está, esa persona no participa: empezar
    no la exige. El worker no ejecuta PHPStan.

    Cada persona LLM recibe el presupuesto **compartido** y su tope blando: el total
    repartido con holgura (el doble del reparto justo) acota lo que una persona con
    prompt grande se comeria del comun (017 B10).

    Roles en `REVIEW_TOOLS_ROLES` (014) reciben `reader_factory` y topes del bucle;
    el resto sigue con una llamada por lote (008).
    """
    reviewers: list[ReviewerPort] = []
    profile = load_profile(settings)
    checks = profile.get("checks", {}) or {}
    if isinstance(checks, dict) and checks.get("typecheck"):
        source = tooling_source or FileToolingOutputSource(
            template=settings.tooling_output_template
        )
        # La pasada degradada se encola **porque** el artefacto no llegó: que la
        # persona estatica no encuentre nada ahí es una fuente sin cubrir, no una
        # review limpia. Sin esto, `complete` da `True` y el PR se publica como si
        # PHPStan hubiera pasado.
        reviewers.append(ToolingReviewer(source=source, required=degraded))

    registry = registry if registry is not None else build_registry(settings)
    roles = llm_roles(settings, registry)
    budget = budget if budget is not None else build_budget(settings)
    # B10: «el primero que llega» sobre el contador comun, con un tope blando por
    # persona de `2 * total / N`. Sin él, una persona con un prompt grande se lleva
    # todo el presupuesto y las demas no revisan.
    limit = 2 * settings.llm_budget_tokens_per_pr // len(roles) if roles else None
    reasoning_sink = build_reasoning_sink(settings) if roles else None
    # Solo los roles que van a correr: sin uno que lea, no se monta el VCS (ni se
    # comprueba twg) para nada.
    tools_roles = frozenset(settings.review_tools_roles_list) & frozenset(roles)
    tools_vcs = (vcs or build_vcs(settings)) if tools_roles else None
    denylist = context_denylist(profile) if tools_roles else ()
    tool_limits = (
        ContextLimits(
            max_turns=settings.review_tools_max_turns,
            max_calls=settings.review_tools_max_calls,
            max_bytes=settings.review_tools_max_bytes,
            calls_per_turn=settings.review_tools_calls_per_turn,
        )
        if tools_roles
        else None
    )
    tool_options = ReviewToolsOptions(
        grep_mode=settings.review_tools_grep_mode,
        read_outline=settings.review_tools_read_outline,
        read_state=settings.review_tools_read_state,
        truncation_notice=settings.review_tools_truncation_notice,
        strict_calls=settings.review_tools_strict_calls,
        io_cache=settings.review_tools_io_cache,
        precache_context=settings.review_tools_precache_context,
    )
    for role in roles:
        llm = registry.port_for(role)
        if llm is None:
            continue
        reader_factory = None
        limits = None
        if role in tools_roles and tools_vcs is not None and tool_limits is not None:
            # Cierra sobre settings/vcs/denylist; el diff llega en review() (014 RH8).
            def open_reader(
                repo: str,
                head_sha: str,
                base_sha: str,
                diff: str,
                *,
                _vcs: VcsPort = tools_vcs,
                _denylist: tuple[str, ...] = denylist,
            ) -> ContextReaderPort:
                return build_reader_factory(settings, vcs=_vcs, diff=diff, denylist=_denylist)(
                    repo, head_sha, base_sha
                )

            reader_factory = open_reader
            limits = tool_limits
        prompts = role_body(settings.node_prompts, role)
        reviewers.append(
            LlmReviewer(
                llm=llm,
                name=role,
                max_findings=settings.llm_max_findings,
                guide=prompts["guide"],
                budget=budget,
                budget_limit=limit,
                budget_total=settings.llm_budget_tokens_per_pr,
                batch_max_chars=settings.llm_batch_max_chars,
                context_max_chars=settings.llm_context_max_chars,
                reasoning_sink=reasoning_sink,
                batch_retries=settings.llm_batch_retries,
                reader_factory=reader_factory,
                tool_limits=limits,
                tool_options=tool_options,
                notebook_chars=settings.review_tools_notebook_chars,
                diff_page_chars=settings.review_tools_diff_page_chars,
                diff_pages_per_batch=settings.review_tools_diff_pages_per_batch,
                diff_pages_per_review=settings.review_tools_diff_pages_per_review,
            )
        )

    if not reviewers:
        return [NullReviewer("null")]
    return reviewers


def build_chat(settings: Settings) -> ChatPort | None:
    """Canal de chat: egress por outbox (C10). Sin canal declarado, no hay canal.

    El worker no conoce el transporte: encola el aviso en `reviews:notices` y el
    bot de Teams lo publica. La outbox es **siempre** la de Redis, aunque Redis no
    responda al arrancar: el adaptador registra y descarta cada aviso que no puede
    encolar (asimetria aceptada, D6; el respaldo real es el CLI, C9), y en cuanto
    Redis vuelve los avisos fluyen. Una outbox en memoria aqui los perderia todos
    hasta reiniciar el worker, porque nadie la consume.
    """
    if not settings.teams_enabled:
        return None
    outbox = RedisChatOutbox(url=settings.redis_url, key=settings.teams_notices_key)
    if not outbox.available():
        logger.warning("Redis no disponible al arrancar; los avisos se perderan hasta que vuelva")
    return OutboxChatAdapter(outbox=outbox)


def build_teams_chat(settings: Settings) -> ChatPort | None:
    """Canal de Teams del worker si el despliegue trae sus secretos (040 D9).

    Montarlo no lo enciende: `teams_enabled` es un dial y el bucle pasa este canal
    a cada job solo si lo publicado lo enciende.
    """
    if not integration_present(settings, "teams_enabled"):
        return None
    return build_chat(settings.model_copy(update={"teams_enabled": True}))


def build_progress(settings: Settings) -> ProgressPort:
    """Puerto de progreso del worker (019 W10): `RedisProgress` o `NullProgress`.

    Con `progress_enabled` el worker anota en Redis el nodo en curso de cada review;
    sin el (o sin Redis configurado), `NullProgress`: la envoltura de nodo queda en
    su sitio pero no toca nada. Es la misma elección por configuración que `build_chat`.
    """
    from agent_review.adapters.progress_null import NullProgress
    from agent_review.adapters.progress_redis import RedisProgress

    if not settings.progress_enabled or not settings.redis_url.strip():
        return NullProgress()
    return RedisProgress(
        url=settings.redis_url,
        ttl_s=settings.progress_ttl_s,
        key_prefix=settings.progress_key,
    )


def build_reasoning_sink(settings: Settings) -> ReasoningSink | None:
    """Destino del razonamiento de los revisores (021 R4), o `None` si no se pide.

    Sin `reasoning_stream_enabled` (o sin Redis) no hay sink: el revisor no escucha
    al modelo y la review es la de siempre (R7).
    """
    if not settings.reasoning_stream_enabled or not settings.redis_url.strip():
        return None
    from agent_review.adapters.reasoning_redis import RedisReasoningSink

    return RedisReasoningSink(
        url=settings.redis_url,
        ttl_s=settings.reasoning_ttl_s,
        max_bytes=settings.reasoning_max_bytes,
    )


def build_history(
    settings: Settings, *, retention_days: Callable[[], float] | None = None
) -> ReviewHistory | None:
    """Histórico de reviews terminadas para el panel (021 R9), o `None` sin Redis.

    `retention_days` lee la retención publicada en cada escritura (dial, 040 D9).
    """
    if not settings.redis_url.strip():
        return None
    from agent_review.history_store import RedisReviewHistory

    return RedisReviewHistory(
        url=settings.redis_url,
        retention_days=(
            retention_days if retention_days is not None else settings.checkpoint_retention_days
        ),
    )


def build_meta_store(settings: Settings) -> ReviewMetaStore:
    """Almacén de metadatos de review (título del PR, etc.)."""
    if not settings.redis_url.strip():
        return InMemoryReviewMetaStore()
    return RedisReviewMetaStore(url=settings.redis_url)


def node_retry_policy(settings: Settings) -> RetryPolicy:
    """Politica de reintento de nodo segun configuracion.

    El default vive en el grafo (`default_retry_policy`), pero el worker la
    parametriza para poder subir/bajar los intentos sin tocar codigo y para
    desactivarla (`node_retry_max_attempts=1`) en escenarios de diagnostico.
    Se desactiva con `max_attempts=1` y no con `None`: `build_graph` lee `None`
    como "usa el default" y volveria a reintentar 3 veces.
    """
    return RetryPolicy(
        max_attempts=max(1, settings.node_retry_max_attempts),
        initial_interval=settings.node_retry_initial_interval_s,
        backoff_factor=settings.node_retry_backoff_factor,
        max_interval=settings.node_retry_max_interval_s,
        retry_on=is_transient,
    )


def build_vcs(settings: Settings) -> VcsPort:
    """Adaptador del proveedor de VCS activo (`VCS_PROVIDER`).

    El grafo solo conoce el `VcsPort`; este es el unico punto que sabe si detras
    hay Bitbucket (CLI `twg`) o GitHub (API REST).
    """
    if settings.vcs_provider == "github":
        if is_missing(settings.github_token):
            # Falla ruidoso en el arranque: descubrirlo en la primera review
            # pareceria un fallo del PR revisado.
            raise RuntimeError(
                "VCS_PROVIDER=github requiere GITHUB_TOKEN; sin el no hay diff ni comentarios."
            )
        logger.info("Adaptador VCS: GitHub (%s/%s)", settings.github_owner, settings.github_repo)
        return GithubVcsAdapter(
            owner=settings.github_owner,
            repo=settings.github_repo,
            token=settings.github_token,
            api_url=settings.github_api_url,
            timeout_s=settings.twg_timeout_s,
        )
    # A2: fallar ruidoso en el arranque si twg no esta, en vez de descubrirlo al
    # procesar la primera review (que pareceria un fallo del PR revisado).
    version = check_twg(settings.twg_bin, timeout_s=settings.twg_timeout_s)
    logger.info("Adaptador VCS: twg %s", version)
    return TwgVcsAdapter(
        workspace=settings.bitbucket_workspace,
        repo=settings.bitbucket_repo,
        twg_bin=settings.twg_bin,
        timeout_s=settings.twg_timeout_s,
        token_file=settings.twg_bbc_token_file,
    )


def build_fixer(
    settings: Settings,
    *,
    registry: ModelRegistry | None = None,
    budget: BudgetPort | None = None,
) -> FixerPort | None:
    """Fixer LLM si el rol `fixer` tiene modelo. Sin el, el nodo `fix` marca
    `NOT_VERIFIABLE` (no se puede proponer parche) en vez de fingir un fix.

    Usa **su propio** binding: el modelo que propone el parche no tiene por que
    ser el que revisa el diff (uno puede querer `json_schema` estricto aqui). El
    presupuesto es el **del fix** (clave distinta de la review, 017 B11).
    """
    registry = registry if registry is not None else build_registry(settings)
    llm = registry.port_for("fixer")
    if llm is None:
        return None
    from agent_review.adapters.budget_memory import InMemoryBudget
    from agent_review.adapters.budget_redis import FIX_KEY_PREFIX

    budget = budget if budget is not None else build_budget(settings, key_prefix=FIX_KEY_PREFIX)
    if budget is None:
        budget = InMemoryBudget(settings.llm_budget_tokens_per_pr)
    prompts = role_body(settings.node_prompts, "fixer")
    return LlmFixer(
        llm=llm,
        budget=budget,
        max_fix_lines=settings.max_fix_lines,
        system=prompts["system"],
        instructions=prompts["instructions"],
        window_lines=settings.fixer_window_lines,
    )


def build_verifier(
    settings: Settings,
    *,
    registry: ModelRegistry | None = None,
    vcs: VcsPort | None = None,
    budget: BudgetPort | None = None,
    budget_client: Any = None,
) -> VerifierPort | None:
    """Verificador adversarial L2 si el rol `verifier` tiene modelo (009 VF8).

    Sin binding el nodo `verify` es paso directo. Con el, abre un lector de
    contexto por review (`build_reader_factory`, 016) y gasta de **su propio**
    contador (`budget:verify`, 073 D1): no el de la review ni el del fix. Sin
    `budget` explícito se construye con `verifier_budget_tokens` y el cliente
    compartido (`budget_client`, el mismo de la review). Los topes del bucle
    salen de Settings (VF7).
    """
    registry = registry if registry is not None else build_registry(settings)
    llm = registry.port_for("verifier")
    if llm is None:
        return None
    vcs = vcs or build_vcs(settings)
    denylist = context_denylist(load_profile(settings))

    def open_reader(repo: str, head_sha: str, base_sha: str, diff: str) -> ContextReaderPort:
        return build_reader_factory(settings, vcs=vcs, diff=diff, denylist=denylist)(
            repo, head_sha, base_sha
        )

    if budget is None:
        from agent_review.adapters.budget_redis import VERIFY_KEY_PREFIX

        budget = build_budget(
            settings,
            key_prefix=VERIFY_KEY_PREFIX,
            total=settings.verifier_budget_tokens,
            client=budget_client,
        )
    prompts = role_body(settings.node_prompts, "verifier")
    return LlmVerifier(
        llm,
        open_reader=open_reader,
        system=prompts["system"],
        instructions=prompts["instructions"],
        limits=ContextLimits(
            max_calls=settings.verifier_max_tool_calls,
            max_bytes=settings.verifier_max_context_bytes,
        ),
        budget=budget,
    )


def build_delivery(settings: Settings) -> DeliveryFormatter:
    """Formato de entrega del parche verificado (E6). `diff` hasta que R1 confirme
    que Bitbucket aplica `suggestion`."""
    if settings.fix_delivery.strip().lower() == "suggestion":
        return SuggestionFormatter()
    return DiffFormatter()


# Distingue «no me pasaron la cancelación» de «este proceso no tiene».
_MISSING: Any = object()


def _git_diff_reader(settings: Settings) -> Callable[[str, str, str, str], str | None] | None:
    """`git diff` en el clon de lectura, o `None` si no hay runner."""
    url = settings.sandbox_runner_url.strip()
    if not url:
        return None
    denylist = context_denylist(load_profile(settings))
    token = settings.sandbox_runner_token.strip()

    def read(repo: str, head: str, base: str, merge_base: str) -> str | None:
        import httpx

        from agent_review.errors import TransientError

        headers = {"Authorization": f"Bearer {token}"} if token else {}
        payload: dict[str, object] = {
            "repo": repo,
            "head_sha": head,
            "base_sha": base,
            "denylist": list(denylist),
        }
        timeout = settings.twg_timeout_s * 2 + 5
        try:
            with httpx.Client(timeout=timeout) as client:
                opened = client.post(f"{url.rstrip('/')}/workspaces", json=payload, headers=headers)
                if opened.status_code >= 500:
                    raise TransientError(f"el runner no abrió el clon ({opened.status_code})")
                if opened.status_code >= 400:
                    return None
                workspace_id = str(opened.json().get("workspace_id") or "")
                if not workspace_id:
                    return None
                response = client.get(
                    f"{url.rstrip('/')}/workspaces/{workspace_id}/diff",
                    params={"base": merge_base, "head": head},
                    headers=headers,
                )
        except httpx.HTTPError as exc:
            raise TransientError(f"el runner no respondió: {exc}") from exc
        if response.status_code >= 500:
            raise TransientError(f"el runner no dio el diff ({response.status_code})")
        if response.status_code >= 400:
            return None
        # Un 200 con cuerpo vacío es un diff, no «esta fuente no sirve»:
        # si no, un clon que vetó todas las rutas cae a los parches sin denylist.
        content = response.json().get("content")
        return content if isinstance(content, str) else ""

    return read


def _group_store(settings: Settings) -> GroupReviewStore | None:
    url = settings.database_url.strip()
    if not url:
        return None
    from agent_review.group_review_store import PostgresGroupReviewStore

    return PostgresGroupReviewStore(url)


def build_runtime(
    settings: Settings,
    *,
    vcs: VcsPort | None = None,
    chat: ChatPort | None = None,
    reviewers: list[ReviewerPort] | None = None,
    policy: PolicyEngine | None = None,
    checkpointer: BaseCheckpointSaver[Any] | None = None,
    fixer: FixerPort | None = None,
    verifier: VerifierPort | None = None,
    progress: ProgressPort | None = None,
    registry: ModelRegistry | None = None,
    cancellation: Any = _MISSING,
    budget_client: Any = None,
    probe_models: bool = True,
    degraded: bool = False,
    cli_model: str | None = None,
) -> Any:
    if settings.review_engine == "claude":
        return _build_claude_runtime(
            settings,
            vcs=vcs,
            chat=chat,
            checkpointer=checkpointer,
            progress=progress,
            cli_model=cli_model,
        )
    validate_tooling_template(settings)
    vcs = vcs or build_vcs(settings)
    # Sin URL de Teams no hay canal: no se construye un adaptador que no publica.
    if chat is None:
        chat = build_chat(settings)
    registry = registry if registry is not None else build_registry(settings)
    # Un unico contador de review para todo el fan-out (017 B1/B10); su tope viaja
    # al grafo para poder derivar el saldo del `ReviewOutcome` sin consultar al
    # puerto durante el `replay`. L2 (009) comparte el mismo contador.
    review_budget = build_budget(settings, client=budget_client)
    if reviewers is None:
        reviewers = build_reviewers(
            settings, registry=registry, budget=review_budget, vcs=vcs, degraded=degraded
        )
    if probe_models:
        validate_models(registry)
    policy = policy or load_policy(settings.autonomy_policy, max_autonomy=settings.max_autonomy)
    saver = checkpointer or build_checkpointer(
        settings.database_url, required=is_production(settings)
    )
    progress = progress if progress is not None else build_progress(settings)
    # La cancelacion (019 W4) viaja como el progreso: `build_graph` no conoce Redis,
    # asi que el composition root le pasa el chequeo ya construido. Sin Redis,
    # `build_cancellation` es `None` y la frontera no consulta nada (W2).
    # Un montaje por review reutiliza la del proceso (`cancellation` ya resuelto).
    if cancellation is _MISSING:
        cancellation = build_cancellation(settings)
    if verifier is None:
        verifier = build_verifier(settings, registry=registry, vcs=vcs, budget_client=budget_client)
    graph = build_graph(
        vcs=vcs,
        reviewers=reviewers,
        policy=policy,
        chat=chat,
        fixer=fixer if fixer is not None else build_fixer(settings, registry=registry),
        verifier=verifier,
        delivery=build_delivery(settings),
        fix_recipes=fix_recipes(settings),
        scope_ignore=settings.scope_ignore,
        scope_classes=scope_classes(load_profile(settings)),
        context_doc_paths=context_doc_paths(context_docs(load_profile(settings))),
        context_docs=context_docs(load_profile(settings)),
        scope_surfaces=scope_surfaces(load_profile(settings)),
        retry_policy=node_retry_policy(settings),
        verification_enabled=verification_enabled(settings),
        budget_total=settings.llm_budget_tokens_per_pr,
        progress=progress,
        cancel=cancellation.is_cancelled if cancellation is not None else None,
        verifier_max_findings=settings.verifier_max_findings,
        verifier_max_concurrent=settings.verifier_max_concurrent,
        verifier_require_verified_for=settings.verifier_require_verified_for_list,
        orchestrator=registry.port_for("orchestrator"),
        list_solutions=(
            _solutions_reader(settings, vcs)
            if registry.port_for("orchestrator") is not None
            else None
        ),
        diff_strategy=settings.llm_diff_strategy,
        batch_max_chars=settings.llm_batch_max_chars,
        moved_min_lines=settings.scope_moved_min_lines,
        group_max_batches=settings.scope_group_max_batches,
        map_max_chars=settings.scope_map_max_chars,
        large_review_max_chars=settings.large_review_max_chars,
        diff_pages_per_review=settings.review_tools_diff_pages_per_review,
        git_diff=_git_diff_reader(settings),
        diff_denylist=context_denylist(load_profile(settings)),
        group_store=_group_store(settings),
        seams_llm=registry.port_for("seams"),
        seams_model=registry.model_for("seams") or "",
        role_models={role: registry.model_for(role) or "" for role in registry.roles},
    )
    from agent_review.llm_limit import limiter

    limiter.set_limit(settings.llm_max_concurrent_calls)
    return graph.compile(checkpointer=saver)


class _SolutionSource:
    """Lista `docs/solutions/` en head y lee el cuerpo de una coincidencia."""

    def __init__(self, settings: Settings, vcs: VcsPort) -> None:
        self._settings = settings
        self._vcs = vcs
        self._denylist = context_denylist(load_profile(settings))

    def _reader(self, repo: str, head_sha: str, base_sha: str, diff: str) -> ContextReaderPort:
        return build_reader_factory(
            self._settings, vcs=self._vcs, diff=diff, denylist=self._denylist
        )(repo, head_sha, base_sha)

    def __call__(self, repo: str, head_sha: str, base_sha: str, diff: str) -> list[str]:
        try:
            result = self._reader(repo, head_sha, base_sha, diff).list_dir(
                "docs/solutions", depth=3
            )
        except Exception as exc:
            if is_transient(exc):
                raise
            return []
        return [item for item in result.items if item]

    def read(self, repo: str, head_sha: str, base_sha: str, diff: str, path: str) -> str | None:
        try:
            result = self._reader(repo, head_sha, base_sha, diff).read_file(path, ref="head")
        except Exception as exc:
            if is_transient(exc):
                raise
            return None
        if result is None or not result.content.strip():
            return None
        return result.content


def _solutions_reader(settings: Settings, vcs: VcsPort) -> _SolutionSource:
    """Lista `docs/solutions/` en head. Sin runner o sin directorio, no hay coincidencia."""
    return _SolutionSource(settings, vcs)


def _build_claude_runtime(
    settings: Settings,
    *,
    vcs: VcsPort | None,
    chat: ChatPort | None,
    checkpointer: BaseCheckpointSaver[Any] | None,
    progress: ProgressPort | None,
    cli_model: str | None = None,
) -> Any:
    """Compila el grafo claude. No construye personas LLM, verificador ni politica.

    De la politica solo lee el tope de inline (`guards.max_inline_comments`, 076).

    `reviewers`, `fixer` y `verifier` de `build_runtime` no aplican: un doble
    inyectado por esa via no se llama. No entra la persona estática: phpstan y
    el resto de artefactos del CI son del motor `llm`. Aquí revisa el CLI.
    """
    validate_tooling_template(settings)
    vcs = vcs or build_vcs(settings)
    if chat is None:
        chat = build_chat(settings)
    saver = checkpointer or build_checkpointer(
        settings.database_url, required=is_production(settings)
    )
    progress = progress if progress is not None else build_progress(settings)
    cancellation = build_cancellation(settings)
    profile = load_profile(settings)
    reviewers: list[ReviewerPort] = [
        # Lee el artefacto del modelo del CLI de esta review (036).
        ClaudeArtifactReviewer(
            ClaudeArtifactStore(root=settings.claude_artifact_root), model=cli_model
        )
    ]
    graph = build_claude_graph(
        vcs=vcs,
        reviewers=reviewers,
        chat=chat,
        scope_ignore=settings.scope_ignore,
        scope_classes=scope_classes(profile),
        retry_policy=node_retry_policy(settings),
        progress=progress,
        cancel=cancellation.is_cancelled if cancellation is not None else None,
        # 076 D6: el sello no usa la politica, pero el tope de inline es el suyo.
        max_inline=max_inline_of(
            load_policy(settings.autonomy_policy, max_autonomy=settings.max_autonomy)
        ),
    )
    return graph.compile(checkpointer=saver)


def verification_enabled(settings: Settings) -> bool:
    """¿Hay quien verifique un parche? `SANDBOX_ENABLED` y la URL del runner.

    Sin ellas el worker de fixes no podria resolver la wave: el fix se marca
    `NOT_VERIFIABLE` al despacharlo en vez de pausar la review hasta el TTL.
    """
    return settings.sandbox_enabled and bool(settings.sandbox_runner_url.strip())


def build_claude_runner(settings: Settings) -> HttpClaudeRunner:
    """Cliente del servicio. El worker no lanza el binario."""
    url = settings.claude_runner_url.strip()
    if not url:
        raise PermanentError("REVIEW_ENGINE=claude necesita CLAUDE_RUNNER_URL")
    return HttpClaudeRunner(
        url=url,
        token=settings.claude_runner_token,
        timeout_s=settings.claude_timeout_s,
    )


def ensure_claude_artifact(
    request: ReviewRequest,
    *,
    runner: ClaudeRunner,
    store: ClaudeArtifactStore,
    note: Callable[[str], None] | None = None,
    progress: ProgressPort | None = None,
    max_turns: int | None = None,
    timeout_s: float | None = None,
    model: str | None = None,
    instructions: str | None = None,
) -> None:
    """Una llamada al CLI por `head_sha`, antes del grafo.

    Artefacto ya válido: no se vuelve a llamar. Stdout inválido o proceso
    caído: no se guarda y se relanza para que el job se reintente. El cupo
    no se reintenta. El grafo no se arranca aquí. El artefacto es de `model`:
    otro modelo en el mismo commit vuelve a llamar al CLI.
    """
    path = store.path_for(
        repo=request.repo, pr_id=request.pr_id, head_sha=request.head_sha, model=model
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    # Dos workers no lanzan el CLI a la vez por el mismo `head_sha`.
    with path.with_suffix(".lock").open("a") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        loaded = store.load(
            repo=request.repo, pr_id=request.pr_id, head_sha=request.head_sha, model=model
        )
        short = request.head_sha[:12]
        if loaded is not None and store.prompt_matches(
            instructions,
            repo=request.repo,
            pr_id=request.pr_id,
            head_sha=request.head_sha,
            model=model,
        ):
            _say(note, f"Claude: artefacto ya válido para {short}. No se llama al CLI.")
            return
        _say(note, f"Claude: empieza el CLI para {short} con {model or 'el modelo del runner'}.")
        # El grafo aún no existe: sin esta marca la review sale de la cola y
        # no entra en «En vuelo» hasta el primer nodo.
        start_progress(progress, request.review_key, "claude")
        started = time.monotonic()
        try:
            call: dict[str, str] = {}
            if instructions:
                call["instructions"] = instructions
            stdout = runner.run(
                repo=request.repo,
                pr_id=request.pr_id,
                head_sha=request.head_sha,
                base_sha=request.base_sha,
                max_turns=max_turns,
                timeout_s=timeout_s,
                model=model,
                **call,
            )
        finally:
            finish_progress(progress, request.review_key, "claude")
        elapsed = time.monotonic() - started
        _say(note, f"Claude: el CLI terminó en {elapsed:.0f}s.")
        try:
            adapted = adapt_agent_mode(stdout)
        except AgentModeRejected as exc:
            if exc.reasons:
                _say(note, _discarded_line(exc.reasons))
            raise ClaudeInvalidOutput(
                f"stdout de claude no es una review terminada para {request.review_key}: {exc}"
            ) from exc
        if adapted.reasons:
            _say(note, _discarded_line(adapted.reasons))
        # Antes que el artefacto: si existe el artefacto, existen sus descartes.
        store.save_discarded(
            list(adapted.rejected),
            repo=request.repo,
            pr_id=request.pr_id,
            head_sha=request.head_sha,
            model=model,
        )
        body = json.dumps(
            [item.model_dump(mode="json") for item in adapted.findings],
            ensure_ascii=False,
        )
        if not store.save(
            body, repo=request.repo, pr_id=request.pr_id, head_sha=request.head_sha, model=model
        ):
            raise ClaudeInvalidOutput(
                f"stdout de claude no es una lista de hallazgos para {request.review_key}"
            )
        store.save_prompt(
            instructions,
            repo=request.repo,
            pr_id=request.pr_id,
            head_sha=request.head_sha,
            model=model,
        )


def _discarded_line(reasons: tuple[str, ...]) -> str:
    """Cuántos y por qué, para no tener que abrir el contenedor del runner."""
    shown = "; ".join(reason[:200] for reason in reasons[:3])
    more = f"; y {len(reasons) - 3} más" if len(reasons) > 3 else ""
    return f"Claude: se descartaron {len(reasons)} hallazgos ({shown}{more})."


def process_request(
    graph: ReviewGraph,
    request: ReviewRequest,
    *,
    paused: PausedStore | None = None,
    chat: ChatPort | None = None,
    vcs: VcsPort | None = None,
    fix_queue: FixQueue | None = None,
    fix_ttl_s: float | None = None,
    claude_runner: ClaudeRunner | None = None,
    claude_store: ClaudeArtifactStore | None = None,
    dial_snapshot: Mapping[str, object] | None = None,
    note: Callable[[str], None] | None = None,
    progress: ProgressPort | None = None,
    claude_instructions: str | None = None,
    claude_max_turns: int | None = None,
    claude_timeout_s: float | None = None,
    claude_model: str | None = None,
) -> ReviewOutcome:
    """Ejecuta la review una vez. No reencola: eso es de `run_forever`.

    Publicar y reencolar no pueden convivir en la misma pasada: `graph.invoke`
    ya corre el nodo `publish`, asi que un reencolado tras una excepcion de
    Teams duplicaria los comentarios. El reintento se decide con la excepcion.

    El grafo se invoca con `thread_id` (= `review_key`): si el mensaje se
    reentrega, el checkpointer devuelve el estado ya terminado y no se vuelve a
    publicar. Tres estados del hilo (ver docs/iniciativas/archivo/002-fase2-hitl/spec.md §4.3):

    - **Pausado** (`interrupt` pendiente): con decision -> `Command(resume=...)`;
      sin decision -> no-op (no se re-ejecuta `scope` ni las personas).
    - **Completado** (`next` vacio): no-op.
    - **A medias** (`next` no vacio, sin `interrupt`): se continua desde el ultimo
      checkpoint con `invoke(None)`. Re-invocar con input arrancaria otra pasada
      desde `START`: pagaria el LLM otra vez, acumularia `findings` (reducer
      `operator.add`) y, tras una decision humana, publicaria hallazgos nuevos que
      nadie decidio (`human_decisions` ya esta en el estado y `hitl` no pausa).

    `paused`/`chat`/`vcs` son opcionales: en los tests se ejecuta sin inbox ni
    aviso, y en produccion se pasan para registrar la pausa y avisar con el enlace
    del PR (spec §4.4).
    """
    logger.info("Procesando review %s (intento %d)", request.review_key, request.attempts + 1)
    config: RunnableConfig = {
        "configurable": {"thread_id": request.thread_id},
        # El hilo de LangSmith (079, decisión 5): LangGraph copia el del
        # checkpointer a los metadatos de sus *runs* solo si este no viene.
        "metadata": {"thread_id": tracing.langsmith_thread(request.thread_id)},
    }
    snapshot = _thread_snapshot(graph, config)
    if snapshot is not None and snapshot.interrupts:
        return _resume_paused(
            graph,
            request,
            config=config,
            paused_state=snapshot,
            dial_snapshot=dial_snapshot,
            paused=paused,
            chat=chat,
            vcs=vcs,
            fix_queue=fix_queue,
            fix_ttl_s=fix_ttl_s,
        )
    if snapshot is not None and not snapshot.next:
        finished = outcome_from_state(cast("ReviewState", snapshot.values))
        if _rerun_incomplete(finished, request):
            # Una review incompleta no es un cierre: el siguiente intento (otro
            # lanzamiento o un reintento) tiene que volver a ejecutar. Una completa
            # sigue reutilizando el hilo para no duplicar comentarios.
            logger.info(
                "Review %s termino incompleta; se borra el hilo y se vuelve a ejecutar",
                request.review_key,
            )
            saver = getattr(graph, "checkpointer", None)
            if saver is None:
                snapshot = None
            else:
                try:
                    saver.delete_thread(request.thread_id)
                except Exception:
                    logger.exception("No se pudo borrar el hilo incompleto %s", request.review_key)
                    return finished
                snapshot = None
        else:
            logger.info(
                "Review %s ya completada en su hilo; no se re-ejecuta ni re-publica",
                request.review_key,
            )
            if request.decision is not None:
                # Carrera habitual: el `expired` del TTL y la decision humana estaban
                # ambos en cola y gano el primero. No se pierde en silencio.
                logger.warning(
                    "Decision de %s sobre %s descartada: el hilo ya estaba completado",
                    request.decision.actor,
                    request.review_key,
                )
            # Si el worker murio entre el resume y la limpieza, la entrada seguiria en
            # el inbox y el barrido la reencolaria en bucle.
            _clear_paused(paused, request)
            return finished
    if snapshot is not None:
        logger.info(
            "Review %s a medias en su hilo (siguiente: %s); se continua desde el checkpoint",
            request.review_key,
            ", ".join(snapshot.next),
        )
        if dial_snapshot is not None:
            # 040 D3: el tramo nuevo corre con lo publicado ahora; la foto lo deja
            # escrito para la ficha (y conserva motor y modelos del hilo, D4).
            update_state = getattr(graph, "update_state", None)
            if update_state is not None:
                update_state(config, {"dial_snapshot": dict(dial_snapshot)})
        result = cast("ReviewState", graph.invoke(None, config=config))
    else:
        if request.decision is not None:
            # Sin hilo (podado o checkpointer en memoria reiniciado) no hay pausa que
            # reanudar: se revisa desde cero y la decision no aplica.
            logger.warning(
                "Decision de %s sobre %s descartada: no hay hilo; se revisa desde cero",
                request.decision.actor,
                request.review_key,
            )
        if claude_runner is not None and claude_store is not None:
            ensure_claude_artifact(
                request,
                runner=claude_runner,
                store=claude_store,
                note=note,
                progress=progress,
                max_turns=claude_max_turns,
                timeout_s=claude_timeout_s,
                model=claude_model,
                instructions=claude_instructions,
            )
        state: ReviewState = {"request": request, "findings": []}
        if dial_snapshot is not None:
            state["dial_snapshot"] = dict(dial_snapshot)
        result = cast("ReviewState", graph.invoke(state, config=config))
    outcome = _log_outcome(result)
    if outcome.paused:
        _on_paused(
            result,
            outcome.request,
            paused=paused,
            chat=chat,
            vcs=vcs,
            fix_queue=fix_queue,
            fix_ttl_s=fix_ttl_s,
        )
    else:
        # Un resume que fallo y se completa en el reintento (rama a medias) tambien
        # debe salir del inbox.
        _clear_paused(paused, request)
    return outcome


def _rerun_incomplete(outcome: ReviewOutcome, request: ReviewRequest) -> bool:
    """Una review que no cubrió lo declarado se puede volver a lanzar.

    Una completa no: repetir la misma ejecución reutiliza el hilo. Una reanudación
    (decisión o fix) tampoco borra el hilo para empezar de cero.
    """
    if outcome.complete or outcome.paused:
        return False
    return request.decision is None and request.fix_resolution is None


def _resume_paused(
    graph: ReviewGraph,
    request: ReviewRequest,
    *,
    config: RunnableConfig,
    paused_state: Any,
    dial_snapshot: Mapping[str, object] | None = None,
    paused: PausedStore | None = None,
    chat: ChatPort | None = None,
    vcs: VcsPort | None = None,
    fix_queue: FixQueue | None = None,
    fix_ttl_s: float | None = None,
) -> ReviewOutcome:
    """Reanuda un hilo pausado, despachando por tipo de pausa (F17).

    ``human``: reanuda con la decision; sin ella, no repite el trabajo.
    ``fix``: reanuda con la wave resuelta por el worker de fixes; sin ella, no-op
    (la reentrega no relanza la verificacion).

    Sin carga, solo comprueba que la pausa siga en el inbox: si el registro se
    perdio (Redis caido al pausar, el job se reencolo), lo repone y, si es de fix,
    re-encola la wave. Sin esa entrada nadie la ve ni el TTL la vence nunca.
    """
    state = cast("ReviewState", paused_state.values)
    human, fix = build_pause(state)
    if fix is not None:
        return _resume_fix_pause(
            graph,
            request,
            config=config,
            paused_state=paused_state,
            state=state,
            fix=fix,
            dial_snapshot=dial_snapshot,
            paused=paused,
            chat=chat,
            vcs=vcs,
            fix_queue=fix_queue,
            fix_ttl_s=fix_ttl_s,
        )
    if request.decision is None:
        logger.info(
            "Review %s esta pausada esperando decision; la reentrega no la re-ejecuta",
            request.review_key,
        )
        _ensure_registered(paused_state, paused=paused, chat=chat, vcs=vcs)
        return outcome_from_state(state, paused=True)
    del human  # la carga humana ya viene validada en `request.decision`
    result = cast(
        "ReviewState", graph.invoke(_resume_command(request.decision, dial_snapshot), config=config)
    )
    logger.info(
        "Review %s reanudada con decision de %s", request.review_key, request.decision.actor
    )
    return _finish_resume(
        result, request, paused=paused, chat=chat, vcs=vcs, fix_queue=fix_queue, fix_ttl_s=fix_ttl_s
    )


def _resume_command(resume: object, dial_snapshot: Mapping[str, object] | None) -> Command[Any]:
    """`Command` que reanuda una pausa y, con foto, escribe el tramo nuevo (040 D3).

    La foto viaja en el mismo `Command` (`update`) y no con `update_state`: un
    `update_state` sobre un hilo pausado crea otro checkpoint y la pausa
    pendiente dejaría de estar ligada a él.
    """
    if dial_snapshot is None:
        return Command(resume=resume)
    return Command(resume=resume, update={"dial_snapshot": dict(dial_snapshot)})


def _resume_fix_pause(
    graph: ReviewGraph,
    request: ReviewRequest,
    *,
    config: RunnableConfig,
    paused_state: Any,
    state: ReviewState,
    fix: FixWaitRequest,
    paused: PausedStore | None,
    chat: ChatPort | None,
    vcs: VcsPort | None,
    fix_queue: FixQueue | None,
    fix_ttl_s: float | None = None,
    dial_snapshot: Mapping[str, object] | None = None,
) -> ReviewOutcome:
    """Reanuda una pausa de fix con la wave resuelta, o no-op si no la hay.

    Antes de invocar, comprueba que la wave pendiente del hilo contenga de verdad
    los `run_key` de la resolucion (R2): si el hilo ya avanzo (o la resolucion es
    de otra wave), no-op. Aplicar una resolucion que el hilo ya no espera
    corromperia el estado del fix.
    """
    if request.fix_resolution is None:
        logger.info(
            "Review %s esta pausada esperando la wave de fix; la reentrega no la re-ejecuta",
            request.review_key,
        )
        _ensure_registered(
            paused_state,
            paused=paused,
            chat=chat,
            vcs=vcs,
            fix_queue=fix_queue,
            fix_ttl_s=fix_ttl_s,
        )
        return outcome_from_state(state, paused=True)
    pending = {job.run_key for job in fix.jobs}
    if not _resolution_matches(pending, request.fix_resolution):
        logger.warning(
            "Resolucion de fix de %s no corresponde a la wave pendiente; no-op",
            request.review_key,
        )
        return outcome_from_state(state, paused=True)
    command = _resume_command(request.fix_resolution, dial_snapshot)
    result = cast("ReviewState", graph.invoke(command, config=config))
    resolved = len(request.fix_resolution.items)
    logger.info("Review %s reanudada con %d resolucion(es) de fix", request.review_key, resolved)
    return _finish_resume(
        result,
        request,
        paused=paused,
        chat=chat,
        vcs=vcs,
        fix_queue=fix_queue,
        fix_ttl_s=fix_ttl_s,
    )


def _resolution_matches(pending: set[str], resolutions: FixResolutions) -> bool:
    """¿La resolucion cubre la wave pendiente del hilo? (guarda contra R3).

    Sin `pending` (el estado no expone la wave, p. ej. un hilo ya resuelto) se
    acepta: la reanudacion la valida el propio `fix_wait` al aplicar. Con `pending`,
    debe haber al menos un `run_key` comun: una resolucion de otra wave no se aplica.
    """
    if not pending:
        return True
    return any(item.run_key in pending for item in resolutions.items)


def _finish_resume(
    result: ReviewState,
    request: ReviewRequest,
    *,
    paused: PausedStore | None,
    chat: ChatPort | None = None,
    vcs: VcsPort | None = None,
    fix_queue: FixQueue | None = None,
    fix_ttl_s: float | None = None,
) -> ReviewOutcome:
    """Cierra una reanudacion: registra la nueva pausa o limpia el inbox.

    Una reanudacion puede volver a pausar (un `hitl` con decision incompleta, o un
    `fix_wait` que pasa a esperar la wave): la pausa nueva hay que registrarla con
    su `kind` y, si es de fix, encolar su wave. Si ya no queda pausa, se limpia el
    inbox; el estado durable del hilo sigue en el checkpointer.
    """
    outcome = _log_outcome(result)
    if outcome.paused:
        _on_paused(
            result,
            request,
            paused=paused,
            chat=chat,
            vcs=vcs,
            fix_queue=fix_queue,
            fix_ttl_s=fix_ttl_s,
        )
    else:
        _clear_paused(paused, request)
    return outcome


def _clear_paused(paused: PausedStore | None, request: ReviewRequest) -> None:
    """Saca la review del inbox si la entrada es de *este* hilo.

    La comprobacion del hilo evita que una pasada degradada ya terminada (hilo
    `:partial`, ver `ReviewRequest.thread_id`) borre la pausa de la pasada completa
    de la misma ejecucion, que comparte `review_key`.
    """
    if paused is None:
        return
    entry = paused.get(request.review_key)
    if entry is not None and entry.request.thread_id == request.thread_id:
        paused.resume(request.review_key)


def _on_paused(
    result: ReviewState,
    request: ReviewRequest,
    *,
    paused: PausedStore | None,
    chat: ChatPort | None,
    vcs: VcsPort | None = None,
    fix_queue: FixQueue | None = None,
    fix_ttl_s: float | None = None,
    paused_at: datetime | None = None,
) -> None:
    """Registra la pausa en el inbox y, si es de fix, encola la wave (F17).

    Una pausa humana avisa en Teams y espera decision; una de fix registra el
    `FixWaitRequest` **sin** aviso de decision y encola la wave para el worker de
    fixes. En ambos casos la review **no** ha publicado aun sus hallazgos aqui.

    El registro es idempotente por `review_key`: una repo reposicion de una pausa
    perdida no duplica la wave en la cola (`_needs_registration` filtra antes).
    """
    human, fix = build_pause(result)
    if human is None and fix is None:
        # No deberia ocurrir: se pauso con pendientes. Se registra para no quedar mudo.
        logger.warning("Review %s pausada sin carga reconocible en el estado", request.review_key)
        return
    current = paused.get(request.review_key) if paused is not None else None
    if _superseded(current, request):
        # La pasada completa ya esta pausada: manda ella. La degradada queda
        # superada y `reconcile_paused` borra su hilo.
        logger.info(
            "Pausa degradada de %s superada por la pasada completa; no se registra",
            request.review_key,
        )
        return
    new_kind = PauseKind.FIX if fix is not None else PauseKind.HUMAN
    new_pause = fix if fix is not None else human
    # Redundante: misma pausa ya registrada (p. ej. una decision incompleta que
    # vuelve a pausar con los mismos pendientes). No se re-registra ni se re-avisa,
    # para no resetear el `created_at` (TTL) ni duplicar el aviso.
    redundant = (
        current is not None
        and current.request.thread_id == request.thread_id
        and current.kind is new_kind
        and current.approval == new_pause
    )
    if paused is not None and not redundant:
        assert new_pause is not None
        paused.pause(
            request,
            new_pause,
            kind=new_kind,
            created_at=paused_at,
            ttl_s=fix_ttl_s if fix is not None else None,
        )
    if fix is not None:
        if not redundant:
            _enqueue_wave(fix_queue, request, fix)
            logger.info(
                "Review %s pausada con %d verificacion(es) de fix en la cola",
                request.review_key,
                len(fix.jobs),
            )
        return
    assert human is not None  # exclusivo con `fix`
    if redundant:
        return
    if chat is not None:
        # El aviso es cosmético: un fallo del canal (o de la outbox) no puede
        # tumbar una pausa ya registrada en el inbox y el checkpoint.
        try:
            chat.notify_decision_pending(
                repo=request.repo,
                pr_id=request.pr_id,
                review_key=request.review_key,
                approval=_with_code_links(human, vcs=vcs),
                link=_pr_url(vcs, request),
            )
        except Exception as exc:
            logger.exception("No se pudo avisar la pausa de %s", request.review_key)
            if is_transient(exc):
                # Un fallo transitorio que sobrevive al adaptador (p. ej. Redis
                # caido en un cambio futuro) se reintenta con el job, como `notify`.
                raise
    if paused is None:
        logger.info(
            "Review %s pausada con %d pendiente(s) (sin inbox configurado)",
            request.review_key,
            len(human.pending),
        )


def _enqueue_wave(fix_queue: FixQueue | None, request: ReviewRequest, wave: FixWaitRequest) -> None:
    """Encola la wave para el worker de fixes. Sin cola, se registra y nada mas."""
    if fix_queue is None:
        logger.warning(
            "Review %s pausada de fix sin cola de fixes configurada; nadie la verificara",
            request.review_key,
        )
        return
    fix_queue.enqueue(FixJob(review_key=request.review_key, request=request, wave=wave))


def _ensure_registered(
    snapshot: Any,
    *,
    paused: PausedStore | None,
    chat: ChatPort | None,
    vcs: VcsPort | None,
    fix_queue: FixQueue | None = None,
    fix_ttl_s: float | None = None,
) -> bool:
    """Repone en el inbox un hilo pausado que no esta en el; `True` si lo repuso.

    El hilo es la verdad durable y el inbox solo su indice. `paused_at` sale del
    checkpoint para que el TTL cuente desde la pausa real, no desde que se repone.
    Reponer una pausa de fix re-encola su wave (idempotente: el worker de fixes la
    salta si su `run_key` ya esta en el set `done`).
    """
    if paused is None:
        return False
    state = cast("ReviewState", snapshot.values)
    request = ReviewRequest.model_validate(state["request"])
    if not _needs_registration(paused.get(request.review_key), request):
        return False
    logger.warning("Pausa de %s ausente del inbox; se repone", request.review_key)
    _on_paused(
        state,
        request,
        paused=paused,
        chat=chat,
        vcs=vcs,
        fix_queue=fix_queue,
        fix_ttl_s=fix_ttl_s,
        paused_at=_snapshot_ts(snapshot),
    )
    return True


def _superseded(current: PausedReview | None, request: ReviewRequest) -> bool:
    """¿La entrada del inbox es de otra pasada que manda sobre este hilo?

    La pasada degradada (`:partial`) y la completa comparten `review_key`, la
    unica clave del inbox. Si ambas pausan, manda la completa: la degradada queda
    superada (no se registra) y `reconcile_paused` borra su hilo.
    """
    return (
        current is not None
        and current.request.thread_id != request.thread_id
        and request.degraded
        and not current.request.degraded
    )


def _needs_registration(current: PausedReview | None, request: ReviewRequest) -> bool:
    """Falta en el inbox, o lo ocupa una pasada degradada que esta supera."""
    if current is None:
        return True
    return current.request.thread_id != request.thread_id and not _superseded(current, request)


def reconcile_paused(
    graph: ReviewGraph,
    paused: PausedStore,
    *,
    chat: ChatPort | None = None,
    vcs: VcsPort | None = None,
    fix_queue: FixQueue | None = None,
    fix_ttl_s: float | None = None,
    thread_ids: list[str] | None = None,
) -> list[str]:
    """Repone en el inbox los hilos pausados que el checkpointer conoce y el inbox no.

    Cubre la caida del worker entre el checkpoint del `interrupt` y `_on_paused`:
    el job ya salio de la cola (`BLPOP`), asi que ninguna reentrega lo arreglaria.
    Reponer una pausa de fix re-encola su wave: el worker de fixes la salta si su
    `run_key` ya esta en el set `done`, asi que la repo reposicion es idempotente.

    Tambien borra los hilos degradados (`:partial`) pausados cuya entrada del
    inbox ocupa la pasada completa: nadie puede decidirlos ni el TTL los vence, y
    la poda los protege por tener `interrupt`, asi que vivirian para siempre.

    `thread_ids` permite pasar los hilos pausados ya calculados (el bucle del
    worker comparte un unico listado del saver con la poda).
    """
    saver = getattr(graph, "checkpointer", None)
    if saver is None:
        return []
    restored: list[str] = []
    for thread_id in thread_ids if thread_ids is not None else paused_thread_ids(saver):
        try:
            snapshot = graph.get_state({"configurable": {"thread_id": thread_id}})
            if not snapshot.interrupts:
                continue
            request = ReviewRequest.model_validate(snapshot.values["request"])
            if _superseded(paused.get(request.review_key), request):
                logger.warning(
                    "Hilo degradado %s superado por la pausa completa; se borra", thread_id
                )
                saver.delete_thread(thread_id)
                continue
            if _ensure_registered(
                snapshot,
                paused=paused,
                chat=chat,
                vcs=vcs,
                fix_queue=fix_queue,
                fix_ttl_s=fix_ttl_s,
            ):
                restored.append(thread_id)
        except Exception:
            logger.exception("No se pudo reponer la pausa del hilo %s", thread_id)
    return restored


def _snapshot_ts(snapshot: Any) -> datetime | None:
    raw = getattr(snapshot, "created_at", None)
    if not raw:
        return None
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)


def _pr_url(vcs: VcsPort | None, request: ReviewRequest) -> str | None:
    """URL del PR para el aviso, si el VCS la tiene; nunca aborta la pausa."""
    if vcs is None:
        return None
    try:
        return vcs.get_pull_request(request.repo, request.pr_id).url or None
    except Exception:
        logger.exception(
            "No se pudo resolver la URL del PR %s#%s para el aviso", request.repo, request.pr_id
        )
        return None


def resolve_launch(
    request: ReviewRequest,
    vcs: VcsPort | None,
    *,
    expected_repo: str = "",
) -> ReviewRequest:
    """Lee el commit de un lanzamiento del panel antes de invocar el grafo.

    El hilo se ata a ese SHA. Si el reintento llega ya con SHA, no se vuelve a
    leer: un push nuevo no cambia la ejecucion que ya empezo. Un fallo del VCS
    sube y el job se reencola; un repo distinto del configurado no llega a llamar.
    """
    if not request.launch or request.head_sha:
        return request
    expected = expected_repo.strip()
    if expected and request.repo.casefold() != expected.casefold():
        raise PermanentError(
            f"Repo {request.repo!r} no admitido: este despliegue solo revisa {expected}"
        )
    if vcs is None:
        raise PermanentError(
            f"No hay VCS para resolver el commit de {request.repo}#{request.pr_id}"
        )
    info = vcs.get_pull_request(request.repo, request.pr_id)
    if not info.head_sha:
        raise PermanentError(f"El PR {request.repo}#{request.pr_id} no tiene commit")
    return request.model_copy(
        update={"head_sha": info.head_sha, "base_sha": request.base_sha or info.base_sha}
    )


def _with_base_sha(request: ReviewRequest, vcs: VcsPort | None) -> ReviewRequest:
    """Rellena `base_sha` desde el VCS si el webhook no lo mando (008 CX1).

    Best-effort: un fallo del VCS deja el request igual; L0 degradara a calcular
    `pre_existing` solo con el lado viejo del diff.
    """
    if request.base_sha or vcs is None:
        return request
    try:
        base_sha = vcs.get_pull_request(request.repo, request.pr_id).base_sha
    except Exception:
        logger.exception("No se pudo resolver base_sha del PR %s#%s", request.repo, request.pr_id)
        return request
    if not base_sha:
        return request
    return request.model_copy(update={"base_sha": base_sha})


def _save_pr_meta(
    request: ReviewRequest,
    vcs: VcsPort | None,
    meta_store: ReviewMetaStore | None,
    dial_snapshot: Mapping[str, object] | None = None,
) -> None:
    """Guarda título del PR, motor y modelos en los metadatos de la review.

    Best-effort: un fallo no aborta la review. El panel los lee para mostrar el ID
    y el título en lugar de la review_key técnica, y con qué motor y qué modelos
    corrió (036 D6). Sin título, se guardan igual el motor y los modelos, y se
    conserva el título que ya hubiera: un fallo del VCS no lo borra.
    """
    if meta_store is None:
        return
    title = ""
    if vcs is not None:
        try:
            title = vcs.get_pull_request(request.repo, request.pr_id).title
        except Exception:
            logger.debug("No se pudo leer el título del PR %s#%s", request.repo, request.pr_id)
    if not title:
        try:
            stored = meta_store.get(request.review_key)
        except Exception:
            stored = None
        if stored is not None:
            title = stored.pr_title
    engine, models = _snapshot_choice(dial_snapshot)
    try:
        meta_store.save(
            request.review_key,
            pr_id=request.pr_id,
            pr_title=title,
            engine=engine,
            models=models,
        )
    except Exception:
        logger.debug("No se pudo guardar metadatos del PR %s#%s", request.repo, request.pr_id)


def _snapshot_choice(
    snapshot: Mapping[str, object] | None,
) -> tuple[str, dict[str, str | None]]:
    """Motor y modelos de la foto, o vacíos si la foto no los trae."""
    if not snapshot:
        return "", {}
    engine = snapshot.get("engine")
    models = snapshot.get("models")
    return (
        engine if isinstance(engine, str) else "",
        {
            str(role): (model if isinstance(model, str) and model else None)
            for role, model in (models.items() if isinstance(models, dict) else ())
        },
    )


def _with_code_links(approval: ApprovalRequest, *, vcs: VcsPort | None) -> ApprovalRequest:
    """Anade a cada pendiente el permalink a su trozo de codigo.

    El canal solo pinta lo que recibe: quien conoce el formato de permalink del
    host es el worker. Nunca aborta la pausa: un fallo del VCS (o un doble de test
    que no implemente `file_url`) deja el pendiente sin enlace y se sigue.
    """
    resolvers = getattr(vcs, "file_url", None) if vcs is not None else None
    if resolvers is None:
        return approval
    enriched: list[PendingDecision] = []
    for item in approval.pending:
        url = None
        try:
            url = resolvers(approval.repo, item.file, ref=approval.head_sha, line=item.line)
        except Exception:
            logger.exception(
                "No se pudo resolver el enlace al codigo de %s:%s", item.file, item.line
            )
        enriched.append(item.model_copy(update={"code_url": url}) if url else item)
    return approval.model_copy(update={"pending": enriched})


def sweep_expired(
    paused: PausedStore,
    queue: ReviewQueue,
    *,
    now: datetime | None = None,
) -> list[ReviewRequest]:
    """Reencola una reanudacion `expired` para cada pausa vencida (spec §4.7).

    Un hilo pausado no puede quedarse eterno: al superar `DECISION_TTL_S` se
    reanuda con `expired` para todos los pendientes (la review se publica "sin
    decision"), nunca se deja colgada. No borra el inbox: lo limpia el resume.
    Cada pausa se encola una vez y solo se reencola si el job se perdio (sigue en
    el inbox pasado un plazo), con tope: si su reanudacion falla de forma
    persistente, acaba en la DLQ en vez de volver con `attempts=0` cada barrido.
    """
    enqueued: list[ReviewRequest] = []
    for review in paused.sweep(now=now):
        # El barrido `expired` es del HITL: una pausa de fix vence por su propio
        # TTL (`FIX_VERIFY_TTL_S`, F20), no se reanuda como "sin decision".
        if review.kind is not PauseKind.HUMAN:
            continue
        # La pausa de publicación no tiene arreglo que autorizar: el silencio
        # es `dropped`. `expired` seguiría escribiendo el resumen del motor llm.
        publication = review.human_request.pause_kind == "publication"
        outcome = DecisionOutcome.DROPPED if publication else DecisionOutcome.EXPIRED
        expired = HitlDecision(
            review_key=review.review_key,
            actor="system:ttl",
            items=[
                FindingDecision(finding_id=item.finding_id, outcome=outcome)
                for item in review.human_request.pending
            ],
        )
        request = review.request.model_copy(update={"decision": expired})
        queue.enqueue(request)
        paused.mark_expired_enqueued(review.review_key, now=now)
        enqueued.append(request)
        logger.warning(
            "Pausa de %s vencida; se reanuda como %s (%d hallazgo(s))",
            review.review_key,
            "sin publicar" if publication else "sin decision",
            len(expired.items),
        )
    return enqueued


def sweep_fix_expired(
    paused: PausedStore,
    queue: ReviewQueue,
    *,
    now: datetime | None = None,
) -> list[ReviewRequest]:
    """Reencola una reanudacion `error` para cada pausa de fix vencida (F20, R4).

    Si el worker de fixes esta apagado o el runner nunca responde, la wave no se
    resuelve. Al vencer `FIX_VERIFY_TTL_S` (el `ttl_s` de la propia entrada) se
    encola una reanudacion con `outcome="error"` por cada `VerifyJob`: el fix queda
    `NOT_VERIFIABLE` y publicado, nunca colgado. No borra el inbox: lo limpia el
    resume. Idempotente como el barrido del HITL (`mark_expired_enqueued`).
    """
    enqueued: list[ReviewRequest] = []
    for review in paused.sweep(now=now):
        if review.kind is not PauseKind.FIX:
            continue
        items = [
            FixResolution(
                run_key=job.run_key,
                outcome="error",
                error="la wave vencio sin resolverse (worker de fixes o runner caido)",
            )
            for job in review.fix_request.jobs
        ]
        request = review.request.model_copy(update={"fix_resolution": FixResolutions(items=items)})
        queue.enqueue(request)
        paused.mark_expired_enqueued(review.review_key, now=now)
        enqueued.append(request)
        logger.warning(
            "Pausa de fix de %s vencida; se reanuda como no verificable (%d job(s))",
            review.review_key,
            len(items),
        )
    return enqueued


def _log_outcome(result: ReviewState) -> ReviewOutcome:
    outcome = outcome_from_state(result)
    counts = outcome.verification_counts
    verification_note = (
        f"; L2 confirmed={counts['confirmed']} refuted={counts['refuted']} "
        f"unproven={counts['unproven']}"
        if outcome.verifications
        else ""
    )
    if outcome.paused:
        logger.info(
            "Review PAUSADA %s; esperando decision humana%s",
            outcome.request.review_key,
            verification_note,
        )
    elif outcome.complete:
        logger.info(
            "Review completada %s%s",
            outcome.request.review_key,
            verification_note,
        )
    else:
        # No se hizo el analisis declarado: no es una review completada. No se
        # reencola: la ingesta diferida ya espero al artefacto (barrera/TTL), asi
        # que reintentar aqui solo duplicaria la publicacion.
        unread = (
            [
                f"{path}={reason.value}"
                for path, reason in outcome.coverage.skipped.items()
                if reason is not SkipReason.IGNORED
            ]
            if outcome.coverage is not None
            else []
        )
        logger.warning(
            "Review INCOMPLETA %s; sin cobertura de: %s%s",
            outcome.request.review_key,
            ", ".join(
                [
                    *(f"{n}={s.value}" for n, s in outcome.unavailable_sources.items()),
                    *unread,
                ]
            ),
            verification_note,
        )
    return outcome


def _thread_snapshot(graph: ReviewGraph, config: RunnableConfig) -> Any | None:
    """Snapshot del hilo (pausado o completado), o `None` si no hay.

    `invoke(input)` sobre un hilo existente re-ejecuta el grafo desde `START`
    (duplicando la publicacion). Antes de invocar se consulta el checkpointer y
    se decide: pausado (hay `interrupts`), completado (`next` vacio) o a medias.
    Sin checkpointer no hay hilo que consultar y se procesa siempre.

    Si la lectura falla, la excepcion sube (el job se reencola): tratarlo como
    "no hay hilo" re-ejecutaria desde `START` un hilo quiza pausado, que volveria
    a pausar y a avisar.
    """
    if getattr(graph, "checkpointer", None) is None:
        return None
    snapshot = graph.get_state(config)
    values = getattr(snapshot, "values", None)
    if not values:
        return None
    return snapshot


# Tras un cupo, los jobs siguientes no vuelven a llamar al CLI hasta que pase.
_QUOTA_COOLDOWN_S = 900.0

# Tras un 429 del clúster que el gateway no pudo absorber, lo mismo pero más
# corto: el clúster no tiene una ventana de cupo, solo picos (ADR-0038).
_CLUSTER_COOLDOWN_S = 300.0

# Caducidad del aviso de parqueo. `session` se suelta al iniciar sesion y `quota`
# enfria los siguientes; `ceiling` no se desbloquea solo, asi que sin fecha el
# aviso de Teams no volveria a salir nunca aunque el operador suba el techo.
# Es generosa: pasada, un techo sigue parkeando el job, pero avisa otra vez.
_PARK_NOTICE_TTL_S = 86400.0

_PARK_NOTICES: dict[str, tuple[str, str]] = {
    "session": (
        "Claude sin sesion",
        "Las reviews de este motor esperan fuera de la cola. Inicia sesion en el panel.",
    ),
    "quota": (
        "Cupo de Claude agotado",
        "La review no se ha publicado. El cupo no se reintenta.",
    ),
    "gateway": (
        "Gateway del cluster caido",
        "Las reviews con el modelo del cluster esperan fuera de la cola. Vuelven solas "
        "cuando nan-gateway responde.",
    ),
    "cluster-wait": (
        "El cluster limita las llamadas",
        "Las reviews esperan unos minutos y vuelven solas a la cola. No se ha publicado.",
    ),
    "ceiling": (
        "Claude llego al techo",
        "Se agotaron los turnos o el tiempo de pared. No se reintenta ni se publica. "
        "El techo se cambia en /config (sección Claude); este job hay que eliminarlo "
        "y lanzarlo de nuevo.",
    ),
}


def panel_claude_link(settings: Settings) -> str | None:
    """URL del escritorio. Vacía si el despliegue no publica el panel.

    El formulario de la sesión está en Despliegue, Credenciales. `web` ya no
    sirve `/claude`.
    """
    base = settings.panel_public_url.strip().rstrip("/")
    if not base:
        return None
    return base


def claude_blocker(
    queue: ReviewQueue,
    probe: Callable[[], str | None] | None,
    *,
    releases: tuple[str, ...] = ("session", "gateway"),
) -> str | None:
    """`None` si este worker puede correr el CLI; si no, el motivo para aparcar.

    La sonda es `GET /session?model=` del runner: `session` (falta el token de
    Anthropic) o `gateway` (el gateway del clúster no responde). Lista, suelta lo
    aparcado por los motivos de `releases` (los que esa sonda resuelve: la sesión
    con Anthropic, el gateway con un modelo del clúster) y borra el aviso del
    gateway, para que la siguiente caída avise otra vez. El cupo y el techo se
    quedan: soltarlos volvería a gastar la misma pasada. Sin sonda (motor `llm`)
    no mira el parking.
    """
    if probe is None:
        return None
    try:
        blocker = probe()
    except Exception:
        logger.warning("No se pudo consultar la sesion de Claude; el job se parkea")
        return "session"
    if blocker is None:
        try:
            for reason in releases:
                queue.release_parked(reason=reason)
            if "gateway" in releases:
                queue.clear_notice("gateway")
        except Exception:
            logger.exception("No se pudo soltar el parking de Claude")
    return blocker


def _runner_up(health: Callable[[], bool]) -> bool:
    try:
        return bool(health())
    except Exception:
        logger.warning("No se pudo comprobar claude-runner", exc_info=True)
        return False


def releases_for(model: str | None) -> tuple[str, ...]:
    """Qué aparcamientos resuelve una sonda con `model` (036 D15).

    Sin modelo (el del entorno del runner), los dos, como antes de 036.
    """
    if not model:
        return ("session", "gateway")
    return ("gateway",) if model in CLUSTER_MODELS else ("session",)


def release_cluster_wait(queue: ReviewQueue) -> list[ReviewRequest]:
    """Suelta `cluster-wait` cuando caduca el enfriamiento del clúster."""
    try:
        if queue.notice_held("cluster-wait"):
            return []
        return queue.release_parked(reason="cluster-wait")
    except Exception:
        logger.exception("No se pudo soltar la espera del cluster")
        return []


def release_quota_wait(queue: ReviewQueue) -> list[ReviewRequest]:
    """Suelta `quota-wait` cuando el aviso de cupo ya caducó.

    El job que agotó el cupo (`quota`) se queda. Soltarlo volvería a gastar
    el límite.
    """
    try:
        if queue.notice_held("quota"):
            return []
        return queue.release_parked(reason="quota-wait")
    except Exception:
        logger.exception("No se pudo soltar la espera de cupo de Claude")
        return []


def park_claude_job(
    queue: ReviewQueue,
    request: ReviewRequest,
    *,
    reason: str,
    chat: ChatPort | None,
    link: str | None,
) -> None:
    """Mueve el job a `reviews:claude:parked` y, la primera vez, avisa."""
    queue.park(request, reason=reason)
    notice = _PARK_NOTICES.get(reason)
    if notice is None:
        return
    ttl = {"quota": _QUOTA_COOLDOWN_S, "cluster-wait": _CLUSTER_COOLDOWN_S}.get(
        reason, _PARK_NOTICE_TTL_S
    )
    if not queue.claim_notice(reason, ttl_s=ttl) or chat is None:
        return
    title, body = notice
    chat.notify(
        repo=request.repo,
        pr_id=request.pr_id,
        review_key=request.review_key,
        title=title,
        body=body,
        link=link,
    )


def dispatch_job(
    queue: ReviewQueue,
    graph: ReviewGraph,
    request: ReviewRequest,
    *,
    max_attempts: int,
    paused: PausedStore | None = None,
    chat: ChatPort | None = None,
    vcs: VcsPort | None = None,
    fix_queue: FixQueue | None = None,
    fix_ttl_s: float | None = None,
    progress: ProgressPort | None = None,
    cancel: CancellationPort | None = None,
    history: ReviewHistory | None = None,
    meta_store: ReviewMetaStore | None = None,
    reasoning: bool = False,
    claude_runner: ClaudeRunner | None = None,
    claude_store: ClaudeArtifactStore | None = None,
    claude_session: Callable[[], str | None] | None = None,
    claude_health: Callable[[], bool] | None = None,
    park_link: str | None = None,
    expected_repo: str = "",
    dial_snapshot: Mapping[str, object] | None = None,
    claude_max_turns: int | None = None,
    claude_timeout_s: float | None = None,
    claude_model: str | None = None,
    claude_instructions: str | None = None,
    eval_runs: Any = None,
    eval_settings: Settings | None = None,
    trace_settings: Settings | None = None,
) -> None:
    """Una vuelta del bucle. Sin sesión, el job sale de la cola y no hay `invoke`.

    Una reanudación (`decision` o `fix_resolution`) y un borrado (`forget`) no
    necesitan el CLI: parquearlos por la sesión dejaría la decisión detrás de un
    login que no hace falta, y mandarlos a la DLQ dejaría sin salida «Olvidar y
    relanzar». Con el runner caído, un job que lo necesita va a la DLQ con el
    motivo (036 D5): no cae al motor `llm`.
    """
    release_quota_wait(queue)
    release_cluster_wait(queue)
    needs_cli = request.decision is None and request.fix_resolution is None and not request.forget
    if needs_cli and claude_health is not None and not _runner_up(claude_health):
        logger.error("Review %s: el motor claude no está disponible", request.review_key)
        queue.dead_letter(request, reason="motor claude no disponible: claude-runner no responde")
        return
    blocker = claude_blocker(queue, claude_session, releases=releases_for(claude_model))
    if needs_cli and blocker is not None:
        park_claude_job(queue, request, reason=blocker, chat=chat, link=park_link)
        return
    _consume(
        queue,
        graph,
        request,
        max_attempts=max_attempts,
        paused=paused,
        chat=chat,
        vcs=vcs,
        fix_queue=fix_queue,
        fix_ttl_s=fix_ttl_s,
        progress=progress,
        cancel=cancel,
        history=history,
        meta_store=meta_store,
        reasoning=reasoning,
        claude_runner=claude_runner,
        claude_store=claude_store,
        park_link=park_link,
        expected_repo=expected_repo,
        dial_snapshot=dial_snapshot,
        claude_max_turns=claude_max_turns,
        claude_timeout_s=claude_timeout_s,
        claude_model=claude_model,
        claude_instructions=claude_instructions,
        eval_runs=eval_runs,
        eval_settings=eval_settings,
        trace_settings=trace_settings,
    )


def _consume(
    queue: ReviewQueue,
    graph: ReviewGraph,
    request: ReviewRequest,
    *,
    max_attempts: int,
    paused: PausedStore | None = None,
    chat: ChatPort | None = None,
    vcs: VcsPort | None = None,
    fix_queue: FixQueue | None = None,
    fix_ttl_s: float | None = None,
    progress: ProgressPort | None = None,
    cancel: CancellationPort | None = None,
    meta_store: ReviewMetaStore | None = None,
    history: ReviewHistory | None = None,
    reasoning: bool = False,
    claude_runner: ClaudeRunner | None = None,
    claude_store: ClaudeArtifactStore | None = None,
    park_link: str | None = None,
    expected_repo: str = "",
    dial_snapshot: Mapping[str, object] | None = None,
    claude_max_turns: int | None = None,
    claude_timeout_s: float | None = None,
    claude_model: str | None = None,
    claude_instructions: str | None = None,
    eval_runs: Any = None,
    eval_settings: Settings | None = None,
    trace_settings: Settings | None = None,
) -> None:
    """Procesa un job; ante un fallo transitorio reencola, y al agotar intentos descarta.

    La marca de progreso se limpia al terminar la pasada (OP8): completada o pausada,
    no queda ningún nodo en curso y el hash de la review debe quedar vacío. El
    `finally` cubre también el fallo: la envoltura de nodo ya cierra su propio campo,
    esto es la garantía de que la review no deja una marca colgando.

    Una `Cancelled` (019 OP28) no reencola: borra el hilo del checkpointer y limpia el
    inbox de pausas. Una review **ya cancelada** (marca puesta o comando encolado,
    OP29) se aborta antes de tocar el grafo: la marca sola no basta en una pausa,
    donde no hay frontera de nodo que la mire. La marca **no** se retira: es el
    *tombstone* que aborta aquí mismo cualquier job rezagado de la review (ver
    `worker.cancel`).

    La review corre dentro del contexto de traza de `trace_settings` (079): con el
    dial apagado o sin ajustes, apagado. El `finally` vacía lo pendiente con tope.
    """
    requeued = False
    pending_key = request.review_key
    try:
        # Un borrado no es una review: no se resuelve el commit ni se mira la
        # marca de cancelacion, que este mismo job retira (ADR-0034).
        fresh_launch = bool(request.launch and not request.head_sha)
        if request.forget:
            _forget_review(
                graph,
                request,
                queue=queue,
                paused=paused,
                cancel=cancel,
                history=history,
                claude_store=claude_store,
                progress=progress,
            )
            _drop_eval(eval_runs, request, "olvidada")
            if request.relaunch:
                _enqueue_fresh_launch(queue, request)
            return
        # La cola aun muestra el job sin SHA. Cancelarlo marca esa clave; se
        # mira antes de llamar al VCS para no resolver un lanzamiento ya abortado.
        if request.cancelled or (cancel is not None and cancel.is_cancelled(pending_key)):
            _on_cancelled(graph, request, paused=paused)
            _drop_eval(eval_runs, request, "cancelada")
            return
        request = resolve_launch(request, vcs, expected_repo=expected_repo)
        if fresh_launch:
            # El clic es posterior a cualquier «Eliminar» ya contado: adopta la
            # generacion vigente. Un reintento que ya trae SHA no entra aqui.
            request = request.model_copy(
                update={"generation": queue.generation(request.review_key)}
            )
            # Desde aquí el job en vuelo lleva la clave que la ficha conoce: un
            # «Eliminar» sobre esta ejecución ve que corre y responde 409.
            queue.rekey_inflight(request)
        elif request.generation < queue.generation(request.review_key):
            logger.info(
                "Review %s obsoleta (generacion %d); no se ejecuta",
                request.review_key,
                request.generation,
            )
            _drop_eval(eval_runs, request, "generación obsoleta")
            return
        if cancel is not None and cancel.is_cancelled(request.review_key):
            _on_cancelled(graph, request, paused=paused)
            _drop_eval(eval_runs, request, "cancelada")
            return
        waiting = _cooldown_wait(
            queue,
            request,
            claude_runner=claude_runner,
            claude_store=claude_store,
            model=claude_model,
        )
        if waiting is not None:
            try:
                park_claude_job(queue, request, reason=waiting, chat=chat, link=park_link)
            except Exception:
                logger.exception("No se pudo parquear %s (%s)", request.review_key, waiting)
                raise
            return
        request = _with_base_sha(request, vcs)
        _save_pr_meta(request, vcs, meta_store, dial_snapshot)
        if request.goldset and not request.forget:
            _journal(
                queue,
                request.review_key,
                "Gold set: el diff es el del caso. No se publica, no se avisa "
                "y el techo de esta ejecución es solo informar.",
            )
        _journal(queue, request.review_key, f"Intento {request.attempts + 1}")
        with tracing.job_context(trace_settings, request, dial_snapshot):
            outcome = process_request(
                graph,
                request,
                paused=paused,
                chat=chat,
                vcs=vcs,
                fix_queue=fix_queue,
                fix_ttl_s=fix_ttl_s,
                claude_runner=claude_runner,
                claude_store=claude_store,
                dial_snapshot=dial_snapshot,
                note=lambda text: _journal(queue, request.review_key, text),
                progress=progress,
                claude_max_turns=claude_max_turns,
                claude_timeout_s=claude_timeout_s,
                claude_model=claude_model,
                claude_instructions=claude_instructions,
            )
        # Una review que ya no espera a nadie entra en el histórico del panel (021 R9).
        # Una reentrega del mismo job actualiza su entrada, no la duplica.
        if history is not None and not outcome.paused:
            engine, models = _snapshot_choice(dial_snapshot)
            history.record(
                ReviewSummary.from_outcome(
                    outcome,
                    finished_at=datetime.now(UTC),
                    reasoning=reasoning,
                    engine=engine,
                    models=models,
                )
            )
        _score_eval(
            eval_runs,
            request,
            outcome,
            graph,
            eval_settings,
            dial_snapshot,
        )
        _journal(queue, request.review_key, _outcome_line(outcome))
    except ClaudeInvalidOutput as exc:
        logger.warning("Stdout de Claude invalido en %s; se reintenta", request.review_key)
        if request.attempts == 0 and chat is not None:
            try:
                chat.notify(
                    repo=request.repo,
                    pr_id=request.pr_id,
                    review_key=request.review_key,
                    title="Salida de Claude invalida",
                    body=(
                        "No cumple el contrato de hallazgos. Se reintentara. No se ha publicado."
                    ),
                )
            except Exception:
                logger.exception("No se pudo avisar la salida invalida de %s", request.review_key)
        log = _remember_failure(queue, request, exc)
        try:
            requeued = _requeue_or_drop(
                queue,
                request,
                max_attempts=max_attempts,
                error=log,
                eval_runs=eval_runs,
            )
        except Exception:
            logger.exception(
                "No se pudo reencolar ni mandar a la DLQ %s; el job sigue en vuelo",
                request.review_key,
            )
            raise
    except ClaudeQuotaExceeded:
        # No se reintenta: otra pasada volvería a gastar el cupo, y entrar al
        # grafo publicaría sin review. El login no lo suelta.
        logger.error("Cupo de Claude agotado en %s; se parkea", request.review_key)
        try:
            park_claude_job(queue, request, reason="quota", chat=chat, link=park_link)
        except Exception:
            logger.exception("No se pudo parquear el cupo de %s", request.review_key)
            raise
    except ClaudeClusterLimited:
        # No gasta un intento: el job no ha fallado, el clúster está saturado.
        # Espera el enfriamiento y vuelve solo (ADR-0038).
        logger.warning("El cluster limito %s; espera el enfriamiento", request.review_key)
        try:
            park_claude_job(queue, request, reason="cluster-wait", chat=chat, link=park_link)
        except Exception:
            logger.exception("No se pudo parquear la espera del cluster de %s", request.review_key)
            raise
    except ClaudeSessionRejected:
        # El runner comprobó el token tras un fallo sin motivo y no vale; ya retiró
        # la sesión (037 D7). Se espera a que alguien pegue otro, sin gastar intento.
        logger.error("El token de Claude no vale en %s; se parkea", request.review_key)
        try:
            park_claude_job(queue, request, reason="session", chat=chat, link=park_link)
        except Exception:
            logger.exception("No se pudo parquear la sesion de %s", request.review_key)
            raise
    except ClaudeCeiling:
        logger.error("Claude llego al techo en %s; se parkea", request.review_key)
        try:
            park_claude_job(queue, request, reason="ceiling", chat=chat, link=park_link)
        except Exception:
            logger.exception("No se pudo parquear el techo de %s", request.review_key)
            raise
    except Cancelled:
        # Cancelacion pedida por una persona (019 OP28, D5): no se reencola ni va a
        # la DLQ. El hilo se **borra** para que ninguna reentrega reanude un trabajo
        # que se ha dejado de querer; limpiar el inbox evita la pausa huerfana.
        _on_cancelled(graph, request, paused=paused)
        _drop_eval(eval_runs, request, "cancelada")
    except Exception as exc:
        if is_transient(exc):
            logger.warning(
                "Fallo transitorio procesando %s (%s); se reencola",
                request.review_key,
                type(exc).__name__,
            )
        else:
            # Un fallo permanente (bug, payload invalido) no se arregla reintentando
            # el job entero, pero la clasificacion de job es mas laxa que la de
            # nodo: se registra para poder distinguirlo en la DLQ.
            logger.exception("Fallo no clasificado como transitorio en %s", request.review_key)
        log = _remember_failure(queue, request, exc)
        requeued = _requeue_quietly(
            queue, request, max_attempts=max_attempts, error=log, eval_runs=eval_runs
        )
    finally:
        clear_progress(progress, request.review_key)
        tracing.flush()
        if not requeued:
            _forget_failure(queue, pending_key)
            if request.review_key != pending_key:
                _forget_failure(queue, request.review_key)


# Enfriamiento vigente → motivo con el que esperan los jobs siguientes.
_COOLDOWNS = (("quota", "quota-wait"), ("cluster-wait", "cluster-wait"))


def _cooldown_wait(
    queue: ReviewQueue,
    request: ReviewRequest,
    *,
    claude_runner: ClaudeRunner | None,
    claude_store: ClaudeArtifactStore | None,
    model: str | None = None,
) -> str | None:
    """Un cupo o un 429 del clúster recientes no deben relanzar el CLI en el job siguiente.

    Devuelve el motivo de espera (`quota-wait` o `cluster-wait`), o `None`.
    """
    if claude_runner is None or claude_store is None:
        return None
    if request.decision is not None or request.fix_resolution is not None:
        return None
    try:
        if (
            claude_store.load(
                repo=request.repo, pr_id=request.pr_id, head_sha=request.head_sha, model=model
            )
            is not None
        ):
            return None
    except Exception:
        logger.exception("No se pudo leer el artefacto de Claude durante el enfriamiento")
        return None
    for notice, waiting in _COOLDOWNS:
        try:
            if queue.notice_held(notice):
                return waiting
        except Exception:
            logger.exception("No se pudo leer el enfriamiento %s de Claude", notice)
    return None


def _forget_review(
    graph: ReviewGraph,
    request: ReviewRequest,
    *,
    queue: ReviewQueue,
    paused: PausedStore | None,
    cancel: CancellationPort | None,
    history: ReviewHistory | None,
    claude_store: ClaudeArtifactStore | None,
    progress: ProgressPort | None,
) -> None:
    """Deja la ejecucion como si no hubiera corrido. Los comentarios del PR siguen.

    El hilo (y el de la pasada degradada), el artefacto de Claude y el estado
    local desaparecen. Un job encolado antes del borrado lleva una generacion
    menor y `_consume` no lo ejecuta.
    """
    review_key = request.review_key
    saver = getattr(graph, "checkpointer", None)
    if saver is not None:
        for thread_id in (review_key, f"{review_key}:partial"):
            try:
                saver.delete_thread(thread_id)
            except Exception:
                logger.exception("No se pudo borrar el hilo %s", thread_id)
    if claude_store is not None and request.head_sha:
        try:
            claude_store.discard(repo=request.repo, pr_id=request.pr_id, head_sha=request.head_sha)
        except Exception:
            logger.exception("No se pudo borrar el artefacto de Claude de %s", review_key)
    try:
        queue.withdraw(review_key)
    except Exception:
        logger.exception("No se pudo retirar de la cola %s", review_key)
    if paused is not None:
        try:
            paused.resume(review_key)
        except Exception:
            logger.exception("No se pudo sacar del inbox %s", review_key)
    clear_mark = getattr(cancel, "clear", None)
    if callable(clear_mark):
        try:
            clear_mark(review_key)
        except Exception:
            logger.exception("No se pudo retirar la marca de cancelacion de %s", review_key)
    if history is not None:
        try:
            history.forget(review_key)
        except Exception:
            logger.exception("No se pudo quitar %s del historico", review_key)
    clear_progress(progress, review_key)
    logger.info(
        "Review %s eliminada; el siguiente lanzamiento de este commit empieza de cero",
        review_key,
    )


def _on_cancelled(
    graph: ReviewGraph,
    request: ReviewRequest,
    *,
    paused: PausedStore | None = None,
) -> None:
    """Cierra una cancelacion: borra el hilo, limpia el inbox y no reencola (D5/OP28).

    Borrar el hilo evita que una reentrega reanude el trabajo abortado desde el
    ultimo checkpoint; es el mismo borrado que hace `reconcile_paused` con los hilos
    `:partial` superados. Pero sin hilo, un job rezagado (la reanudacion del
    fix-worker, una decision encolada) arrancaria la review **desde cero**: por eso
    la marca de cancelacion se deja puesta hasta su TTL (`CANCEL_TTL_S`), y el
    chequeo previo de `_consume` aborta esos rezagados. Limpiar el inbox evita la
    pausa huerfana inmortal (familia de D15).

    Nada de esto puede tumbar al worker: el job ya salio de la cola y el bucle vive.
    """
    saver = getattr(graph, "checkpointer", None)
    thread_id = request.thread_id
    if saver is not None:
        try:
            saver.delete_thread(thread_id)
        except Exception:
            logger.exception("No se pudo borrar el hilo cancelado %s", thread_id)
    try:
        _clear_paused(paused, request)
    except Exception:
        logger.exception("No se pudo sacar del inbox la review cancelada %s", request.review_key)
    logger.info("Review %s cancelada; hilo borrado y fuera del inbox", request.review_key)


def _remember_failure(queue: ReviewQueue, request: ReviewRequest, exc: BaseException) -> str:
    """Acumula el traceback de este intento y devuelve el log que verá la DLQ."""
    text = _format_failure(request, exc)
    _journal(queue, request.review_key, text)
    try:
        queue.note_failure(request.review_key, text)
        logged = queue.failure_log(request.review_key)
    except Exception:
        logger.exception("No se pudo guardar el log de %s", request.review_key)
        return text
    return logged or text


def _say(note: Callable[[str], None] | None, text: str) -> None:
    logger.info("%s", text)
    if note is None:
        return
    try:
        note(text)
    except Exception:
        logger.exception("No se pudo anotar %s", text)


def _journal(queue: ReviewQueue, review_key: str, text: str) -> None:
    """Anota el log de la ficha. Un fallo de Redis no tumba el job."""
    line = text.strip()
    if not line:
        return
    record = getattr(queue, "append_journal", None)
    if record is None:
        return
    try:
        record(review_key, line)
    except Exception:
        logger.exception("No se pudo anotar el log de %s", review_key)


def _outcome_line(outcome: ReviewOutcome) -> str:
    count = len(outcome.findings)
    if outcome.paused:
        return (
            f"Pausa: {count} hallazgo(s) esperan una decisión antes de escribir en el pull request."
        )
    if outcome.complete and count == 0:
        return (
            "Terminó sin hallazgos. El motor claude no escribe un comentario vacío "
            "en el pull request."
        )
    if outcome.complete:
        return f"Terminó con {count} hallazgo(s)."
    unread = (
        [
            f"{path}={reason.value}"
            for path, reason in outcome.coverage.skipped.items()
            if reason is not SkipReason.IGNORED
        ]
        if outcome.coverage is not None
        else []
    )
    missing = [f"{name}={status.value}" for name, status in outcome.unavailable_sources.items()]
    detail = ", ".join([*missing, *unread]) or "sin detalle"
    return f"Review incompleta {outcome.request.review_key}; sin cobertura de: {detail}"


def _enqueue_fresh_launch(queue: ReviewQueue, request: ReviewRequest) -> None:
    """Un lanzamiento nuevo, después de que el borrado ya haya corrido."""
    if request.goldset:
        from agent_review.goldset import GoldsetError, load_case, request_for

        try:
            fresh = request_for(load_case(request.goldset))
        except GoldsetError as exc:
            logger.exception("No se pudo relanzar el caso %s", request.goldset)
            _journal(
                queue,
                request.review_key,
                f"No se relanzó el caso {request.goldset}: {exc}. "
                "La ejecución anterior ya se borró.",
            )
            return
        queue.enqueue(fresh)
        logger.info("Caso %s relanzado como %s", request.goldset, fresh.review_key)
        return
    from agent_review.web.launch import PANEL_PIPELINE_IDS

    engine = request.engine if request.engine in PANEL_PIPELINE_IDS else "llm"
    fresh = ReviewRequest(
        repo=request.repo,
        pr_id=request.pr_id,
        head_sha="",
        pipeline_id=PANEL_PIPELINE_IDS[engine],
        launch=True,
        engine=engine,
    )
    queue.enqueue(fresh)
    logger.info("Review %s#%s relanzada con el motor %s", request.repo, request.pr_id, engine)


def _forget_failure(queue: ReviewQueue, review_key: str) -> None:
    try:
        queue.clear_failure(review_key)
    except Exception:
        logger.exception("No se pudo borrar el log de %s", review_key)


def _format_failure(request: ReviewRequest, exc: BaseException) -> str:
    trace = "".join(traceback.format_exception(exc)).strip()
    if len(trace) > 4000:
        trace = "…\n" + trace[-4000:]
    return f"intento {request.attempts + 1}\n{trace}"


def _eval_store_for(store: Any, request: ReviewRequest, database_url: str) -> Any:
    """El almacén de esta pasada. Un ping fallido al arrancar no es para siempre."""
    if store is not None or not request.eval_run_id:
        return store
    from agent_review.eval_runs import try_store

    return try_store(database_url, timeout=1)


def _drop_eval(store: Any, request: ReviewRequest, reason: str) -> None:
    """Cierra la celda sin informe. Un fallo del almacén no mueve el job."""
    if store is None or not request.eval_run_id:
        return
    from agent_review.eval_score import close_invalid

    close_invalid(store, request, reason)


def _score_eval(
    store: Any,
    request: ReviewRequest,
    outcome: ReviewOutcome,
    graph: ReviewGraph,
    settings: Settings | None,
    dial_snapshot: Mapping[str, object] | None,
) -> None:
    """Puntúa el hilo si ya no está en pausa. El grafo no se entera."""
    if store is None or not request.eval_run_id or outcome.paused or settings is None:
        return
    from agent_review.eval_score import close_live

    snapshot = _thread_snapshot(graph, {"configurable": {"thread_id": request.thread_id}})
    values = dict(snapshot.values) if snapshot is not None else {}
    close_live(
        store,
        request,
        outcome.findings,
        values,
        settings=settings,
        saver=getattr(graph, "checkpointer", None),
        dial_snapshot=dial_snapshot,
    )


def _requeue_or_drop(
    queue: ReviewQueue,
    request: ReviewRequest,
    *,
    max_attempts: int,
    error: str = "",
    eval_runs: Any = None,
) -> bool:
    """Reencola o descarta. True si el job sigue en la cola."""
    if request.attempts + 1 >= max_attempts:
        # Job descartado a proposito tras fallos persistentes: no desaparece en el
        # log, va a la DLQ para poder reinyectarlo o inspeccionarlo (B2). El log
        # de los intentos viaja en la entrada: el panel lo pinta al abrir el enlace.
        logger.error(
            "Review %s agoto los %d intentos; se manda a la DLQ",
            request.review_key,
            max_attempts,
        )
        reason = f"intentos agotados ({max_attempts})"
        queue.dead_letter(request, reason=reason, error=error)
        _drop_eval(eval_runs, request, reason)
        return False
    retry = request.model_copy(update={"attempts": request.attempts + 1})
    queue.enqueue(retry)
    logger.warning(
        "Review %s reencolada para el intento %d/%d",
        retry.review_key,
        retry.attempts + 1,
        max_attempts,
    )
    return True


def _checkpoint_values(saver: Any, thread_id: str) -> dict[str, object] | None:
    """Valores del hilo, o `None` si todavía no existe."""
    if saver is None:
        return None
    tup = saver.get_tuple({"configurable": {"thread_id": thread_id}})
    if tup is None:
        return None
    checkpoint = getattr(tup, "checkpoint", None)
    if not isinstance(checkpoint, dict):
        return {}
    values = checkpoint.get("channel_values")
    if not isinstance(values, dict):
        return {}
    return values


def _claude_ceilings(snapshot: Mapping[str, object] | None) -> tuple[int | None, float | None]:
    """Techos publicados en la foto de esta review. `None` deja el entorno del runner."""
    if not snapshot:
        return None, None
    overrides = snapshot.get("overrides")
    if not isinstance(overrides, dict):
        return None, None
    turns = overrides.get("claude_max_turns")
    timeout = overrides.get("claude_timeout_s")
    max_turns = turns if isinstance(turns, int) and not isinstance(turns, bool) else None
    timeout_s = (
        float(timeout)
        if isinstance(timeout, (int, float)) and not isinstance(timeout, bool)
        else None
    )
    return max_turns, timeout_s


def prepare_review(
    settings: Settings,
    store: Any,
    saver: Any,
    request: ReviewRequest,
    *,
    registry: ModelRegistry | RegistryProvider | None = None,
) -> tuple[Settings, dict[str, object]]:
    """Settings con los que montar esta review, y la foto que viaja en el estado.

    Cada vez que se toma el job manda lo publicado (040 D3) y la foto suma un
    tramo. La foto lleva también el motor y los modelos (036 D2, D6; 040 D4): los
    del hilo si ya existe; si no, los publicados. Los `Settings` devueltos traen
    ese motor, no el publicado.
    """
    from agent_review.engines import choice_from_checkpoint, legacy_bindings, pinned_choice
    from agent_review.panel_config import apply_document, pinned_snapshot

    # Sin lectura no hay review: montar con los defaults publicaría una revisión de
    # fábrica y fijaría el motor. El job se reencola o va a la DLQ (`_on_mount_failure`).
    # `RememberingStore` ya devuelve la última lectura buena si la hubo.
    published = store.read()
    checkpoint = _checkpoint_values(saver, request.thread_id)
    snapshot = pinned_snapshot(
        published_revision=published.revision,
        published=published.overrides,
        checkpoint=checkpoint,
    )
    overrides = snapshot.get("overrides")
    document = overrides if isinstance(overrides, dict) else {}
    effective = apply_document(settings, document)
    prior = (
        _legacy_bindings(store)
        if checkpoint is not None and choice_from_checkpoint(checkpoint) is None
        else None
    )
    engine, models = pinned_choice(
        checkpoint=checkpoint,
        request_engine=request.engine,
        effective=effective,
        legacy_engine=settings.review_engine,
        legacy_models=legacy_bindings(prior) if prior is not None else None,
    )
    if (
        engine == "llm"
        and not effective.llm_reviewer_enabled
        and choice_from_checkpoint(checkpoint or {}) is None
    ):
        # Interruptor apagado (040 D9): una review nueva no monta modelos. Un hilo
        # que ya los fijó sigue con los suyos (040 D4).
        models = dict.fromkeys(models)
    snapshot["engine"] = engine
    snapshot["models"] = models
    snapshot["diff_strategy"] = effective.llm_diff_strategy
    if effective.review_engine != engine:
        effective = effective.model_copy(update={"review_engine": engine})
    return effective, snapshot


class LiveDials:
    """Lo publicado, para lo que el bucle del worker usa fuera del grafo (040 D9).

    El grafo de cada review ya se monta con lo publicado (`prepare_review`). Esto
    cubre lo que vive en el bucle: los intentos del job y de la wave, el TTL de una
    pausa, la retención de la poda y el canal de Teams. `refresh` lee el almacén al
    tomar cada job y antes de cada poda. Sin almacén se queda con `settings`; si la
    lectura falla, con lo último que leyó.
    """

    def __init__(self, settings: Settings, store: Any = None) -> None:
        self._base = settings
        self._store = store
        self.settings = settings

    def refresh(self) -> Settings:
        if self._store is None:
            return self.settings
        from agent_review.config_store import ConfigReadError
        from agent_review.panel_config import apply_document

        try:
            published = self._store.read()
        except ConfigReadError:
            logger.warning("No se pudo leer la configuración publicada; sigo con la última")
            return self.settings
        self.settings = apply_document(self._base, published.overrides)
        return self.settings


class WaveAttempts:
    """Cola de fixes que sella cada wave con sus intentos publicados (040 D9).

    El worker de fixes no lee Postgres: el dial `max_fix_attempts_job` le llega
    dentro del job, como los techos del CLI llegan a claude-runner en `POST /run`.
    """

    def __init__(self, inner: FixQueue, max_attempts: int) -> None:
        self._inner = inner
        self._max_attempts = max(1, max_attempts)

    def enqueue(self, job: FixJob) -> None:
        if job.max_attempts is None:
            job = job.model_copy(update={"max_attempts": self._max_attempts})
        self._inner.enqueue(job)

    def dequeue(self, *, timeout_s: float = 5.0) -> FixJob | None:
        return self._inner.dequeue(timeout_s=timeout_s)

    def ack(self) -> None:
        self._inner.ack()

    def reclaim_inflight(self) -> int:
        return self._inner.reclaim_inflight()

    def dead_letter(self, job: FixJob, *, reason: str) -> None:
        self._inner.dead_letter(job, reason=reason)

    def dead_letters(self) -> list[dict[str, object]]:
        return self._inner.dead_letters()

    def mark_done(self, run_key: str) -> None:
        self._inner.mark_done(run_key)

    def is_done(self, run_key: str) -> bool:
        return self._inner.is_done(run_key)


def _with_wave_attempts(fix_queue: FixQueue | None, max_attempts: int) -> FixQueue | None:
    return None if fix_queue is None else WaveAttempts(fix_queue, max_attempts)


def _legacy_bindings(store: Any) -> tuple[Mapping[str, object], ...] | None:
    """Documentos del historial, o `None` si el almacén no los puede leer."""
    history = getattr(store, "history", None)
    if not callable(history):
        return None
    from agent_review.config_store import ConfigReadError

    try:
        entries = history()
    except ConfigReadError:
        return None
    return tuple(entry.overrides for entry in entries)


def _registry_for(
    registry: ModelRegistry | RegistryProvider | None, effective: Settings
) -> ModelRegistry | None:
    """Registro de esta review: el del proveedor para lo publicado, o el inyectado."""
    if isinstance(registry, RegistryProvider):
        return registry.for_settings(effective)
    return registry


def _requeue_quietly(
    queue: ReviewQueue,
    request: ReviewRequest,
    *,
    max_attempts: int,
    error: str = "",
    eval_runs: Any = None,
) -> bool:
    """Reencola o descarta. True si el job sigue en la cola.

    Si el reencolado o la DLQ fallan, el error sube. El bucle no confirma el job:
    sigue en vuelo y la reclamación lo reintenta. Tragarse el fallo y devolver
    confirmaba un job que no había llegado ni a la cola ni a la DLQ.
    """
    try:
        return _requeue_or_drop(
            queue, request, max_attempts=max_attempts, error=error, eval_runs=eval_runs
        )
    except Exception:
        logger.exception(
            "No se pudo reencolar ni mandar a la DLQ %s; el job sigue en vuelo",
            request.review_key,
        )
        raise


def _on_mount_failure(
    queue: ReviewQueue,
    request: ReviewRequest,
    exc: BaseException,
    *,
    settings: Settings,
    max_attempts: int | None = None,
    eval_runs: Any = None,
) -> None:
    """Un fallo al montar el grafo de una review no pierde el job.

    `prepare_review` lee el almacén y el checkpointer y `build_runtime` relee el
    perfil y el YAML: cualquiera puede fallar por la misma causa por la que
    fallaría la review. El job ya salió de la cola, así que el camino es el mismo
    que el de un fallo de trabajo: reencolar o, agotados los intentos, la DLQ.

    Un modelo que el registro no admite (036 D5, D13) no cambia reintentando: va a
    la DLQ con el motivo, sin gastar intentos, y no cae al modelo del YAML.
    """
    if isinstance(exc, ModelsConfigError):
        logger.error("Review %s: modelos no disponibles (%s)", request.review_key, exc)
        log = _remember_failure(queue, request, exc)
        try:
            reason = f"modelos no disponibles: {exc}"
            queue.dead_letter(request, reason=reason, error=log)
            _drop_eval(eval_runs, request, reason)
        except Exception:
            logger.exception("No se pudo mandar %s a la DLQ", request.review_key)
            raise
        _forget_failure(queue, request.review_key)
        return
    if is_transient(exc):
        logger.warning(
            "Fallo transitorio montando la review %s (%s); se reencola",
            request.review_key,
            type(exc).__name__,
        )
    else:
        logger.exception("Fallo montando la review %s", request.review_key)
    log = _remember_failure(queue, request, exc)
    kept = _requeue_quietly(
        queue,
        request,
        eval_runs=eval_runs,
        max_attempts=max_attempts if max_attempts is not None else settings.max_review_attempts,
        error=log,
    )
    if not kept:
        _forget_failure(queue, request.review_key)


def _mount_or_requeue(
    settings: Settings,
    store: Any,
    saver: Any,
    queue: ReviewQueue,
    request: ReviewRequest,
    *,
    vcs: VcsPort | None,
    chat: ChatPort | None,
    progress: ProgressPort | None,
    registry: ModelRegistry | RegistryProvider | None,
    cancellation: Any,
    budget_client: Any,
    max_attempts: int | None = None,
    eval_runs: Any = None,
) -> MountedReview | None:
    """Grafo y foto de esta review, o `None` si no se pudo montar y ya se reencoló.

    Montar (leer la foto, releer perfil y YAML, compilar) puede fallar igual que
    el trabajo. El job ya salió de la cola, así que un fallo pasa por el mismo
    camino de error y el bucle sigue con el siguiente.
    """
    try:
        return _review_runtime(
            settings,
            store,
            saver,
            request,
            vcs=vcs,
            chat=chat,
            progress=progress,
            registry=registry,
            cancellation=cancellation,
            budget_client=budget_client,
        )
    except Exception as exc:
        _on_mount_failure(
            queue,
            request,
            exc,
            settings=settings,
            max_attempts=max_attempts,
            eval_runs=eval_runs,
        )
        return None


class MountedReview(NamedTuple):
    """Lo que el bucle necesita de una review ya montada."""

    graph: ReviewGraph
    dial_snapshot: dict[str, object]
    ceilings: tuple[int | None, float | None]
    engine: str
    # Modelo del CLI con el motor claude; `None` con llm.
    cli_model: str | None
    # Perfil publicado (040 D7): viaja con la wave al sandbox, que no lee la base.
    profile: dict[str, Any] | None = None
    # Prompt publicado del rol `cli`. Vacío con el motor llm.
    cli_instructions: str = ""
    # Lo publicado con el motor y los modelos de la review: la traza (079) lee aquí
    # sus diales y la versión de la política.
    settings: Settings | None = None


def _review_runtime(
    settings: Settings,
    store: Any,
    saver: Any,
    request: ReviewRequest,
    *,
    vcs: VcsPort | None,
    chat: ChatPort | None,
    progress: ProgressPort | None,
    registry: ModelRegistry | RegistryProvider | None,
    cancellation: Any,
    budget_client: Any,
) -> MountedReview:
    """Grafo de *esta* review, montado con la foto de diales que le toca.

    Fuera del bucle para poder probarlo con una cola y un checkpointer falsos: es
    la costura que decide si lo publicado llega de verdad a una review. El motor y
    los modelos salen de la foto (036): con `llm`, el grafo se monta con un
    registro cuyos roles son los de la review.

    Un borrado (`forget`) solo usa el checkpointer: monta con el registro base,
    para que un modelo fijado que ya no está en el registro no lo mande a la DLQ.
    """
    from agent_review.engines import CLI_ROLE
    from agent_review.panel_config import apply_document

    if request.goldset and not request.forget:
        # Aunque el bucle ya lo haya forzado: un montaje directo no puede salir en claude.
        request = request.model_copy(update={"engine": "llm"})
        vcs = vcs_for(request, vcs)
    effective, dial_snapshot = prepare_review(settings, store, saver, request, registry=registry)
    if request.goldset and not request.forget:
        effective = goldset_settings(effective)
    _engine, models = _snapshot_choice(dial_snapshot)
    # Los techos del CLI salen de la foto y el worker los manda en la llamada.
    cli_model = models.get(CLI_ROLE) if effective.review_engine == "claude" else None
    # El borrado no hereda el modelo pineado: si ya no está en el registro,
    # `for_settings` lo instalaría y `port_for` reventaría antes de olvidar el hilo.
    registry_settings = (
        apply_document(settings, store.read().overrides) if request.forget else effective
    )
    review_registry = _registry_for(registry, registry_settings)
    if effective.review_engine == "llm" and review_registry is not None and not request.forget:
        review_registry = review_registry.for_review(models)
    graph = build_runtime(
        effective,
        vcs=vcs,
        chat=chat,
        progress=progress,
        checkpointer=saver,
        registry=review_registry,
        cancellation=cancellation,
        budget_client=budget_client,
        probe_models=False,
        degraded=request.degraded,
        cli_model=cli_model,
    )
    return MountedReview(
        graph=graph,
        dial_snapshot=dial_snapshot,
        ceilings=_claude_ceilings(dial_snapshot),
        engine=effective.review_engine,
        cli_model=cli_model,
        profile=load_profile(effective),
        cli_instructions=str(role_body(effective.node_prompts, "cli")["instructions"]),
        settings=effective,
    )


class _ProfiledFixQueue:
    """Cola de fixes de una review: cada wave lleva el perfil publicado (040 D7).

    El `sandbox-runner` y el worker de fixes no leen la base de datos. El perfil
    con el que se verifica es el que montó esta review, igual que los techos del
    CLI viajan en `POST /run`.
    """

    def __init__(self, inner: FixQueue, profile: Mapping[str, Any]) -> None:
        self._inner = inner
        self._profile = dict(profile)

    def enqueue(self, job: FixJob) -> None:
        self._inner.enqueue(job.model_copy(update={"profile": self._profile}))

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)


def with_profile(fix_queue: FixQueue | None, profile: Mapping[str, Any] | None) -> FixQueue | None:
    """La cola de fixes, con el perfil de la review si lo hay."""
    if fix_queue is None or profile is None:
        return fix_queue
    return cast(FixQueue, _ProfiledFixQueue(fix_queue, profile))


def sweep_pending(
    settings: Settings,
    queue: ReviewQueue,
    *,
    pending: PendingStore | None = None,
    claims: IdempotencyStore | None = None,
) -> list[ReviewRequest]:
    """Encola las ingestas vencidas y solo entonces las marca degradadas.

    El orden es el de `sweep_expired`: si `enqueue` falla, el registro sigue
    vencido y el siguiente barrido lo vuelve a ver. Una degradada antigua (sin
    `degraded_enqueued_at`) se reintenta; la marca evita reencolarla en cada
    pasada.

    La cola no deduplica (`RPUSH`). El claim es el de la idempotencia del
    webhook, sobre el hilo degradado (`thread_id`, sufijo `:partial`): reclamar
    `review_key` taparía la pasada completa, que usa esa misma clave. Si el
    claim ya existe, no se encola otra vez y sí se persiste la marca.
    """
    pending = pending if pending is not None else build_pending(settings)
    if claims is None and isinstance(pending, RedisPendingStore):
        claims = RedisIdempotencyStore(url=settings.redis_url)
    enqueued: list[ReviewRequest] = []
    for review in pending.due():
        if review.degraded_enqueued_at is not None:
            continue
        request = review.request.model_copy(update={"degraded": True})
        claim_key = request.thread_id
        owned = claims is None or claims.claim(claim_key)
        if owned:
            try:
                queue.enqueue(request)
            except Exception:
                if claims is not None:
                    try:
                        claims.release(claim_key)
                    except Exception:
                        logger.exception(
                            "No se pudo liberar la clave %s; queda reclamada", claim_key
                        )
                raise
        pending.mark_degraded_enqueued(review.key)
        if not owned:
            logger.info(
                "Ingesta vencida para %s ya reclamada; no se duplica el encolado",
                review.key,
            )
            continue
        enqueued.append(request)
        logger.warning(
            "Ingesta vencida para %s; review degradada encolada (faltan: %s)",
            review.key,
            ", ".join(review.missing) or "nada",
        )
    return enqueued


def _keep_going(name: str, step: Callable[..., object]) -> None:
    """Un barrido que falla se anota. No sale del bucle: el poll sigue.

    Reclamar, barrer y podar comparten el mismo hilo que saca jobs. Una
    excepcion sin esta frontera tumba el proceso y deja de consumir la cola.
    """
    try:
        step()
    except Exception:
        logger.exception("%s fallo; el bucle sigue", name)


def run_forever(
    *,
    settings: Settings | None = None,
    queue: ReviewQueue | None = None,
    graph: ReviewGraph | None = None,
    pending: PendingStore | None = None,
    paused: PausedStore | None = None,
    fix_queue: FixQueue | None = None,
    poll_s: float = 5.0,
    sweep_s: float = 30.0,
    prune_s: float = 3600.0,
) -> None:
    from agent_review.prompt_assembly import ensure_manifest

    ensure_manifest()
    settings = settings or get_settings()
    owns_runtime = graph is None
    if not owns_runtime:
        require_production_secrets(settings)
    logging.basicConfig(level=settings.log_level)
    queue = queue or build_queue(settings)
    fix_queue = fix_queue if fix_queue is not None else build_fix_queue(settings)
    # Teams se monta si hay secretos; cada job lo usa si lo publicado lo enciende.
    teams_chat = build_teams_chat(settings)
    chat: ChatPort | None = None
    # El progreso se construye aparte para poder limpiarlo al cerrar cada pasada
    # (OP8) y para que `build_runtime` reciba el mismo objeto.
    progress = build_progress(settings)
    # Cancelacion (019 OP28): el mismo adaptador que instala `build_runtime` en el
    # *seam* de nodo, aqui para abortar al desencolar los jobs ya cancelados.
    cancellation = build_cancellation(settings)
    # El worker guarda el VCS para el enlace del aviso de pausa. Con un grafo
    # inyectado (tests) no lo hay y el aviso sale sin enlace.
    vcs: VcsPort | None = None
    saver: Any = None
    registry: ModelRegistry | None = None
    registries: RegistryProvider | None = None
    budget_client: Any = None
    config_store: Any = None
    live = LiveDials(settings)
    if owns_runtime:
        from agent_review.config_store import build_config_store
        from agent_review.redis_utils import build_redis_client

        config_store = build_config_store(settings)
        # Un único proveedor del registro (040 D7): lo publicado, rehecho cuando
        # cambia. Se monta sin mirar el interruptor del LLM, que es un dial: cada
        # review decide si lo usa (040 D9). Se sondea el de arranque; uno publicado
        # después ya se validó al publicarlo.
        registries = RegistryProvider(settings, config_store)
        registry = registries.current()
        validate_models(registry)
        live = LiveDials(settings, config_store)
        live.refresh()
        # Los parámetros de arranque ya son diales: el VCS, el progreso y el log
        # se montan con lo sembrado, no con el default del código.
        settings = live.settings
        require_production_secrets(settings)
        logging.getLogger().setLevel(settings.log_level)
        progress = build_progress(settings)
        vcs = build_vcs(settings)
        if settings.redis_url.strip():
            budget_client = build_redis_client(settings.redis_url)
        # Cola, checkpointer y registro: una vez. El grafo de cada review se monta
        # en el bucle. Este sirve para reconciliar hilos: `get_state` no usa diales.
        saver = build_checkpointer(settings.database_url, required=is_production(settings))
        graph = build_runtime(
            settings,
            vcs=vcs,
            chat=chat,
            progress=progress,
            checkpointer=saver,
            registry=registry,
            cancellation=cancellation,
            budget_client=budget_client,
            probe_models=False,
        )
    if graph is None:
        # Solo un grafo inyectado puede llegar aquí sin runtime montado, y ya se
        # comprobó arriba; el `raise` deja el tipo estrechado para el bucle.
        raise RuntimeError("el worker no tiene grafo")
    pending_store = pending if pending is not None else build_pending(settings)
    # TTL de decisión y retención: lo publicado cuando se pausa o se escribe.
    paused_store = (
        paused
        if paused is not None
        else build_paused(settings, decision_ttl_s=lambda: live.settings.decision_ttl_s)
    )
    history = build_history(
        settings, retention_days=lambda: live.settings.checkpoint_retention_days
    )
    meta_store = build_meta_store(settings)
    # Los dos motores conviven (036 D3): el runner se construye siempre que el
    # despliegue lo tenga, y cada job usa el motor de su foto.
    http_runner: HttpClaudeRunner | None = None
    claude_store: ClaudeArtifactStore | None = None
    if settings.claude_runner_url.strip() or settings.review_engine == "claude":
        claude_store = ClaudeArtifactStore(root=settings.claude_artifact_root)
        http_runner = build_claude_runner(settings)
    if owns_runtime and budget_client is not None:
        # Qué motores y qué modelos puede montar este worker (036 D4): el panel solo
        # ofrece eso. Un hilo aparte, como el latido.
        from agent_review.deployment import (
            announce_deployment,
            announce_knobs,
            deployment_snapshot,
            knobs_from,
        )
        from agent_review.engines import engines_snapshot, start_announcer

        announced_registries, announced_runner = registries, http_runner
        # Qué secretos faltan para cada interruptor de integración: el panel no los
        # ve y no deja encender uno incompleto (040 D9). El entorno no cambia en vivo.
        integrations = integrations_status(settings)
        # La foto y los parámetros de runtime salen de lo publicado en cada anuncio.

        def _announce() -> dict[str, object]:
            current = live.refresh()
            announce_knobs(budget_client, knobs_from(current))
            announce_deployment(budget_client, deployment_snapshot(current))
            return engines_snapshot(
                announced_registries.current() if announced_registries is not None else None,
                announced_runner,
                integrations=integrations,
            )

        start_announcer(budget_client, _announce)
    saver = saver if saver is not None else getattr(graph, "checkpointer", None)
    logger.info("Worker de reviews arrancado (Fase 2)")
    last_sweep = time.monotonic()
    last_prune = time.monotonic()
    start_heartbeat()
    start_inflight_heartbeat(queue)
    eval_store = None
    if owns_runtime:
        from agent_review.eval_runs import try_store

        eval_store = try_store(settings.database_url, timeout=1)
    while True:
        _keep_going("reclamar jobs en vuelo", queue.reclaim_inflight)
        request = queue.dequeue(timeout_s=poll_s)
        if request is not None:
            should_ack = True
            try:
                # Lo publicado al tomar el job manda en el bucle (040 D9).
                current = live.refresh()
                if owns_runtime:
                    eval_store = _eval_store_for(eval_store, request, current.database_url)
                chat = teams_chat if current.teams_enabled else None
                try:
                    request, job_vcs, job_chat = bind_goldset_job(request, vcs, chat)
                except GoldsetError as exc:
                    logger.error("Gold set de %s inutilizable: %s", request.review_key, exc)
                    try:
                        queue.dead_letter(request, reason=str(exc), error=str(exc))
                        _drop_eval(eval_store, request, str(exc))
                    except Exception:
                        logger.exception("No se pudo descartar %s", request.review_key)
                        should_ack = False
                    continue
                active = graph
                dial_snapshot: Mapping[str, object] | None = None
                claude_max_turns: int | None = None
                claude_timeout_s: float | None = None
                engine: str = settings.review_engine
                claude_model: str | None = settings.claude_model
                claude_instructions: str | None = None
                job_fix_queue: FixQueue | None = fix_queue
                trace_settings: Settings | None = current
                if owns_runtime:
                    mounted = _mount_or_requeue(
                        settings,
                        config_store,
                        saver,
                        queue,
                        request,
                        vcs=job_vcs,
                        chat=job_chat,
                        progress=progress,
                        registry=registries,
                        cancellation=cancellation,
                        budget_client=budget_client,
                        max_attempts=current.max_review_attempts,
                        eval_runs=eval_store,
                    )
                    if mounted is None:
                        continue
                    job_fix_queue = with_profile(fix_queue, mounted.profile)
                    active = mounted.graph
                    dial_snapshot = mounted.dial_snapshot
                    claude_max_turns, claude_timeout_s = mounted.ceilings
                    engine = mounted.engine
                    claude_model = mounted.cli_model
                    claude_instructions = mounted.cli_instructions or None
                    trace_settings = mounted.settings or current
                job_runner = http_runner if engine == "claude" else None
                if engine == "claude" and job_runner is None and not request.forget:
                    _engine_unavailable(queue, request)
                    continue
                dispatch_job(
                    queue,
                    active,
                    request,
                    max_attempts=current.max_review_attempts,
                    paused=paused_store,
                    chat=job_chat,
                    vcs=job_vcs,
                    fix_queue=_with_wave_attempts(job_fix_queue, current.max_fix_attempts_job),
                    fix_ttl_s=current.fix_verify_ttl_s,
                    progress=progress,
                    cancel=cancellation,
                    history=history,
                    meta_store=meta_store,
                    reasoning=settings.reasoning_stream_enabled,
                    claude_runner=job_runner,
                    claude_store=claude_store if job_runner is not None else None,
                    claude_session=_session_probe(job_runner, claude_model),
                    claude_health=job_runner.healthy if job_runner is not None else None,
                    park_link=panel_claude_link(current),
                    expected_repo=settings.configured_repo(),
                    dial_snapshot=dial_snapshot,
                    claude_max_turns=claude_max_turns,
                    claude_timeout_s=claude_timeout_s,
                    claude_model=claude_model,
                    claude_instructions=claude_instructions,
                    eval_runs=eval_store,
                    eval_settings=current,
                    trace_settings=trace_settings,
                )
            except Exception:
                logger.exception(
                    "Review %s: no se pudo despachar; el job sigue en vuelo",
                    request.review_key,
                )
                should_ack = False
            finally:
                if should_ack:
                    queue.ack()
            continue
        # La cola esta vacia: es el momento de aplicar los TTL (ingesta y decision).
        now = time.monotonic()
        if now - last_sweep >= live.settings.fix_sweep_s:
            live.refresh()
            published = live.settings
            gateway_model = published.claude_gateway_model
            if http_runner is not None:
                _keep_going(
                    "parking de claude",
                    lambda model=gateway_model: sweep_claude_parking(queue, http_runner, model),
                )
            _keep_going("espera de cupo", lambda: release_quota_wait(queue))
            _keep_going("espera del cluster", lambda: release_cluster_wait(queue))
            _keep_going(
                "ingesta",
                lambda current=published: sweep_pending(current, queue, pending=pending_store),
            )
            _keep_going("pausas vencidas", lambda: sweep_expired(paused_store, queue))
            _keep_going("fixes vencidos", lambda: sweep_fix_expired(paused_store, queue))
            last_sweep = now
        # La poda lista todos los hilos (escaneo caro en Postgres): va con su propio
        # intervalo, mucho mas largo que los TTL.
        if saver is not None and now - last_prune >= prune_s:
            _keep_going(
                "poda",
                lambda: _prune_live(
                    live, saver, paused_store, teams_chat, vcs, fix_queue, history, graph
                ),
            )
            last_prune = now


def _prune_live(
    live: LiveDials,
    saver: Any,
    paused_store: PausedStore,
    teams_chat: ChatPort | None,
    vcs: VcsPort | None,
    fix_queue: FixQueue | None,
    history: Any,
    graph: ReviewGraph,
) -> None:
    """Poda con lo publicado ahora: retención, Teams e intentos de la wave (040 D9)."""
    current = live.refresh()
    _prune_idle(
        saver,
        paused_store,
        teams_chat if current.teams_enabled else None,
        vcs,
        _with_wave_attempts(fix_queue, current.max_fix_attempts_job),
        current,
        history,
        graph,
    )


def _prune_idle(
    saver: Any,
    paused_store: PausedStore,
    chat: Any,
    vcs: VcsPort | None,
    fix_queue: FixQueue | None,
    settings: Settings,
    history: Any,
    graph: ReviewGraph,
) -> None:
    """Reconciliacion y poda. El llamador atrapa el fallo para no tumbar el poll."""
    latest = latest_checkpoints(saver)
    if latest is not None:
        # Antes de podar: repone las pausas que el inbox perdio, para que
        # la poda (y el barrido del TTL) las vean.
        reconcile_paused(
            graph,
            paused_store,
            chat=chat,
            vcs=vcs,
            fix_queue=fix_queue,
            fix_ttl_s=settings.fix_verify_ttl_s,
            thread_ids=paused_thread_ids(saver, latest=latest),
        )
        # Dos estrategias sobre el mismo listado: los completados antiguos
        # (politica por defecto) y los `fix_wait` vencidos (F21). Los
        # `human` que sobreviven a la primera quedan intocables en ambas.
        prune_completed_threads(
            saver,
            older_than_days=settings.checkpoint_retention_days,
            paused_threads=[review.review_key for review in paused_store.all()],
            latest=latest,
        )
        prune_fix_threads(
            saver,
            max_age_s=settings.fix_wait_max_age_s,
            paused_kinds=paused_thread_kinds(saver, latest=latest),
            latest=latest,
        )
    # El histórico vive lo mismo que el detalle al que enlaza (021 R9).
    if history is not None:
        history.prune(older_than_days=settings.checkpoint_retention_days)


def sweep_claude_parking(queue: ReviewQueue, runner: HttpClaudeRunner, gateway_model: str) -> None:
    """Suelta lo aparcado que ya puede correr (036 D15).

    La sesión de Anthropic y el gateway del clúster se miran por separado: cada
    sonda suelta solo lo que resuelve.
    """
    claude_blocker(queue, lambda: runner.blocker("claude"), releases=("session",))
    claude_blocker(queue, lambda: runner.blocker(gateway_model), releases=("gateway",))


def _session_probe(
    runner: HttpClaudeRunner | None, model: str | None
) -> Callable[[], str | None] | None:
    """Sonda de `GET /session` para el modelo de esta review, o `None` sin CLI."""
    if runner is None:
        return None
    return lambda: runner.blocker(model)


def _engine_unavailable(queue: ReviewQueue, request: ReviewRequest) -> None:
    """Motor claude sin runner en este worker: a la DLQ con el motivo (036 D5)."""
    logger.error(
        "Review %s pide el motor claude y este worker no tiene CLAUDE_RUNNER_URL",
        request.review_key,
    )
    queue.dead_letter(
        request, reason="motor claude no disponible: el worker no tiene CLAUDE_RUNNER_URL"
    )


def start_heartbeat(path: str = HEARTBEAT_PATH, interval_s: float = 10.0) -> None:
    """Lanza el latido en un hilo aparte y devuelve el control.

    Refrescar el latido solo entre polls lo ataria a la duracion de la review: una
    review larga (B3 es secuencial) dejaria el fichero viejo y el healthcheck
    reiniciaria un worker que esta trabajando. Con un hilo independiente el latido
    mide "el proceso sigue vivo", no "el bucle esta en reposo".
    """

    def _loop() -> None:
        while True:
            _touch_heartbeat(path)
            time.sleep(interval_s)

    threading.Thread(target=_loop, name="reviews-heartbeat", daemon=True).start()


def _touch_heartbeat(path: str = HEARTBEAT_PATH) -> None:
    """Refresca el latido que usa el healthcheck para saber que el worker vive.

    El proceso puede morir sin que nadie lo note (hoy no hay watchdog): el latido
    convierte "el contenedor sigue arriba" en "el bucle sigue corriendo". Si el
    fichero se queda viejo, `restart: unless-stopped` lo re-arranca.
    """
    try:
        Path(path).write_text(str(time.time()), encoding="utf-8")
    except OSError:
        logger.debug("No se pudo escribir el latido del worker en %s", path)


def main() -> None:
    try:
        run_forever()
    finally:
        # Lo que quedó en la cola de trazas sale antes de apagar (079, decisión 6).
        tracing.close()


if __name__ == "__main__":
    main()
