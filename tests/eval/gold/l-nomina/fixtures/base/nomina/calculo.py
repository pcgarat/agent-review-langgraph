"""Calculadora anterior. El salario del mes sale entero, sin conceptos."""


def salario_del_mes(mensual: int) -> int:
    if mensual < 0:
        raise ValueError("mensual")
    return mensual
