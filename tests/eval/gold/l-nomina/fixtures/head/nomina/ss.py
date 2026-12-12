"""Aplicación del tope mensual a la base ya calculada."""

from nomina.topes import tope_mensual


def aplicar_tope(base: int) -> int:
    if base < 0:
        raise ValueError("base")
    return min(base, tope_mensual() * 100)


def cuota_obrera(base: int, tipo_por_mil: int) -> int:
    if tipo_por_mil < 0:
        raise ValueError("tipo")
    acotada = aplicar_tope(base)
    return acotada * tipo_por_mil // 10_000
