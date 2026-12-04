"""Motor y modelos de cada review (036).

El panel publica el motor y un modelo por rol; cada review fija los suyos al
empezar y los conserva al reanudar o reintentar (D2). Aquí vive esa regla, para
que el worker la aplique y el `web` la lea igual.
"""

from __future__ import annotations

from collections.abc import Mapping

from agent_review.models_config import ROLES, resolve_bindings, role_dials
from agent_review.settings import Settings

# Rol del modelo en el motor claude: hay uno solo, el del CLI.
CLI_ROLE = "cli"

ENGINES = ("llm", "claude")


def dial_choice(settings: Settings) -> tuple[str, dict[str, str]]:
    """Motor y diales de modelo de unos `Settings` ya efectivos (lo publicado)."""
    engine = settings.review_engine
    if engine == "claude":
        return engine, {CLI_ROLE: settings.claude_model}
    return engine, role_dials(settings)


def resolve_models(
    engine: str, dials: Mapping[str, str], yaml_bindings: Mapping[str, str]
) -> dict[str, str | None]:
    """Modelo de cada rol, ya resuelto. Con `claude`, el del CLI tal cual."""
    if engine == "claude":
        return {CLI_ROLE: str(dials.get(CLI_ROLE, "") or "") or None}
    return resolve_bindings(yaml_bindings, {role: dials.get(role, "") for role in ROLES})


def pinned_choice(
    *,
    checkpoint: Mapping[str, object] | None,
    request_engine: str,
    request_models: Mapping[str, str],
    effective: Settings,
    yaml_bindings: Mapping[str, str],
    legacy_engine: str,
) -> tuple[str, dict[str, str | None]]:
    """Motor y modelos con los que monta esta review (D2).

    - El hilo ya existe y su foto los trae: los del hilo, también con `repin`.
    - El hilo existe sin ellos (anterior a 036): el motor del entorno del worker,
      que es con el que corrió, y los modelos del YAML.
    - Hilo nuevo: los que fijó el panel al encolar (D9) o, sin ellos, lo publicado.
    """
    if checkpoint is not None:
        pinned = _from_checkpoint(checkpoint)
        if pinned is not None:
            return pinned
        return legacy_engine, resolve_models(
            legacy_engine,
            {CLI_ROLE: effective.claude_model} if legacy_engine == "claude" else {},
            yaml_bindings,
        )
    if request_engine in ENGINES and request_engine != effective.review_engine:
        effective = effective.model_copy(update={"review_engine": request_engine})
    engine, dials = dial_choice(effective)
    if request_engine in ENGINES and request_models:
        dials = dict(request_models)
    return engine, resolve_models(engine, dials, yaml_bindings)


def _from_checkpoint(values: Mapping[str, object]) -> tuple[str, dict[str, str | None]] | None:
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
