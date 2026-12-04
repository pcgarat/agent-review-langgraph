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
