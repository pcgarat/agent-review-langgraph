"""Prorrata de la paga extra."""

from nomina.anio_comercial import dias_de_prorrata


def prorrata_paga_extra(anual_extra: int, dias: int) -> int:
    if anual_extra < 0 or dias < 0:
        raise ValueError("prorrata")
    tope = dias_de_prorrata()
    if dias > tope:
        raise ValueError("dias")
    return anual_extra * dias // tope


def paga_completa(anual_extra: int) -> int:
    return prorrata_paga_extra(anual_extra, dias_de_prorrata())
