"""Ficha agregada de una review en la API del panel (iniciativa 029, P8).

La ficha HTML hacia seis peticiones para pintarse y parte de sus datos (`notes`,
`journal`, disponibilidad de consola y de razonamiento) solo existia dentro del
HTML. Este recurso los devuelve juntos, para que la SPA pinte el **Log** y sepa
que canales ofrecer sin abrir los SSE: la disponibilidad es un booleano, no un
stream.

El `:path` de la ruta es necesario porque la `review_key` lleva `/` y `:`
(`cqm/emotivoo-v2:42:<sha>:<pipeline>`); sin el, el routing cortaria en el primer
`/`.
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from agent_review import tracing
from agent_review.claude_activity import activity_paths, review_target
from agent_review.domain.trace import ReviewTrace
from agent_review.ports.reasoning import ReasoningReader
from agent_review.settings import Settings, get_settings
from agent_review.web.auth import Session, require_session
from agent_review.web.deps import get_console, get_read_model, get_reasoning
from agent_review.web.read_model import (
    ActiveNode,
    PanelReadModel,
    PausedItem,
)
from agent_review.web.runner_client import RunnerConsoleClient

router = APIRouter()


class ClaudeAvailability(BaseModel):
    """Qué se puede hacer con la actividad del CLI de Claude en esta review.

    `available` dice si la ficha de Claude aplica: el motor es `claude` y la clave
    identifica un commit, así que hay algo que consultar aunque el CLI aún no haya
    escrito nada. `events_available` dice si ya hay transcripción que seguir por
    SSE (sin fichero de estado, el stream se quedaría esperando para siempre) y
    `download_available` si existe el log entero, que es la misma condición que el
    `404` de `claude/download`.
    """

    available: bool
    events_available: bool
    download_available: bool


class Launch(BaseModel):
    """Documento del primer tramo: con qué salió la review (058 D6).

    `revision` y `at` son los de ese tramo. `actor` y `overrides` salen de la
    fila de esa revisión en el historial, no de lo publicado ahora ni del
    último tramo.
    """

    revision: int
    at: str | None = None
    actor: str
    overrides: dict[str, object]


class DialSegment(BaseModel):
    """Un tramo de la review: una vez que el worker tomó el job (040 D3).

    `revision` es la revisión de diales publicada con la que corrió el tramo; `at`,
    cuándo lo tomó (ISO 8601). Un hilo anterior a 040 trae un único tramo sin fecha.
    """

    revision: int
    at: str | None = None


class ReviewDetail(BaseModel):
    """Todo lo que la ficha necesita en una petición (spec 029 §5.3).

    `engine` y `models` son los de **esta** review (036 D2): los que fijó su hilo,
    los que guardó el worker en la meta al montarla o, sin rastro de ninguno, el
    motor del entorno del `web` y ningún modelo. `models` va por rol (`cli` con el
    motor `claude`); `None` es un rol sin modelo.

    `claude` es `None` cuando el motor de la review no es `claude`: sin CLI no hay
    actividad que enseñar y una sección vacía en la SPA fingiría un canal que la
    review no tiene. Con ese motor, el objeto dice qué partes existen.

    `dial_segments` lista los tramos de la review (040 D3) y `dial_revision_changed`
    dice si la revisión de diales cambió entre ellos. `pinned_drift` es el aviso de
    040 D4: el motor o los modelos fijados en el hilo difieren de lo publicado
    ahora, y la review termina con los suyos. `None` si coinciden o si la review
    ya no está en cola, en curso, aparcada ni en pausa.

    `launch` es el documento con el que el worker tomó el job la primera vez
    (058 D6): la fila del historial de la revisión del primer tramo. `None` si
    aún no hay tramo o si esa revisión ya no está en el historial. No es el
    documento del último tramo.

    `in_dead` es el de `presence`: true solo si la review está en la DLQ. En
    cola, en curso, aparcada o en pausa es false. Sin él, un descarte que nunca
    arrancó y una review en cola traen los dos `trace` nulo.
    """

    review_key: str
    trace: ReviewTrace | None = None
    paused: PausedItem | None = None
    in_dead: bool = False
    # True si la review sigue en cola, en curso, aparcada o en pausa. Con
    # `trace` nulo, es lo que distingue la cola de un descarte o de un rastro
    # que solo tiene notas.
    tracked: bool = False
    notes: list[str]
    journal: list[str]
    console_available: bool
    reasoning_available: bool
    engine: str = "llm"
    models: dict[str, str | None] = Field(default_factory=dict)
    claude: ClaudeAvailability | None = None
    # Nodos que el worker está ejecutando ahora. Vacío en una pausa: el progreso
    # se limpia al interrumpir, y el diagrama no debe pintar un spinner.
    running: list[ActiveNode] = Field(default_factory=list)
    dial_segments: list[DialSegment] = Field(default_factory=list)
    dial_revision_changed: bool = False
    pinned_drift: str | None = None
    launch: Launch | None = None
    # «Abrir en LangSmith» (079 D9): el hilo de esta `review_key`, o el degradado si
    # no hubo pasada completa. `None` con el
    # dial de LangSmith apagado o sin `langsmith_project_url` publicado.
    langsmith_url: str | None = None


# Las dependencias de inyección viven en `web.deps`: `main` incluye este router
# y el import de vuelta sería circular.


@router.get("/api/reviews/{review_key:path}")
def review_detail(
    review_key: str,
    request: Request,
    session: Annotated[Session, Depends(require_session)],
    model: Annotated[PanelReadModel, Depends(get_read_model)],
    console: Annotated[RunnerConsoleClient, Depends(get_console)],
    reasoning: Annotated[ReasoningReader | None, Depends(get_reasoning)],
) -> ReviewDetail:
    """Traza, pausa, log y canales disponibles de una review.

    `404` solo cuando no queda rastro por ningún lado: sin recorrido en el
    checkpointer, sin `notes` ni `journal`, sin descarte en la DLQ y sin estar
    en la cola, en curso, aparcada o en pausa. El cuadro de mando enlaza esas
    reviews antes de que exista un recorrido; la ficha sale con `trace: null`,
    igual que un descarte que nunca arrancó el grafo. `in_dead` los distingue.
    """
    del session  # cualquier rol lee; los comandos son los que exigen `operador`
    ops = model.presence(review_key)
    trace = model.trace(review_key)
    notes = model.notes(review_key)
    journal = model.journal(review_key)
    if trace is None and not ops.in_dead and not _log_text(notes, journal) and not ops.tracked:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Sin recorrido para {review_key}")
    settings = _published(request, get_settings())
    engine, models = review_choice(model, review_key, settings)
    segments = dial_segments(model, review_key)
    launch = _launch(request, segments)
    return ReviewDetail(
        review_key=review_key,
        trace=trace,
        paused=ops.paused,
        in_dead=ops.in_dead,
        tracked=ops.tracked,
        notes=notes,
        journal=journal,
        console_available=console.available() and ops.run_key is not None,
        reasoning_available=reasoning is not None and reasoning.exists(review_key),
        engine=engine,
        models=models,
        claude=_claude_availability(review_key, settings, engine),
        running=ops.running,
        dial_segments=segments,
        dial_revision_changed=len({segment.revision for segment in segments}) > 1,
        launch=launch,
        langsmith_url=tracing.thread_url(settings, _traced_thread(model, review_key, trace)),
        # Solo en una review que aún puede correr: en una terminada, el aviso
        # saldría en todo el historial en cuanto se publicara otro motor.
        pinned_drift=(pinned_drift(engine, models, settings) if ops.tracked else None),
    )


def _traced_thread(model: PanelReadModel, review_key: str, trace: ReviewTrace | None) -> str:
    """Hilo que lleva la traza en LangSmith: el completo o, si solo corrió, el degradado.

    La pasada degradada traza bajo su propio hilo (`:partial`); sin pasada completa,
    enlazar a `review_key` abriría un hilo vacío.
    """
    if trace is None:
        partial = f"{review_key}:partial"
        if model.trace(partial) is not None:
            return partial
    return review_key


def _log_text(notes: list[str], journal: list[str]) -> str:
    """Mismo criterio que el Log de la ficha HTML: líneas vacías no son contenido."""
    lines = [line.strip() for line in (*notes, *journal) if line.strip()]
    return "\n\n".join(lines)


def _published(request: Request, settings: Settings) -> Settings:
    """`Settings` con lo publicado encima (039); sin almacén o sin lectura, tal cual.

    Solo sirve de respaldo para una review sin motor en su rastro: no merece un
    `503` si Postgres no contesta.
    """
    from agent_review.config_store import ConfigReadError
    from agent_review.panel_config import apply_document

    store = getattr(request.app.state, "config_store", None)
    if store is None:
        return settings
    try:
        return apply_document(settings, store.read().overrides)
    except ConfigReadError:
        return settings


def review_choice(
    model: object, review_key: str, settings: Settings
) -> tuple[str, dict[str, str | None]]:
    """Motor y modelos de la review; sin rastro, el motor publicado."""
    reader = getattr(model, "review_choice", None)
    found = reader(review_key) if callable(reader) else None
    if isinstance(found, tuple) and len(found) == 2:
        engine, models = found
        return str(engine), dict(models)
    return settings.review_engine, {}


def _launch(request: Request, segments: list[DialSegment]) -> Launch | None:
    """Documento del primer tramo. `None` si el worker no lo fijó o la fila ya no está.

    La fecha es la del tramo. El actor y el documento salen de esa revisión en
    el historial, leída por número: no se recorre `history()`. Un almacén que
    no contesta deja la ficha sin foto, igual que si la fila no estuviera.
    """
    if not segments:
        return None
    from agent_review.config_store import ConfigReadError, ConfigStore

    store: ConfigStore | None = getattr(request.app.state, "config_store", None)
    if store is None:
        return None
    first = segments[0]
    try:
        entry = store.revision(first.revision)
    except ConfigReadError:
        return None
    if entry is None:
        return None
    return Launch(
        revision=first.revision,
        at=first.at,
        actor=entry.actor,
        overrides=dict(entry.overrides),
    )


def dial_segments(model: object, review_key: str) -> list[DialSegment]:
    """Tramos de la foto del hilo; vacío si el modelo de lectura no los da."""
    reader = getattr(model, "dial_segments", None)
    found = reader(review_key) if callable(reader) else None
    if not isinstance(found, list):
        return []
    segments: list[DialSegment] = []
    for item in found:
        try:
            segments.append(DialSegment.model_validate(item))
        except ValueError:
            continue
    return segments


def pinned_drift(
    engine: str,
    models: dict[str, str | None],
    published: Settings,
) -> str | None:
    """Aviso si el motor o los modelos de la review no son los publicados (040 D4).

    Un hilo empezado conserva su motor y sus modelos (ADR-0042 §2): lo publicado
    después no los cambia, solo relanzar. Un dial vacío es rol sin modelo.
    """
    from agent_review.engines import CLI_ROLE, dial_choice
    from agent_review.settings import LLM_MODEL_OFF

    published_engine, dials = dial_choice(published)
    if published_engine != engine:
        return f"Corre con `{engine}`; lo publicado es `{published_engine}`. Relanza para cambiar."
    running: list[str] = []
    wanted: list[str] = []
    for role in sorted(models):
        pinned = models[role]
        if engine == "claude":
            if role != CLI_ROLE:
                continue
            want: str | None = dials.get(CLI_ROLE) or None
        else:
            dial = str(dials.get(role, "") or "").strip()
            want = None if not dial or dial == LLM_MODEL_OFF else dial
        if want != pinned:
            running.append(f"`{role}={pinned or LLM_MODEL_OFF}`")
            wanted.append(f"`{role}={want or LLM_MODEL_OFF}`")
    if not running:
        return None
    return (
        f"Corre con {', '.join(running)}; lo publicado es {', '.join(wanted)}. "
        "Relanza para cambiar."
    )


def _claude_availability(
    review_key: str, settings: Settings, engine: str
) -> ClaudeAvailability | None:
    """Actividad del CLI para este commit, o `None` si su motor no es `claude`."""
    if engine != "claude":
        return None
    target = review_target(review_key)
    if target is None:
        return ClaudeAvailability(available=False, events_available=False, download_available=False)
    repo, pr_id, head_sha = target
    status_path, log_path = activity_paths(
        Path(settings.claude_session_path), repo=repo, pr_id=pr_id, head_sha=head_sha
    )
    return ClaudeAvailability(
        available=True,
        # El SSE existe si hay **contenido** que seguir. El runner crea el log
        # vacío antes de la primera línea; un stream sobre él no emitiría nada y
        # la ficha abriría una conexión que no hace nada.
        events_available=_has_content(log_path),
        download_available=log_path.is_file(),
    )


def has_transcript(review_key: str, settings: Settings) -> bool:
    """Si este commit tiene una transcripción que el SSE pueda recorrer.

    No basta con que el fichero exista: el runner lo crea vacío antes de la
    primera línea. Un stream sobre él no emitiría nada.
    """
    target = review_target(review_key)
    if target is None:
        return False
    repo, pr_id, head_sha = target
    _status, log_path = activity_paths(
        Path(settings.claude_session_path), repo=repo, pr_id=pr_id, head_sha=head_sha
    )
    return _has_content(log_path)


def _has_content(log_path: Path) -> bool:
    """Un log con algo escrito. `is_file()` miente: `start()` lo deja vacío."""
    try:
        return log_path.is_file() and log_path.stat().st_size > 0
    except OSError:
        return False
