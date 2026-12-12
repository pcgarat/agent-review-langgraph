"""Días que cuentan para el devengo parcial."""

from datetime import date, timedelta


def laborables_del_periodo(inicio: date, fin: date) -> int:
    """Cuenta solo de lunes a viernes. `fin` no entra."""
    if fin < inicio:
        raise ValueError("periodo")
    total = 0
    dia = inicio
    while dia < fin:
        if dia.weekday() < 5:
            total += 1
        dia += timedelta(days=1)
    return total


def naturales_del_periodo(inicio: date, fin: date) -> int:
    if fin < inicio:
        raise ValueError("periodo")
    return (fin - inicio).days
