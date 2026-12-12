"""Devengo que ya existía. La paga extra no entra aquí."""


def devengado_sin_paga(salario: int, paga_extra_cobrada: int) -> int:
    """La paga extra cobrada no forma parte de este importe y sí cotiza."""
    if salario < 0 or paga_extra_cobrada < 0:
        raise ValueError("importe")
    return salario
