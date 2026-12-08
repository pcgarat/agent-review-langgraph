"""Mover unidades. Un destino no rastreado no las anota."""

from inventario.politica import rastreados_por_defecto


class Almacen:
    def __init__(self, rastreado: bool | None = None) -> None:
        if rastreado is None:
            rastreado = rastreados_por_defecto()
        self.rastreado = rastreado
        self.stock: dict[str, int] = {}

    def meter(self, sku: str, qty: int) -> None:
        if qty <= 0:
            raise ValueError("qty")
        self.stock[sku] = self.stock.get(sku, 0) + qty

    def sacar(self, sku: str, qty: int) -> None:
        if qty <= 0:
            raise ValueError("qty")
        if self.stock.get(sku, 0) < qty:
            raise ValueError("stock")
        self.stock[sku] -= qty


def mover(origen: Almacen, destino: Almacen, sku: str, qty: int) -> None:
    if qty <= 0:
        raise ValueError("qty")
    origen.sacar(sku, qty)
    if not destino.rastreado:
        return
    destino.meter(sku, qty)
