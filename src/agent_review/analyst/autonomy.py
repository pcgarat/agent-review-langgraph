"""Qué puede aplicarse sin una persona (090 D8 y D9). Sin red, sin base y sin ficheros.

Cada función devuelve lo que falta, en texto para el escritorio. Vacío es que se puede.
Los motivos hablan de los casos apartados: no salen del escritorio (D7).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from agent_review.analyst.guard import is_protected
from agent_review.analyst.judge_run import GRAPH_PATHS
from agent_review.analyst.verdict import BETTER, GroupScore, Verdict
from agent_review.globs import matches_any
from agent_review.panel_config import catalog, factory_values, initial_values
from agent_review.settings import Settings

PROPOSE = "propone"
APPLY = "aplica"
APPLY_ALL = "aplica-todo"
# De menos a más.
LEVELS = (PROPOSE, APPLY, APPLY_ALL)

MIN_HELD_CASES = 5

# El corrector no entra en la medida: ni se compara ni se toca solo.
_UNMEASURED_ROLES = frozenset({"fixer"})
_TUNING_SECTIONS = frozenset(
    {"Motor", "Nodos", "Presupuesto y lotes", "Verificador", "Bucle de lectura"}
)
# De esas secciones, lo que el `juez` no mide: el motor, el CLI, el corrector y lo que el
# harness fija (corre en serie) o no ejercita (los reintentos).
UNMEASURED_DIALS = frozenset(
    {
        "review_engine",
        "claude_model",
        "llm_model_fixer",
        "llm_max_concurrent_calls",
        "llm_batch_retries",
        "verifier_max_concurrent",
    }
)
# Se compara, pero no se cambia solo: lleva direcciones de proveedores.
_COMPARED_ONLY = frozenset({"models_registry"})

# También se comparan, y tampoco se cambian solos: el grafo medido los lee, pero deciden
# qué se publica y qué parte del repo se mira.
_READ_BY_GRAPH = frozenset({"autonomy_policy", "repo_profile", "scope_ignore"})

# Lo único que se acepta solo: lo que corre el grafo que mide el `juez`. Es una lista
# cerrada, fichero a fichero: un módulo nuevo lo acepta una persona hasta que se añada.
# Faltan a propósito `graph/build.py` (la aprobación, los arreglos y la publicación, que el
# `juez` no ejercita), `policy/`, `profile.py` y `adapters/text_utils.py` (tapa secretos).
_MERGEABLE = (
    *(
        f"src/agent_review/{name}.py"
        for name in (
            "adapters/citation_lines",
            "adapters/llm_grouper",
            "adapters/llm_reviewer",
            "adapters/llm_verifier",
            "adapters/tool_loop",
            "change_map",
            "diff_page",
            "diff_reduce",
            "gate",
            "group_diff",
            "group_plan",
            "notebook",
            "orchestrator",
            "outline",
            "output_budgets",
            "prompt_assembly",
            "ranking",
            "reviewer_prompts",
            "scope",
            "verification/l0",
        )
    ),
    # Las del corrector y `cli` no entran en la medida.
    *(
        f"src/agent_review/personas/{name}.md"
        for name in ("arch", "depth", "intent", "seams", "select", "verifier")
    ),
    # La ayuda acompaña al cambio y no se ejecuta.
    "src/agent_review/help/**.md",
    "contracts/**",
    "image/claude/skills/ce-code-review/references/**",
    "tests/**",
    "docs/**",
    "context.md",
)
# Lo que da permisos o fija los topes del propio analista: tampoco se acepta solo, y el
# motivo lo dice. Una mejora de verdad podría traer dentro más autonomía para la siguiente.
_PERMISSIONS = (
    "src/agent_review/settings.py",
    "src/agent_review/panel_config.py",
    "src/agent_review/config_store.py",
    "src/agent_review/migrations.py",
    "src/agent_review/deployment.py",
    "src/agent_review/web/**",
)


def lowest(*levels: str) -> str:
    """El más prudente. Uno desconocido vale como `propone`."""
    known = [LEVELS.index(level) if level in LEVELS else 0 for level in levels]
    return LEVELS[min(known, default=0)]


def measured_dials() -> frozenset[str]:
    """Los diales que lee el grafo que mide el `juez`."""
    return frozenset(
        item.name
        for item in catalog()
        if item.section in _TUNING_SECTIONS and item.name not in UNMEASURED_DIALS
    )


def verdict_missing(verdict: Verdict) -> list[str]:
    """Lo que le falta al veredicto para fiarse de él sin una persona (D9)."""
    seen, held = verdict.seen, verdict.held
    if not verdict.accepted or seen is None or held is None:
        return ["el juez no confirma la mejora en los casos vistos y en los apartados"]
    missing = [
        f"en los casos {name} no hay una mejora clara"
        for name, group in (("vistos", seen), ("apartados", held))
        if group.verdict != BETTER
    ]
    if held.cases < MIN_HELD_CASES:
        missing.append(f"hacen falta {MIN_HELD_CASES} casos apartados y hay {held.cases}")
    missing += [
        f"en los casos {name} publica más trampas"
        for name, group in (("vistos", seen), ("apartados", held))
        if _more_traps(group)
    ]
    return missing


def _more_traps(group: GroupScore) -> bool:
    """Aunque quepan en el ruido. Sin la cifra, se da por que sí."""
    before, after = group.current.get("trampas"), group.candidate.get("trampas")
    return before is None or after is None or after > before


def has_settings(proposal: Mapping[str, Any]) -> bool:
    return any(proposal.get(part) for part in ("guias", "modelos", "diales"))


def touches_graph(files: Iterable[str]) -> bool:
    return any(path.startswith(tuple(f"{root}/" for root in GRAPH_PATHS)) for path in files)


def merge_missing(files: Iterable[str]) -> list[str]:
    """Las rutas que impiden aceptar el código solo."""
    outside: list[str] = []
    permissions: list[str] = []
    for path in files:
        folded = path.casefold()
        if not is_protected(path) and matches_any(folded, list(_PERMISSIONS)):
            permissions.append(path)
        elif is_protected(path) or not matches_any(folded, list(_MERGEABLE)):
            outside.append(path)
    missing = []
    if outside:
        missing.append(f"cambia dependencias u otra cosa que el juez no mide: {_shown(outside)}")
    if permissions:
        missing.append(f"cambia ficheros que dan permisos o fijan topes: {_shown(permissions)}")
    return missing


def _shown(names: list[str]) -> str:
    extra = len(names) - 3
    return ", ".join(sorted(names)[:3]) + (f" y {extra} más" if extra > 0 else "")


# --- La configuración ----------------------------------------------------------------


def proposed_dials(
    proposal: Mapping[str, Any], prompts: Mapping[str, Mapping[str, str]]
) -> dict[str, Any]:
    """La candidata como diales, sobre unas guías. Lo que no nombra se queda como está."""
    found: dict[str, Any] = {
        f"llm_model_{role}": model for role, model in (proposal.get("modelos") or {}).items()
    }
    found.update(proposal.get("diales") or {})
    guides = proposal.get("guias") or {}
    if guides:
        merged = {role: dict(body) for role, body in prompts.items()}
        for role, body in guides.items():
            merged[role] = {**merged.get(role, {}), **body}
        found["node_prompts"] = merged
    return found


def measured_values(settings: Settings, published: Mapping[str, object]) -> dict[str, Any]:
    """Lo publicado que lee el grafo: sobre esto mide el `juez` los dos lados.

    Las guías del corrector, que no entran en la medida, son las de fábrica: cambiarlas no
    obliga a medir otra vez.
    """
    values = initial_values(settings, published)
    names = measured_dials() | _READ_BY_GRAPH
    found: dict[str, Any] = {name: values[name] for name in sorted(names)}
    factory = _prompts(factory_values())
    found["node_prompts"] = {
        role: dict(factory[role] if role in _UNMEASURED_ROLES else body)
        for role, body in _prompts(values).items()
    }
    return found


def with_proposal(values: Mapping[str, Any], proposal: Mapping[str, Any]) -> dict[str, Any]:
    return {**values, **proposed_dials(proposal, _prompts(values))}


def settings_missing(proposal: Mapping[str, Any]) -> list[str]:
    """Los ajustes de la candidata que siempre publica una persona."""
    allowed = measured_dials() - _COMPARED_ONLY
    foreign = sorted(set(proposed_dials(proposal, {})) - allowed)
    if set(proposal.get("guias") or {}) & _UNMEASURED_ROLES:
        foreign.append("node_prompts")
    if foreign:
        return [f"propone ajustes que siempre publica una persona: {', '.join(foreign)}"]
    return []


def basis_missing(
    settings: Settings, measured: Mapping[str, object], published: Mapping[str, object]
) -> list[str]:
    """Si lo publicado ahora es lo que se midió.

    Sin poner la propuesta encima: taparía justo lo que una persona haya publicado en los
    mismos ajustes, y se perdería sin que nadie lo hubiera comparado.
    """
    then = measured_values(settings, measured)
    now = measured_values(settings, published)
    differ = sorted(name for name in now if now[name] != then.get(name))
    return [f"alguien ha cambiado desde la medida: {', '.join(differ)}"] if differ else []


def _prompts(values: Mapping[str, object]) -> Mapping[str, Mapping[str, str]]:
    prompts = values.get("node_prompts")
    return prompts if isinstance(prompts, Mapping) else {}
