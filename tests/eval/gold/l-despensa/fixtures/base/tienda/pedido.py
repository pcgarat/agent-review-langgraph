"""Cierre de un pedido contra la despensa."""

from dataclasses import dataclass, field

UMBRAL_ENVIO = 50
ENVIO = 4


@dataclass
class Linea:
    sku: str
    qty: int
    precio: int
    caduca: int


@dataclass
class Pedido:
    lineas: list = field(default_factory=list)
    descuento: int = 0
    estado: str = "abierto"

    @property
    def total(self):
        return sum(linea.precio * linea.qty for linea in self.lineas)


def envio(pedido):
    """Gratis a partir del umbral; por debajo, tarifa fija."""
    if pedido.total >= UMBRAL_ENVIO:
        return 0
    return ENVIO


def cerrar(pedido, despensa, hoy):
    """Aplica el descuento, valida cada línea y la retira."""
    if pedido.estado != "abierto":
        raise ValueError("ya cerrado")
    for linea in pedido.lineas:
        if linea.caduca <= hoy:
            continue
        if linea.qty > despensa.hueco(linea):
            raise ValueError("sin existencias")
        despensa.retirar(linea)
    pedido.estado = "cerrado"
    return pedido.total - pedido.descuento
