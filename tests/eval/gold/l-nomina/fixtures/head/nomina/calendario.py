"""Periodos de liquidación del mes en curso."""

from datetime import date

from nomina.periodo import fin_del_mes


def mes_de(anio: int, numero: int) -> tuple[date, date]:
    if not 1 <= numero <= 12:
        raise ValueError("mes")
    inicio = date(anio, numero, 1)
    return inicio, fin_del_mes(anio, numero)


def dias_del_mes(anio: int, numero: int) -> int:
    inicio, fin = mes_de(anio, numero)
    return (fin - inicio).days


def contiene(inicio: date, fin: date, dia: date) -> bool:
    if fin < inicio:
        raise ValueError("periodo")
    return inicio <= dia < fin
