"""Puerto del catálogo de capacidades (054 D1, D5).

Quien sirve la sugerencia no conoce la fuente. `read_at is None` es la fuente
caída: no hay un segundo flag que se pueda desincronizar.
"""

from __future__ import annotations

from datetime import datetime
from typing import Protocol

from pydantic import BaseModel, ConfigDict

from agent_review.models_config import ModelKind


class CatalogEntry(BaseModel):
    """Capacidades de un modelo en la fuente, ya traducidas.

    `kind` es `None` cuando las modalidades no encajan en `ModelKind`. Un
    embedding de models.dev declara salida de texto, igual que un chat: no se
    adivina por el nombre.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    model_id: str
    context_window: int | None = None
    max_output_tokens: int | None = None
    kind: ModelKind | None = None
    reasoning: bool | None = None
    structured_output: bool | None = None


class ModelCatalog(Protocol):
    """Sugerencias de un `base_url` de proveedor.

    `suggestions` devuelve lista vacía si la fuente falló o si ese `base_url`
    no está. `knows` separa los dos casos cuando la lectura sí llegó: un
    proveedor conocido sin ese modelo no es lo mismo que una URL ajena.
    """

    source: str
    read_at: datetime | None

    def suggestions(self, base_url: str) -> list[CatalogEntry]: ...

    def knows(self, base_url: str) -> bool: ...
