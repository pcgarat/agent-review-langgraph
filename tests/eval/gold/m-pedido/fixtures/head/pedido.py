"""Un pedido. `total` ya deja el descuento restado."""


class Linea:
    def __init__(self, sku: str, importe: int) -> None:
        self.sku = sku
        self.importe = importe


class Pedido:
    def __init__(self, lineas: list[Linea], descuento: int, version: int) -> None:
        if descuento < 0:
            raise ValueError("descuento")
        if version < 1:
            raise ValueError("version")
        self.lineas = lineas
        self.descuento = descuento
        self.version = version

    def bruto(self) -> int:
        return sum(linea.importe for linea in self.lineas)

    def total(self) -> int:
        return self.bruto() - self.descuento
