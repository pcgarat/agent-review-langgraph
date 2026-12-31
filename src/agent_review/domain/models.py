from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

CONFIDENCE_ANCHORS = (0, 25, 50, 75, 100)


class Severity(StrEnum):
    P0 = "P0"
    P1 = "P1"
    P2 = "P2"
    P3 = "P3"


class AutofixClass(StrEnum):
    GATED_AUTO = "gated_auto"
    MANUAL = "manual"
    ADVISORY = "advisory"


class Owner(StrEnum):
    DOWNSTREAM_RESOLVER = "downstream-resolver"
    HUMAN = "human"
    RELEASE = "release"


class ProtectedSubject(StrEnum):
    MEMORY_SAFETY = "memory-safety"
    CONCURRENCY = "concurrency"
    DATA_LOSS = "data-loss"
    AUTHORIZATION_AUTHENTICATION = "authorization-authentication"
    INJECTION = "injection"
    PUBLIC_CONTRACT = "public-contract"
    SECRETS_EXPOSURE = "secrets-exposure"
    CRYPTOGRAPHY = "cryptography"


class Verification(StrEnum):
    """Estado del hallazgo en la cascada de verificacion (007 D2).

    Nace `unverified`; solo la cascada lo promueve o lo refuta. Un `refuted` se
    conserva en el estado (D3): alimenta la metrica de falsos positivos.
    """

    UNVERIFIED = "unverified"
    VERIFIED_STATIC = "verified_static"
    VERIFIED_GROUNDED = "verified_grounded"
    VERIFIED_EXECUTED = "verified_executed"
    REFUTED = "refuted"


class Verdict(StrEnum):
    """Veredicto del verificador adversarial (009 §5.2).

    Se mapea al contrato de 007 (`Finding.verification`) en el nodo `verify`:
    `CONFIRMED` → `verified_grounded`, `REFUTED` → `refuted`, `UNPROVEN` →
    `unverified`. L2 nunca toca la severidad.
    """

    CONFIRMED = "confirmed"
    REFUTED = "refuted"
    UNPROVEN = "unproven"


class Impact(StrEnum):
    """Qué consecuencia tiene un defecto confirmado (097 D2).

    El `Verdict` dice si el hecho es verdad; esto, si es un fallo. Lo que no es
    `FAILURE` se queda en la ficha, salvo un `P0` o un tema protegido.
    """

    FAILURE = "failure"
    UPKEEP = "upkeep"
    INTENDED = "intended"
    PREEXISTING = "preexisting"
    # Lo pone el nodo cuando el `Trigger` es `ASSUMED`: el modelo no lo elige (099).
    UNREACHED = "unreached"


class Trigger(StrEnum):
    """Quién da la entrada o el estado que provoca un fallo confirmado (099)."""

    CODE = "code"
    CONTRACT = "contract"
    OUTSIDE = "outside"
    # Nadie: lo supone el verificador. Un fallo así no se publica.
    ASSUMED = "assumed"


class VerificationResult(BaseModel):
    """Resultado de verificar un hallazgo (009 §5.2).

    Distinto del enum `Verification` de 007: este es el *output* del puerto; aquel
    es el campo del `Finding`. El nodo adjudica (cita servida, escenario) y escribe
    el mapeo sobre el hallazgo. Vive en el dominio para poder viajar en
    `ReviewOutcome` sin ciclo puerto↔modelo.
    """

    finding_id: str
    verdict: Verdict
    failure_scenario: str | None = None
    evidence: list[str] = Field(default_factory=list)
    files_read: list[str] = Field(default_factory=list)
    reason: str = ""
    # Tramos del hunk que el verificador recibió con el hallazgo, por ruta (048
    # D6): una cita en esas líneas cuenta como servida aunque no leyera el fichero.
    diff_ranges: dict[str, list[tuple[int, int]]] = Field(default_factory=dict)
    # El modelo confirmó con citas servidas y solo le faltó el escenario de tres partes
    # (096 D7). Lo escribe `_adjudicate`, nunca el modelo: `hold` no lo esconde.
    confirmed_without_scenario: bool = False
    # El modelo contestó `unproven`: leyó y no pudo ni probarlo ni descartarlo (097 D14).
    # No lo lleva un veredicto que cayó después por la cita o por falta de respuesta.
    undecided: bool = False
    # Ids de los hallazgos que el verificador juntó con este porque describen el mismo
    # defecto, él incluido (096 D3). Vacía: va solo, y el nodo `verify` no lo funde.
    defect_ids: list[str] = Field(default_factory=list)
    # Solo con `confirmed` (097 D1). `None`: el modelo no lo dijo, o es un veredicto de
    # antes; cuenta como `failure`.
    impact: Impact | None = None
    # Solo con un fallo confirmado (099). `None`: el modelo no lo dijo, o es un veredicto
    # de antes; no retiene nada.
    trigger: Trigger | None = None
    # Solo con `confirmed` (099): el defecto existe y el revisor lo contó mal. Es el título
    # que se publica. `None`: vale el suyo.
    title: str | None = None


# Motivos fijos de un `unproven` que el gate tiene que reconocer sin interpretar
# la prosa del verificador (073 D2, D5). Constantes de dominio: `verify` y el
# motor usan las mismas cadenas.
UNREAD_NO_BUDGET = "sin presupuesto para leer"
UNREAD_FAILED = "verificador fallo"
UNREAD_NO_VERIFIER = "sin verificador en esta review"
# 073 D6: hallazgo del umbral que el tope `verifier_max_findings` dejó sin
# verificar. El veredicto no es que no pudo leer: es que no llegó a mirarlo.
# Con `hold` no se publica (decisión 6); el motivo es propio para contarlo aparte.
UNREAD_NOT_SELECTED = "sin verificar: fuera del tope del verificador"
# 096 D7: leyó y confirmó, pero su escenario no tiene las tres partes.
CONFIRMED_WITHOUT_SCENARIO = "confirmado sin un escenario completo"
# 097 D14: un `P0` o un tema protegido que leyó y dejó sin decidir.
SERIOUS_UNDECIDED = "grave, y el verificador no pudo probarlo ni descartarlo"
# El verificador contestó, o cerró sin contestar, y de este hallazgo no hay veredicto:
# el bucle acabó sin el objeto final, o la respuesta no dice nada claro de él (096 D6).
NO_VERDICT_AT_CAP = "sin veredicto antes del tope"
NO_VERDICT_FROM_MODEL = "sin veredicto del modelo"
NO_VERDICT_UNNAMED = "sin veredicto: la respuesta no nombra este hallazgo"
NO_VERDICT_REPEATED = "sin veredicto: la respuesta lo pone en dos defectos"
NO_VERDICT_UNKNOWN = "veredicto desconocido"
NO_VERDICT_REASONS = frozenset(
    {NO_VERDICT_AT_CAP, NO_VERDICT_FROM_MODEL, NO_VERDICT_UNNAMED, NO_VERDICT_REPEATED}
)


def keeps_severity(finding: Finding) -> bool:
    """¿El `impact` no puede bajarlo? Un `P0` o un tema protegido (097 D4)."""
    return finding.severity is Severity.P0 or finding.protected_subject is not None


def could_not_read(reason: str | None) -> bool:
    """¿El motivo dice que el verificador no pudo leer (073 D2/D5)?

    Cubre el presupuesto agotado, un fallo del modelo y la ausencia de
    verificador. Un `unproven` por otro motivo (cita no servida, sin escenario)
    sí leyó: el gate puede esconderlo. Un hallazgo que el tope dejó fuera no
    llegó a leer, pero la decisión 6 lo esconde igual con `hold`: no entra aquí.
    """
    text = (reason or "").strip()
    if not text:
        return False
    if text in (UNREAD_NO_BUDGET, UNREAD_NO_VERIFIER):
        return True
    # El nodo añade el error tras dos puntos (`UNREAD_FAILED: exc`); un detalle
    # vacío deja `UNREAD_FAILED:` y sigue siendo un fallo del verificador.
    return text == UNREAD_FAILED or text.startswith(UNREAD_FAILED + ":")


def no_verdict(reason: str | None) -> bool:
    """¿El motivo dice que nadie llegó a juzgar el hallazgo?"""
    text = (reason or "").strip()
    return text in NO_VERDICT_REASONS or text.startswith(f"{NO_VERDICT_UNKNOWN}:")


def published_when_held(cause: str | None) -> bool:
    """¿Se publica degradado aunque la política sea `hold`?

    Lo que el verificador no pudo leer (073 D5) y lo que confirmó sin escribir el
    escenario completo (096 D7): esconder cualquiera de los dos taparía un defecto por
    un motivo que no habla del defecto. Tampoco se esconde lo que se quedó sin veredicto
    (`no_verdict`): que el modelo olvide un id no dice nada del hallazgo. Un `unproven` que
    sí contestó el modelo solo se publica si es grave (097 D14).
    """
    if could_not_read(cause) or no_verdict(cause):
        return True
    return (cause or "").strip() in (CONFIRMED_WITHOUT_SCENARIO, SERIOUS_UNDECIDED)


def unread_not_selected(reason: str | None) -> bool:
    """¿El motivo dice que el tope de candidatos lo dejó fuera (073 D6)?"""
    return (reason or "").strip() == UNREAD_NOT_SELECTED


class FindingReadings(BaseModel):
    """Lo que el revisor leyó y lo que citó sin leer, de un hallazgo (048 D6).

    `served` son las lecturas que sostienen la evidencia (`ruta:inicio-fin`, o la
    ruta sola si se leyó entera). `unread_cited` son las citas `ruta:línea` del
    `failure_scenario` y de la evidencia que el revisor no tenía servidas. El
    verificador tiene que leer esas rutas antes de confirmar. Viaja en el estado
    (`finding_readings`) y no en el `Finding`, que tiene esquema espejo en
    `contracts/findings-schema.json`.
    """

    served: list[str] = Field(default_factory=list)
    unread_cited: list[str] = Field(default_factory=list)

    def union(self, other: FindingReadings) -> FindingReadings:
        """Las dos listas sin repetir, en orden de llegada (el merge de un grupo)."""
        return FindingReadings(
            served=list(dict.fromkeys([*self.served, *other.served])),
            unread_cited=list(dict.fromkeys([*self.unread_cited, *other.unread_cited])),
        )


class ContextScope(StrEnum):
    """Lo que sostiene la afirmacion: solo el diff o algo que el revisor no ve (007 D5)."""

    IN_DIFF = "in_diff"
    OUTSIDE_DIFF = "outside_diff"


# Severidades que, sin verificar, deben trazar su escenario de fallo (007 I1).
SCENARIO_SEVERITIES = frozenset({Severity.P0, Severity.P1, Severity.P2})


class ToolingSourceStatus(StrEnum):
    """Estado de la fuente de tooling de una persona estatica.

    Distingue "analisis presente" de "no se pudo leer la salida": sin esto, un
    artefacto ausente y un analisis limpio producen los mismos 0 hallazgos.
    """

    PRESENT = "present"
    MISSING = "missing"
    UNREADABLE = "unreadable"

    @property
    def available(self) -> bool:
        return self is ToolingSourceStatus.PRESENT


class FindingAction(StrEnum):
    REPORT = "report"
    ESCALATE = "escalate"
    FIX_WITH_APPROVAL = "fix_with_approval"
    FIX_AUTO = "fix_auto"
    # Motor claude (025): publicar el hallazgo. No es `fix_*`: el despacho de
    # arreglos no la elige. La politica de autonomia no la emite.
    PUBLISH = "publish"

    @property
    def pending(self) -> bool:
        """¿La accion pide a una persona? Freno, aprobacion de un fix, o publicar."""
        return self in (
            FindingAction.ESCALATE,
            FindingAction.FIX_WITH_APPROVAL,
            FindingAction.PUBLISH,
        )


# Acciones que dejan la review pendiente de una persona. Se mantiene como
# frozenset de strings por compatibilidad.
PENDING_ACTIONS = frozenset(
    {
        FindingAction.ESCALATE.value,
        FindingAction.FIX_WITH_APPROVAL.value,
        FindingAction.PUBLISH.value,
    }
)


class Finding(BaseModel):
    """Espejo del findings-schema de ce-code-review."""

    id: str
    title: str = Field(max_length=100)
    severity: Severity
    file: str
    line: int = Field(ge=1)
    why_it_matters: str
    autofix_class: AutofixClass
    owner: Owner
    confidence: int
    evidence: list[str] = Field(min_length=1)
    pre_existing: bool = False
    suggested_fix: str | None = None
    protected_subject: ProtectedSubject | None = None
    # Contrato de verificacion (007). Son hechos, no decisiones: ninguno cambia la
    # severidad; la publicada la calcula solo el gate de 011 (D11).
    failure_scenario: str | None = None
    verification: Verification = Verification.UNVERIFIED
    verification_evidence: list[str] = Field(default_factory=list)
    context_scope: ContextScope | None = None

    @field_validator("confidence")
    @classmethod
    def _anchored(cls, value: int) -> int:
        if value not in CONFIDENCE_ANCHORS:
            raise ValueError(f"confidence debe ser uno de {CONFIDENCE_ANCHORS}")
        return value

    @model_validator(mode="after")
    def _verification_contract(self) -> Finding:
        # I1: una hipotesis P0-P2 traza su camino de fallo; opinar no basta.
        if (
            self.severity in SCENARIO_SEVERITIES
            and self.verification is Verification.UNVERIFIED
            and not (self.failure_scenario or "").strip()
        ):
            raise ValueError("un P0-P2 sin verificar necesita failure_scenario (007 I1)")
        # I2: un veredicto sin cita es otra opinion.
        if self.verification is not Verification.UNVERIFIED and not self.verification_evidence:
            raise ValueError(
                "un hallazgo verificado o refutado necesita verification_evidence (007 I2)"
            )
        return self


class SkipReason(StrEnum):
    """Por que un fichero del PR no se reviso (012 §5.2)."""

    IGNORED = "ignored"  # SCOPE_IGNORE / patrones por defecto
    TOO_LARGE = "too_large"  # no cabe solo en un lote
    BUDGET = "budget"  # presupuesto agotado antes de su lote
    FAILED = "failed"  # su lote fallo de forma permanente
    DEFERRED = "deferred"  # el parche no vino, o el test no cupo en el grupo


class FileClass(StrEnum):
    """Clase de un fichero para priorizar y para decidir si la review es parcial."""

    CODE = "code"
    CONFIG = "config"
    TEST = "test"
    DOCS = "docs"


# Clases cuya ausencia hace parcial una review (012 C7): docs o tests sin revisar
# se listan, pero no la marcan como parcial.
PARTIAL_CLASSES = frozenset({FileClass.CODE, FileClass.CONFIG})


class ReviewCoverage(BaseModel):
    """Que ficheros del PR se revisaron, cuales no y por que (012 C1).

    Solo cuenta lo **declarado**: un fichero que nadie revisa ni declara saltado
    (p. ej. una review sin persona LLM, que es opcional) no hace parcial la review.
    Quien revisa por lotes declara todo lo que no llego a mirar.
    """

    files_total: int = 0
    reviewed: list[str] = Field(default_factory=list)
    skipped: dict[str, SkipReason] = Field(default_factory=dict)
    file_class: dict[str, FileClass] = Field(default_factory=dict)
    # L1 (008 CX8): rutas de fichero/doc cuyo contenido completo no cabia en el
    # tope; el diff del lote si se reviso. No marca la review como parcial.
    context_omitted: list[str] = Field(default_factory=list)
    # Lo que la reducción quitó del diff efectivo (060 D2), con su motivo.
    reductions: list[str] = Field(default_factory=list)

    @property
    def partial(self) -> bool:
        # Lo ignorado es ruido por decision (lockfiles, generados): no cuenta.
        return any(
            self.class_of(path) in PARTIAL_CLASSES and reason is not SkipReason.IGNORED
            for path, reason in self.skipped.items()
        )

    def class_of(self, path: str) -> FileClass:
        return self.file_class.get(path, FileClass.CODE)

    def combine(self, other: ReviewCoverage) -> ReviewCoverage:
        """Une dos coberturas: revisado si **alguien** lo reviso (012 §5.2).

        Un fichero saltado por varios conserva el primer motivo declarado; uno que
        alguien reviso deja de contar como saltado.
        """
        reviewed = list(dict.fromkeys([*self.reviewed, *other.reviewed]))
        done = set(reviewed)
        skipped = {
            path: reason
            for path, reason in {**other.skipped, **self.skipped}.items()
            if path not in done
        }
        return ReviewCoverage(
            files_total=max(self.files_total, other.files_total),
            reviewed=reviewed,
            skipped=skipped,
            file_class={**other.file_class, **self.file_class},
            context_omitted=list(dict.fromkeys([*self.context_omitted, *other.context_omitted])),
            reductions=list(dict.fromkeys([*self.reductions, *other.reductions])),
        )


class ReviewContext(BaseModel):
    """Contexto L1 ensamblado una vez en `scope` (008 D4).

    Ficheros completos al `head_sha` y documentos curados del perfil. El diff
    indexado no se duplica aqui: vive en `state["diff"]` y se reparsea donde
    haga falta (checkpointer-friendly). Inmutable hacia fuera (`frozen`).
    """

    model_config = ConfigDict(frozen=True)

    head_sha: str = ""
    base_sha: str = ""
    contents: dict[str, str] = Field(default_factory=dict)
    docs: dict[str, str] = Field(default_factory=dict)
    # Personas con modelo que admitió la puerta en esta review (048 D2). El tope
    # blando por persona (017 B10) se reparte entre ellas. 0: sin dato.
    llm_peers: int = 0
    # Intención del cambio (065 D11). Vacío: el orquestador no corrió o no la escribió.
    intent: str = ""
    # Comentarios de review ajenos (065 D8). Solo los lee `previous_comments`.
    review_comments: tuple[ReviewComment, ...] = ()
    # Cuerpo de las soluciones que casan con el diff (065 D7). Solo las lee `learnings`.
    solutions: dict[str, str] = Field(default_factory=dict)
    # Título y cuerpo del PR (070 D5). Vacío: un estado anterior a este cambio, o un
    # PR sin cuerpo. Los leen la intención y el `pr-context` de cada persona.
    pr_title: str = ""
    pr_description: str = ""


class ToolUsage(BaseModel):
    """Uso del bucle de herramientas de una persona (014 H8 / criterio 8).

    Viaja en `ReviewerResult` y, por persona, en `ReviewOutcome.tool_usage` para
    que 006 mida el coste sin releer el estado. Sin herramientas, la persona
    deja `None` / no escribe su clave.
    """

    turns: int = 0
    tool_calls: int = 0
    bytes_served: int = 0
    files_read: list[str] = Field(default_factory=list)


class ReviewComment(BaseModel):
    """Comentario de una review anterior y dónde se escribió (098 D9).

    `line` es la línea en la cabeza actual; `None` si el código comentado cambió
    después. Sin `path` es el cuerpo de una review, que no habla de un fichero.
    """

    model_config = ConfigDict(frozen=True)

    body: str
    path: str = ""
    line: int | None = None
    original_line: int | None = None
    commit_id: str = ""

    @model_validator(mode="before")
    @classmethod
    def _from_text(cls, value: object) -> object:
        """Un checkpoint anterior a la 098 guardaba solo el texto."""
        return {"body": value} if isinstance(value, str) else value


class DiscardedFinding(BaseModel):
    """Un hallazgo que la skill devolvió y un filtro tiró antes del merge (034).

    `contract`: el objeto `mode:agent` no cumple el contrato de hallazgos, o uno de
    `previous_comments` no cita el código del comentario (098 D10). `l0`:
    no se puede situar, porque su fichero no está en el diff o no dice la línea (098
    D4). Es un hecho para la ficha; no vuelve a entrar. `persona` es quien lo escribió;
    vacío en los de `claude`.
    """

    stage: Literal["contract", "l0"]
    persona: str = ""
    id: str | None = None
    title: str | None = None
    file: str | None = None
    reason: str = Field(max_length=300)


class ReviewerResult(BaseModel):
    """Hallazgos de una persona mas el estado de su fuente de datos.

    `tooling_status` solo lo pueblan las personas estaticas; una persona sin
    fuente externa (LLM, nula) devuelve `None` y no aporta avisos ni degrada la
    review. Cuando una persona estatica no puede leer su salida, el estado
    viaja hasta el publish para que "sin hallazgos" no se lea como "sin errores".

    `budget_exhausted` y `tokens_used` son el **hecho** del presupuesto (017 B4).
    `coverage` es lo que la persona leyo de verdad (012): solo la pueblan las
    personas que revisan el diff por lotes; `None` = no declara cobertura.
    `tool_usage` es el gasto del bucle de herramientas (014); `None` = sin bucle.
    `discarded` son los hallazgos que la persona leyó y tiró (034). `unanchored` son los
    que siguen sin una línea del diff, con el motivo (098): qué se hace con ellos se
    decide después de la unión.
    """

    findings: list[Finding] = Field(default_factory=list)
    tooling_status: ToolingSourceStatus | None = None
    budget_exhausted: bool = False
    tokens_used: int = 0
    # Caché del proveedor en este paso. `None`: algún turno no lo reportó.
    cached_tokens: int | None = None
    # Cortes de stream que provocaron otro intento del lote.
    stream_cuts: int = 0
    # Llamadas cuyo `max_tokens` recortó el techo del modelo (049 D8). Cero no se
    # escribe: la ficha deja el texto de hoy.
    output_capped: int = 0
    # `[antes, tope]` si la persona llegó a `max_findings` (075 D9): antes > tope es
    # que el código recortó; antes == tope, que el modelo pudo callarse alguno.
    findings_capped: tuple[int, int] | None = None
    coverage: ReviewCoverage | None = None
    tool_usage: ToolUsage | None = None
    discarded: list[DiscardedFinding] = Field(default_factory=list)
    # Motivo por id de hallazgo. Fuera de `Finding`: el contrato no cambia.
    unanchored: dict[str, str] = Field(default_factory=dict)
    # Lecturas por id de hallazgo (048 D6). Solo la puebla el revisor LLM.
    finding_readings: dict[str, FindingReadings] = Field(default_factory=dict)
    # Hallazgos que la persona marca para el verificador aunque la severidad
    # quede fuera del umbral (065 D14). No vive en `Finding`: el contrato no cambia.
    requires_verification: dict[str, bool] = Field(default_factory=dict)
    # Lo que la hoja de la skill deja fuera de los hallazgos (059). No se publican.
    residual_risks: list[str] = Field(default_factory=list)
    testing_gaps: list[str] = Field(default_factory=list)


class PublicationMode(StrEnum):
    """Como publica el gate un hallazgo (011 G10).

    `full` = inline + resumen; `summary` = solo resumen (refutado con
    `on_refuted: summary`); `drop` = no se publica (sigue en `merged` para la
    metrica).
    """

    FULL = "full"
    SUMMARY = "summary"
    DROP = "drop"


class Decision(BaseModel):
    finding_id: str
    action: FindingAction
    reason: str
    # Regla de la politica que disparo la decision ("rule:3" o "guard:0").
    # Permite auditar el por que sin releer la politica del momento.
    matched_rule: str
    # Version de la politica aplicada, para trazabilidad.
    policy_version: str
    # Severidad efectiva del gate (011). `None` = decisions antiguas / dobles de
    # test: el render cae a `finding.severity`.
    severity: Severity | None = None
    severity_reason: str = ""
    publication: PublicationMode = PublicationMode.FULL


# ---------------------------------------------------------------------------
# HITL (Fase 2): el contrato de la pausa y de la decision humana.
# ---------------------------------------------------------------------------


class DecisionOutcome(StrEnum):
    """Que decide una persona sobre un hallazgo pendiente."""

    APPROVED = "approved"  # en llm autoriza el arreglo; en claude, publicar
    REJECTED = "rejected"  # descarta el hallazgo (falso positivo o no aplica)
    NOTED = "noted"  # se atiende fuera del agente (deuda, ticket)
    EXPIRED = "expired"  # nadie decidio dentro del TTL
    DROPPED = "dropped"  # motor claude: ni inline ni resumen. No es `rejected`


class FindingDecision(BaseModel):
    finding_id: str
    outcome: DecisionOutcome
    note: str = ""


class HitlDecision(BaseModel):
    """Respuesta humana a una review pausada. Viaja *en* el job de reanudacion."""

    review_key: str
    actor: str
    decided_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    # Estable por decision: un reintento del resume reutiliza el mismo id.
    decision_id: str = Field(default_factory=lambda: uuid4().hex)
    items: list[FindingDecision] = Field(default_factory=list)

    def outcome_for(self, finding_id: str) -> DecisionOutcome | None:
        for item in self.items:
            if item.finding_id == finding_id:
                return item.outcome
        return None


class PendingDecision(BaseModel):
    """Lo que el nodo `hitl` pide a una persona: contexto + accion propuesta.

    Lleva lo justo para decidir sin abrir el PR: el hallazgo (`title`,
    `severity`), donde esta (`file:line`) y por que importa (`why_it_matters`).
    El canal pinta la tarjeta con esto; no lee el inbox ni el diffs
    (C12). Con default `""` para leer sin romper las pausas ya en Redis.
    """

    finding_id: str
    proposed_action: FindingAction  # escalate | fix_with_approval
    reason: str
    matched_rule: str
    policy_version: str
    title: str
    file: str
    line: int = Field(ge=1)
    severity: Severity
    why_it_matters: str = ""
    # Enlace directo al codigo del hallazgo en el `head_sha`. Lo resuelve el
    # worker (unico que conoce el VCS) al pausar; el canal solo lo pinta.
    code_url: str | None = None


class ApprovalRequest(BaseModel):
    """Carga del `interrupt`: lo que se muestra en el aviso y en el CLI."""

    # Discriminante de la pausa (Fase 3-E7): una pausa humana frente a la pausa
    # del fix (`FixWaitRequest`). Simetrico con `FixWaitRequest.kind`.
    kind: Literal["human"] = "human"
    review_key: str
    repo: str
    pr_id: int
    head_sha: str
    pending: list[PendingDecision] = Field(default_factory=list)
    command_hint: str = ""
    # Motor claude (025). `publication` cambia la pregunta de la tarjeta (qué se
    # publica). Ausente, la tarjeta del motor llm: Aprobar, Rechazar y Anotar.
    # Lo copia `build_approval` desde el estado; el grafo llm no lo escribe.
    pause_kind: Literal["publication"] | None = None


class ChatNotice(BaseModel):
    """Aviso del worker al canal de chat; viaja por la outbox (C10).

    Es el mensaje que el worker **encola** (`reviews:notices`): durable y sin
    conocer el transporte. `published` es el teaser de una review ya publicada en
    el PR; `pause` es la tarjeta de decision y lleva la `ApprovalRequest`
    **estructurada** (C12), no su render en texto. `withdraw` pide al canal que
    retire la tarjeta ya publicada: lo encola quien gano la decision (la bandeja
    o el propio bot) para que el mensaje desaparezca tambien del otro sitio.
    `review_key`, `repo` y `pr_id` viajan siempre: son la identidad con la que el
    canal resuelve el hilo (C6).
    """

    kind: Literal["published", "pause", "withdraw"]
    review_key: str
    repo: str
    pr_id: int
    link: str | None = None
    # `kind=published`: el teaser, ya renderizado por el grafo.
    title: str = ""
    body: str = ""
    # `kind=pause`: la carga del `interrupt`; el canal pinta la tarjeta con ella.
    approval: ApprovalRequest | None = None

    @model_validator(mode="after")
    def _check_payload(self) -> ChatNotice:
        """Un aviso incompleto no llega a la outbox: falla al construirlo."""
        if self.kind == "pause":
            if self.approval is None:
                raise ValueError("un aviso de pausa necesita la ApprovalRequest")
        elif self.kind == "published" and not self.title.strip():
            raise ValueError("un aviso de review necesita titulo")
        return self


class VerifyJob(BaseModel):
    """Una verificacion pendiente en el sandbox (un hallazgo, un intento).

    Es la unidad que consume el worker de fixes: lleva todo lo necesario para un
    `VerifyRequest` (E7) sin que ese proceso conozca el grafo ni el VCS.
    """

    run_key: str  # review_key:finding_id:attempt — idempotencia
    finding_id: str
    attempt: int = Field(ge=1)
    repo: str
    head_sha: str
    patch: str
    recipes: list[str] = Field(default_factory=list)
    targets: list[str] = Field(default_factory=list)


class FixWaitRequest(BaseModel):
    """Carga del `interrupt` del nodo `fix_wait`: la wave de verificaciones.

    Espejo de `ApprovalRequest`. El worker de reviews la registra en el inbox y
    la encola en la cola de fixes; el worker de fixes la resuelve entera.
    """

    kind: Literal["fix"] = "fix"
    review_key: str
    repo: str
    pr_id: int
    head_sha: str
    jobs: list[VerifyJob] = Field(default_factory=list)


class FixResolution(BaseModel):
    """Resultado de una verificacion, producido por el worker de fixes."""

    run_key: str
    # `error` es un fallo del runner/peticion (no un check rojo): el fix queda
    # `NOT_VERIFIABLE`, nunca `FAILED` (que implicaria que la verificacion corrio).
    outcome: Literal["passed", "failed", "error"]
    checks: list[CommandResult] = Field(default_factory=list)
    image_digest: str | None = None
    error: str = ""


class FixResolutions(BaseModel):
    """Valor del `Command(resume=...)` de `fix_wait`: una wave resuelta de una vez."""

    items: list[FixResolution] = Field(default_factory=list)


class FixJob(BaseModel):
    """Unidad de la cola de fixes: una wave a verificar y su reanudacion.

    Viaja entera por `FixQueue` para que el worker de fixes pueda, sin grafo ni
    checkpointer, verificar los `jobs` y encolar de vuelta el `request` ya con su
    `fix_resolution`. `request` conserva la identidad del hilo (`review_key`), que
    es la clave del resume. `attempts` cuenta las reentregas del job de fix ante
    un fallo transitorio del runner, igual que `ReviewRequest.attempts`.
    """

    review_key: str
    request: ReviewRequest
    wave: FixWaitRequest
    attempts: int = Field(default=0, ge=0)
    # Intentos que admite la wave (`MAX_FIX_ATTEMPTS_JOB`, dial de 040 D9). Lo
    # pone el worker de reviews con lo publicado al encolar: el worker de fixes no
    # habla con Postgres. `None` (un job de antes): el default del código.
    max_attempts: int | None = Field(default=None, ge=1)
    # Perfil del repo publicado con el que montó la review (040 D7). El worker de
    # fixes no lee la base de datos: lo reenvía al runner en cada `POST /verify`.
    profile: dict[str, Any] | None = None


class ReviewRequest(BaseModel):
    repo: str
    pr_id: int
    head_sha: str
    # SHA de la base del PR (008 D10). Lo puebla el webhook si lo manda, o el
    # worker desde `VcsPort.get_pull_request` si llega vacío. Vacío = L0 calcula
    # `pre_existing` solo con el lado viejo del diff.
    base_sha: str = ""
    personas: list[str] = Field(default_factory=list)
    # Identifica la ejecucion del CI que produjo los artefactos. Un pipeline
    # nuevo sobre el mismo commit es una review nueva; sin el, se cae a la clave
    # de commit.
    pipeline_id: str = ""

    # Procesamientos ya intentados por el worker. Un fallo transitorio reencola
    # el mismo request con `attempts + 1`; agotados los intentos, se descarta con
    # el `review_key` en el log para reinyectarlo a mano.
    attempts: int = Field(default=0, ge=0)

    # HITL (Fase 2): si viene una decision, este job es una *reanudacion* de un
    # hilo pausado, no una review nueva. La identidad (review_key/thread_id) no
    # cambia: la reanudacion reutiliza el hilo de la review.
    decision: HitlDecision | None = None

    # Fase 3-E7: reanudacion de una pausa de fix. La wave la resolvio el worker de
    # fixes y la aplica el worker de reviews, por la misma cola que la decision.
    # `None` en una review normal: el campo no cambia su forma.
    fix_resolution: FixResolutions | None = None

    # Panel (019 W6): comando de cancelacion encolado. La marca de Redis
    # (`reviews:cancel:<review_key>`) la ve la frontera de nodo de una review que
    # corre o espera en la cola, pero una review **pausada** no tiene ningun nodo
    # que la mire: este campo es la senal que el worker aplica al desencolar, sin
    # reanudar el grafo (no se publica nada).
    cancelled: bool = False

    # `repin_dials` (027) se retiró en 040 D3: cada vez que el worker toma un job
    # monta con lo publicado. Un job ya encolado que aún lo traiga se valida igual
    # porque el modelo ignora los campos que no conoce.

    # Pasada degradada: la encola el barrido de ingesta cuando vence la espera sin
    # todos los artefactos. Tiene su propio hilo (`thread_id`) para que, si el
    # artefacto llega tarde, la pasada completa de la misma ejecucion no encuentre
    # el hilo ya terminado y se quede en no-op.
    degraded: bool = False

    # Lanzamiento desde el panel: el job viaja sin `head_sha` y el worker lo lee
    # del VCS antes de invocar el grafo. Sin este flag, un SHA vacio es un job
    # mal formado, no una orden de resolverlo.
    launch: bool = False
    # Lanzamiento desde el panel (036 D9): motor publicado al encolar, el mismo que
    # va en el `pipeline_id`. El worker lo usa para un hilo nuevo; un hilo que ya
    # existe conserva el suyo. Vacío (CI): manda lo publicado. Los modelos no
    # viajan: se leen al montar.
    engine: str = ""

    # Caso del gold set (`pr_3`). Vacío en una review de un PR. El worker lee el
    # diff del directorio y no llama al VCS del despliegue (ADR-0064).
    goldset: str = ""

    # Corrida que agrupa este caso con el resto del clic o del comando (069).
    # Vacío: el job no se puntúa.
    eval_run_id: str = ""

    # El panel pide borrar esta ejecucion. El worker no invoca el grafo: borra
    # el hilo, el artefacto de Claude y el estado local. Los comentarios del PR
    # se quedan (ADR-0034).
    forget: bool = False
    # Con `forget`: al terminar el borrado, el worker encola un lanzamiento nuevo.
    relaunch: bool = False

    # Generacion de la ejecucion. «Eliminar» la sube; un job con una menor no
    # corre, para que un rezagado no rehaga lo que se acaba de borrar.
    generation: int = Field(default=0, ge=0)

    @property
    def idempotency_key(self) -> str:
        return f"{self.repo}:{self.pr_id}:{self.head_sha}"

    @property
    def review_key(self) -> str:
        """Clave de la *ejecucion* de la review, estable por pipeline."""
        if self.pipeline_id:
            return f"{self.idempotency_key}:{self.pipeline_id}"
        return self.idempotency_key

    @property
    def thread_id(self) -> str:
        """Hilo del checkpointer: una review re-ejecutada no duplica comentarios.

        Es la clave de ejecucion (`review_key`), no el commit: un `pipeline_id`
        nuevo sobre el mismo `sha` es una review nueva (intencional), y por eso
        va en el hilo. Repetir la *misma* ejecucion reutiliza el hilo.

        La pasada degradada lleva el sufijo `:partial`: comparte `review_key` (y
        token de dedupe) con la completa, pero no su hilo.
        """
        if self.degraded:
            return f"{self.review_key}:partial"
        return self.review_key

    @property
    def dedupe_token(self) -> str:
        """Marca de esta *ejecucion* de review, embebida en lo que publica.

        Se ancla a la clave de ejecucion (`review_key`), no solo al commit: un
        reintento del mismo `pipeline_id` reutiliza el token y el publish
        reconoce que ya publico, mientras que un `pipeline_id` nuevo sobre el
        mismo `sha` es una review nueva (intencional) y publica la suya. Asi el
        dedupe coincide con `thread_id` y deja de regir "gana la primera marca
        por commit". El `sha` va dentro, de modo que commits distintos nunca
        colisionan.
        """
        digest = hashlib.sha256(self.review_key.encode()).hexdigest()[:12]
        return f"reviews:{digest}"

    def ingest_key(self, tool: str) -> str:
        """Clave del *evento de CI* que deposita la salida de `tool`."""
        return f"{self.idempotency_key}:{tool}"


class FindingTally(BaseModel):
    """Hallazgos de la review por destino. `total` es la suma de los demás."""

    total: int = 0
    published: int = 0
    # La política los deja publicar y no cupieron en el comentario (071).
    left_out: int = 0
    # El verificador no los sostuvo, o el tope los dejó sin mirar.
    held: int = 0
    refuted: int = 0
    # Ciertos, pero no son un fallo (097 D3).
    minor: int = 0
    unanchored: int = 0
    # En el motor `claude`, los que una persona no eligió.
    declined: int = 0
    # Aún sin decidir o sin publicar.
    pending: int = 0
    # Severidad efectiva de los que la política y la persona dejan publicar.
    by_severity: dict[str, int] = Field(default_factory=dict)


class ReviewOutcome(BaseModel):
    request: ReviewRequest
    findings: list[Finding] = Field(default_factory=list)
    decisions: list[Decision] = Field(default_factory=list)
    # Fuentes estaticas declaradas que no se pudieron leer. Derivado del estado
    # del grafo, nunca almacenado por las personas: si no esta vacio, la review
    # NO esta completa y "sin hallazgos" no puede leerse como "sin errores".
    unavailable_sources: dict[str, ToolingSourceStatus] = Field(default_factory=dict)
    # HITL (Fase 2): decision humana ya aplicada, si la hubo.
    human_decisions: HitlDecision | None = None
    # El grafo quedo pausado esperando a una persona (no publico los hallazgos).
    paused: bool = False
    # Fase 3: resultado del fix por hallazgo, indexado por `finding_id`.
    fixes: dict[str, FixResult] = Field(default_factory=dict)
    # 017: personas que se cortaron por presupuesto y tokens confirmados por persona.
    # El **hecho** viaja aqui; el render en la cobertura es de 012.
    budget_exhausted: list[str] = Field(default_factory=list)
    tokens_spent: dict[str, int] = Field(default_factory=dict)
    # Saldo del contador compartido al cerrar la review, si el grafo conocia el
    # tope (`None` en tests sin presupuesto). Informativo y derivado del estado:
    # nunca se consulta el puerto durante el `replay` (017 B4).
    tokens_remaining: int | None = None
    # 012: que se reviso y que no. `None` en hilos de antes de 012.
    coverage: ReviewCoverage | None = None
    # 009: veredictos L2 por finding_id. El eval cuenta confirmed/refuted/unproven
    # sin releer el estado del grafo (§5.6).
    verifications: dict[str, VerificationResult] = Field(default_factory=dict)
    # 014: uso del bucle de herramientas por persona (`turns`/`tool_calls`/
    # `bytes_served`/`files_read`). Vacio si nadie activo herramientas.
    tool_usage: dict[str, ToolUsage] = Field(default_factory=dict)
    # Destino de cada hallazgo (098 D12). `None` si el resultado no sale de un estado.
    tally: FindingTally | None = None

    @property
    def tokens_total(self) -> int:
        """Gasto confirmado de toda la review, sumando a todas las personas."""
        return sum(self.tokens_spent.values())

    @property
    def verification_counts(self) -> dict[str, int]:
        """Recuento `confirmed`/`refuted`/`unproven` para el log y el eval (009)."""
        counts = {v.value: 0 for v in Verdict}
        for result in self.verifications.values():
            counts[result.verdict.value] = counts.get(result.verdict.value, 0) + 1
        return counts

    @property
    def complete(self) -> bool:
        # Ni una fuente estatica sin cubrir ni codigo o configuracion sin leer (012).
        partial = self.coverage is not None and self.coverage.partial
        return not self.unavailable_sources and not partial

    @property
    def pending_approvals(self) -> list[str]:
        """Ids que esperan a una persona. Derivado, nunca almacenado."""
        return [d.finding_id for d in self.decisions if d.action.value in PENDING_ACTIONS]


ActionLiteral = Literal["report", "escalate", "fix_with_approval", "fix_auto"]


# ---------------------------------------------------------------------------
# Ejecucion de recipes (sandbox). El resultado de un comando es un valor de
# dominio: lo produce el sandbox, lo consume el fix y lo expone el outcome.
# ---------------------------------------------------------------------------


class CommandResult(BaseModel):
    recipe: str
    argv: list[str]
    exit_code: int
    duration_s: float
    stdout_tail: str = ""
    stderr_tail: str = ""

    @property
    def ok(self) -> bool:
        return self.exit_code == 0


# ---------------------------------------------------------------------------
# Fase 3: fix verificado. El agente propone un parche, lo verifica en el
# sandbox y, solo si pasa, lo entrega como sugerencia. Nunca escribe el repo.
# ---------------------------------------------------------------------------


class FixStatus(StrEnum):
    VERIFIED = "verified"  # pasa todo; se publica como sugerencia
    FAILED = "failed"  # agota intentos; escala con log
    INVALID_PATCH = "invalid_patch"  # no pasa la validacion local
    NOT_VERIFIABLE = "not_verifiable"  # imagen cambiada, sin digest, runner caido
    SKIPPED = "skipped"  # tope max_fixes_per_pr o presupuesto
    # Bloqueo de seguridad: ruta nunca-auto o tema protegido. Ni con aprobacion
    # humana se arregla: la proteccion manda sobre la decision (D3 invertida).
    BLOCKED = "blocked"
    # E7: parche valido, verificacion **despachada** al worker de fixes y aun sin
    # resolver. Es el unico estado que `fix_dispatch` no puede cerrar por si mismo:
    # la wave se resuelve en otro proceso y el grafo reanuda en `fix_wait`.
    PENDING = "pending_verification"


class ProposedPatch(BaseModel):
    """Parche propuesto por el fixer: reemplaza un rango de un solo fichero.

    El `diff` es unificado (un hunk, un fichero), pero lo que se publica es el
    rango `start_line..end_line` con `replacement`: una sugerencia inline
    reemplaza lineas del lado nuevo del diff, no aplica un parche.
    """

    finding_id: str
    file: str
    diff: str
    start_line: int = Field(ge=1)
    end_line: int = Field(ge=1)
    replacement: str


class FixResult(BaseModel):
    finding_id: str
    status: FixStatus
    attempts: int = Field(default=0, ge=0)
    patch: ProposedPatch | None = None
    # Tails de los checks ejecutados, nunca el log completo.
    checks: list[CommandResult] = Field(default_factory=list)
    image_digest: str | None = None
    reason: str = ""

    @property
    def verified(self) -> bool:
        return self.status is FixStatus.VERIFIED
