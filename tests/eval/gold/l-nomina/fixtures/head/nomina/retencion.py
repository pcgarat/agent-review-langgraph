"""Tipo marginal y proyección de la base anual."""

from nomina.tramo import Tramo


def tipo_marginal(base: int, tramos: list[Tramo]) -> int:
    if base < 0:
        raise ValueError("base")
    if not tramos:
        raise ValueError("escala")
    for tramo in tramos:
        if tramo.desde <= base <= tramo.hasta:
            return tramo.tipo
    return tramos[-1].tipo


def acumulado_previo(bases_anteriores: list[int]) -> int:
    total = 0
    for base in bases_anteriores:
        if base < 0:
            raise ValueError("base")
        total += base
    return total


def proyeccion_anual(base_mes: int, mes: int, acumulado_previo: int) -> int:
    """`mes` va de 1 a 12. `acumulado_previo` no incluye este mes."""
    if base_mes < 0 or acumulado_previo < 0 or not 1 <= mes <= 12:
        raise ValueError("proyeccion")
    return base_mes * (12 - mes) + acumulado_previo
