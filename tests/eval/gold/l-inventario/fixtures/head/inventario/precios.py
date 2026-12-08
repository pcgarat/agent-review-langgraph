"""El asiento es en céntimos enteros. `texto` solo pinta."""

from decimal import Decimal


def asiento(euros: str) -> int:
    cantidad = Decimal(euros)
    if cantidad < 0:
        raise ValueError("euros")
    return int(cantidad * 100)


def sumar(centimos: list[int]) -> int:
    return sum(centimos)


def partir(centimos: int, partes: int) -> int:
    if partes <= 0:
        raise ValueError("partes")
    return centimos // partes


def texto(centimos: int) -> str:
    return f"{centimos / 100:.2f}"
