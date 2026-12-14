"""Read model del panel (iniciativa 019, OP13/OP14, W3).

El panel es CQRS-lite: lee el estado operativo de Redis y el recorrido del
checkpointer de Postgres, y nunca escribe el estado del grafo (el worker sigue siendo
el unico escritor). Este modulo aisla esas dos fuentes tras el `Protocol
PanelReadModel`, de modo que los endpoints se prueban con un fake en memoria, sin
Redis ni Postgres.

Dos adaptadores, uno por fuente: `RedisPanelReadModel` (cola, en vuelo, pausas,
descartes y presupuesto) y `PgTraceReader` (el recorrido, con el saver de solo
lectura de OP2). `CompositePanelReadModel` los une bajo el mismo protocolo.
"""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol, TypeVar, runtime_checkable

import redis
from langgraph.checkpoint.base import BaseCheckpointSaver
from pydantic import BaseModel, Field, computed_field

from agent_review.checkpointer import build_reader_checkpointer
from agent_review.domain.models import PendingDecision, ReviewRequest
from agent_review.domain.paused import PausedReview, PauseKind
from agent_review.domain.trace import PauseKindName, ReviewTrace
from agent_review.queue import (
    DEAD_LETTER_KEY,
    JOURNAL_PREFIX,
    PARKED_KEY,
    QUEUE_KEY,
    ParkReason,
    parse_parked,
)
from agent_review.redis_utils import build_redis_client
from agent_review.review_meta_store import RedisReviewMetaStore
from agent_review.settings import Settings
from agent_review.trace import read_review_notes, read_trace

logger = logging.getLogger(__name__)

# Prefijos de las claves que el panel lee. El de progreso es configurable
# (`PROGRESS_KEY`); los demas son los del worker y la API (arquitectura.md §5).
PAUSED_KEY_PREFIX = "reviews:paused"
BUDGET_KEY_PREFIX = "budget"
# Sub-claves del presupuesto que no son el contador de una review (017 B11): el
# contador del fix y lo reservado sin confirmar no se listan como reviews.
_BUDGET_SKIP_PREFIXES = ("reserved:", "fix:", "verify:")
_TRACE_READER_RETRY = timedelta(seconds=30)

_T = TypeVar("_T")


class QueueItem(BaseModel):
    """Una review encolada en `reviews:jobs`, por antiguedad."""

    review_key: str
    repo: str = ""
    pr_id: int = 0
    head_sha: str = ""
    pipeline_id: str = ""
    attempts: int = 0
    launch: bool = False
    pr_title: str = ""
    # Motor y modelos de la review (036): los que guardó el worker al montarla; en
    # cola o aparcada sin montar, el motor que fijó el panel y ningún modelo.
    engine: str = ""
    models: dict[str, str | None] = Field(default_factory=dict)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def display_label(self) -> str:
        """Etiqueta legible: `#ID - título` o solo `#ID` si no hay título."""
        title = self.pr_title.strip()
        if title:
            return f"#{self.pr_id} - {title}"
        return f"#{self.pr_id}"


class ActiveNode(BaseModel):
    """Un nodo en curso del progreso del worker (W10), con su rama del fan-out."""

    node: str
    started_at: datetime | None = None
    branches: int = 1


class ActiveReview(BaseModel):
    """Review con algo en vuelo ahora mismo (`reviews:active:<review_key>`)."""

    review_key: str
    nodes: list[ActiveNode] = Field(default_factory=list)
    pr_id: int = 0
    pr_title: str = ""
    # Motor y modelos de la review (036): los que guardó el worker al montarla; en
    # cola o aparcada sin montar, el motor que fijó el panel y ningún modelo.
    engine: str = ""
    models: dict[str, str | None] = Field(default_factory=dict)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def display_label(self) -> str:
        """Etiqueta legible: `#ID - título` o solo `#ID` si no hay título."""
        title = self.pr_title.strip()
        if title:
            return f"#{self.pr_id} - {title}"
        if self.pr_id:
            return f"#{self.pr_id}"
        return self.review_key


class DeadLetterItem(BaseModel):
    """Una review descartada en la DLQ (`reviews:jobs:dead`), reintentable."""

    review_key: str
    attempts: int = 0
    reason: str = ""
    discarded_at: datetime | None = None
    error: str = ""
    pr_id: int = 0
    pr_title: str = ""
    # Motor y modelos de la review (036): los que guardó el worker al montarla; en
    # cola o aparcada sin montar, el motor que fijó el panel y ningún modelo.
    engine: str = ""
    models: dict[str, str | None] = Field(default_factory=dict)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def display_label(self) -> str:
        """Etiqueta legible: `#ID - título` o solo `#ID` si no hay título."""
        title = self.pr_title.strip()
        if title:
            return f"#{self.pr_id} - {title}"
        if self.pr_id:
            return f"#{self.pr_id}"
        return self.review_key


class BudgetItem(BaseModel):
    """Gasto de tokens de una review (`budget:<review_key>`), 017."""

    review_key: str
    committed: int = 0
    reserved: int = 0
    total: int = 0
    remaining: int = 0


class PausedItem(BaseModel):
    """Una pausa del inbox; su carga segun `kind` (`human`/`fix`)."""

    review_key: str
    kind: PauseKindName
    created_at: datetime
    state: str
    pending: list[PendingDecision] = Field(default_factory=list)
    command_hint: str = ""
    jobs: list[dict[str, Any]] = Field(default_factory=list)
    publication: bool = False
    pr_id: int = 0
    pr_title: str = ""
    # Motor y modelos de la review (036): los que guardó el worker al montarla; en
    # cola o aparcada sin montar, el motor que fijó el panel y ningún modelo.
    engine: str = ""
    models: dict[str, str | None] = Field(default_factory=dict)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def display_label(self) -> str:
        """Etiqueta legible: `#ID - título` o solo `#ID` si no hay título."""
        title = self.pr_title.strip()
        if title:
            return f"#{self.pr_id} - {title}"
        if self.pr_id:
            return f"#{self.pr_id}"
        return self.review_key


class PausedGroups(BaseModel):
    """Las pausas separadas por `kind`: las humanas esperan decision, las de fix, la wave."""

    human: list[PausedItem] = Field(default_factory=list)
    fix: list[PausedItem] = Field(default_factory=list)


class ParkedItem(BaseModel):
    """Un job del motor `claude` esperando en `reviews:claude:parked` (030).

    No esta en la cola ni corriendo: el worker lo aparto porque no podia
    ejecutarlo. `reason` dice que lo desatasca, y es lo unico que distingue una
    espera de un token de un cupo agotado que no se debe reintentar.

    El request entero no se expone: el panel no lo usa y un campo nuevo del modelo
    apareceria en la API sin querer.
    """

    review_key: str
    repo: str = ""
    pr_id: int = 0
    pipeline_id: str = ""
    reason: ParkReason
    launch: bool = False
    pr_title: str = ""
    # Motor y modelos de la review (036): los que guardó el worker al montarla; en
    # cola o aparcada sin montar, el motor que fijó el panel y ningún modelo.
    engine: str = ""
    models: dict[str, str | None] = Field(default_factory=dict)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def display_label(self) -> str:
        """Etiqueta legible: `#ID - título` o solo `#ID` si no hay título."""
        title = self.pr_title.strip()
        if title:
            return f"#{self.pr_id} - {title}"
        if self.pr_id:
            return f"#{self.pr_id}"
        return self.review_key


class PanelState(BaseModel):
    """Todo lo que el panel pinta de un tiron (OP13)."""

    generated_at: datetime
    queue: list[QueueItem] = Field(default_factory=list)
    active: list[ActiveReview] = Field(default_factory=list)
    paused: PausedGroups = Field(default_factory=PausedGroups)
    # Jobs apartados por el worker. Van aparte de `queue` porque no van a arrancar
    # solos: hace falta una accion, o que caduque un aviso (030).
    parked: list[ParkedItem] = Field(default_factory=list)
    dead: list[DeadLetterItem] = Field(default_factory=list)
    budget: list[BudgetItem] = Field(default_factory=list)


class ReviewPresence(BaseModel):
    """Lo que la ficha necesita del estado operativo de una sola review.

    No es el cuadro de mando: no lleva presupuesto, ni el resto de la cola, ni
    los metadatos de las demás reviews.
    """

    tracked: bool = False
    in_dead: bool = False
    paused: PausedItem | None = None
    running: list[ActiveNode] = Field(default_factory=list)
    run_key: str | None = None


@runtime_checkable
class PanelReadModel(Protocol):
    """Lo que el panel puede leer: estado operativo y recorrido de una review."""

    def state(self) -> PanelState: ...

    def presence(self, review_key: str) -> ReviewPresence:
        """Cola, en curso, aparcada, pausa o descarte de una review, sin el resto."""
        ...

    def trace(self, review_key: str) -> ReviewTrace | None:
        """Recorrido del hilo, o `None` si no existe (o no hay fuente de datos)."""
        ...

    def notes(self, review_key: str) -> list[str]:
        """Motivo de un cierre incompleto o parcial, leído del estado final."""
        ...

    def journal(self, review_key: str) -> list[str]:
        """Líneas que el worker fue anotando para esta review."""
        ...


class RedisPanelReadModel:
    """Estado operativo desde Redis (cola, en vuelo, pausas, descartes, presupuesto).

    Best-effort por seccion: si Redis no responde, esa seccion vuelve vacia y se
    registra un aviso, en vez de tumbar todo el panel por una fuente que puede
    volver (mismo criterio que el progreso del worker, criterio 8 de la 019).
    """

    def __init__(
        self,
        *,
        url: str,
        progress_key: str = "reviews:active",
        budget_total: int = 0,
        queue_key: str = QUEUE_KEY,
        dead_key: str = DEAD_LETTER_KEY,
        paused_key: str = PAUSED_KEY_PREFIX,
        budget_key: str = BUDGET_KEY_PREFIX,
        client: redis.Redis | None = None,
    ) -> None:
        self._client = client if client is not None else build_redis_client(url)
        self._queue_key = queue_key
        self._dead_key = dead_key
        self._paused_key = paused_key
        self._progress_key = progress_key
        self._budget_key = budget_key
        self._budget_total = max(0, budget_total)
        self._meta_store = RedisReviewMetaStore(url=url, client=self._client)

    def review_choice(self, review_key: str) -> tuple[str, dict[str, str | None]] | None:
        """Motor y modelos que el worker guardó en la meta al montar, si los hay."""
        meta = self._guard("meta", lambda: self._meta_store.get(review_key), None)
        if meta is None or not meta.engine:
            return None
        return meta.engine, dict(meta.models)

    def journal(self, review_key: str) -> list[str]:
        try:
            raw = self._client.lrange(f"{JOURNAL_PREFIX}{review_key}", 0, -1)
        except redis.exceptions.RedisError as exc:
            logger.warning("panel: Redis no respondio en el log de %s (%s)", review_key, exc)
            return []
        return [text for item in raw if (text := _as_text(item).strip())]

    def state(self) -> PanelState:
        panel_state = PanelState(
            generated_at=datetime.now(UTC),
            queue=self._guard("cola", self._read_queue, []),
            active=self._guard("en vuelo", self._read_active, []),
            paused=self._guard("pausas", self._read_paused, PausedGroups()),
            parked=self._guard("aparcados", self._read_parked, []),
            dead=self._guard("descartes", self._read_dead, []),
            budget=self._guard("presupuesto", self._read_budget, []),
        )
        return self._enrich_with_meta(panel_state)

    def presence(self, review_key: str) -> ReviewPresence:
        """Una review, por su clave. No recorre el presupuesto ni el resto del panel.

        La cola, lo aparcado y la DLQ siguen siendo listas: se leen y se corta al
        encontrar la clave. En curso y la pausa son un hash y una clave propios.
        """
        no_nodes: list[ActiveNode] = []
        paused = self._guard("pausa", lambda: self._paused_of(review_key), None)
        running = self._guard("en vuelo", lambda: self._running_of(review_key), no_nodes)
        in_queue = self._guard("cola", lambda: self._queue_has(review_key), False)
        in_parked = self._guard("aparcados", lambda: self._parked_has(review_key), False)
        in_dead = self._guard("descartes", lambda: self._dead_has(review_key), False)
        return ReviewPresence(
            tracked=in_queue or in_parked or bool(running) or paused is not None,
            in_dead=in_dead,
            paused=paused,
            running=running,
            run_key=_run_key(paused),
        )

    def _enrich_with_meta(self, state: PanelState) -> PanelState:
        """Añade el título del PR, el motor y los modelos a los items del estado."""
        review_keys = [q.review_key for q in state.queue]
        review_keys.extend(a.review_key for a in state.active)
        review_keys.extend(p.review_key for p in state.paused.human)
        review_keys.extend(p.review_key for p in state.paused.fix)
        review_keys.extend(pk.review_key for pk in state.parked)
        review_keys.extend(d.review_key for d in state.dead)
        if not review_keys:
            return state
        metas = self._meta_store.get_many(review_keys)
        if not metas:
            return state
        for queue_item in state.queue:
            if (meta := metas.get(queue_item.review_key)) is not None:
                queue_item.pr_title = meta.pr_title
        for active_item in state.active:
            if (meta := metas.get(active_item.review_key)) is not None:
                active_item.pr_id = meta.pr_id
                active_item.pr_title = meta.pr_title
        for human_item in state.paused.human:
            if (meta := metas.get(human_item.review_key)) is not None:
                human_item.pr_id = meta.pr_id
                human_item.pr_title = meta.pr_title
        for fix_item in state.paused.fix:
            if (meta := metas.get(fix_item.review_key)) is not None:
                fix_item.pr_id = meta.pr_id
                fix_item.pr_title = meta.pr_title
        for parked_item in state.parked:
            if (meta := metas.get(parked_item.review_key)) is not None:
                parked_item.pr_title = meta.pr_title
        for dead_item in state.dead:
            if (meta := metas.get(dead_item.review_key)) is not None:
                dead_item.pr_id = meta.pr_id
                dead_item.pr_title = meta.pr_title
        items: list[QueueItem | ActiveReview | PausedItem | ParkedItem | DeadLetterItem] = [
            *state.queue,
            *state.active,
            *state.paused.human,
            *state.paused.fix,
            *state.parked,
            *state.dead,
        ]
        for item in items:
            if (meta := metas.get(item.review_key)) is not None and meta.engine:
                item.engine = meta.engine
                item.models = dict(meta.models)
        return state

    def _guard(self, label: str, operation: Callable[[], _T], fallback: _T) -> _T:
        try:
            return operation()
        except redis.exceptions.RedisError as exc:
            logger.warning("panel: Redis no respondio en %s (%s); seccion vacia", label, exc)
            return fallback

    def _queue_has(self, review_key: str) -> bool:
        for raw in self._client.lrange(self._queue_key, 0, -1):
            request = _parse_request(raw)
            if request is not None and request.review_key == review_key:
                return True
        return False

    def _running_of(self, review_key: str) -> list[ActiveNode]:
        raw = self._client.hgetall(f"{self._progress_key}:{review_key}")
        if not raw:
            return []
        return [_active_node(name, value) for name, value in raw.items()]

    def _paused_of(self, review_key: str) -> PausedItem | None:
        raw = self._client.get(f"{self._paused_key}:{review_key}")
        if raw is None:
            return None
        try:
            review = PausedReview.model_validate_json(raw)
        except ValueError:
            logger.warning("panel: entrada de pausa ilegible de %s", review_key)
            return None
        return _paused_item(review)

    def _parked_has(self, review_key: str) -> bool:
        for _reason, request in parse_parked(self._client.lrange(PARKED_KEY, 0, -1)):
            if request.review_key == review_key:
                return True
        return False

    def _dead_has(self, review_key: str) -> bool:
        for raw in self._client.lrange(self._dead_key, 0, -1):
            entry = _parse_object(raw)
            if entry is not None and str(entry.get("review_key", "")) == review_key:
                return True
        return False

    def _read_queue(self) -> list[QueueItem]:
        items: list[QueueItem] = []
        for raw in self._client.lrange(self._queue_key, 0, -1):
            request = _parse_request(raw)
            if request is None:
                continue
            items.append(
                QueueItem(
                    review_key=request.review_key,
                    repo=request.repo,
                    pr_id=request.pr_id,
                    head_sha=request.head_sha,
                    pipeline_id=request.pipeline_id,
                    attempts=request.attempts,
                    launch=request.launch,
                    engine=request.engine,
                )
            )
        return items

    def _read_active(self) -> list[ActiveReview]:
        reviews: list[ActiveReview] = []
        for key in self._scan(f"{self._progress_key}:*"):
            review_key = key[len(self._progress_key) + 1 :]
            nodes = [_active_node(name, raw) for name, raw in self._client.hgetall(key).items()]
            reviews.append(ActiveReview(review_key=review_key, nodes=nodes))
        return reviews

    def _read_paused(self) -> PausedGroups:
        groups = PausedGroups()
        for key in self._scan(f"{self._paused_key}:*"):
            raw = self._client.get(key)
            if raw is None:
                continue
            try:
                review = PausedReview.model_validate_json(raw)
            except ValueError:
                logger.warning("panel: entrada de pausa ilegible en %s", key)
                continue
            item = _paused_item(review)
            (groups.fix if review.kind is PauseKind.FIX else groups.human).append(item)
        return groups

    def _read_parked(self) -> list[ParkedItem]:
        """Jobs aparcados por el worker, con su motivo (030).

        El parse del payload es el del worker (`parked_entries`): una entrada
        ilegible o con un motivo desconocido se descarta alli con un aviso, en vez
        de llegar aqui como un motivo que la pantalla no sabria explicar.
        """
        items: list[ParkedItem] = []
        for reason, request in parse_parked(self._client.lrange(PARKED_KEY, 0, -1)):
            items.append(
                ParkedItem(
                    review_key=request.review_key,
                    repo=request.repo,
                    pr_id=request.pr_id,
                    pipeline_id=request.pipeline_id,
                    reason=reason,
                    launch=request.launch,
                    engine=request.engine,
                )
            )
        return items

    def _read_dead(self) -> list[DeadLetterItem]:
        items: list[DeadLetterItem] = []
        for raw in self._client.lrange(self._dead_key, 0, -1):
            entry = _parse_object(raw)
            if entry is None:
                continue
            items.append(
                DeadLetterItem(
                    review_key=str(entry.get("review_key", "")),
                    attempts=_as_int(entry.get("attempts")),
                    reason=str(entry.get("reason", "")),
                    discarded_at=_dt_from_epoch(entry.get("discarded_at")),
                    error=_as_text(entry.get("error")),
                )
            )
        return items

    def _read_budget(self) -> list[BudgetItem]:
        items: list[BudgetItem] = []
        prefix = f"{self._budget_key}:"
        for key in self._scan(f"{self._budget_key}:*"):
            review_key = key[len(prefix) :]
            if not review_key or review_key.startswith(_BUDGET_SKIP_PREFIXES):
                continue
            committed = _as_int(self._client.get(key))
            reserved = _as_int(self._client.get(f"{prefix}reserved:{review_key}"))
            items.append(
                BudgetItem(
                    review_key=review_key,
                    committed=committed,
                    reserved=reserved,
                    total=self._budget_total,
                    remaining=max(0, self._budget_total - committed - reserved),
                )
            )
        return items

    def _scan(self, pattern: str) -> list[str]:
        # `SCAN` en vez de `KEYS`: no bloquea el Redis que comparte con el worker.
        return [str(key) for key in self._client.scan_iter(match=pattern)]


class PgTraceReader:
    """Recorrido desde el checkpointer de solo lectura (OP2), sin construir el grafo (D1).

    El saver se abre **de forma perezosa**: si Postgres no responde, el panel sigue
    sirviendo el estado de Redis y el endpoint de recorrido da `404`, en vez de
    tumbar el arranque por una fuente que puede volver. El éxito se guarda; un
    fallo se reintenta a los 30 s, sin volver a abrir el pool en cada petición.
    Un solo `threading.Lock` porque los endpoints sincronos de FastAPI corren en
    un pool de hilos.
    """

    def __init__(self, *, database_url: str) -> None:
        self._database_url = database_url
        self._lock = threading.Lock()
        self._saver: BaseCheckpointSaver[Any] | None = None
        self._resolved = False
        self._failed_at: datetime | None = None

    def _reader(self) -> BaseCheckpointSaver[Any] | None:
        if self._resolved:
            return self._saver
        with self._lock:
            if self._resolved:
                return self._saver
            failed_at = self._failed_at
            if failed_at is not None and datetime.now(UTC) - failed_at < _TRACE_READER_RETRY:
                return None
            try:
                self._saver = build_reader_checkpointer(self._database_url)
            except Exception:
                logger.exception("No se pudo abrir el checkpointer de lectura del panel")
                self._saver = None
                self._failed_at = datetime.now(UTC)
                return None
            self._failed_at = None
            self._resolved = True
            return self._saver

    def reader_unavailable(self) -> bool:
        """¿No hay fuente de recorrido ahora? (Postgres no respondió, o aún no toca reintentar)."""
        return self._reader() is None

    def trace(self, review_key: str) -> ReviewTrace | None:
        return read_trace(self._reader(), review_key)

    def notes(self, review_key: str) -> list[str]:
        return read_review_notes(self._reader(), review_key)

    def dial_revision(self, review_key: str) -> int | None:
        """Revisión de diales que fijó el hilo, o `None` si no hay foto."""
        from agent_review.panel_config import snapshot_revision

        return self._from_snapshot(review_key, snapshot_revision)

    def dial_segments(self, review_key: str) -> list[dict[str, object]] | None:
        """Tramos de la foto del hilo (040 D3), o `None` si no hay foto."""
        from agent_review.panel_config import snapshot_segments

        return self._from_snapshot(review_key, snapshot_segments)

    def review_choice(self, review_key: str) -> tuple[str, dict[str, str | None]] | None:
        """Motor y modelos que fijó el hilo (036 D2), o `None` si no los lleva."""
        from agent_review.engines import choice_from_checkpoint

        return self._from_snapshot(review_key, choice_from_checkpoint)

    def _from_snapshot(
        self, review_key: str, read: Callable[[dict[str, Any]], _T | None]
    ) -> _T | None:
        """Lo que `read` saque de los valores del hilo o de su hilo parcial."""
        saver = self._reader()
        if saver is None:
            return None
        for thread_id in (review_key, f"{review_key}:partial"):
            try:
                tup = saver.get_tuple({"configurable": {"thread_id": thread_id}})
            except Exception:
                logger.exception("No se pudo leer la foto de diales de %s", review_key)
                return None
            if tup is None:
                continue
            checkpoint = getattr(tup, "checkpoint", None)
            values = checkpoint.get("channel_values") if isinstance(checkpoint, dict) else None
            found = read(values) if isinstance(values, dict) else None
            if found is not None:
                return found
        return None

    def close(self) -> None:
        """Cierra el pool de lectura si llegó a abrirse.

        Sin pool (Postgres no respondió) no marca el lector como resuelto: si no,
        el reintento no podría volver a abrirlo. El cierre del pool, cuando
        existe, sigue siendo best-effort.
        """
        with self._lock:
            saver = self._saver
            self._saver = None
            if saver is not None:
                self._resolved = True
        pool = getattr(saver, "conn", None)
        if pool is None:
            return
        try:
            pool.close()
        except Exception:  # pragma: no cover - cierre best effort
            logger.debug("No se pudo cerrar el pool de lectura del panel", exc_info=True)


class CompositePanelReadModel:
    """Une las dos fuentes bajo el mismo `PanelReadModel`: estado (Redis) y recorrido (Postgres)."""

    def __init__(self, *, state_model: RedisPanelReadModel, trace_reader: PgTraceReader) -> None:
        self._state_model = state_model
        self._trace_reader = trace_reader

    def state(self) -> PanelState:
        return self._state_model.state()

    def presence(self, review_key: str) -> ReviewPresence:
        return self._state_model.presence(review_key)

    def trace(self, review_key: str) -> ReviewTrace | None:
        return self._trace_reader.trace(review_key)

    def notes(self, review_key: str) -> list[str]:
        try:
            return self._trace_reader.notes(review_key)
        except Exception:
            logger.exception("panel: no se pudo leer el motivo de %s", review_key)
            return []

    def journal(self, review_key: str) -> list[str]:
        return self._state_model.journal(review_key)

    def review_choice(self, review_key: str) -> tuple[str, dict[str, str | None]] | None:
        """Motor y modelos de la review: los del hilo y, si no hay, los de su meta.

        El hilo manda porque es lo que corrió; la meta cubre lo que aún no tiene
        checkpoint (aparcado, o caído al montar) y lo que ya caducó en Postgres.
        """
        try:
            found = self._trace_reader.review_choice(review_key)
        except Exception:
            logger.exception("panel: no se pudo leer el motor de %s", review_key)
            found = None
        return found if found is not None else self._state_model.review_choice(review_key)

    def dial_segments(self, review_key: str) -> list[dict[str, object]]:
        """Tramos de diales con los que corrió la review (040 D3); vacío sin foto."""
        try:
            found = self._trace_reader.dial_segments(review_key)
        except Exception:
            logger.exception("panel: no se pudo leer los tramos de %s", review_key)
            found = None
        return found or []

    def dial_pins(self) -> list[tuple[str, int]] | None:
        """Reviews en curso y la revisión de diales que cada una fijó.

        `None` significa «no pude leer»: el panel lo dice en vez de enseñar una
        lista vacía, que se leería como «ninguna review en curso».
        """
        if self._trace_reader.reader_unavailable():
            return None
        state = self.state()
        keys = [item.review_key for item in state.active]
        keys.extend(item.review_key for item in state.paused.human)
        keys.extend(item.review_key for item in state.paused.fix)
        pins: list[tuple[str, int]] = []
        for key in keys:
            revision = self._trace_reader.dial_revision(key)
            if revision is not None:
                pins.append((key, revision))
        return pins

    def close(self) -> None:
        self._trace_reader.close()


def build_panel_read_model(settings: Settings) -> PanelReadModel:
    """Raiz de composicion del read model del panel.

    Se construye una vez (en el arranque del `web`), no por peticion: el pool de
    lectura de Postgres es caro y el panel es un proceso de vida larga (R6).
    """
    return CompositePanelReadModel(
        state_model=RedisPanelReadModel(
            url=settings.redis_url,
            progress_key=settings.progress_key,
            budget_total=settings.llm_budget_tokens_per_pr,
        ),
        trace_reader=PgTraceReader(database_url=settings.database_url),
    )


def _parse_request(raw: object) -> ReviewRequest | None:
    if not isinstance(raw, str):
        return None
    try:
        return ReviewRequest.model_validate_json(raw)
    except ValueError:
        logger.warning("panel: request de cola ilegible")
        return None


def _parse_object(raw: object) -> dict[str, Any] | None:
    if not isinstance(raw, str):
        return None
    try:
        entry = json.loads(raw)
    except ValueError:
        logger.warning("panel: entrada de la DLQ ilegible")
        return None
    return entry if isinstance(entry, dict) else None


def _active_node(name: object, raw: object) -> ActiveNode:
    """Un campo del hash de progreso: `{node, started_at, branches}` en JSON."""
    data = _parse_object(raw) or {}
    return ActiveNode(
        node=str(data.get("node", name)),
        started_at=_parse_dt(data.get("started_at")),
        branches=max(1, _as_int(data.get("branches")) or 1),
    )


def presence_from_state(state: PanelState, review_key: str) -> ReviewPresence:
    """La misma lectura que `presence`, sobre un `PanelState` ya materializado.

    La usan los fakes de la ficha. Una review en curso cuenta aunque su lista de
    nodos esté vacía: estar en `active` es el rastro, no el spinner.
    """
    paused_items = (*state.paused.human, *state.paused.fix)
    paused = next((item for item in paused_items if item.review_key == review_key), None)
    running: list[ActiveNode] = []
    in_active = False
    for review in state.active:
        if review.review_key == review_key:
            in_active = True
            running = review.nodes
            break
    return ReviewPresence(
        tracked=(
            in_active
            or any(item.review_key == review_key for item in state.queue)
            or any(item.review_key == review_key for item in state.parked)
            or paused is not None
        ),
        in_dead=any(item.review_key == review_key for item in state.dead),
        paused=paused,
        running=running,
        run_key=_run_key(paused),
    )


def _run_key(paused: PausedItem | None) -> str | None:
    """Primer `run_key` de la wave de fix. La consola pregunta si el canal existe."""
    if paused is None or paused.kind != "fix":
        return None
    for job in paused.jobs:
        run_key = str(job.get("run_key", ""))
        if run_key:
            return run_key
    return None


def _paused_item(review: PausedReview) -> PausedItem:
    """Forma comun por `kind`: `human` expone pendientes; `fix`, la wave en curso."""
    if review.kind is PauseKind.FIX:
        wave = review.fix_request
        return PausedItem(
            review_key=review.review_key,
            kind="fix",
            created_at=review.created_at,
            state="VERIFYING",
            jobs=[{"run_key": job.run_key, "finding_id": job.finding_id} for job in wave.jobs],
        )
    approval = review.human_request
    return PausedItem(
        review_key=review.review_key,
        kind="human",
        created_at=review.created_at,
        state="PAUSED",
        pending=list(approval.pending),
        command_hint=approval.command_hint,
        publication=approval.pause_kind == "publication",
    )


def _as_text(value: object) -> str:
    if isinstance(value, str):
        return value
    return ""


def _as_int(value: object) -> int:
    try:
        return int(str(value))
    except (TypeError, ValueError):
        return 0


def _parse_dt(value: object) -> datetime | None:
    if isinstance(value, datetime):
        return value if value.tzinfo is not None else value.replace(tzinfo=UTC)
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)


def _dt_from_epoch(value: object) -> datetime | None:
    if not isinstance(value, (int, float)):
        return None
    try:
        return datetime.fromtimestamp(float(value), tz=UTC)
    except (OSError, OverflowError, ValueError):
        return None
