"""Cierre de un periodo. El fin no se ha redefinido."""

from datetime import date


def fin_del_mes(anio: int, numero: int) -> date:
    """fin es el primer día que ya no pertenece al periodo."""
    if not 1 <= numero <= 12:
        raise ValueError("mes")
    if numero == 12:
        return date(anio + 1, 1, 1)
    return date(anio, numero + 1, 1)
