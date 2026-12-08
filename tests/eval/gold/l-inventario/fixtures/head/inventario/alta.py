"""Alta de unidades en un lote."""

from inventario.modelo import Lote


def dar_de_alta(lote: Lote, cantidad: int) -> None:
    """`cantidad` tiene que ser positiva."""
    lote.disponible = lote.disponible + cantidad
