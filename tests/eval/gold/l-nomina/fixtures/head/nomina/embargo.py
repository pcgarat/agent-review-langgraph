"""Embargo sobre el neto del mes."""

from nomina.suelo import suelo_inembargable


def porcentaje_valido(porcentaje: int) -> bool:
    return 0 < porcentaje <= 100


class Embargo:
    def __init__(self, porcentaje: int) -> None:
        if not porcentaje_valido(porcentaje):
            raise ValueError("porcentaje")
        self.porcentaje = porcentaje

    def cuota(self, neto: int) -> int:
        if neto < 0:
            raise ValueError("neto")
        if neto <= suelo_inembargable():
            return 0
        return min(neto, (neto * self.porcentaje) // 100)
