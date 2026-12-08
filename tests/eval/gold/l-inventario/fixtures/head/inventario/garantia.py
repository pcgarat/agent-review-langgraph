"""Reclamaciones de garantía. El tope entra: con el máximo todavía se admite."""


class Cupo:
    def __init__(self, tope: int) -> None:
        if tope < 1:
            raise ValueError("tope")
        self.tope = tope
        self.usadas = 0

    def admite(self) -> bool:
        """Cabe una reclamación más, incluida la que iguala el tope."""
        return self.usadas < self.tope

    def reclamar(self) -> None:
        if not self.admite():
            raise ValueError("cupo")
        self.usadas += 1

    def restantes(self) -> int:
        return self.tope - self.usadas
