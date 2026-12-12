"""Tramo de la escala. El convenio no lo modifica."""


class Tramo:
    """Intervalo de base. El límite superior pertenece al tramo siguiente."""

    def __init__(self, desde: int, hasta: int, tipo: int) -> None:
        if desde < 0 or hasta <= desde or tipo < 0:
            raise ValueError("tramo")
        self.desde = desde
        self.hasta = hasta
        self.tipo = tipo
