"""Intervalos de días [inicio, fin): el fin no entra."""


def ancho(inicio: int, fin: int) -> int:
    if fin < inicio:
        raise ValueError("fin")
    return fin - inicio


def contiene(inicio: int, fin: int, punto: int) -> bool:
    return inicio <= punto < fin


def solapan(a_ini: int, a_fin: int, b_ini: int, b_fin: int) -> bool:
    return a_ini <= b_fin and b_ini <= a_fin
