"""Lista de picking. No descuenta stock: quien mueve es la transferencia."""

from inventario.modelo import canon


class PedidoLinea:
    def __init__(self, sku: str, qty: int) -> None:
        if qty <= 0:
            raise ValueError("qty")
        self.sku = canon(sku)
        self.qty = qty


class Picking:
    def __init__(self, pedido: str, lineas: list[PedidoLinea]) -> None:
        if not pedido or not lineas:
            raise ValueError("picking")
        self.pedido = pedido
        self.lineas = list(lineas)

    def unidades(self) -> int:
        return sum(linea.qty for linea in self.lineas)


def faltantes(pedido: list[PedidoLinea], hay: dict[str, int]) -> list[PedidoLinea]:
    """Líneas que el hueco no cubre. `hay` usa la clave canónica."""
    fuera = []
    for linea in pedido:
        if hay.get(linea.sku, 0) < linea.qty:
            fuera.append(linea)
    return fuera


def cubierto(pedido: list[PedidoLinea], hay: dict[str, int]) -> bool:
    return not faltantes(pedido, hay)
