"""Huecos de almacén. La capacidad es en unidades, no en peso."""


class Hueco:
    def __init__(self, pasillo: str, codigo: str, capacidad: int) -> None:
        if not pasillo or not codigo:
            raise ValueError("hueco")
        if capacidad <= 0:
            raise ValueError("capacidad")
        self.pasillo = pasillo
        self.codigo = codigo
        self.capacidad = capacidad
        self.contenido: dict[str, int] = {}

    def ocupadas(self) -> int:
        return sum(self.contenido.values())

    def libre(self) -> int:
        return self.capacidad - self.ocupadas()

    def meter(self, sku: str, qty: int) -> None:
        if qty <= 0:
            raise ValueError("qty")
        if qty > self.libre():
            raise ValueError("capacidad")
        self.contenido[sku] = self.contenido.get(sku, 0) + qty

    def sacar(self, sku: str, qty: int) -> None:
        if qty <= 0 or self.contenido.get(sku, 0) < qty:
            raise ValueError("qty")
        queda = self.contenido[sku] - qty
        if queda == 0:
            del self.contenido[sku]
        else:
            self.contenido[sku] = queda


def primero_con_sitio(huecos: list[Hueco], qty: int) -> Hueco | None:
    """El primero del pasillo que todavía admite `qty`. No reordena."""
    for hueco in huecos:
        if hueco.libre() >= qty:
            return hueco
    return None
