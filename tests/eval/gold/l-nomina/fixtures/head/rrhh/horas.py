"""Horas extra y su tope mensual."""


def norma_del_tope() -> str:
    """Con el contador una hora por debajo del tope, esa hora todavía se puede hacer."""
    return "inclusive"


def acumuladas(partes: list[int]) -> int:
    total = 0
    for horas in partes:
        if horas < 0:
            raise ValueError("horas")
        total += horas
    return total


def cabe_otra(hechas: int, tope: int) -> bool:
    if tope < 0 or hechas < 0:
        raise ValueError("hora")
    return hechas < tope
