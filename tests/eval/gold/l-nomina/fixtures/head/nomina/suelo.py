"""Suelo del embargo. Esta PR no lo toca."""

SMI_DIARIO = 4_000


def suelo_inembargable() -> int:
    """El porcentaje del embargo se aplica solo al exceso sobre este suelo."""
    return SMI_DIARIO * 30
