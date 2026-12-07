"""Adaptador de models.dev (054 D1, D3, D5).

El JSON de la fuente no sale de este módulo. Una caché de 24 h y, si la
lectura falla, 60 s sin volver a llamar. El fallo no se propaga.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import httpx

from agent_review.catalog.ports import CatalogEntry
from agent_review.models_config import ModelKind

logger = logging.getLogger(__name__)

SOURCE = "https://models.dev/api.json"
_FRESH = timedelta(hours=24)
_BACKOFF = timedelta(seconds=60)
_DEFAULT_PORTS = {"https": 443, "http": 80}


def normalize_base_url(url: str) -> str:
    """URL de emparejamiento: sin barra final y con el host en minúsculas.

    El puerto por defecto del esquema tampoco cuenta: `https://host:443/v1` y
    `https://host/v1` son el mismo proveedor.
    """
    parts = urlsplit(url.strip())
    host = (parts.hostname or "").lower()
    if host == "":
        return url.strip().rstrip("/")
    scheme = parts.scheme.lower()
    port = parts.port
    if port == _DEFAULT_PORTS.get(scheme):
        port = None
    netloc = f"{host}:{port}" if port else host
    return urlunsplit((scheme, netloc, parts.path.rstrip("/"), parts.query, ""))


def index_providers(payload: object) -> dict[str, list[CatalogEntry]]:
    """Índice `base_url` normalizado → modelos con algún límite.

    Un proveedor sin modelos utilizables queda con lista vacía: se conoce la
    URL. Un documento que no es un objeto es un fallo de la fuente.
    """
    if not isinstance(payload, dict):
        raise ValueError("models.dev no devolvió un objeto")
    index: dict[str, list[CatalogEntry]] = {}
    for provider in payload.values():
        if not isinstance(provider, dict):
            continue
        api = provider.get("api")
        if not isinstance(api, str) or api.strip() == "":
            continue
        key = normalize_base_url(api)
        if key in index:
            continue
        index[key] = _entries(provider.get("models"))
    return index


class ModelsDevCatalog:
    """`GET` de `api.json` con caché en memoria. Un fallo deja `read_at` en `None`."""

    def __init__(
        self,
        *,
        base_url: str = SOURCE,
        client: Any | None = None,
        now: Callable[[], datetime] | None = None,
        timeout_s: float = 5.0,
    ) -> None:
        self.source = base_url
        self.read_at: datetime | None = None
        self._client = client
        self._now = now or (lambda: datetime.now(UTC))
        self._timeout_s = timeout_s
        self._lock = threading.Lock()
        self._index: dict[str, list[CatalogEntry]] | None = None
        self._failed_at: datetime | None = None

    def suggestions(self, base_url: str) -> list[CatalogEntry]:
        index = self._index_of()
        if index is None:
            return []
        return list(index.get(normalize_base_url(base_url), []))

    def knows(self, base_url: str) -> bool:
        index = self._index_of()
        if index is None:
            return False
        return normalize_base_url(base_url) in index

    def _index_of(self) -> dict[str, list[CatalogEntry]] | None:
        # Una sola descarga aunque lleguen dos peticiones a la vez: la segunda
        # espera a la primera y reutiliza su resultado.
        with self._lock:
            now = self._now()
            if self._index is not None and self.read_at is not None and now - self.read_at < _FRESH:
                return self._index
            if self._failed_at is not None and now - self._failed_at < _BACKOFF:
                return None
            try:
                index = index_providers(self._download())
            except (httpx.HTTPError, ValueError) as exc:
                self._failed_at = self._now()
                self.read_at = None
                self._index = None
                logger.warning("No se pudo leer el catálogo %s: %s", self.source, exc)
                return None
            self._failed_at = None
            self._index = index
            self.read_at = self._now()
            return index

    def _download(self) -> object:
        if self._client is None:
            response = httpx.get(self.source, timeout=self._timeout_s)
        else:
            response = self._client.get(self.source, timeout=self._timeout_s)
        response.raise_for_status()
        try:
            body = response.json()
        except ValueError as exc:
            raise ValueError("JSON inválido") from exc
        return body


def _entries(models: object) -> list[CatalogEntry]:
    if not isinstance(models, dict):
        return []
    found: list[CatalogEntry] = []
    for model_id, body in models.items():
        if not isinstance(model_id, str) or model_id == "":
            continue
        entry = _entry(model_id, body)
        if entry is not None:
            found.append(entry)
    return found


def _entry(model_id: str, body: object) -> CatalogEntry | None:
    if not isinstance(body, dict):
        return None
    raw_limit = body.get("limit")
    limit = raw_limit if isinstance(raw_limit, dict) else {}
    context = _limit(limit.get("context"))
    output = _limit(limit.get("output"))
    if context is None and output is None:
        return None
    return CatalogEntry(
        model_id=model_id,
        context_window=context,
        max_output_tokens=output,
        kind=_kind(body.get("modalities")),
        reasoning=_flag(body.get("reasoning")),
        structured_output=_flag(body.get("structured_output")),
    )


def _limit(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


def _flag(value: object) -> bool | None:
    if isinstance(value, bool):
        return value
    return None


def _kind(modalities: object) -> ModelKind | None:
    """`chat` si hay texto de salida; `stt` si la entrada es solo audio; `tts` si solo sale audio.

    models.dev no tiene una modalidad de embedding ni de rerank: los dos salen
    como texto. Devolver `chat` en ese caso sería una suposición, y el nombre
    del modelo no es una modalidad.
    """
    if not isinstance(modalities, dict):
        return None
    output = _modes(modalities.get("output"))
    incoming = _modes(modalities.get("input"))
    if "text" in output:
        if incoming == ["audio"]:
            return "stt"
        return "chat"
    if output == ["audio"]:
        return "tts"
    return None


def _modes(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str)]
