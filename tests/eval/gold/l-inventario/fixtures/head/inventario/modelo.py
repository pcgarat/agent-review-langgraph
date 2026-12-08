"""Lotes. `canon` es la clave de agrupación, no el texto que se muestra."""

from dataclasses import dataclass, field
from datetime import date


def canon(sku: str) -> str:
    return sku.strip().lower()


@dataclass
class Lote:
    sku: str
    disponible: int
    caduca: date
    movimientos: list[int] = field(default_factory=list)

    def clave(self) -> str:
        return canon(self.sku)
