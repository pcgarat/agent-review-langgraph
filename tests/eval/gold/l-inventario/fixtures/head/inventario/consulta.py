"""Consultas de lectura sobre lotes ya dados de alta."""

from datetime import date

from inventario.modelo import Lote, canon


def sirve(lote: Lote, hoy: date) -> bool:
    """El día de caducidad incluido: ese día todavía se sirve."""
    return hoy <= lote.caduca


def por_sku(lotes: list[Lote], sku: str) -> list[Lote]:
    clave = canon(sku)
    return [lote for lote in lotes if lote.clave() == clave]


def disponibles(lotes: list[Lote]) -> int:
    return sum(lote.disponible for lote in lotes if lote.disponible > 0)


def proximos(lotes: list[Lote], hoy: date, dias: int) -> list[Lote]:
    if dias < 0:
        raise ValueError("dias")
    limite = hoy.toordinal() + dias
    return [lote for lote in lotes if lote.caduca.toordinal() <= limite and sirve(lote, hoy)]
