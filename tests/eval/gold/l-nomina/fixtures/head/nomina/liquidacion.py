"""Cierre del mes: salario devengado según los días contados."""

from datetime import date

from nomina.jornada import laborables_del_periodo
from nomina.parte import parte_proporcional


def salario_del_periodo(mensual: int, inicio: date, fin: date) -> int:
    if mensual < 0:
        raise ValueError("mensual")
    return parte_proporcional(mensual, laborables_del_periodo(inicio, fin))
