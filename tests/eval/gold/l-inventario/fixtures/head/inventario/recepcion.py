"""Albarán de entrada. No toca el stock: solo deja constancia de lo recibido."""

from inventario.modelo import canon


class LineaRecepcion:
    def __init__(self, sku: str, cantidad: int) -> None:
        if cantidad <= 0:
            raise ValueError("cantidad")
        self.sku = canon(sku)
        self.cantidad = cantidad


class Albaran:
    def __init__(self, proveedor: str, lineas: list[LineaRecepcion]) -> None:
        if not proveedor.strip():
            raise ValueError("proveedor")
        if not lineas:
            raise ValueError("lineas")
        self.proveedor = proveedor.strip()
        self.lineas = list(lineas)

    def unidades(self) -> int:
        return sum(linea.cantidad for linea in self.lineas)

    def skus(self) -> list[str]:
        return sorted({linea.sku for linea in self.lineas})


def fusionar(albaranes: list[Albaran]) -> dict[str, int]:
    """Suma cantidades por SKU canónico. No decide dónde se guardan."""
    totales: dict[str, int] = {}
    for albaran in albaranes:
        for linea in albaran.lineas:
            totales[linea.sku] = totales.get(linea.sku, 0) + linea.cantidad
    return totales
