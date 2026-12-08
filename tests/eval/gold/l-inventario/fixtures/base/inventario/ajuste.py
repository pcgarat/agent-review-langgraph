"""Ajustes. Un delta 0 deja el asiento de un recuento que cuadra."""

from inventario.modelo import Lote


def politica_cero() -> str:
    return "un delta 0 deja el asiento del recuento que cuadra"


def cabe(lote: Lote, delta: int) -> bool:
    return delta >= 0 or lote.disponible + delta >= 0


def ajustar(lote: Lote, delta: int) -> None:
    if not cabe(lote, delta):
        raise ValueError("stock")
    lote.disponible += delta
    if delta != 0:
        lote.movimientos.append(delta)
