"""Media de la jornada registrada, en minutos."""


def media_de_jornada(minutos: list[int]) -> int:
    """La media entera trunca. No compensa el resto en otro día."""
    if not minutos:
        raise ValueError("vacio")
    for valor in minutos:
        if valor < 0:
            raise ValueError("minutos")
    return sum(minutos) // len(minutos)
