"""Parte proporcional que ya usaba la nómina anterior."""


def parte_proporcional(mensual: int, trabajados: int) -> int:
    """`trabajados` son días naturales del mes, sobre 30."""
    if mensual < 0 or trabajados < 0:
        raise ValueError("parte")
    return mensual * trabajados // 30
