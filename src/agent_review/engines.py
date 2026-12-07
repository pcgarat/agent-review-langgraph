"""Motor y modelos de cada review (036).

El panel publica el motor y un modelo por rol; cada review fija los suyos al
empezar y los conserva al reanudar o reintentar (D2). Aquí vive esa regla, para
que el worker la aplique y el `web` la lea igual.
"""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from functools import partial
from typing import Any, Protocol

from agent_review.models_config import (
    REVIEW_ROLES,
    ROLES,
    ModelsConfigError,
    require_reviewer,
    resolve_roles,
    role_dials,
)
from agent_review.settings import CLAUDE_MODELS, CLUSTER_MODELS, LLM_MODEL_OFF, Settings

logger = logging.getLogger(__name__)

# Rol del modelo en el motor claude: hay uno solo, el del CLI.
CLI_ROLE = "cli"

ENGINES = ("llm", "claude")

# Anuncio del worker (036 D4): qué motores y qué modelos puede montar. Con TTL:
# si el worker muere, el panel los muestra como desconocidos.
ENGINES_KEY = "reviews:worker:engines"
ANNOUNCE_INTERVAL_S = 60.0
ANNOUNCE_TTL_S = 180

_NO_SESSION = "sin sesión de Claude: sus reviews esperarán aparcadas"


def dial_choice(settings: Settings) -> tuple[str, dict[str, str]]:
    """Motor y diales de modelo de unos `Settings` ya efectivos (lo publicado)."""
    engine = settings.review_engine
    if engine == "claude":
        return engine, {CLI_ROLE: settings.claude_model}
    return engine, role_dials(settings)


def resolve_models(engine: str, dials: Mapping[str, str]) -> dict[str, str | None]:
    """Modelo de cada rol, ya resuelto. Con `claude`, el del CLI tal cual."""
    if engine == "claude":
        return {CLI_ROLE: str(dials.get(CLI_ROLE, "") or "") or None}
    return resolve_roles(dials)


def legacy_bindings(documents: Sequence[Mapping[str, object]]) -> dict[str, str] | None:
    """Último mapa `bindings` de una serie de documentos, del más nuevo al más viejo.

    `None` si ninguno lo trae. Un hilo anterior a 036 corría con ese mapa, no con
    el dial: la `0017` deja quieto un dial que ya tenía valor.
    """
    for document in reversed(tuple(documents)):
        if not isinstance(document, Mapping):
            continue
        raw = document.get("models_registry")
        if not isinstance(raw, Mapping) or "bindings" not in raw:
            continue
        bindings = raw.get("bindings")
        found: dict[str, str] = {}
        if isinstance(bindings, Mapping):
            for role, model in bindings.items():
                if isinstance(role, str) and isinstance(model, str) and model.strip():
                    found[role] = model.strip()
        return found
    return None


def pinned_choice(
    *,
    checkpoint: Mapping[str, object] | None,
    request_engine: str,
    effective: Settings,
    legacy_engine: str,
    legacy_models: Mapping[str, str] | None = None,
) -> tuple[str, dict[str, str | None]]:
    """Motor y modelos con los que monta esta review (D2).

    - El hilo ya existe y su foto los trae: los del hilo, aunque lo publicado cambie (040 D4).
    - El hilo existe sin ellos (anterior a 036): el motor del entorno del worker,
      que es con el que corrió. Los modelos son el último `bindings` del historial
      (`legacy_models`). Sin esa fila, los diales publicados: tras la `0017` son
      el modelo que la migración copió a cada dial vacío.
    - Hilo nuevo: el motor que fijó el panel al encolar (D9) o, sin él, el
      publicado; los modelos, siempre los publicados para ese motor.
    """
    if checkpoint is not None:
        pinned = choice_from_checkpoint(checkpoint)
        if pinned is not None:
            return pinned
        if legacy_engine == "claude":
            dials: Mapping[str, str] = {CLI_ROLE: effective.claude_model}
        elif legacy_models is not None:
            dials = {role: legacy_models.get(role, "") for role in ROLES}
        else:
            dials = role_dials(effective)
        return legacy_engine, resolve_models(legacy_engine, dials)
    if request_engine in ENGINES and request_engine != effective.review_engine:
        effective = effective.model_copy(update={"review_engine": request_engine})
    engine, dials = dial_choice(effective)
    return engine, resolve_models(engine, dials)


def choice_from_checkpoint(
    values: Mapping[str, object],
) -> tuple[str, dict[str, str | None]] | None:
    """Motor y modelos de la foto de un hilo, o `None` si es anterior a 036."""
    snapshot = values.get("dial_snapshot")
    if not isinstance(snapshot, dict):
        return None
    engine = snapshot.get("engine")
    models = snapshot.get("models")
    if engine not in ENGINES or not isinstance(models, dict):
        return None
    return str(engine), {
        str(role): (model if isinstance(model, str) and model else None)
        for role, model in models.items()
    }


# --- Anuncio ---------------------------------------------------------------


class _Registry(Protocol):
    @property
    def config(self) -> Any: ...

    def model_for(self, role: str) -> str | None: ...


class _Runner(Protocol):
    def healthy(self) -> bool: ...

    def blocker(self, model: str | None = None) -> str | None: ...


def engines_snapshot(
    registry: _Registry | None,
    runner: _Runner | None,
    *,
    now: datetime | None = None,
    integrations: Mapping[str, list[str]] | None = None,
) -> dict[str, object]:
    """Qué motores y qué modelos puede montar este worker ahora (D4, D10, D14).

    `llm` está siempre: el registro se construye al arrancar, aunque no tenga
    modelos (las personas deterministas corren igual). `claude` depende de que el
    runner responda; cada modelo del CLI, de la sesión (Anthropic) o del gateway.

    `integrations` dice qué secretos le faltan al worker para cada interruptor de
    integración (040 D9): el panel no puede encender uno al que le falte algo.
    """
    llm_models: list[str] = []
    if registry is not None:
        models = registry.config.models
        llm_models = sorted(name for name, spec in models.items() if spec.kind == "chat")
    claude: dict[str, object]
    if runner is None:
        claude = {
            "available": False,
            "reason": "el worker no tiene CLAUDE_RUNNER_URL",
            "models": {},
        }
    elif not _safe(runner.healthy, False):
        claude = {"available": False, "reason": "claude-runner no responde", "models": {}}
    else:
        claude = {"available": True, "reason": "", "models": _cli_models(runner)}
    snapshot: dict[str, object] = {
        "llm": {"available": True, "reason": "", "models": llm_models},
        "claude": claude,
        "updated_at": (now or datetime.now(UTC)).isoformat(),
    }
    if integrations is not None:
        snapshot["integrations"] = {name: list(missing) for name, missing in integrations.items()}
    return snapshot


def _cli_models(runner: _Runner) -> dict[str, dict[str, object]]:
    found: dict[str, dict[str, object]] = {}
    for model in ["claude", *sorted(CLUSTER_MODELS)]:
        blocker = _safe(partial(runner.blocker, model), "session")
        if model == "claude":
            found[model] = {
                "available": True,
                "reason": "",
                "warning": "" if blocker is None else _NO_SESSION,
            }
        else:
            found[model] = {
                "available": blocker is None,
                "reason": "" if blocker is None else "nan-gateway no responde",
                "warning": "",
            }
    return found


def _safe(call: Callable[[], Any], fallback: Any) -> Any:
    try:
        return call()
    except Exception:
        logger.warning("No se pudo sondear claude-runner", exc_info=True)
        return fallback


def announce(client: Any, snapshot: Mapping[str, object]) -> None:
    """Escribe el anuncio con TTL. Un Redis caído no tumba el worker."""
    try:
        client.set(ENGINES_KEY, json.dumps(snapshot, ensure_ascii=False), ex=ANNOUNCE_TTL_S)
    except Exception:
        logger.warning("No se pudo anunciar los motores", exc_info=True)


def read_engines(client: Any) -> dict[str, Any] | None:
    """El anuncio vigente, o `None` si no hay (worker caído o sin Redis)."""
    if client is None:
        return None
    try:
        raw = client.get(ENGINES_KEY)
    except Exception:
        logger.warning("No se pudo leer el anuncio de motores", exc_info=True)
        return None
    if raw is None:
        return None
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def start_announcer(
    client: Any,
    build: Callable[[], Mapping[str, object]],
    *,
    interval_s: float = ANNOUNCE_INTERVAL_S,
) -> threading.Thread:
    """Anuncia ya y luego cada `interval_s`, en un hilo aparte (como el latido)."""

    def _loop() -> None:
        while True:
            announce(client, _safe(build, {}))
            stop.wait(interval_s)

    stop = threading.Event()
    thread = threading.Thread(target=_loop, name="engine-announcer", daemon=True)
    thread.start()
    return thread


# --- Validación del guardado ------------------------------------------------


class ChoiceError(ValueError):
    """Un motor o un modelo que el panel no puede publicar. `field` es el dial."""

    def __init__(self, field: str, detail: str) -> None:
        self.field = field
        super().__init__(f"{field}: {detail}")


def check_choice(
    effective: Settings,
    engines: Mapping[str, Any] | None,
    *,
    changed: set[str],
) -> None:
    """¿Se puede publicar este motor y estos modelos? (D4, D13, D14)

    Solo se comprueba la disponibilidad de lo que cambia en este guardado: un
    gateway caído no impide guardar otro dial. Los modelos de cada rol se
    comprueban contra el registro que se publica (`models_registry`, 040 D7), no
    contra el anuncio: es el mismo con el que montará el worker. Si cambia el
    registro, se comprueban todos. La independencia del verificador y que quede
    alguna persona se comprueban siempre con el motor `llm`.
    """
    claude = _section(engines, "claude")
    declared = _registry_choices(effective)
    registry_changed = "models_registry" in changed
    if "review_engine" in changed and effective.review_engine == "claude":
        if claude is None:
            raise ChoiceError("review_engine", "el worker no ha anunciado sus motores")
        if not claude.get("available"):
            raise ChoiceError("review_engine", str(claude.get("reason") or "no disponible"))
    if "claude_model" in changed:
        _check_cli_model(effective.claude_model, claude)
    dials = role_dials(effective)
    model_dials = {f"llm_model_{role}" for role in ROLES}
    for role in ROLES:
        name = f"llm_model_{role}"
        value = dials[role]
        if (name not in changed and not registry_changed) or value in {"", LLM_MODEL_OFF}:
            continue
        if value not in declared:
            raise ChoiceError(name, f"{value!r} no está en el registro de modelos")
    if effective.review_engine != "llm" and not changed & (model_dials | {"models_registry"}):
        return
    resolved = resolve_roles(dials)
    if effective.review_engine == "llm":
        try:
            require_reviewer(resolved)
        except ModelsConfigError as exc:
            raise ChoiceError("llm_model_correctness", str(exc)) from exc
    verifier = resolved.get("verifier")
    for role in REVIEW_ROLES:
        if verifier and resolved.get(role) == verifier:
            raise ChoiceError(
                "llm_model_verifier",
                f"no puede usar el modelo de la persona {role} ({verifier}): "
                "haría de sello de goma (009 V2)",
            )


def _registry_choices(effective: Settings) -> frozenset[str]:
    """Modelos `chat` del registro publicado en `effective`."""
    from agent_review.models_config import load_models_config

    try:
        config = load_models_config(effective.models_registry)
    except ModelsConfigError as exc:
        raise ChoiceError("models_registry", str(exc)) from exc
    return frozenset(name for name, spec in config.models.items() if spec.kind == "chat")


def _check_cli_model(model: str, claude: Mapping[str, Any] | None) -> None:
    if model not in CLAUDE_MODELS:
        raise ChoiceError("claude_model", f"{model!r} no es un modelo del CLI")
    if claude is None:
        raise ChoiceError("claude_model", "el worker no ha anunciado sus motores")
    if not claude.get("available"):
        raise ChoiceError("claude_model", str(claude.get("reason") or "no disponible"))
    entry = claude.get("models", {}).get(model)
    if not isinstance(entry, dict) or not entry.get("available"):
        reason = entry.get("reason") if isinstance(entry, dict) else ""
        raise ChoiceError("claude_model", str(reason or "no disponible"))


def _section(engines: Mapping[str, Any] | None, name: str) -> Mapping[str, Any] | None:
    if not engines:
        return None
    section = engines.get(name)
    return section if isinstance(section, dict) else None


def published_settings(settings: Settings) -> Settings:
    """`Settings` con la configuración publicada encima. Sin lectura, `settings`."""
    from agent_review.config_store import ConfigReadError, build_config_store
    from agent_review.panel_config import apply_document

    try:
        store = build_config_store(settings)
        try:
            published = store.read()
        finally:
            close = getattr(store, "close", None)
            if callable(close):
                close()
    except (ConfigReadError, OSError, RuntimeError):
        return settings
    return apply_document(settings, published.overrides)


def main(argv: list[str] | None = None) -> int:
    """`destino`: `anthropic` o `gateway`, según el modelo del CLI publicado.

    Lo usa `make up` para saber si hace falta el token de Claude.
    """
    import sys

    from agent_review.claude_backend import resolve_backend
    from agent_review.settings import get_settings

    args = sys.argv[1:] if argv is None else argv
    if args != ["destino"]:
        print("uso: python -m agent_review.engines destino", file=sys.stderr)
        return 2
    effective = published_settings(get_settings())
    print(resolve_backend(None, effective).kind)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
