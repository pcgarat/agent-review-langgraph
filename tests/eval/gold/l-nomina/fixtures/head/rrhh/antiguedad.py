"""Orden de la plantilla por fecha de alta."""

from datetime import date


class Persona:
    def __init__(self, nombre: str, alta: date) -> None:
        self.nombre = nombre
        self.alta = alta


def por_antiguedad(personas: list[Persona]) -> list[Persona]:
    """El más antiguo va el primero."""
    return sorted(personas, key=lambda persona: persona.alta)
