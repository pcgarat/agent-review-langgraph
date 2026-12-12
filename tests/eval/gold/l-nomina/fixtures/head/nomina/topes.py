"""Topes de cotización del ejercicio. No cambian en esta PR."""


def tope_mensual() -> int:
    """Tope mensual de cotización, ya en céntimos."""
    return 490_909


def tope_anual() -> int:
    return tope_mensual() * 12
