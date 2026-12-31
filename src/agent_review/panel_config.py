"""Diales que el panel publica (027, 039, ADR-0031, ADR-0044).

El documento guardado lleva todos los diales con su valor. El valor inicial de un
control es el publicado; un dial que falte en el documento toma el default del
código (039 D6). El entorno no da valores a los diales.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal, TypeVar, get_args, get_origin

from agent_review.settings import (
    ANALYST_CALLS_MAX,
    ANALYST_CALLS_MIN,
    ANALYST_DAILY_CALLS_MAX,
    ANALYST_HOUR_MAX,
    ANALYST_JUDGE_CALLS_MAX,
    ANALYST_TIMEOUT_MAX_S,
    ANALYST_TIMEOUT_MIN_S,
    CLAUDE_PANEL_TIMEOUT_MAX_S,
    CLAUDE_PANEL_TIMEOUT_MIN_S,
    CLAUDE_PANEL_TURNS_MAX,
    CLAUDE_PANEL_TURNS_MIN,
    INTEGRATION_SWITCHES,
    LLM_MODEL_OFF,
    Dial,
    DocumentDial,
    Secret,
    Settings,
)

# Orden de las secciones en la página. Un dial con otra sección no se pinta.
# Motor va primero: decide qué secciones cuentan. Claude, después: es el techo que
# parkea el job. El resto es del motor llm.
SECTIONS: tuple[str, ...] = (
    "Motor",
    "Nodos",
    "Claude",
    "Presupuesto y lotes",
    "Verificador",
    "Bucle de lectura",
    "Política",
    "Operación",
    "Entorno",
    "Repositorio",
    "Panel",
    "Teams",
    "Runner",
    "Sandbox",
    # Trazas en LangSmith (079): interruptor, proyecto, región, contenido y enlace.
    "Trazas",
    # Claude Code afinando el grafo (090): modelo y topes.
    "Analista",
    "Ingesta",
)

# Solo se aplica a un valor distinto del publicado: uno ya publicado fuera del
# rango se conserva si no se toca.
_RANGES: dict[str, tuple[float, float]] = {
    "claude_max_turns": (CLAUDE_PANEL_TURNS_MIN, CLAUDE_PANEL_TURNS_MAX),
    "claude_timeout_s": (CLAUDE_PANEL_TIMEOUT_MIN_S, CLAUDE_PANEL_TIMEOUT_MAX_S),
    # Operación (040 D9). Un 0 en intentos dejaría el job sin ninguna pasada.
    "max_fix_lines": (1, 10_000),
    "fixer_window_lines": (1, 10_000),
    "max_fix_attempts_job": (1, 100),
    "max_review_attempts": (1, 100),
    "decision_ttl_s": (60, 365 * 24 * 3600),
    "checkpoint_retention_days": (1, 3650),
    "node_retry_max_attempts": (1, 20),
    "node_retry_initial_interval_s": (0, 600),
    "node_retry_backoff_factor": (1, 10),
    "node_retry_max_interval_s": (0, 3600),
    "llm_context_safety_margin": (0, 1),
    # Analista (090 D12). Ningún tope se apaga: sin nadie delante hace falta uno.
    "analyst_max_calls": (ANALYST_CALLS_MIN, ANALYST_CALLS_MAX),
    "analyst_judge_max_calls": (ANALYST_CALLS_MIN, ANALYST_JUDGE_CALLS_MAX),
    "analyst_timeout_s": (ANALYST_TIMEOUT_MIN_S, ANALYST_TIMEOUT_MAX_S),
    "analyst_daily_max_calls": (ANALYST_CALLS_MIN, ANALYST_DAILY_CALLS_MAX),
    "analyst_launch_hour": (0, ANALYST_HOUR_MAX),
}

# Interruptores de integración (040 D9): encender uno exige que el worker anuncie
# que tiene sus secretos. El panel no los ve.
INTEGRATION_DIALS: frozenset[str] = frozenset(INTEGRATION_SWITCHES)


class ConfigError(ValueError):
    """Un documento que el panel no puede publicar. `field` es el nombre del dial."""

    def __init__(self, field: str, detail: str) -> None:
        self.field = field
        super().__init__(f"{field}: {detail}")


class RevisionConflict(ConfigError):
    """Otro guardado entró antes. `current` es la revisión que sigue vigente."""

    def __init__(self, current: int) -> None:
        self.current = current
        super().__init__("revision", f"la revisión vigente es {current}")


class StaleForm(ConfigError):
    """El formulario se pintó con otros valores iniciales que los publicados ahora.

    Un despliegue puede añadir o retirar un dial con la página abierta. Guardar
    entonces rechazaría un dial nuevo por «falta en el formulario», así que el
    guardado se rechaza y el operador recarga.
    """

    def __init__(self, field: str) -> None:
        super().__init__(field, "la página tiene valores iniciales de otra versión")


@dataclass(frozen=True)
class DialField:
    name: str
    section: str
    help: str


def catalog() -> tuple[DialField, ...]:
    """Diales en el orden de `Settings`. Un secreto con sección es un error."""
    found: list[DialField] = []
    for name, info in Settings.model_fields.items():
        dial = _meta(info, Dial)
        secret = _meta(info, Secret)
        if dial is not None and secret is not None:
            raise RuntimeError(f"{name} declara Dial y Secret")
        if dial is None:
            continue
        if dial.section not in SECTIONS:
            raise RuntimeError(f"{name} tiene sección desconocida: {dial.section!r}")
        found.append(DialField(name=name, section=dial.section, help=dial.help))
    return tuple(found)


def startup_readers() -> dict[str, list[str]]:
    """Servicios que solo leen cada dial al arrancar (053 D9, ADR-0059).

    Solo salen los diales con algún lector. El escritorio lo usa para avisar
    antes de publicar, y `web` para saber qué reinicio queda pendiente.
    """
    found: dict[str, list[str]] = {}
    for name, info in Settings.model_fields.items():
        dial = _meta(info, Dial)
        if dial is not None and dial.restart:
            found[name] = sorted(dial.restart)
    return found


def factory_values() -> dict[str, object]:
    """Default del código de cada dial: el «Valor de fábrica» (039 D5).

    Un dial documento (040 D7) tiene de fábrica lo que sembró su migración.
    """
    return {
        item.name: Settings.model_fields[item.name].get_default(call_default_factory=True)
        for item in catalog()
    }


def document_dials() -> frozenset[str]:
    """Diales cuyo valor es un objeto (040 D7)."""
    return frozenset(
        name for name, info in Settings.model_fields.items() if _meta(info, DocumentDial)
    )


def initial_values(settings: Settings, published: Mapping[str, object]) -> dict[str, object]:
    """Valor publicado de cada dial; el default del código si falta (039 D4, D6).

    En `node_prompts`, un rol que el documento aún no tiene se completa con el
    texto de fábrica. Si no, la ficha de Nodos pinta el sistema y el prompt vacíos.
    """
    from agent_review.node_prompts import complete_node_prompts

    effective = apply_document(settings, published)
    values = {item.name: getattr(effective, item.name) for item in catalog()}
    prompts = values.get("node_prompts")
    if isinstance(prompts, dict):
        values["node_prompts"] = complete_node_prompts(prompts)
    return values


def document_for(
    settings: Settings,
    submitted: Mapping[str, object],
    *,
    published: Mapping[str, object],
    painted: Mapping[str, object] | None = None,
    integrations: Mapping[str, object] | None = None,
) -> dict[str, object]:
    """Formulario entero → documento completo, con todos los diales del catálogo.

    `published` es el documento vigente: da el valor inicial con el que se compara
    (rangos). `painted` son los valores iniciales con los que
    se pintó el formulario; si difieren de los publicados ahora, el guardado se
    rechaza para que el operador recargue. Todas las claves del catálogo son
    obligatorias en el formulario (040 D1: no hay candado del despliegue).

    `integrations` es lo que el worker anuncia que le falta para cada interruptor
    de integración (`settings.integrations_status`). Encender uno sin anuncio o
    con secretos que faltan es un `ConfigError` (040 D9).
    """
    fields = {item.name: Settings.model_fields[item.name] for item in catalog()}
    unknown = sorted(set(submitted) - set(fields))
    if unknown:
        raise ConfigError(unknown[0], "no es un dial")
    initial = initial_values(settings, published)
    if painted is not None:
        # Antes que «falta en el formulario»: un dial que un despliegue añadió o
        # retiró con la página abierta se resuelve recargando (409), no culpando al
        # formulario (400).
        drift = sorted(set(painted) ^ set(initial))
        drift += sorted(
            name
            for name, value in painted.items()
            if name in initial and _differs(name, initial[name], value)
        )
        if drift:
            raise StaleForm(drift[0])
    missing = sorted(set(initial) - set(submitted))
    if missing:
        raise ConfigError(missing[0], "falta en el formulario")
    document: dict[str, object] = {}
    for name, raw in submitted.items():
        value = _coerce(name, raw, fields[name].annotation)
        if value != initial[name]:
            _reject_out_of_range(name, value)
            _reject_bad_url(name, value)
            _reject_bad_endpoint(name, value)
            _reject_bad_cli_model(name, value)
            _reject_integration_without_secrets(name, value, integrations)
        document[name] = value
    return document


def publishable_value(name: str, value: object) -> object:
    """El valor de un dial suelto, con las mismas reglas que al publicarlo.

    Lo usa la candidata del evaluador (088 AF19): un dial que el panel rechazaría
    no llega al grafo. Lanza `ConfigError` con el dial y el motivo.
    """
    coerced = _coerce(name, value, Settings.model_fields[name].annotation)
    _reject_out_of_range(name, coerced)
    _reject_bad_url(name, coerced)
    _reject_bad_endpoint(name, coerced)
    _reject_bad_cli_model(name, coerced)
    return coerced


def _reject_integration_without_secrets(
    name: str, value: object, integrations: Mapping[str, object] | None
) -> None:
    """Encender una integración exige sus secretos en el worker (040 D9)."""
    if name not in INTEGRATION_DIALS or value is not True:
        return
    announced = integrations.get(name) if integrations is not None else None
    if not isinstance(announced, list):
        raise ConfigError(name, "el worker no ha anunciado qué integraciones puede montar")
    missing = [str(item) for item in announced]
    if missing:
        raise ConfigError(name, "faltan secretos en el despliegue: " + ", ".join(missing))


def _differs(name: str, current: object, painted: object) -> bool:
    """¿El valor pintado difiere del publicado ahora?

    Se comparan ya normalizados por el tipo del campo: el formulario manda texto y
    `Settings` trae `int`/`bool`, así que un `10` y un `"10"` son el mismo valor.
    """
    try:
        return _coerce(name, painted, Settings.model_fields[name].annotation) != current
    except ConfigError:
        return True


def apply_document(settings: Settings, document: Mapping[str, object]) -> Settings:
    """Settings efectivos: el documento sobre los defaults del código.

    Una clave desconocida (un dial retirado) no se aplica.
    """
    allowed = {item.name for item in catalog()}
    update = {key: value for key, value in document.items() if key in allowed}
    if not update:
        return settings
    return settings.model_copy(update=update)


def choose_document(
    *,
    published: Mapping[str, object],
    checkpoint: Mapping[str, object] | None,
) -> dict[str, object]:
    """Documento con el que monta esta review: lo publicado, siempre (040 D3).

    La excepción es el motor y los modelos de un hilo que ya existe (040 D4,
    ADR-0042 §2): si su foto los trae, se copian sobre lo publicado como diales
    (`review_engine`, `claude_model`, `llm_model_<rol>`). Un checkpoint de `llm`
    no se reanuda con el grafo de `claude`, y las personas y el verificador
    juzgan con los modelos con los que empezaron.
    """
    document = dict(published)
    document.update(_pinned_dials(checkpoint))
    return document


def _pinned_dials(checkpoint: Mapping[str, object] | None) -> dict[str, object]:
    """Motor y modelos de la foto del hilo, como diales del documento."""
    from agent_review.engines import CLI_ROLE, ENGINES
    from agent_review.models_config import ROLES

    if not checkpoint:
        return {}
    raw = checkpoint.get("dial_snapshot")
    if not isinstance(raw, dict):
        return {}
    pinned: dict[str, object] = {}
    engine = raw.get("engine")
    if engine in ENGINES:
        pinned["review_engine"] = engine
    models = raw.get("models")
    if not isinstance(models, dict):
        return pinned
    if CLI_ROLE in models:
        model = models.get(CLI_ROLE)
        if isinstance(model, str) and model:
            pinned["claude_model"] = model
    for role in ROLES:
        if role in models:
            model = models.get(role)
            pinned[f"llm_model_{role}"] = (
                model if isinstance(model, str) and model else LLM_MODEL_OFF
            )
    strategy = raw.get("diff_strategy")
    if strategy in {"entero", "auto"}:
        pinned["llm_diff_strategy"] = strategy
    return pinned


def snapshot_revision(values: Mapping[str, object] | None) -> int | None:
    """Revisión de diales del último tramo del hilo, si el checkpoint la trae."""
    if not values:
        return None
    snapshot = values.get("dial_snapshot")
    if not isinstance(snapshot, dict):
        return None
    revision = snapshot.get("revision")
    if isinstance(revision, bool) or not isinstance(revision, int):
        return None
    return revision


# Tramos que se guardan como mucho: un job aparcado que vuelve a la cola muchas
# veces no hace crecer la foto sin límite. El primero se queda: es el arranque.
# Del resto se conservan los últimos.
MAX_SEGMENTS = 50


def snapshot_segments(values: Mapping[str, object] | None) -> list[dict[str, object]] | None:
    """Tramos de la foto del hilo (040 D3), o `None` si el hilo no tiene foto.

    Un hilo anterior a 040 no trae `segments`: su único tramo conocido es la
    revisión que fijó, sin fecha (`at` es `None`).
    """
    if not values:
        return None
    snapshot = values.get("dial_snapshot")
    if not isinstance(snapshot, dict):
        return None
    raw = snapshot.get("segments")
    if isinstance(raw, list):
        segments: list[dict[str, object]] = []
        for item in raw:
            if not isinstance(item, dict):
                continue
            revision = item.get("revision")
            if isinstance(revision, bool) or not isinstance(revision, int):
                continue
            at = item.get("at")
            segments.append({"revision": revision, "at": at if isinstance(at, str) else None})
        return segments
    revision = snapshot_revision(values)
    return [] if revision is None else [{"revision": revision, "at": None}]


def pinned_snapshot(
    *,
    published_revision: int,
    published: Mapping[str, object],
    checkpoint: Mapping[str, object] | None,
    now: datetime | None = None,
) -> dict[str, object]:
    """Foto que se escribe en el estado cada vez que el worker toma el job (040 D3).

    `revision` es siempre la publicada ahora; `overrides`, el documento con el
    que se monta (`choose_document`). `segments` añade un tramo `{revision, at}`
    a los que ya traía el hilo, para que la ficha diga con qué revisión corrió
    cada uno. El motor y los modelos los añade quien monta (`prepare_review`).
    """
    segments = list(snapshot_segments(checkpoint) or [])
    at = (now or datetime.now(UTC)).isoformat()
    segments.append({"revision": published_revision, "at": at})
    if len(segments) > MAX_SEGMENTS:
        segments = segments[:1] + segments[1:][-(MAX_SEGMENTS - 1) :]
    return {
        "revision": published_revision,
        "overrides": choose_document(published=published, checkpoint=checkpoint),
        "segments": segments,
    }


_Marker = TypeVar("_Marker", Dial, DocumentDial, Secret)


def _meta(field_info: object, kind: type[_Marker]) -> _Marker | None:
    metadata = getattr(field_info, "metadata", ())
    return next((item for item in metadata if isinstance(item, kind)), None)


def _reject_out_of_range(name: str, value: object) -> None:
    bounds = _RANGES.get(name)
    if bounds is None or isinstance(value, bool) or not isinstance(value, (int, float)):
        return
    low, high = bounds
    if value < low or value > high:
        raise ConfigError(name, f"tiene que estar entre {low:g} y {high:g}")


# Diales que la interfaz pone en un `href` (079 D9): vacíos o una URL `http(s)`.
_URL_DIALS = frozenset({"langsmith_project_url"})


def _reject_bad_url(name: str, value: object) -> None:
    if name not in _URL_DIALS or not isinstance(value, str) or not value.strip():
        return
    from urllib.parse import urlsplit

    parts = urlsplit(value.strip())
    if parts.scheme not in {"http", "https"} or not parts.netloc:
        raise ConfigError(name, "tiene que ser una URL http(s) con host, o vacía")


def _reject_bad_endpoint(name: str, value: object) -> None:
    """`langsmith_endpoint` recibe la clave y los prompts: solo la API de LangSmith."""
    if name != "langsmith_endpoint" or not isinstance(value, str):
        return
    from agent_review.tracing import endpoint_problem

    problem = endpoint_problem(value)
    if problem is not None:
        raise ConfigError(name, problem)


# Un alias (`opus`) o un id de modelo, con su sufijo de ventana (`[1m]`).
_CLI_MODEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/\[\]-]{0,99}")


def _reject_bad_cli_model(name: str, value: object) -> None:
    """`analyst_model` acaba en `--model`: que no parezca otra opción ni lleve espacios."""
    if name != "analyst_model" or not isinstance(value, str) or not value:
        return
    if _CLI_MODEL.fullmatch(value) is None:
        raise ConfigError(name, "tiene que ser el nombre de un modelo de Claude, o vacío")


def _coerce(name: str, value: object, annotation: object) -> object:
    document = _meta(Settings.model_fields[name], DocumentDial)
    if document is not None:
        return _coerce_document(name, value, document)
    if annotation is bool:
        return _coerce_bool(name, value)
    if annotation is int:
        return _coerce_int(name, value)
    if annotation is float:
        return _coerce_float(name, value)
    if annotation is str or get_origin(annotation) is Literal:
        return _coerce_str(name, value, annotation)
    raise ConfigError(name, "tipo no publicable")


def _coerce_document(name: str, value: object, dial: DocumentDial) -> dict[str, object]:
    """Texto YAML o un objeto → objeto validado con el cargador del dial (040 D7).

    El documento se guarda como JSON en `panel_config`: lo que no sea JSON (una
    fecha de YAML, por ejemplo) se rechaza aquí y no al leerlo.
    """
    import yaml

    raw: object = value
    if isinstance(value, str):
        try:
            raw = yaml.safe_load(value)
        except yaml.YAMLError as exc:
            mark = getattr(exc, "problem_mark", None)
            where = f" (línea {mark.line + 1})" if mark is not None else ""
            problem = getattr(exc, "problem", None) or str(exc)
            raise ConfigError(name, f"YAML inválido{where}: {problem}") from None
    if not isinstance(raw, Mapping):
        raise ConfigError(name, "se espera un mapa (YAML u objeto)")
    try:
        document = json.loads(json.dumps(raw, allow_nan=False))
    except (TypeError, ValueError) as exc:
        raise ConfigError(name, f"tiene valores que no son JSON: {exc}") from None
    try:
        dial.load(document)
    except Exception as exc:  # noqa: BLE001 - cada cargador lanza su propio error
        raise ConfigError(name, str(exc)) from None
    return dict(document)


def _coerce_bool(name: str, value: object) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        token = value.strip().lower()
        if token in {"true", "1", "yes", "on"}:
            return True
        if token in {"false", "0", "no", "off"}:
            return False
    raise ConfigError(name, "se espera un booleano")


def _coerce_int(name: str, value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, str)):
        raise ConfigError(name, "se espera un entero")
    text = str(value).strip()
    if not text:
        raise ConfigError(name, "se espera un entero")
    try:
        number = int(text)
    except ValueError:
        raise ConfigError(name, "se espera un entero") from None
    if number < 0:
        raise ConfigError(name, "no puede ser negativo")
    return number


def _coerce_float(name: str, value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise ConfigError(name, "se espera un número")
    if isinstance(value, str):
        text = value.strip()
        if not text:
            raise ConfigError(name, "se espera un número")
        try:
            number = float(text)
        except ValueError:
            raise ConfigError(name, "se espera un número") from None
    else:
        number = float(value)
    if number != number or number in {float("inf"), float("-inf")}:
        raise ConfigError(name, "se espera un número")
    return number


def _coerce_str(name: str, value: object, annotation: object) -> str:
    if not isinstance(value, str):
        raise ConfigError(name, "se espera un texto")
    text = value.strip()
    if get_origin(annotation) is Literal and text not in get_args(annotation):
        allowed = ", ".join(str(item) for item in get_args(annotation))
        raise ConfigError(name, f"debe ser uno de: {allowed}")
    if name == "claude_model" and not text:
        # Vacío es Anthropic, como en `Settings` (039 D10).
        return "claude"
    return text
