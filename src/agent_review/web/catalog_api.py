"""`GET /api/models/catalog` (iniciativa 054) y el `POST` del borrador (056).

El GET junta lo que el registro publicado declara con la sugerencia del
catálogo. El POST hace lo mismo con el documento que el formulario está
editando. Ninguno escribe: publicar sigue siendo el formulario de diales.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request, status

from agent_review.catalog.models_dev import ModelsDevCatalog
from agent_review.catalog.ports import CatalogEntry, ModelCatalog
from agent_review.config_store import ConfigReadError
from agent_review.models_config import (
    ModelsConfig,
    ModelsConfigError,
    ModelSpec,
    load_models_config,
)
from agent_review.settings import get_settings
from agent_review.web.auth import Session, require_session
from agent_review.web.config_api import published_settings

router = APIRouter()

REASON_UNAVAILABLE = "el catálogo no está disponible"
REASON_UNKNOWN_URL = "el catálogo no conoce este base_url"
REASON_UNKNOWN_MODEL = "el catálogo no conoce este modelo"


@router.get("/api/models/catalog")
def models_catalog(
    session: Annotated[Session, Depends(require_session)],
    request: Request,
) -> dict[str, object]:
    """Sugerencias junto a lo declarado. Una fuente caída sigue siendo `200`."""
    del session
    settings = get_settings()
    try:
        published = published_settings(request, settings)
        config = load_models_config(published.models_registry)
    except ConfigReadError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    except ModelsConfigError as exc:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "el registro de modelos publicado no se puede leer",
        ) from exc
    return catalog_document(config, get_catalog(request))


@router.post("/api/models/catalog")
def models_catalog_preview(
    session: Annotated[Session, Depends(require_session)],
    request: Request,
    body: dict[str, Any],
) -> dict[str, object]:
    """Sugerencias del borrador. Misma respuesta que el GET. No escribe."""
    del session
    raw = body.get("models_registry")
    if not isinstance(raw, dict):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "models_registry debe ser un objeto")
    try:
        config = load_models_config(raw)
    except ModelsConfigError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return catalog_document(config, get_catalog(request))


def get_catalog(request: Request) -> ModelCatalog:
    """Catálogo del proceso. Los tests dejan uno en `app.state.model_catalog`."""
    catalog: ModelCatalog | None = getattr(request.app.state, "model_catalog", None)
    if catalog is None:
        catalog = ModelsDevCatalog()
        request.app.state.model_catalog = catalog
    return catalog


def catalog_document(config: ModelsConfig, catalog: ModelCatalog) -> dict[str, object]:
    """Respuesta de la ruta. La lectura ocurre al pedir las sugerencias."""
    if not config.providers:
        catalog.suggestions("")
    matched = {
        name: (
            {entry.model_id: entry for entry in catalog.suggestions(provider.base_url)},
            catalog.knows(provider.base_url),
        )
        for name, provider in config.providers.items()
    }
    available = catalog.read_at is not None
    providers = {
        name: [
            _row(model_name, config.api_model_of(model_name), spec, *matched[name], available)
            for model_name, spec in config.models.items()
            if spec.provider == name
        ]
        for name in config.providers
    }
    return {
        "available": available,
        "source": catalog.source,
        "read_at": _stamp(catalog.read_at),
        "providers": providers,
    }


def _row(
    model_name: str,
    api_model: str,
    spec: ModelSpec,
    entries: dict[str, CatalogEntry],
    known: bool,
    available: bool,
) -> dict[str, object]:
    entry = entries.get(api_model)
    row: dict[str, object] = {
        "model": model_name,
        "api_model": api_model,
        "declared": {
            "context_window": spec.context_window,
            "max_output_tokens": spec.max_output_tokens,
        },
        "catalog": None if entry is None else _suggestion(entry),
    }
    if entry is None:
        row["reason"] = _reason(available, known)
    return row


def _suggestion(entry: CatalogEntry) -> dict[str, object]:
    return {
        "context_window": entry.context_window,
        "max_output_tokens": entry.max_output_tokens,
        "kind": entry.kind,
        "reasoning": entry.reasoning,
        "structured_output": entry.structured_output,
    }


def _reason(available: bool, known: bool) -> str:
    if not available:
        return REASON_UNAVAILABLE
    if not known:
        return REASON_UNKNOWN_URL
    return REASON_UNKNOWN_MODEL


def _stamp(moment: datetime | None) -> str | None:
    if moment is None:
        return None
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
