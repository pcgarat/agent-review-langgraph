"""Las mediciones que recibe Claude, en ficheros de su carpeta de entrada (090 D4).

De los **casos apartados** no puede salir nada: ni cifra, ni nombre, ni veredicto (D7).
Hoy `make eval-apartados` no guarda corrida, así que las tablas de corridas no los
tienen. Aquí no se da por hecho, y hay dos filtros:

- Solo pasan las celdas de un caso que está en `tests/eval/gold/` del commit de partida.
  Una persona puede medir un directorio de fuera del repo y dejar su nombre en una
  corrida. La conclusión y el reparto por rol se recalculan con las celdas que pasan.
- Cada objeto se copia por una **lista cerrada de campos**. Un campo nuevo no sale hasta
  que alguien lo añade aquí.

Tampoco salen los diales publicados (`dial_snapshot`): pueden nombrar el repo de un
cliente, y lo que Claude escribe acaba en un repo público.
"""

from __future__ import annotations

import json
from collections.abc import Collection, Mapping, Sequence
from typing import Any

from agent_review.analyst.model import (
    DONE,
    AnalystError,
    AnalystSession,
    branch_of,
)
from agent_review.analyst.verdict import BETTER, NOT_JUDGED, UNCLEAR, WORSE
from agent_review.eval_runs import (
    MOMENTS,
    Cell,
    EvalRunStore,
    Run,
    aggregate_by_role,
    clip,
    conclude,
)

RUN_FILE = "corrida.json"
PREVIOUS_FILE = "anteriores.json"
SESSIONS_FILE = "sesiones.json"
REQUEST_FILE = "peticion.json"

# Lo reciente basta para ver la tendencia; el resto solo ocuparía contexto.
PREVIOUS_KEEP = 20
SESSIONS_KEEP = 50

_WHAT = {
    RUN_FILE: (
        "La medición de la que partes: cada caso visto con su informe, la causa de cada "
        "etiqueta perdida y, si la hay, la traza de cada nodo. `corrida` es null si aún no "
        "hay ninguna."
    ),
    PREVIOUS_FILE: (
        "Resúmenes de las mediciones cerradas anteriores, de la más reciente a la más "
        "antigua, para ver la tendencia. No todas miden la misma configuración."
    ),
    SESSIONS_FILE: (
        "Lo que probaron otras sesiones del analista, de la más reciente a la más antigua. "
        "No repitas una hipótesis que ya falló sin decir qué cambia ahora."
    ),
    REQUEST_FILE: (
        "Lo que te piden: el nodo a mejorar (vacío: lo eliges tú) y tus topes de llamadas al "
        "modelo y de tiempo."
    ),
}

_CONFIG = (
    "name",
    "diff_strategy",
    "batch_max_chars",
    "tools",
    "verifier",
    "orchestrator",
    "seams",
    "grouper",
    "model_id",
    "guide_sha256",
    "recording",
    "recorded_to",
)
_COUNTS = (
    "published",
    "tp",
    "fp",
    "acceptable",
    "repeated",
    "fp_labeled",
    "fp_labeled_repeated",
    "fp_unknown",
    "fn",
    "fp_p0_p1",
    "fp_p0_p1_unknown",
    "tp_inverted",
)
_METRICS = ("precision", "recall", "severity_accuracy", "cost_per_tp_tokens", "coverage")
_USAGE = ("prompt", "completion", "reasoning", "cached", "total", "calls")
_MOMENT = (
    "published",
    "findings",
    "tp",
    "tp_any",
    "fp",
    "fp_labeled",
    "fp_labeled_repeated",
    "repeated",
    "fn",
    "recall",
    "precision",
)
_ROLE = ("labels", "scored", "calls", "tokens", "cases", "sample")
# Lo que midió el `juez`. Los demás veredictos dicen que no pudo saberlo.
_ACCEPTED = {BETTER: True, WORSE: False, UNCLEAR: False}
_REPORT_IDS = ("matched", "unmatched", "missing", "acceptable", "inverted", "repeated")


def build_inputs(
    session: AnalystSession,
    *,
    base_sha: str,
    seen_cases: Collection[str],
    runs: EvalRunStore,
    sessions: Sequence[AnalystSession],
) -> dict[str, str]:
    """Nombre y contenido de cada fichero de entrada de la sesión."""
    try:
        start, previous = _pick_runs(session.request.run_id, seen_cases, runs)
    except AnalystError:
        raise
    except Exception as exc:
        raise AnalystError("no se pudieron leer las mediciones: la base no responde") from exc
    bodies: dict[str, dict[str, Any]] = {
        RUN_FILE: {"corrida": _run(start) if start is not None else None},
        PREVIOUS_FILE: {"corridas": [_run_summary(run) for run in previous]},
        SESSIONS_FILE: {
            "sesiones": [
                _session(item)
                for item in sessions
                if item.id != session.id and item.closed and (item.tried or item.state == DONE)
            ][:SESSIONS_KEEP]
        },
        REQUEST_FILE: {
            "sesion": session.id,
            "nodo": session.request.node,
            "tope_llamadas": session.request.max_calls,
            "tope_segundos": session.request.timeout_s,
            "corrida": start.id if start is not None else "",
            "rama": branch_of(session.id),
            "commit_base": base_sha,
        },
    }
    return {
        name: json.dumps({"que_es": _WHAT[name], **body}, ensure_ascii=False, indent=2) + "\n"
        for name, body in bodies.items()
    }


def _pick_runs(
    wanted: str, seen_cases: Collection[str], runs: EvalRunStore
) -> tuple[Run | None, list[Run]]:
    """La corrida de partida y las anteriores a ella, ya sin celdas que no se pueden ver."""
    start: Run | None = None
    if wanted:
        found = runs.get(wanted)
        if found is None:
            raise AnalystError(f"no existe la corrida {wanted}")
        if found.status != "cerrada":
            raise AnalystError(f"la corrida {wanted} aún no ha terminado")
        start = _visible(found, seen_cases)
        if start is None:
            raise AnalystError(f"la corrida {wanted} no mide ningún caso del repo")
    previous: list[Run] = []
    for summary in runs.list_runs():
        if len(previous) >= PREVIOUS_KEEP:
            break
        run_id = str(summary.get("id") or "")
        if summary.get("status") != "cerrada" or (start is not None and run_id == start.id):
            continue
        full = runs.get(run_id)
        run = _visible(full, seen_cases) if full is not None else None
        if run is None:
            continue
        if start is None:
            start = run
        elif run.created_at <= start.created_at:
            previous.append(run)
    return start, previous


def _visible(run: Run, seen_cases: Collection[str]) -> Run | None:
    """La corrida con solo sus casos vistos. `None` si no le queda ninguno."""
    cells = [cell for cell in run.cells if cell.case_name in seen_cases]
    if not cells:
        return None
    return Run(
        id=run.id,
        created_at=run.created_at,
        closed_at=run.closed_at,
        mode=run.mode,
        origin=run.origin,
        command=run.command,
        config=run.config,
        codigo=run.codigo,
        commit=run.commit,
        status=run.status,
        graph_shape=run.graph_shape,
        # Nunca la guardada: resume también las celdas que se han quitado.
        conclusion=conclude(run.command, cells),
        cells=cells,
    )


def _run_summary(run: Run) -> dict[str, Any]:
    body = _run_head(run)
    cells = []
    for cell in run.cells:
        report = cell.report or {}
        metrics, counts = _map(report.get("metrics")), _map(report.get("counts"))
        cells.append(
            {
                "case": cell.case_name,
                "config": cell.config_name,
                "verdict": cell.verdict,
                "invalid": clip(cell.invalid),
                "recall": _scalar(metrics.get("recall")),
                "precision": _scalar(metrics.get("precision")),
                "fp_labeled": _scalar(counts.get("fp_labeled")),
            }
        )
    body["cells"] = cells
    return body


def _run_head(run: Run) -> dict[str, Any]:
    return {
        "id": run.id,
        "created_at": run.created_at.isoformat(),
        "closed_at": run.closed_at.isoformat() if run.closed_at is not None else None,
        "mode": run.mode,
        "origin": run.origin,
        "command": run.command,
        "conclusion": run.conclusion,
        "commit": run.commit,
        "codigo": run.codigo,
        "config": _config(run.config),
    }


def _run(run: Run) -> dict[str, Any]:
    body = _run_head(run)
    shape = _map(run.graph_shape)
    body["graph_shape"] = {
        "nodes": _texts(shape.get("nodes")),
        "edges": [_texts(edge) for edge in _items(shape.get("edges"))],
    }
    body["by_role"] = _by_role(
        aggregate_by_role(
            cell.report.get("by_role")
            for cell in run.cells
            if cell.report is not None and not cell.invalid
        )
    )
    body["cells"] = [_cell(cell) for cell in run.cells]
    return body


def _config(raw: Mapping[str, Any]) -> dict[str, Any]:
    body = _pick(raw, _CONFIG)
    if "roster" in raw:
        body["roster"] = _texts(raw["roster"])
    # `make eval-banco` mide varias configuraciones en la misma corrida.
    if "configs" in raw:
        body["configs"] = [
            _config(item) for item in _items(raw["configs"]) if isinstance(item, Mapping)
        ]
    return body


def _cell(cell: Cell) -> dict[str, Any]:
    trace = _map(cell.trace)
    return {
        "case": cell.case_name,
        "config": cell.config_name,
        "verdict": cell.verdict,
        "reason": clip(cell.reason),
        "invalid": clip(cell.invalid),
        "groups": cell.groups,
        "path": cell.path,
        "gates": [_pick(item, ("code", "detail")) for item in cell.gates],
        "attribution": [_pick(item, ("id", "cause", "detail")) for item in cell.attribution],
        "report": _report(cell.report) if cell.report is not None else None,
        "trace": [
            {**_pick(node, ("name", "tokens", "output")), "summary": _numbers(node.get("summary"))}
            for node in _items(trace.get("nodes"))
            if isinstance(node, Mapping)
        ],
    }


def _report(raw: Mapping[str, Any]) -> dict[str, Any]:
    metrics = _map(raw.get("metrics"))
    body: dict[str, Any] = {
        **_pick(raw, ("mode", "criterion")),
        "counts": _pick(_map(raw.get("counts")), _COUNTS),
        "metrics": {
            **_pick(metrics, _METRICS),
            "recall_by_subset": _numbers(metrics.get("recall_by_subset")),
        },
        "usage": _pick(_map(raw.get("usage")), _USAGE),
        "operations": _numbers(raw.get("operations")),
        "skipped": _numbers(raw.get("skipped")),
        "moments": _moments(_map(raw.get("moments"))),
        "by_role": _by_role(_map(raw.get("by_role"))),
    }
    for name in _REPORT_IDS:
        body[name] = _texts(raw.get(name))
    return body


def _by_role(raw: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    return {
        str(role): {**_pick(entry, _ROLE), **_moments(entry)}
        for role, entry in raw.items()
        if isinstance(entry, Mapping)
    }


def _moments(raw: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    return {
        name: _pick(point, _MOMENT)
        for name in MOMENTS
        if isinstance(point := raw.get(name), Mapping)
    }


def _session(session: AnalystSession) -> dict[str, Any]:
    """La memoria de una sesión. Del `juez` solo se sabe si la aceptó o no (D7).

    Ni una cifra suya, ni su motivo. Tampoco el resumen, el informe, el error ni la
    dirección del PR. `null`: no la midió, o no pudo concluir con lo que midió. No es un
    rechazo, y la sesión siguiente no tiene que descartar la idea.
    """
    verdict = session.verdict.get("verdict", NOT_JUDGED)
    return {
        "sesion": session.id,
        "fecha": session.created_at.isoformat(),
        "nodo_pedido": session.request.node,
        "estado": session.state,
        "acabo_en_pr": session.state == DONE,
        "aceptada": _ACCEPTED.get(verdict),
        "probado": [
            {
                "nodo": clip(str(item.get("node") or "")),
                "hipotesis": clip(str(item.get("hypothesis") or "")),
                "resultado": clip(str(item.get("result") or "")),
            }
            for item in session.tried
        ],
    }


def _map(value: object) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _items(value: object) -> Sequence[Any]:
    return value if isinstance(value, (list, tuple)) else ()


def _scalar(value: object) -> str | int | float | bool | None:
    """Un valor simple. Lo compuesto no pasa: llevaría campos que nadie ha revisado."""
    if isinstance(value, str):
        return clip(value)
    return value if isinstance(value, (bool, int, float)) else None


def _pick(source: Mapping[str, Any], fields: Sequence[str]) -> dict[str, Any]:
    return {name: _scalar(source[name]) for name in fields if name in source}


def _numbers(value: object) -> dict[str, int | float | None]:
    """Un mapa de cuentas con claves que cambian (personas, operaciones, motivos)."""
    return {
        str(key): item
        for key, item in _map(value).items()
        if item is None or isinstance(item, (int, float))
    }


def _texts(value: object) -> list[str]:
    return [clip(item) for item in _items(value) if isinstance(item, str)]
