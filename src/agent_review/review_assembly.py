"""Del documento de diales al grafo `llm`: lo comparten el worker y el harness (088 AF2).

El worker monta cada review con sus puertos de producción (VCS real, Redis,
lector del clon). El harness del gold set monta el mismo grafo con los suyos
(VCS del caso, lector de fixtures, puertos de grabación o *replay*). Lo que sale
de `Settings` y del perfil (personas, verificador y argumentos de `build_graph`)
vive aquí, para que la medida corra el grafo de producción y no una copia.

Este módulo no construye ningún puerto con red: los recibe.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any, Protocol

from langgraph.types import RetryPolicy

from agent_review.adapters.llm_grouper import LlmGrouper
from agent_review.adapters.llm_reviewer import LlmReviewer
from agent_review.adapters.llm_verifier import LlmVerifier
from agent_review.adapters.null_reviewer import NullReviewer
from agent_review.adapters.tool_loop import ReviewToolsOptions
from agent_review.adapters.tooling_reviewer import ToolingReviewer
from agent_review.adapters.tooling_source import FileToolingOutputSource
from agent_review.errors import is_transient
from agent_review.fix.delivery import DeliveryFormatter, DiffFormatter, SuggestionFormatter
from agent_review.models_config import REVIEW_ROLES
from agent_review.node_prompts import orchestrator_guide_texts, role_body
from agent_review.policy.engine import PolicyEngine, load_policy
from agent_review.ports.budget import BudgetPort
from agent_review.ports.context import ContextLimits, ContextReaderPort
from agent_review.ports.grouper import GrouperPort
from agent_review.ports.llm import LlmPort
from agent_review.ports.reasoning import ReasoningSink
from agent_review.ports.reviewer import ReviewerPort
from agent_review.ports.tooling import ToolingOutputSource
from agent_review.ports.vcs import VcsPort
from agent_review.ports.verifier import VerifierPort
from agent_review.profile import (
    context_denylist,
    context_doc_paths,
    context_docs,
    fix_recipes,
    scope_classes,
    scope_surfaces,
)
from agent_review.settings import Settings

# Abre un lector de contexto para una review: repo, head, base y diff.
OpenReader = Callable[[str, str, str, str], ContextReaderPort]


class RoleModels(Protocol):
    """Lo que el montaje necesita del registro: qué rol tiene modelo y su puerto.

    `ModelRegistry` lo cumple. El harness da otro que envuelve cada puerto con su
    rol (grabación o *replay*).
    """

    @property
    def roles(self) -> Mapping[str, str]: ...

    def model_for(self, role: str) -> str | None: ...

    def port_for(self, role: str) -> LlmPort | None: ...


def persona_roles(models: RoleModels) -> list[str]:
    """Roles de persona que de verdad revisan: los que tienen modelo."""
    return [role for role in REVIEW_ROLES if models.port_for(role) is not None]


def persona_reviewers(
    settings: Settings,
    *,
    models: RoleModels,
    profile: Mapping[str, Any],
    budget: BudgetPort,
    reader: Callable[[], OpenReader] | None,
    reasoning_sink_for: Callable[[str], ReasoningSink | None],
    tooling_source: ToolingOutputSource | None = None,
    degraded: bool = False,
) -> list[ReviewerPort]:
    """Personas a partir del perfil del repo y de los diales.

    La persona estática entra si el perfil declara `checks.typecheck`. Cada
    persona LLM usa el modelo de su rol y gasta del presupuesto **compartido**,
    con un tope blando de `2 * total / N` (017 B10).

    `reader` se llama una sola vez y solo si algún rol con modelo está en
    `review_tools_roles`: sin uno que lea, el worker no monta el VCS para nada.
    `reasoning_sink_for` da el destino del razonamiento de cada rol: el worker
    comparte uno; el harness da a cada rol el suyo, que etiqueta lote y turno.
    """
    reviewers: list[ReviewerPort] = []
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

    roles = persona_roles(models)
    # B10: «el primero que llega» sobre el contador comun, con un tope blando por
    # persona de `2 * total / N`. Sin él, una persona con un prompt grande se lleva
    # todo el presupuesto y las demas no revisan.
    limit = 2 * settings.llm_budget_tokens_per_pr // len(roles) if roles else None
    tools_roles = frozenset(settings.review_tools_roles_list) & frozenset(roles)
    open_reader = reader() if tools_roles and reader is not None else None
    tool_limits = (
        ContextLimits(
            max_turns=settings.review_tools_max_turns,
            max_calls=settings.review_tools_max_calls,
            max_bytes=settings.review_tools_max_bytes,
            calls_per_turn=settings.review_tools_calls_per_turn,
        )
        if open_reader is not None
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
        llm = models.port_for(role)
        if llm is None:
            continue
        uses_tools = role in tools_roles and open_reader is not None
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
                reasoning_sink=reasoning_sink_for(role),
                batch_retries=settings.llm_batch_retries,
                reader_factory=open_reader if uses_tools else None,
                tool_limits=tool_limits if uses_tools else None,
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


def llm_verifier(
    settings: Settings,
    *,
    llm: LlmPort,
    open_reader: OpenReader,
    budget: BudgetPort | None,
) -> LlmVerifier:
    """Verificador adversarial L2 con los textos del dial y sus topes (009 VF7)."""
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


def llm_grouper(settings: Settings, *, llm: LlmPort, budget: BudgetPort | None) -> LlmGrouper:
    """Agrupador de repetidos (096 D8). Va en serie si el verificador va en serie."""
    return LlmGrouper(llm, budget=budget, width=settings.verifier_max_concurrent)


def review_policy(settings: Settings) -> PolicyEngine:
    """La política publicada bajo su techo de autonomía."""
    return load_policy(settings.autonomy_policy, max_autonomy=settings.max_autonomy)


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


def build_delivery(settings: Settings) -> DeliveryFormatter:
    """Formato de entrega del parche verificado (E6). `diff` hasta que R1 confirme
    que Bitbucket aplica `suggestion`."""
    if settings.fix_delivery.strip().lower() == "suggestion":
        return SuggestionFormatter()
    return DiffFormatter()


def graph_arguments(
    settings: Settings,
    *,
    models: RoleModels,
    profile: Mapping[str, Any],
    vcs: VcsPort,
    reviewers: Sequence[ReviewerPort],
    verifier: VerifierPort | None,
    policy: PolicyEngine,
    grouper: GrouperPort | None = None,
    verification_enabled: bool = False,
    list_solutions: Callable[[str, str, str, str], Sequence[str]] | None = None,
    git_diff: Any = None,
    group_store: Any = None,
) -> dict[str, Any]:
    """Argumentos de `build_graph` que salen de los diales, del perfil y del registro.

    Quedan fuera los puertos que solo tiene el worker (canal, fixer, progreso,
    cancelación): los añade quien llama. `list_solutions`, `git_diff` y
    `group_store` también los inyecta quien llama; sin ellos, el grafo sigue sin
    esas fuentes, como el worker sin runner ni base.
    """
    docs = context_docs(dict(profile))
    orchestrator = models.port_for("orchestrator")
    return {
        "vcs": vcs,
        "reviewers": list(reviewers),
        "policy": policy,
        "verifier": verifier,
        "grouper": grouper,
        "delivery": build_delivery(settings),
        "fix_recipes": fix_recipes(settings),
        "scope_ignore": settings.scope_ignore,
        "scope_classes": scope_classes(dict(profile)),
        "context_doc_paths": context_doc_paths(docs),
        "context_docs": docs,
        "scope_surfaces": scope_surfaces(dict(profile)),
        "retry_policy": node_retry_policy(settings),
        "verification_enabled": verification_enabled,
        "budget_total": settings.llm_budget_tokens_per_pr,
        "verifier_max_findings": settings.verifier_max_findings,
        "verifier_max_concurrent": settings.verifier_max_concurrent,
        "verifier_require_verified_for": settings.verifier_require_verified_for_list,
        "orchestrator": orchestrator,
        # Guías de `depth`, `intent` y `select` del dial (088 AF27). El harness
        # usa `Settings()` sin documento publicado: le llegan las de fábrica.
        "orchestrator_guides": orchestrator_guide_texts(settings.node_prompts),
        "list_solutions": list_solutions if orchestrator is not None else None,
        "diff_strategy": settings.llm_diff_strategy,
        "batch_max_chars": settings.llm_batch_max_chars,
        "moved_min_lines": settings.scope_moved_min_lines,
        "group_max_batches": settings.scope_group_max_batches,
        "map_max_chars": settings.scope_map_max_chars,
        "large_review_max_chars": settings.large_review_max_chars,
        "diff_pages_per_review": settings.review_tools_diff_pages_per_review,
        "git_diff": git_diff,
        "diff_denylist": context_denylist(dict(profile)),
        "group_store": group_store,
        "seams_llm": models.port_for("seams"),
        "seams_model": models.model_for("seams") or "",
        "role_models": {role: models.model_for(role) or "" for role in models.roles},
    }
