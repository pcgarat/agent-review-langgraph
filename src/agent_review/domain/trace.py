from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from agent_review.domain.models import DiscardedFinding, FindingTally, ToolUsage

# Estado del hilo reconstruido del checkpointer: no queda nada por ejecutar
# (`completed`), espera a una persona o a una wave de fix (`paused`) o quedo a
# medias (`in_progress`: un nodo fallo o el worker murio a mitad).
TraceState = Literal["completed", "paused", "in_progress"]
# `kind` de la pausa segun el payload del `interrupt` (`human`/`fix`). Se aliasa
# para no repetir el `Literal` entre el dominio y el calculo de la traza.
PauseKindName = Literal["human", "fix"]


class TraceNode(BaseModel):
    """Un nodo ejecutado del recorrido, reconstruido del checkpointer.

    La tarea de un nodo corre desde un checkpoint y sus escrituras quedan en él:
    `entered_at` es el sello de ese checkpoint y `closed_at` el del siguiente, el
    que aplicó sus escrituras (075 D4). Sin siguiente, el nodo está en curso, en
    pausa o fallido: lo dice el estado del hilo. El nodo **en curso ahora** no se
    deduce de aquí (el checkpointer es historia): lo dice la marca de progreso del
    worker.
    """

    name: str
    # Posicion en el orden real de ejecucion (0 = primer nodo). Es el ordinal del
    # recorrido, no el `step` de LangGraph (que cuenta tambien la entrada).
    index: int
    # Checkpoint desde el que corrió la tarea del nodo: cuándo empezó.
    entered_at: datetime | None = None
    # Checkpoint que aplicó sus escrituras: cuándo terminó. Con `entered_at` da la
    # duración. `None` si el nodo no cerró (en curso, en pausa o fallido).
    closed_at: datetime | None = None
    # El paso pasó por un `interrupt` (`hitl`, `fix_wait`): la ventana incluye la
    # espera a la persona o a la wave, no es trabajo del nodo.
    waited: bool = False
    # Canales del estado que escribió el paso, sin `branch:*` ni internos de
    # LangGraph (075 D3). En un fan-out, los de la tarea de esta visita.
    writes: list[str] = Field(default_factory=list)
    # Cifras de lo que hizo el nodo (034), sacadas de lo que escribió su tarea.
    # `None`: el nodo no tiene resumidor, aún no cerró o corrió en paralelo.
    summary: dict[str, int] | None = None
    # Hallazgos que el nodo tiró y por qué. Solo `persona` del motor claude.
    discarded: list[DiscardedFinding] = Field(default_factory=list)
    # Tokens que este paso escribió (`node_tokens`, o `tokens_spent` en un hilo
    # anterior). Cero es «no gastó» o un hilo de antes sin el canal.
    tokens: int = 0
    # `None`: este paso no midió la caché. Cero es medido.
    cached_tokens: int | None = None
    stream_cuts: int = 0
    # Lecturas del bucle en este paso. `None`: el nodo no escribió `tool_usage`.
    readings: ToolUsage | None = None
    # Texto acotado de lo que el nodo dejó. Vacío si no hay nada que enseñar.
    output: str = ""
    # Caracteres que se perdieron al acotar `output` (075 D5). `None`: completo.
    output_truncated: int | None = None


class PersonaStep(BaseModel):
    """Lo que una persona del fan-out dejó en esta ejecución.

    `executed` es False si no corrió, None si el revisor aún no ha cerrado y
    True si su rama terminó. `cached_tokens` es None cuando este hilo no midió
    la caché de esa persona (un hilo anterior la sumó en la clave `reviewer`).
    """

    name: str
    executed: bool | None = None
    # La puerta la declinó y aun así corrió: la despachó `select` (075 D8).
    declined: bool = False
    tokens: int = 0
    cached_tokens: int | None = None
    stream_cuts: int = 0
    readings: ToolUsage | None = None
    output: str = ""
    summary: dict[str, int] | None = None
    # Segundos desde el checkpoint del fan-out hasta que la rama devolvió (075 D6).
    # `None`: el hilo es anterior o la rama no terminó.
    duration_s: float | None = None
    # `[antes, tope]` si llegó a `max_findings` (075 D9). Antes > tope: el código
    # recortó; antes == tope: el modelo pudo callarse alguno.
    findings_capped: list[int] | None = None
    # Riesgos residuales y huecos de tests que declaró y no son hallazgos (075 D14).
    notes: list[str] = Field(default_factory=list)


class GraphShape(BaseModel):
    """Nodos y aristas con los que se compiló el grafo al arrancar la review.

    Viaja en el estado (`graph_shape`) para que un despliegue posterior no
    redibuje el recorrido con el mapa de hoy. `edges` son pares `[origen, destino]`.
    """

    nodes: list[str] = Field(default_factory=list)
    edges: list[list[str]] = Field(default_factory=list)


class ReviewReads(BaseModel):
    """Lecturas de toda la review, sumadas del `tool_usage` final."""

    turns: int = 0
    calls: int = 0
    bytes: int = 0
    files: list[str] = Field(default_factory=list)


class ReviewTrace(BaseModel):
    """Recorrido de una review: nodos ejecutados, orden real y punto de parada.

    Es un **read model** derivado del checkpointer (iniciativa 019, OP1/OP3): no
    viaja por el estado del grafo, asi que no entra en la allowlist del serde.
    """

    review_key: str
    # Hilo del checkpointer. Diverge de `review_key` en la pasada degradada
    # (`:partial`), que comparte review_key con la completa pero no hilo.
    thread_id: str
    state: TraceState
    nodes: list[TraceNode] = Field(default_factory=list)
    # Nodo(s) pendientes: donde esta parada la review (`__start__` solo si aun no
    # corrio nada). Vacio cuando el hilo termino.
    next: list[str] = Field(default_factory=list)
    # `kind` de la pausa pendiente (`human`/`fix`), o `None` si no esta pausada.
    pause_kind: PauseKindName | None = None
    # Instante del ultimo checkpoint: la ultima actividad conocida del hilo.
    updated_at: datetime | None = None
    # Instante del checkpoint de entrada: cuándo empezó el hilo.
    started_at: datetime | None = None
    # URL y rama de origen, escritas por `scope` al leer el PR. Vacías en un
    # hilo anterior a esta foto.
    pr_url: str = ""
    source_branch: str = ""
    # Gasto de la review: suma de `node_tokens` (incluye el fix) o, si ese canal
    # no existe, la de `tokens_spent`.
    tokens: int = 0
    # Tope del contador de la review (`budget_total`). El fix tiene el suyo y no
    # entra aquí. `None` si el grafo no conocía el tope.
    token_limit: int | None = None
    # Hallazgos tras el merge, o los del fan-out si el merge aún no escribió.
    findings: int = 0
    # Los de `merged` por destino (098 D12). `None` si la política aún no decidió.
    tally: FindingTally | None = None
    # Reintentos del job (`request.attempts`) más las visitas de más de un nodo
    # (el bucle del fix). El `RetryPolicy` no deja una visita nueva.
    retries: int = 0
    reads: ReviewReads = Field(default_factory=ReviewReads)
    # Vacío en un hilo que no guardó la forma: el escritorio usa el mapa del motor.
    shape: GraphShape = Field(default_factory=GraphShape)
    # Una fila por persona del fan-out. La ficha dibuja un cuadrado por cada una.
    reviewers: list[PersonaStep] = Field(default_factory=list)
