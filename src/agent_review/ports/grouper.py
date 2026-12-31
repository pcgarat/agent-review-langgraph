from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from agent_review.domain.models import Finding


@dataclass(frozen=True)
class Grouping:
    """Qué hallazgos parecen el mismo defecto, y lo que costó preguntarlo.

    `groups` lleva posiciones de la lista recibida. Vacío si no hay repetidos o si el
    agrupador falló: quien llama se queda con la cercanía (096 D11).
    """

    groups: tuple[tuple[int, ...], ...] = ()
    tokens: int = 0
    cached: int | None = None
    # Pasadas que no dieron grupos por un fallo, una respuesta que no se entiende o falta
    # de saldo. La review sigue; una grabación completa no vale (096 D11).
    failed: int = 0


@runtime_checkable
class GrouperPort(Protocol):
    """Propone repetidos que la cercanía no ve: lejos o en otro fichero (096 D8).

    Solo propone. Fundir lo decide el verificador (096 D9).
    """

    def group(self, findings: Sequence[Finding], *, review_key: str = "") -> Grouping: ...
