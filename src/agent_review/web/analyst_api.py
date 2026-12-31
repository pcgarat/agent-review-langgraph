"""El analista desde el escritorio (090 AN10): lanzar, mirar y cancelar una sesión.

`web` no lanza a Claude: crea la sesión en Postgres y encola su id. El servicio
`analista` la recoge. Como gasta modelo sin nadie delante, la API exige `confirm` y
aplica los topes por sesión y por día (D12); no basta con que los pinte el botón.
"""

from __future__ import annotations

import logging
import re
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import JSONResponse
from pydantic import (
    BaseModel,
    ConfigDict,
    StrictBool,
    StrictFloat,
    StrictInt,
    StrictStr,
    ValidationError,
)

from agent_review.analyst.apply import NO_CONFIG, UndoRefused, undo
from agent_review.analyst.launch import Limits, limits_of, start_of_day
from agent_review.analyst.model import (
    CANCELLED,
    FAILED,
    SESSION_ID,
    AnalystBusy,
    AnalystError,
    AnalystSession,
)
from agent_review.analyst.ports import AnalystQueue, AnalystStore
from agent_review.analyst.queue import RedisAnalystQueue
from agent_review.analyst.store import PostgresAnalystStore
from agent_review.config_store import ConfigReadError
from agent_review.eval_jobs import EXAM_NODES
from agent_review.eval_runs import EvalRunStore, EvalRunUnavailable, PostgresEvalRunStore
from agent_review.goldset import case_names
from agent_review.settings import (
    ANALYST_CALLS_MIN,
    ANALYST_TIMEOUT_MIN_S,
    Settings,
    get_settings,
)
from agent_review.web.auth import Session, require_command_session, require_session
from agent_review.web.config_api import config_store, published_settings

logger = logging.getLogger(__name__)

router = APIRouter()

LIST_LIMIT = 50
CONFIRM = "Una sesión gasta modelo: vuelve a pedirla con confirm"
BUSY = "Ya hay una sesión del analista abierta: espera a que acabe o cancélala"
DAILY = "Se han gastado las llamadas de hoy: vuelve a intentarlo mañana (UTC) o sube el tope"
NO_BASE = "La base no responde"
NO_QUEUE = "El analista necesita Redis, que no está disponible"
NOT_FOUND = "No hay esa sesión"
UNSEEN = (
    "Esta medición solo tiene casos que no están en el repositorio, y Claude no puede verlos: "
    "elige otra"
)
_RUN = re.compile(r"ev-[0-9a-f]{8}")
# Cómo se guarda cada hipótesis y cómo la nombra el contrato con la pantalla.
_TRIED = (("node", "nodo"), ("hypothesis", "hipotesis"), ("result", "resultado"))


class LaunchBody(BaseModel):
    """Lo que manda el diálogo. Los topes solo pueden bajar los de los diales."""

    model_config = ConfigDict(extra="forbid")

    run_id: StrictStr | None = None
    node: StrictStr | None = None
    max_calls: StrictInt | None = None
    timeout_s: StrictInt | StrictFloat | None = None
    confirm: StrictBool = False


async def _launch_body(request: Request) -> LaunchBody:
    """El cuerpo, con `400` y un texto: el `422` de FastAPI trae una lista."""
    try:
        raw = await request.json()
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "El cuerpo no es JSON") from exc
    try:
        return LaunchBody.model_validate(raw)
    except ValidationError as exc:
        names = sorted({str(item["loc"][0]) for item in exc.errors() if item["loc"]})
        detail = "No vale: " + ", ".join(names) if names else "El cuerpo tiene que ser un objeto"
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail) from exc


def analyst_store(request: Request) -> AnalystStore:
    """Las sesiones. Los tests dejan un almacén en `app.state.analyst_store`."""
    existing = getattr(request.app.state, "analyst_store", None)
    if isinstance(existing, AnalystStore):
        return existing
    store = PostgresAnalystStore(get_settings().database_url)
    request.app.state.analyst_store = store
    return store


def analyst_queue(request: Request) -> AnalystQueue:
    """La cola y el directo. Los tests dejan una en `app.state.analyst_queue`."""
    existing = getattr(request.app.state, "analyst_queue", None)
    if isinstance(existing, AnalystQueue):
        return existing
    url = get_settings().redis_url.strip()
    queue = RedisAnalystQueue(url=url) if url else None
    if queue is None or not queue.available():
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, NO_QUEUE)
    request.app.state.analyst_queue = queue
    return queue


def _run_store(request: Request) -> EvalRunStore:
    existing = getattr(request.app.state, "eval_run_store", None)
    if isinstance(existing, EvalRunStore):
        return existing
    store = PostgresEvalRunStore(get_settings().database_url)
    request.app.state.eval_run_store = store
    return store


@contextmanager
def _base() -> Iterator[None]:
    """Un fallo del almacén es un `503`. Que haya otra abierta no es un fallo."""
    try:
        yield
    except AnalystBusy:
        raise
    except AnalystError as exc:
        logger.warning("Las sesiones del analista no responden: %s", exc)
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, NO_BASE) from exc


@contextmanager
def _redis() -> Iterator[None]:
    try:
        yield
    except HTTPException:
        raise
    except Exception as exc:
        logger.warning("La cola del analista no responde: %s", type(exc).__name__)
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, NO_QUEUE) from exc


def _public(session: AnalystSession, *, report: bool = False) -> dict[str, Any]:
    """La sesión del contrato. El informe, solo en el detalle: puede ser largo."""
    body: dict[str, Any] = {
        "id": session.id,
        "state": session.state,
        "closed": session.closed,
        "actor": session.actor,
        "created_at": session.created_at.isoformat(),
        "started_at": _stamp(session.started_at),
        "finished_at": _stamp(session.finished_at),
        "request": session.request.to_dict(),
        "usage": session.usage.to_dict(),
        "judge_calls": session.judge_calls,
        "verdict": session.verdict or None,
        "applied": session.applied or None,
        "branch": session.branch,
        "base_sha": session.base_sha,
        "head_sha": session.head_sha,
        "title": session.title,
        "summary": session.summary,
        "pr_url": session.pr_url,
        "protected": list(session.protected),
        "error": session.error,
        "tried": [{shown: item.get(key, "") for key, shown in _TRIED} for item in session.tried],
    }
    if report:
        body["report"] = session.report
    return body


def _stamp(moment: datetime | None) -> str | None:
    return moment.isoformat() if moment is not None else None


def _limits(request: Request) -> Limits:
    """Lo publicado ahora y las llamadas de hoy.

    Una sesión cuenta en el día en que se creó, aunque siga gastando pasada la medianoche.
    """
    try:
        settings: Settings = published_settings(request, get_settings())
    except ConfigReadError as exc:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "No se pudo leer lo publicado"
        ) from exc
    with _base():
        spent = analyst_store(request).calls_since(start_of_day())
    return limits_of(settings, spent)


def _session(request: Request, session_id: str) -> AnalystSession:
    if SESSION_ID.fullmatch(session_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND)
    with _base():
        found = analyst_store(request).get(session_id)
    if found is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND)
    return found


def _bad(detail: str) -> HTTPException:
    return HTTPException(status.HTTP_400_BAD_REQUEST, detail)


def _conflict(detail: str, code: str, **extra: object) -> JSONResponse:
    return JSONResponse(
        status_code=status.HTTP_409_CONFLICT, content={"detail": detail, "code": code, **extra}
    )


def _check_origin(request: Request, run_id: str, node: str) -> None:
    """El nodo y la corrida, antes de crear nada: el servicio la daría por fallida."""
    if node and node not in EXAM_NODES:
        raise _bad(f"No hay nodo {node!r}")
    if not run_id:
        return
    found = None
    if _RUN.fullmatch(run_id) is not None:
        try:
            found = _run_store(request).get(run_id)
        except EvalRunUnavailable as exc:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, NO_BASE) from exc
    if found is None:
        raise _bad(f"No hay corrida {run_id!r}")
    if found.status != "cerrada":
        raise _bad(f"La corrida {run_id} aún no ha terminado")
    # Sin nombrar el caso: puede ser un apartado, y esto se lee en pantalla.
    if _seen_cases(request).isdisjoint(cell.case_name for cell in found.cells):
        raise _bad(UNSEEN)


def _seen_cases(request: Request) -> frozenset[str]:
    """Los casos que Claude puede ver. Los tests apuntan a otro directorio."""
    root = getattr(request.app.state, "goldset_root", None)
    return case_names(root if isinstance(root, Path) else None)


def _capped(name: str, asked: float | None, low: float, high: float) -> None:
    """Un tope pedido solo baja el del dial. La comparación rechaza también un NaN."""
    # Un dial publicado por debajo del mínimo manda: el tope pedido puede igualarlo.
    if asked is not None and not min(low, high) <= asked <= high:
        raise _bad(f"{name} tiene que estar entre {min(low, high):g} y {high:g}")


@router.get("/api/analyst/sessions")
def list_sessions(
    request: Request,
    session: Annotated[Session, Depends(require_session)],
) -> dict[str, object]:
    """Las últimas sesiones, la abierta y los topes con los que saldría otra."""
    del session
    limits = _limits(request)
    with _base():
        found = analyst_store(request).list_sessions(limit=LIST_LIMIT)
    return {
        "sessions": [_public(item) for item in found],
        # De la misma lectura: una consulta aparte podría contradecir a la lista. La
        # abierta siempre está en ella, porque con una abierta no se crea otra.
        "active": next((item.id for item in found if not item.closed), None),
        "nodes": list(EXAM_NODES),
        # Una medición sin ninguno de estos no sirve de partida.
        "cases": sorted(_seen_cases(request)),
        "limits": limits.to_dict(),
    }


@router.post("/api/analyst/sessions", status_code=status.HTTP_201_CREATED, response_model=None)
def create_session(
    request: Request,
    session: Annotated[Session, Depends(require_command_session)],
    body: Annotated[LaunchBody, Depends(_launch_body)],
) -> dict[str, Any] | JSONResponse:
    """Crea la sesión y la encola. Sin `confirm`, `409` con lo que podría gastar."""
    run_id, node = (body.run_id or "").strip(), (body.node or "").strip()
    _check_origin(request, run_id, node)
    store = analyst_store(request)
    # Antes que el gasto de hoy: si no hay ninguna abierta, el de la última ya está entero.
    with _base():
        active = store.active()
    limits = _limits(request)
    _capped("max_calls", body.max_calls, ANALYST_CALLS_MIN, limits.max_calls)
    _capped("timeout_s", body.timeout_s, ANALYST_TIMEOUT_MIN_S, limits.timeout_s)
    if active is not None:
        return _conflict(BUSY, "busy", active=active.id)
    if limits.left_today < ANALYST_CALLS_MIN:
        return _conflict(
            DAILY,
            "daily_limit",
            calls_today=limits.calls_today,
            daily_max_calls=limits.daily_max_calls,
        )
    asked = limits.request(
        run_id=run_id, node=node, max_calls=body.max_calls, timeout_s=body.timeout_s
    )
    if not body.confirm:
        estimate = {
            "max_calls": asked.max_calls,
            "judge_max_calls": asked.judge_max_calls,
            "timeout_s": asked.timeout_s,
            "model": asked.model,
            "calls_today": limits.calls_today,
            "daily_max_calls": limits.daily_max_calls,
        }
        return _conflict(CONFIRM, "confirm", estimate=estimate)
    # Con Redis caído se sabe aquí, antes de dejar una sesión fallida.
    queue = analyst_queue(request)
    try:
        with _base():
            created = store.create(asked, actor=session.user)
    except AnalystBusy:
        # Alguien entró entre la consulta y el alta: decide el índice de la tabla.
        with _base():
            active = store.active()
        return _conflict(BUSY, "busy", active=active.id if active is not None else None)
    try:
        queue.enqueue(created.id)
    except Exception as exc:
        logger.warning("No se pudo encolar %s: %s", created.id, type(exc).__name__)
        return _public(_undo(store, created, exc))
    logger.info("Sesión %s del analista encolada por %s", created.id, session.user)
    return _public(created)


def _undo(store: AnalystStore, created: AnalystSession, cause: Exception) -> AnalystSession:
    """Cierra la que no se pudo encolar: abierta, bloquearía las siguientes para siempre.

    Un corte puede llegar con la orden ya hecha. Si el servicio ya la empezó, no hay
    nada que deshacer y se devuelve tal como está.
    """
    with _base():
        closed = store.close_queued(created.id, state=FAILED, error="no se pudo encolar")
        started = store.get(created.id) if closed is None else None
    if started is not None and not started.closed:
        return started
    raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, NO_QUEUE) from cause


@router.get("/api/analyst/sessions/{session_id}")
def get_session(
    session_id: str,
    request: Request,
    session: Annotated[Session, Depends(require_session)],
) -> dict[str, Any]:
    del session
    return _public(_session(request, session_id), report=True)


@router.get("/api/analyst/sessions/{session_id}/events")
def session_events(
    session_id: str,
    request: Request,
    session: Annotated[Session, Depends(require_session)],
    after: int = 0,
) -> dict[str, Any]:
    """Los pasos posteriores a `after`, para sondear."""
    del session
    # La sesión, antes que los pasos: con `closed` se deja de sondear, así que lo
    # escrito hasta entonces tiene que venir en esta misma respuesta.
    found = _session(request, session_id)
    with _redis():
        events, following = analyst_queue(request).events(session_id, after=after)
    return {
        "events": events,
        "next": following,
        "state": found.state,
        "closed": found.closed,
        "usage": found.usage.to_dict(),
    }


@router.post("/api/analyst/sessions/{session_id}/cancel", status_code=status.HTTP_202_ACCEPTED)
def cancel_session(
    session_id: str,
    request: Request,
    session: Annotated[Session, Depends(require_command_session)],
) -> dict[str, Any]:
    """`en cola` se cierra aquí, sin esperar al servicio; una empezada solo se marca."""
    found = _session(request, session_id)
    store = analyst_store(request)
    if not found.closed:
        with _base():
            cancelled = store.close_queued(
                session_id, state=CANCELLED, error=f"cancelada por {session.user}"
            )
        if cancelled is not None:
            logger.info("Sesión %s cancelada en cola por %s", session_id, session.user)
            _note_cancelled(request, cancelled)
            return _public(cancelled)
        # Ya no estaba en cola: se mira otra vez, que pudo acabar entre medias.
        found = _session(request, session_id)
    if found.closed:
        raise HTTPException(status.HTTP_409_CONFLICT, f"La sesión ya está cerrada: {found.state}")
    with _redis():
        analyst_queue(request).request_cancel(session_id)
    logger.info("Cancelación de la sesión %s pedida por %s", session_id, session.user)
    return _public(found)


@router.post("/api/analyst/sessions/{session_id}/undo", response_model=None)
def undo_session(
    session_id: str,
    request: Request,
    session: Annotated[Session, Depends(require_command_session)],
) -> dict[str, Any] | JSONResponse:
    """Devuelve a su valor anterior los ajustes que publicó la sesión (D10)."""
    found = _session(request, session_id)
    if not found.closed:
        return _conflict("La sesión no ha terminado", "open")
    settings = get_settings()
    try:
        done = undo(config_store(request, settings), settings, found, actor=session.user)
    except UndoRefused as exc:
        return _conflict(f"No se puede deshacer: {exc}", "undo")
    except ConfigReadError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, NO_CONFIG.capitalize()) from exc
    found.applied["undone"] = {"revision": done.revision, "actor": session.user}
    logger.info("Ajustes de %s deshechos por %s", session_id, session.user)
    # Lo publicado manda: si esto falla, repetir contesta que ya no son los suyos.
    with _base():
        analyst_store(request).save(found)
    return _public(found, report=True)


def _note_cancelled(request: Request, session: AnalystSession) -> None:
    """El último paso del directo. Sin Redis se pierde: la sesión ya está cancelada."""
    text = f"{session.state.capitalize()}: {session.error}"
    try:
        analyst_queue(request).append_event(
            session.id, {"at": time.time(), "kind": "fin", "text": text}
        )
    except Exception as exc:  # noqa: BLE001 - es solo lo que se ve en directo
        logger.warning("No se pudo anotar la cancelación: %s", type(exc).__name__)
