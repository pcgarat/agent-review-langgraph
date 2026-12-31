"""Recorrido de una review, reconstruido del checkpointer (iniciativa 019, OP1).

Recorre **que nodos corrieron, en que orden y donde
esta parada** la review, sin infraestructura nueva. El sustrato ya estaba: el
checkpointer de Postgres guarda, por paso, que nodo se ejecuto y que dejo escrito.

Deliberadamente **no** depende del grafo compilado (D1 del plan): la API declaro que
no habla con Postgres, asi que esto lo consume el proceso `web` con un checkpointer
de solo lectura. Se apoya solo en la API publica del `BaseCheckpointSaver`
(`list`/`get_tuple`) y reproduce el calculo de `next` que LangGraph hace en
`get_state_history` (`pregel/main.py`), en vez de construir el grafo para leerlo.
"""

from __future__ import annotations

import logging
import re
from collections import Counter
from datetime import UTC, datetime
from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver, CheckpointTuple, PendingWrite
from pydantic import ValidationError

from agent_review.checkpointer import pause_kind_of
from agent_review.domain.models import DiscardedFinding, FindingTally, ToolUsage
from agent_review.domain.tally import finding_tally
from agent_review.domain.trace import (
    GraphShape,
    PauseKindName,
    PersonaStep,
    ReviewReads,
    ReviewTrace,
    TraceNode,
    TraceState,
)
from agent_review.gate import persona_lines

logger = logging.getLogger(__name__)

# Arista de salida de un paso: `branch:to:<nodo>`. El fan-out de `reviewer` no usa
# una arista sino la lista de `Send` en `__pregel_tasks` (ver `_edge_targets`).
_BRANCH_RE = re.compile(r"^branch:to:(?P<node>.+)$")
# `__start__`/`__end__` no son nodos del grafo: son los extremos del recorrido.
_NODE_END = "__end__"
# Canales con los que LangGraph marca el cierre anormal de un paso. El resto son
# datos del estado.
_INTERRUPT_CHANNEL = "__interrupt__"
_ERROR_CHANNEL = "__error__"


def read_review_notes(saver: BaseCheckpointSaver[Any] | None, thread_id: str) -> list[str]:
    """Hechos del estado final que el recorrido de nodos no cuenta.

    Una review incompleta deja el motivo en `source_status`, no en el nombre del
    nodo. Sin esto la ficha dice «incompleta» y no dice por qué.
    """
    if saver is None or not thread_id:
        return []
    try:
        tup = saver.get_tuple({"configurable": {"thread_id": thread_id}})
    except Exception:  # pragma: no cover - base caida
        logger.exception("No se pudo leer el estado del hilo %s", thread_id)
        return []
    if tup is None:
        return []
    checkpoint = getattr(tup, "checkpoint", None)
    values = checkpoint.get("channel_values") if isinstance(checkpoint, dict) else None
    if not isinstance(values, dict):
        return []
    return notes_from_values(values)


def notes_from_values(values: dict[str, Any]) -> list[str]:
    """Líneas del log a partir de los canales del último checkpoint."""
    lines: list[str] = []
    sources = values.get("source_status") or {}
    if isinstance(sources, dict):
        for name, status in sorted(sources.items(), key=lambda item: str(item[0])):
            label = _label(status)
            if label == "present":
                continue
            note = _SOURCE_NOTES.get(label, "la salida no está disponible")
            lines.append(f"Fuente estática {name}: {label}. {note}")
    coverage = values.get("coverage")
    skipped = getattr(coverage, "skipped", None)
    if isinstance(coverage, dict):
        skipped = coverage.get("skipped")
    if isinstance(skipped, dict):
        for path, reason in sorted(skipped.items(), key=lambda item: str(item[0])):
            label = _label(reason)
            if label == "ignored":
                continue
            lines.append(f"Sin revisar {path}: {label}.")
    admitted = values.get("admitted_personas")
    declined = values.get("declined_personas")
    lines.extend(
        persona_lines(
            admitted if isinstance(admitted, dict) else None,
            declined if isinstance(declined, list) else None,
        )
    )
    exhausted = values.get("budget_exhausted") or []
    if exhausted:
        names = ", ".join(sorted(str(item) for item in exhausted))
        lines.append(f"Presupuesto agotado en: {names}.")
    if values.get("published") and lines:
        lines.append("Se escribió el aviso en el pull request.")
    if values.get("silence_without_choice") and not values.get("published"):
        merged = values.get("merged")
        if not isinstance(merged, list):
            merged = values.get("findings") if isinstance(values.get("findings"), list) else []
        if not merged:
            lines.append(
                "Terminó sin hallazgos. El motor claude no escribe un comentario vacío "
                "en el pull request."
            )
    return lines


def _label(value: Any) -> str:
    raw = getattr(value, "value", value)
    return str(raw)


_SOURCE_NOTES = {
    "missing": (
        "No se encontró la salida de la herramienta. "
        "La review no cubre ese análisis y cero hallazgos no significa un PR limpio."
    ),
    "unreadable": (
        "La salida de la herramienta no se pudo leer. "
        "La review no cubre ese análisis y cero hallazgos no significa un PR limpio."
    ),
}


def read_trace(saver: BaseCheckpointSaver[Any] | None, thread_id: str) -> ReviewTrace | None:
    """Recorrido del hilo `thread_id`, o `None` si no existe (OP1).

    Sin saver (proceso sin Postgres) devuelve `None`: una lectura imposible no es
    un hilo vacio, y quien llama debe distinguir «no hay panel de datos» de «esta
    review no tiene recorrido».
    """
    if saver is None or not thread_id:
        return None
    config: Any = {"configurable": {"thread_id": thread_id}}
    try:
        tuples = list(saver.list(config))
    except Exception:  # pragma: no cover - base caida
        logger.exception("No se pudo leer el historial del hilo %s", thread_id)
        return None
    if not tuples:
        return None
    return _build_trace(thread_id, tuples)


def _build_trace(thread_id: str, tuples: list[CheckpointTuple]) -> ReviewTrace:
    """Arma el recorrido a partir del historial, de mas nuevo a mas viejo.

    Las escrituras pendientes de un checkpoint son las de las tareas que corrieron
    **desde** el: entre su sello y el del checkpoint siguiente, que las aplica.
    Entre esas escrituras van las aristas de salida (`branch:to:<nodo>`, o los
    `Send` del fan-out en `__pregel_tasks`). Por tanto los destinos que anota el
    checkpoint `j` son los nodos que corren desde `j + 1` (el inmediatamente mas
    nuevo), y sus escrituras estan en `j + 1`.

    La ventana de un nodo es la de su tarea (075 D4): entra con el sello del
    checkpoint desde el que corre y se cierra con el del siguiente. Sin siguiente,
    el nodo esta en curso, en pausa o fallido, y no tiene cierre. Un nodo que pausa
    con `interrupt` se cierra con el checkpoint de la reanudacion: su ventana
    incluye la espera, y se marca `waited`.
    """
    nodes: list[TraceNode] = []
    values = tuples[0].checkpoint.get("channel_values") or {}
    # La lista `tuples` viene de mas nuevo a mas viejo: se recorre al reves para
    # emitir los nodos en su orden real de ejecucion. El checkpoint mas nuevo no
    # anota destinos que hayan corrido: los suyos aun no tienen checkpoint propio.
    for index in range(len(tuples) - 1, 0, -1):
        targets = _edge_targets(tuples[index].pending_writes)
        # La tarea corre desde el checkpoint siguiente y sus escrituras quedan en el.
        ran_from = tuples[index - 1]
        closer = tuples[index - 2] if index >= 2 else None
        entered = _tuple_ts(ran_from)
        closed = _tuple_ts(closer) if closer is not None else None
        waited = any(write[1] == _INTERRUPT_CHANNEL for write in ran_from.pending_writes or [])
        batch: list[TraceNode] = []
        for name in targets:
            summary, discarded = (
                _summarize(name, ran_from, reviewer=_send_reviewer(tuples[index].pending_writes))
                if len(targets) == 1
                else (None, [])
            )
            node = TraceNode(
                name=name,
                index=len(nodes) + len(batch),
                entered_at=entered,
                closed_at=closed,
                waited=waited,
                summary=summary,
                discarded=discarded,
            )
            batch.append(node)
        _annotate_batch(batch, ran_from.pending_writes, values)
        nodes.extend(batch)

    _stamp_output_capped(nodes, tuples)
    state, pending = _state_of(tuples, nodes)
    account = _account(values, nodes)
    reviewers = _personas_of(values, nodes)
    return ReviewTrace(
        review_key=thread_id,
        thread_id=thread_id,
        state=state,
        nodes=nodes,
        next=pending,
        pause_kind=_pause_kind(tuples[0]) if state == "paused" else None,
        updated_at=_tuple_ts(tuples[0]),
        started_at=_tuple_ts(tuples[-1]),
        reviewers=reviewers,
        **account,
    )


def _stamp_output_capped(nodes: list[TraceNode], tuples: list[CheckpointTuple]) -> None:
    """Cuelga del último nodo `reviewer` cuántas llamadas recortó el techo (049 D8).

    Cada rama escribe su recuento en el canal `output_capped`. Cero no se escribe,
    y sin recuento la ficha deja el texto de hoy. No entra en las cifras de
    hallazgos: un `capped` ahí diría que la skill no devolvió nada.
    """
    total = 0
    for tup in tuples:
        for _task_id, channel, value in tup.pending_writes or []:
            if channel != "output_capped" or not isinstance(value, dict):
                continue
            total += sum(item for item in value.values() if isinstance(item, int))
    if total <= 0:
        return
    for node in reversed(nodes):
        if node.name != "reviewer":
            continue
        summary = dict(node.summary or {})
        summary["capped"] = total
        node.summary = summary
        return


def _pause_kind(newest: CheckpointTuple) -> PauseKindName | None:
    """Normaliza a `human`/`fix` el `kind` crudo que saca `pause_kind_of`.

    El checkpointer devuelve el `kind` como `str` (una pausa antigua sin el se
    asume humana); aqui se acota al `Literal` del dominio, y cualquier valor
    inesperado cae a `human`, el default tolerante de la Fase 2.
    """
    kind = pause_kind_of(newest)
    return "fix" if kind == "fix" else "human"


def _state_of(
    tuples: list[CheckpointTuple], nodes: list[TraceNode]
) -> tuple[TraceState, list[str]]:
    """Estado del hilo y nodos pendientes, leidos del checkpoint mas nuevo.

    Los canales que LangGraph escribe al cerrar un paso delatan el estado:
    `__error__` (un nodo fallo) o `__interrupt__` (pausa). Sin ninguno de los dos, el
    hilo esta completado **solo si** su ultimo checkpoint no despacha nada: un nodo
    corriendo ahora (o uno cuyo worker murio a mitad) deja ese checkpoint con su
    arista `branch:to:<nodo>` (o los `Send` del fan-out) en `channel_values` y sin
    escrituras propias. Es lo que LangGraph usa para calcular `next`.
    """
    newest = tuples[0]
    channels = {write[1] for write in newest.pending_writes or []}
    # El nodo que quedo pendiente es el ultimo despachado: el destino que dejo el
    # checkpoint inmediatamente anterior, que no llego a cerrar un paso propio.
    pending = _edge_targets(tuples[1].pending_writes) if len(tuples) > 1 else []
    if _ERROR_CHANNEL in channels:
        return "in_progress", pending
    if _INTERRUPT_CHANNEL in channels:
        return "paused", pending
    if not nodes:
        # Ni un solo nodo cerrado: el hilo solo tiene el checkpoint de entrada.
        # Llamarlo completado seria mentir; lo honesto es «aun no ha empezado».
        return "in_progress", _edge_targets(newest.pending_writes)
    running = _dispatched_by(newest)
    if running:
        return "in_progress", running
    return "completed", []


def _dispatched_by(tup: CheckpointTuple) -> list[str]:
    """Nodos que el checkpoint `tup` deja despachados y aun sin cerrar.

    Se leen de sus `channel_values` con la misma convencion que las escrituras
    (`branch:to:<nodo>` y `__pregel_tasks`), asi que se reutiliza `_edge_targets`.
    """
    values = tup.checkpoint.get("channel_values") or {}
    return _edge_targets([("", channel, value) for channel, value in values.items()])


def _edge_targets(pending: list[PendingWrite] | None) -> list[str]:
    """Nodos a los que apunta un checkpoint: aristas de salida + `Send` del fan-out.

    Un paso normal deja una arista `branch:to:<nodo>`; el fan-out (`reviewer`) deja
    la lista de `Send` en `__pregel_tasks`. `__end__` no es un nodo del grafo. Cada
    `Send` es una tarea, pero las ramas que escriben la misma arista disparan el
    nodo una sola vez: la arista repetida da un solo destino (075 D4).
    """
    targets: list[str] = []
    edges: set[str] = set()
    for _task_id, channel, value in pending or []:
        if channel == "__pregel_tasks":
            sends = value if isinstance(value, (list, tuple)) else [value]
            for send in sends:
                node = getattr(send, "node", None)
                if isinstance(node, str) and node and node != _NODE_END:
                    targets.append(node)
            continue
        match = _BRANCH_RE.match(channel)
        if match and match.group("node") != _NODE_END and match.group("node") not in edges:
            edges.add(match.group("node"))
            targets.append(match.group("node"))
    return targets


# Persona cuyas cifras se cuentan (034): las de `llm` corren en paralelo y sus
# escrituras no dicen qué rama fue cada una.
_COUNTED_PERSONA = "claude"


def _send_reviewer(pending: list[PendingWrite] | None) -> str | None:
    """Revisor del único `Send` del fan-out, o `None` si no hay uno solo."""
    for _task_id, channel, value in pending or []:
        if channel != "__pregel_tasks":
            continue
        sends = value if isinstance(value, (list, tuple)) else [value]
        if len(sends) != 1:
            return None
        arg = getattr(sends[0], "arg", None)
        reviewer = arg.get("reviewer") if isinstance(arg, dict) else None
        return reviewer if isinstance(reviewer, str) else None
    return None


def _summarize(
    name: str, ran_from: CheckpointTuple, *, reviewer: str | None
) -> tuple[dict[str, int] | None, list[DiscardedFinding]]:
    """Cifras de lo que escribió la tarea del nodo `name` (034 §4.1).

    Sin escrituras el nodo no cerró: no hay cifras que dar.
    """
    pending = ran_from.pending_writes or []
    if not pending:
        return None, []
    writes = {channel: value for _task_id, channel, value in pending}
    if name == "scope":
        coverage = writes.get("coverage")
        skipped = _field(coverage, "skipped")
        ignored = sum(1 for reason in (skipped or {}).values() if _label(reason) == "ignored")
        total = _field(coverage, "files_total")
        if not isinstance(total, int):
            return None, []
        return {"files": total, "ignored": ignored}, []
    if name == "reviewer" and reviewer == _COUNTED_PERSONA:
        found = writes.get("findings")
        discarded = [
            item if isinstance(item, DiscardedFinding) else DiscardedFinding.model_validate(item)
            for item in writes.get("discarded") or []
        ]
        kept = len(found) if isinstance(found, list) else 0
        contract = sum(1 for item in discarded if item.stage == "contract")
        l0 = sum(1 for item in discarded if item.stage == "l0")
        summary = {"returned": kept + contract + l0, "contract": contract, "l0": l0, "kept": kept}
        return summary, discarded
    if name == "merge":
        merged = writes.get("merged")
        before = (ran_from.checkpoint.get("channel_values") or {}).get("findings")
        if not isinstance(merged, list):
            return None, []
        count = len(before) if isinstance(before, list) else len(merged)
        return {"before": count, "after": len(merged)}, []
    if name == "stamp":
        decisions = writes.get("decisions")
        if not isinstance(decisions, list):
            return None, []
        publish = sum(1 for item in decisions if _label(_field(item, "action")) == "publish")
        return {"publish": publish, "other": len(decisions) - publish}, []
    if name == "publish":
        inline = writes.get("inlined_count")
        failed = writes.get("inline_failed")
        return {
            "published": 1 if writes.get("published") else 0,
            "inline": inline if isinstance(inline, int) else 0,
            "failed": failed if isinstance(failed, int) else 0,
        }, []
    return None, []


def _field(value: Any, key: str) -> Any:
    if isinstance(value, dict):
        return value.get(key)
    return getattr(value, key, None)


_OUTPUT_LIMIT = 4000


def _annotate_batch(
    batch: list[TraceNode], pending: list[PendingWrite] | None, values: dict[str, Any]
) -> None:
    """Cuelga del último nodo del paso el gasto, las lecturas y la salida.

    Un fan-out deja varias visitas con el mismo nombre y las escrituras juntas.
    El total va en la última: quien suma por nombre no lo cuenta dos veces. La
    tarea de `seams`, que corre en el mismo paso, se separa por su `task_id`: es
    la que sella `persona_clock` con su nombre (075 D11). Un hilo anterior, sin
    ese sello, lo deja todo en la última visita.
    """
    if not batch:
        return
    writes = list(pending or [])
    seams = next((node for node in batch if node.name == _SEAMS), None)
    if seams is not None and len(batch) > 1:
        tasks = {
            task
            for task, channel, value in writes
            if channel == "persona_clock" and isinstance(value, dict) and _SEAMS in value
        }
        if tasks:
            _annotate(seams, [write for write in writes if write[0] in tasks], values)
            host = next(node for node in reversed(batch) if node.name != _SEAMS)
            _annotate(host, [write for write in writes if write[0] not in tasks], values)
            return
    _annotate(batch[-1], writes, values)


_SEAMS = "seams"


def _annotate(node: TraceNode, pending: list[PendingWrite], values: dict[str, Any]) -> None:
    node.tokens = _tokens_in(pending)
    node.cached_tokens = _sum_channel(pending, "cached_tokens")
    node.stream_cuts = _sum_channel(pending, "stream_cuts") or 0
    node.readings = _reads_in(pending)
    node.writes = _channels_of(pending)
    grouped = _grouped(pending)
    if node.closed_at is None and not node.waited and not grouped:
        # En curso o fallido sin escribir nada: no hay salida que contar. Los
        # textos de «no hizo nada» son de un paso que terminó.
        node.output, node.output_truncated = "", None
        return
    node.output, node.output_truncated = _safe_output(
        node.name, grouped, _Context(values=values, waited=node.waited)
    )


def _channels_of(pending: list[PendingWrite]) -> list[str]:
    """Canales del estado que escribió el paso, sin los internos (075 D3)."""
    names: list[str] = []
    for _task_id, channel, _value in pending:
        if not isinstance(channel, str) or channel.startswith(("__", "branch:")):
            continue
        if channel not in names:
            names.append(channel)
    return names


def _tokens_in(pending: list[PendingWrite] | None) -> int:
    """`node_tokens` de este paso; si el hilo es anterior, `tokens_spent`."""
    node = _sum_channel(pending, "node_tokens")
    if node is not None:
        return node
    return _sum_channel(pending, "tokens_spent") or 0


def _sum_channel(pending: list[PendingWrite] | None, channel: str) -> int | None:
    seen = False
    total = 0
    for _task_id, name, value in pending or []:
        if name != channel or not isinstance(value, dict):
            continue
        seen = True
        for item in value.values():
            if isinstance(item, int):
                total += item
    return total if seen else None


def _reads_in(pending: list[PendingWrite] | None) -> ToolUsage | None:
    acc: ToolUsage | None = None
    for _task_id, channel, value in pending or []:
        if channel != "tool_usage" or not isinstance(value, dict):
            continue
        for item in value.values():
            usage = _as_usage(item)
            if usage is None:
                continue
            acc = usage if acc is None else _add_usage(acc, usage)
    return acc


def _as_usage(value: Any) -> ToolUsage | None:
    if isinstance(value, ToolUsage):
        return value
    if not isinstance(value, dict):
        return None
    try:
        return ToolUsage.model_validate(value)
    except Exception:
        return None


def _add_usage(left: ToolUsage, right: ToolUsage) -> ToolUsage:
    files = list(left.files_read)
    for path in right.files_read:
        if path not in files:
            files.append(path)
    return ToolUsage(
        turns=left.turns + right.turns,
        tool_calls=left.tool_calls + right.tool_calls,
        bytes_served=left.bytes_served + right.bytes_served,
        files_read=files,
    )


def _grouped(pending: list[PendingWrite] | None) -> dict[str, list[Any]]:
    grouped: dict[str, list[Any]] = {}
    for _task_id, channel, value in pending or []:
        if not isinstance(channel, str) or channel.startswith(("__", "branch:")):
            continue
        grouped.setdefault(channel, []).append(value)
    return grouped


class _Context:
    """Lo que una rama de `_output_of` necesita además de las escrituras del paso."""

    def __init__(self, *, values: dict[str, Any] | None = None, waited: bool = False) -> None:
        self.values = values or {}
        self.waited = waited


def _safe_output(
    name: str, grouped: dict[str, list[Any]], context: _Context | None = None
) -> tuple[str, int | None]:
    """Salida acotada del nodo y cuántos caracteres se perdieron al acotarla (D5)."""
    try:
        text = _output_of(name, grouped, context or _Context()).strip()
    except Exception:
        logger.debug("No se pudo leer la salida de %s", name, exc_info=True)
        return "", None
    clipped = _clip(text)
    lost = len(text) - (len(clipped) - 1) if clipped != text else None
    return clipped, lost


def _clip(text: str) -> str:
    text = text.strip()
    if len(text) <= _OUTPUT_LIMIT:
        return text
    return text[: _OUTPUT_LIMIT - 1].rstrip() + "…"


# Nodos del prólogo del orquestador (065). Sin orquestador no escriben nada.
_PROLOGUE = frozenset({"depth", "intent", "learnings_match", "select"})
_FIX_CHAIN = frozenset({"fix_dispatch", "fix_wait", "publish_fix"})
_NOTIFY = frozenset({"notify", "notify_fix"})
# Todos los nodos con rama en `_output_of`. El test de contrato lo contrasta con
# los dos grafos (075 D2): un nodo nuevo sin rama falla ahí, no en la ficha.
OUTPUT_NODES = frozenset(
    {"scope", "reviewer", "seams", "merge", "verify", "policy", "stamp", "hitl", "publish"}
    | _PROLOGUE
    | _FIX_CHAIN
    | _NOTIFY
)


def _output_of(name: str, grouped: dict[str, list[Any]], context: _Context) -> str:
    if name == "scope":
        return _scope_output(grouped)
    if name in _PROLOGUE:
        return _prologue_output(name, grouped, context)
    if name in {"reviewer", _SEAMS}:
        lines = [_finding_line(item) for item in _as_list(grouped, "findings")]
        lines.extend(_discard_line(item) for item in _as_list(grouped, "discarded"))
        text = "\n".join(line for line in lines if line)
        if name != _SEAMS:
            return text
        if not text and grouped:
            text = "Sin hallazgos en las costuras entre grupos."
        # `seams` es un nodo, no una persona de la ficha: su tope va aquí (075 D9).
        capped = _capped_dict(context.values.get("findings_capped")).get(_SEAMS)
        if capped is not None:
            before, cap = capped
            text += (
                f"\n{before} → {cap}: {before - cap} fuera por el tope de {cap}"
                if before > cap
                else f"\n{cap}, el tope: el modelo pudo callarse alguno"
            )
        return text.strip()
    if name == "merge":
        return _merge_output(grouped)
    if name == "verify":
        return _verify_output(grouped, context)
    if name in {"policy", "stamp"}:
        lines = [_decision_line(item) for item in _as_list(grouped, "decisions")]
        return "\n".join(line for line in lines if line)
    if name == "hitl":
        return _hitl_output(grouped, context)
    if name == "publish":
        return _publish_output(grouped)
    if name in _FIX_CHAIN:
        return _fix_output(name, grouped, context)
    if name in _NOTIFY:
        return _notify_output(name, grouped)
    return ""


def _scope_output(grouped: dict[str, list[Any]]) -> str:
    coverage = _last(grouped, "coverage")
    total = _field(coverage, "files_total")
    skipped = _field(coverage, "skipped")
    ignored = 0
    if isinstance(skipped, dict):
        ignored = sum(1 for reason in skipped.values() if _label(reason) == "ignored")
    lines: list[str] = []
    if isinstance(total, int):
        lines.append(f"{total} ficheros en el diff · {ignored} ignorados")
    admitted = _last(grouped, "admitted_personas")
    if isinstance(admitted, dict) and admitted:
        lines.append("Entran: " + ", ".join(str(name) for name in admitted))
    declined = _last(grouped, "declined_personas")
    if isinstance(declined, list) and declined:
        reasons = _last(grouped, "declined_reasons")
        if isinstance(reasons, dict) and reasons:
            # 077 D2: con motivo, una línea por persona; un hilo de antes no lo tiene.
            lines.append("No entran:")
            lines.extend(f"- {name}: {reasons.get(name) or 'sin motivo'}" for name in declined)
        else:
            lines.append("No entran: " + ", ".join(str(name) for name in declined))
    return "\n".join(lines)


def _prologue_output(name: str, grouped: dict[str, list[Any]], context: _Context) -> str:
    """Lo que decidió un paso del orquestador (075 D2)."""
    if not grouped:
        values = context.values
        if "review_depth" not in values and "skill_roster" not in values:
            return "Orquestador apagado: no decidió."
        return "No escribió nada."
    unread = _last(grouped, "orchestrator_unread")
    unread_note = (
        " La respuesta del modelo no se leyó."
        if isinstance(unread, list) and name in unread
        else ""
    )
    lines: list[str] = []
    if name == "depth":
        depth = _text(_last(grouped, "review_depth")) or "full"
        reason = _text(_last(grouped, "review_depth_reason"))
        lines.append(f"Profundidad: {depth}" + (f" — {reason}" if reason else "") + ".")
    elif name == "intent":
        intent = _text(_last(grouped, "review_intent"))
        lines.append(f"Intención: {intent}" if intent else "Sin intención declarada.")
    elif name == "learnings_match":
        matches = [str(item) for item in _last(grouped, "learnings_matches") or []]
        if matches:
            lines.append(f"Casan {len(matches)} aprendizajes:")
            lines.extend(f"- {path}" for path in matches)
        else:
            lines.append("Ningún aprendizaje de docs/solutions casa con el diff.")
    roster = _last(grouped, "skill_roster")
    if isinstance(roster, dict) and roster:
        lines.append("Despacha:")
        lines.extend(f"- {role}: {reason}" for role, reason in roster.items())
    elif name == "select":
        lines.append("Sin roster propio: despacha la puerta.")
    rejected = _last(grouped, "roster_rejected")
    if name == "select" and isinstance(rejected, dict) and rejected:
        # 077 D1: lo que `select` propuso y la puerta no dejó salir.
        lines.append("Rechazadas por la puerta:")
        lines.extend(f"- {role}: {text}" for role, text in rejected.items())
    if unread_note:
        lines.append(unread_note.strip())
    return "\n".join(lines)


def _merge_output(grouped: dict[str, list[Any]]) -> str:
    """Antes y después del merge y qué duplicados quitó (075 D10)."""
    merged = _as_list(grouped, "merged")
    dropped = [item for item in _as_list(grouped, "merge_dropped") if isinstance(item, dict)]
    lines: list[str] = []
    if "merge_dropped" in grouped:
        lines.append(f"{len(merged) + len(dropped)} → {len(merged)}")
        for item in dropped:
            title = _text(item.get("title")) or _text(item.get("finding_id")) or "hallazgo"
            persona = _text(item.get("persona"))
            lines.append(f"- fuera: {title}" + (f" ({persona})" if persona else ""))
    lines.extend(_finding_line(item) for item in merged)
    return "\n".join(line for line in lines if line)


def _verify_output(grouped: dict[str, list[Any]], context: _Context) -> str:
    """Cada veredicto y lo que la política hizo con él; lo que el tope dejó (D7)."""
    decided = {
        _text(_field(item, "finding_id")): item for item in context.values.get("decisions") or []
    }
    lines: list[str] = []
    for item in _as_list(grouped, "verifications"):
        line = _verdict_line(item)
        decision = decided.get(_text(_field(item, "finding_id")))
        if decision is not None:
            action = _label(_field(decision, "action"))
            severity = _label(_field(decision, "severity"))
            tail = f" → {action}" + (f" como {severity}" if severity not in ("", "None") else "")
            line += tail
        else:
            # 096 D5: `verify` lo fundió; la decisión es del que queda.
            kept = next(
                (other for other in _field(item, "defect_ids") or [] if other in decided), None
            )
            if kept:
                line += f" → mismo defecto que {kept}"
        lines.append(line)
    omitted = [str(item) for item in _last(grouped, "verification_omitted") or []]
    if omitted:
        lines.append("El tope dejó sin verificar: " + ", ".join(omitted) + ".")
    return "\n".join(line for line in lines if line)


_NOTIFY_TEXT = {
    "encolado": "Aviso encolado para el canal de Teams.",
    "perdido": "La cola de avisos no respondió: el aviso a Teams se perdió.",
    "apagado": "Canal de Teams desactivado.",
    "nada que avisar": "Nada que avisar.",
    "falló": "El aviso a Teams falló; se registró y la review siguió.",
}


def _notify_output(name: str, grouped: dict[str, list[Any]]) -> str:
    """Qué hizo el aviso (075 D10). Un hilo anterior no lo guardó."""
    notified = _last(grouped, "notified")
    status = _text(notified.get(name)) if isinstance(notified, dict) else ""
    return _NOTIFY_TEXT.get(status, status)


def _finding_line(item: Any) -> str:
    title = _text(_field(item, "title")) or "Sin título"
    severity = _label(_field(item, "severity"))
    file = _text(_field(item, "file"))
    line = _field(item, "line")
    where = f"{file}:{line}" if file and line not in (None, "") else file
    head = f"[{severity}] {title}" if severity and severity != "None" else title
    return f"- {head}" + (f" ({where})" if where else "")


def _discard_line(item: Any) -> str:
    title = _text(_field(item, "title")) or "Sin título"
    stage = _text(_field(item, "stage"))
    reason = _text(_field(item, "reason"))
    head = f"- descartado ({stage}): {title}" if stage else f"- descartado: {title}"
    return f"{head} — {reason}" if reason else head


def _verdict_line(item: Any) -> str:
    finding_id = _text(_field(item, "finding_id")) or "hallazgo"
    verdict = _label(_field(item, "verdict"))
    reason = _text(_field(item, "reason"))
    head = f"- {finding_id}: {verdict}" if verdict else f"- {finding_id}"
    return f"{head} — {reason}" if reason else head


def _decision_line(item: Any) -> str:
    finding_id = _text(_field(item, "finding_id")) or "hallazgo"
    action = _label(_field(item, "action"))
    reason = _text(_field(item, "reason"))
    head = f"- {finding_id}: {action}" if action else f"- {finding_id}"
    line = f"{head} — {reason}" if reason else head
    # 075 D7: la regla que disparó la decisión y por qué esa severidad.
    rule = _text(_field(item, "matched_rule"))
    severity = _label(_field(item, "severity"))
    severity_reason = _text(_field(item, "severity_reason"))
    extra = [rule] if rule else []
    if severity not in ("", "None"):
        extra.append(f"{severity}: {severity_reason}" if severity_reason else severity)
    return f"{line} [{'; '.join(extra)}]" if extra else line


def _hitl_output(grouped: dict[str, list[Any]], context: _Context) -> str:
    human = _last(grouped, "human_decisions")
    if human is None:
        if context.waited:
            return "Esperando la decisión humana."
        return "No hizo falta decisión humana."
    actor = _text(_field(human, "actor"))
    lines = [f"Decidió {actor}."] if actor else []
    items = _field(human, "items") or []
    if isinstance(items, list):
        for item in items:
            finding_id = _text(_field(item, "finding_id")) or "hallazgo"
            outcome = _label(_field(item, "outcome"))
            lines.append(f"- {finding_id}: {outcome}" if outcome else f"- {finding_id}")
    return "\n".join(lines)


def _publish_output(grouped: dict[str, list[Any]]) -> str:
    published = _last(grouped, "published")
    inline = _last(grouped, "inlined_count")
    failed = _last(grouped, "inline_failed")
    left_out = _last(grouped, "quota_left_out")
    if published is True:
        text = "Comentario en el PR"
        if isinstance(left_out, int) and left_out > 0:
            # 075 D13: lo que el cupo de la 071 dejó fuera del comentario.
            text += f" · {left_out} no entraron en el cupo"
        if isinstance(inline, int) and inline > 0:
            text += f" · {inline} en línea"
        if isinstance(failed, int) and failed > 0:
            # 076 D4: el rechazo del VCS sale en la ficha, no en el PR.
            text += f" · {failed} rechazados por el VCS"
        return text
    if published is False:
        return "No se escribió en el PR."
    return ""


def _fix_output(name: str, grouped: dict[str, list[Any]], context: _Context) -> str:
    lines: list[str] = []
    for value in grouped.get("fixes", []):
        if not isinstance(value, dict):
            continue
        for finding_id, result in value.items():
            status = _label(_field(result, "status"))
            lines.append(f"- {finding_id}: {status}" if status else f"- {finding_id}")
    if lines:
        return "\n".join(lines)
    if name == "fix_wait" and context.waited:
        return "Esperando la wave de fixes."
    if name == "publish_fix":
        # `publish_fix` no escribe en el estado: lo que tenía para publicar son los
        # fixes que acabaron, y eso sí queda en `fixes`.
        fixes = context.values.get("fixes")
        done = [
            key
            for key, result in (fixes.items() if isinstance(fixes, dict) else [])
            if _label(_field(result, "status")) not in ("", "None", "pending_verification")
        ]
        if done:
            return f"{len(done)} fixes terminados: su resultado va al PR."
        return "Sin fixes que publicar."
    return "Sin fixes que despachar."


def _as_list(grouped: dict[str, list[Any]], key: str) -> list[Any]:
    out: list[Any] = []
    for value in grouped.get(key, []):
        if isinstance(value, list):
            out.extend(value)
        elif isinstance(value, dict):
            out.extend(value.values())
        elif value is not None:
            out.append(value)
    return out


def _last(grouped: dict[str, list[Any]], key: str) -> Any:
    values = grouped.get(key) or []
    return values[-1] if values else None


# Claves de gasto por nodo, no por persona. Un hilo anterior dejó ahí la suma.
_NODE_KEYS = frozenset({"reviewer", "verify", "fix_dispatch"})


def _personas_of(values: dict[str, Any], nodes: list[TraceNode]) -> list[PersonaStep]:
    """Una fila por persona admitida, rechazada o con rastro propio.

    La caché y los cortes solo se reparten si la clave es la persona. La clave
    `reviewer` es la suma de un hilo anterior y no se copia a cada cuadrado.
    Una persona estática sin hallazgos solo deja su nombre en `source_status`.
    """
    admitted = values.get("admitted_personas")
    admitted_names = list(admitted) if isinstance(admitted, dict) else []
    declined_raw = values.get("declined_personas")
    declined = [str(name) for name in declined_raw] if isinstance(declined_raw, list) else []
    raw_status = values.get("source_status")
    source_names = [
        key for key in (raw_status if isinstance(raw_status, dict) else {}) if isinstance(key, str)
    ]
    tokens = _int_dict(values.get("tokens_spent"))
    cached = {
        key: value
        for key, value in _int_dict(values.get("cached_tokens")).items()
        if key not in _NODE_KEYS
    }
    cuts = {
        key: value
        for key, value in _int_dict(values.get("stream_cuts")).items()
        if key not in _NODE_KEYS
    }
    capped = _int_dict(values.get("output_capped"))
    usage = values.get("tool_usage")
    usage = usage if isinstance(usage, dict) else {}
    sources = values.get("finding_sources")
    sources = sources if isinstance(sources, dict) else {}
    findings = values.get("findings")
    findings = findings if isinstance(findings, list) else []
    names: list[str] = []
    for name in (
        *admitted_names,
        *declined,
        *tokens,
        *cached,
        *cuts,
        *capped,
        *usage,
        *(owner for owner in sources.values() if isinstance(owner, str)),
        *source_names,
    ):
        text = str(name)
        if not text or text in _NODE_KEYS or text in names:
            continue
        names.append(text)
    closed = any(node.name == "reviewer" for node in nodes)
    clock = _float_dict(values.get("persona_clock"))
    starts = {node.name: node.entered_at for node in nodes if node.name in {"reviewer", _SEAMS}}
    reached = _capped_dict(values.get("findings_capped"))
    lost = Counter(_field(item, "persona") for item in values.get("discarded") or [])
    raw_notes = values.get("persona_notes")
    notes_by = raw_notes if isinstance(raw_notes, dict) else {}
    admitted_set = {str(name) for name in admitted_names}
    declined_set = set(declined)
    steps: list[PersonaStep] = []
    for name in names:
        evidence = (
            name in tokens
            or name in cached
            or name in cuts
            or name in capped
            or name in usage
            or any(owner == name for owner in sources.values())
            or name in source_names
        )
        # La evidencia manda sobre la puerta (075 D8): una persona declinada que
        # gastó, leyó o encontró algo corrió, porque la despachó `select`.
        refused = name in declined_set and name not in admitted_set
        if refused and not evidence:
            executed: bool | None = False
        elif name in admitted_set or evidence:
            executed = True if closed else None
        else:
            executed = False if closed else None
        own = [item for item in findings if _owner(sources, item) == name]
        summary: dict[str, int] | None = None
        if executed is True:
            l0 = lost.get(name, 0)
            summary = {"returned": len(own) + l0, "contract": 0, "l0": l0, "kept": len(own)}
            if capped.get(name, 0) > 0:
                summary["capped"] = capped[name]
        output = ""
        if executed is True:
            output = _clip(
                "\n".join(line for line in (_finding_line(item) for item in own) if line)
            )
        steps.append(
            PersonaStep(
                name=name,
                executed=executed,
                declined=refused and executed is not False,
                tokens=tokens.get(name, 0),
                cached_tokens=cached.get(name),
                stream_cuts=cuts.get(name, 0),
                readings=_as_usage(usage.get(name)),
                output=output,
                summary=summary,
                duration_s=_branch_seconds(
                    clock.get(name), starts.get(_SEAMS if name == _SEAMS else "reviewer")
                ),
                findings_capped=reached.get(name),
                notes=_persona_notes(notes_by.get(name)),
            )
        )
    return steps


def _float_dict(raw: Any) -> dict[str, float]:
    if not isinstance(raw, dict):
        return {}
    return {
        str(key): float(value)
        for key, value in raw.items()
        if isinstance(value, (int, float)) and not isinstance(value, bool)
    }


def _capped_dict(raw: Any) -> dict[str, list[int]]:
    if not isinstance(raw, dict):
        return {}
    out: dict[str, list[int]] = {}
    for key, value in raw.items():
        if (
            isinstance(value, (list, tuple))
            and len(value) == 2
            and all(isinstance(item, int) for item in value)
        ):
            out[str(key)] = [int(value[0]), int(value[1])]
    return out


def _branch_seconds(end: float | None, start: datetime | None) -> float | None:
    """Duración de una rama: del checkpoint del fan-out a su sello (075 D6)."""
    if end is None or start is None:
        return None
    seconds = end - start.timestamp()
    return round(seconds, 3) if seconds >= 0 else None


def _persona_notes(raw: Any) -> list[str]:
    """Riesgos y huecos de tests de la persona, con su etiqueta (075 D14)."""
    if not isinstance(raw, dict):
        return []
    lines = [f"Riesgo: {item}" for item in raw.get("residual_risks") or [] if _text(item)]
    lines.extend(f"Hueco de tests: {item}" for item in raw.get("testing_gaps") or [] if _text(item))
    return lines


def _owner(sources: dict[str, Any], finding: Any) -> str:
    found = _text(_field(finding, "id"))
    if not found:
        found = f"{_field(finding, 'file')}:{_field(finding, 'line')}:{_field(finding, 'title')}"
    owner = sources.get(found)
    return owner if isinstance(owner, str) else ""


def _int_dict(raw: Any) -> dict[str, int]:
    if not isinstance(raw, dict):
        return {}
    return {str(key): value for key, value in raw.items() if isinstance(value, int)}


def _account(values: dict[str, Any], nodes: list[TraceNode]) -> dict[str, Any]:
    return {
        "pr_url": _text(values.get("pr_url")),
        "source_branch": _text(values.get("source_branch")),
        "tokens": _review_tokens(values, nodes),
        "token_limit": _limit(values.get("budget_total")),
        "findings": _finding_count(values),
        "tally": _tally(values),
        "retries": _retries(values, nodes),
        "reads": _review_reads(values.get("tool_usage")),
        "shape": _shape(values.get("graph_shape")),
    }


def _review_tokens(values: dict[str, Any], nodes: list[TraceNode]) -> int:
    if "node_tokens" in values:
        return _sum_dict(values.get("node_tokens"))
    if "tokens_spent" in values:
        return _sum_dict(values.get("tokens_spent"))
    return sum(node.tokens for node in nodes)


def _limit(raw: Any) -> int | None:
    return raw if isinstance(raw, int) else None


def _sum_dict(raw: Any) -> int:
    if not isinstance(raw, dict):
        return 0
    return sum(item for item in raw.values() if isinstance(item, int))


def _tally(values: dict[str, Any]) -> FindingTally | None:
    """Destino de cada hallazgo. `None` antes de la política o en un estado ilegible."""
    if not values.get("decisions"):
        return None
    try:
        return finding_tally(values)
    except ValidationError:
        logger.warning("Un hallazgo guardado no se pudo contar por destino", exc_info=True)
        return None


def _finding_count(values: dict[str, Any]) -> int:
    merged = values.get("merged")
    if isinstance(merged, list):
        return len(merged)
    findings = values.get("findings")
    return len(findings) if isinstance(findings, list) else 0


def _retries(values: dict[str, Any], nodes: list[TraceNode]) -> int:
    """Reintentos del job más las vueltas de más del bucle del fix (075 D12).

    Cada vuelta repite `fix_dispatch`, `publish` y `fix_wait`, y cuenta una vez:
    la marca es `fix_dispatch`. Las ramas de un fan-out no son reintentos.
    """
    request = values.get("request")
    attempts = _field(request, "attempts") if request is not None else 0
    if not isinstance(attempts, int):
        attempts = 0
    rounds = sum(1 for node in nodes if node.name == "fix_dispatch")
    return attempts + max(0, rounds - 1)


def _review_reads(raw: Any) -> ReviewReads:
    if not isinstance(raw, dict):
        return ReviewReads()
    turns = calls = nbytes = 0
    files: list[str] = []
    for value in raw.values():
        usage = _as_usage(value)
        if usage is None:
            continue
        turns += usage.turns
        calls += usage.tool_calls
        nbytes += usage.bytes_served
        for path in usage.files_read:
            if path not in files:
                files.append(path)
    return ReviewReads(turns=turns, calls=calls, bytes=nbytes, files=files)


def _shape(raw: Any) -> GraphShape:
    if not isinstance(raw, dict):
        return GraphShape()
    nodes = [item for item in raw.get("nodes") or [] if isinstance(item, str)]
    edges: list[list[str]] = []
    for edge in raw.get("edges") or []:
        if (
            isinstance(edge, (list, tuple))
            and len(edge) == 2
            and isinstance(edge[0], str)
            and isinstance(edge[1], str)
        ):
            edges.append([edge[0], edge[1]])
    return GraphShape(nodes=nodes, edges=edges)


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _tuple_ts(tup: CheckpointTuple) -> datetime | None:
    raw = tup.checkpoint.get("ts")
    if isinstance(raw, datetime):
        return raw if raw.tzinfo is not None else raw.replace(tzinfo=UTC)
    if not isinstance(raw, str) or not raw:
        return None
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)
