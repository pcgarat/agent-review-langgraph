"""Coste de envío en céntimos, a partir de la zona y del peso en gramos."""

ZONAS = frozenset({"local", "peninsula", "isla"})
FRANQUICIA = 5000


def zona_valida(zona: str) -> str:
    if zona not in ZONAS:
        raise ValueError("zona")
    return zona


def tramo(gramos: int) -> int:
    """Tramo de 500 g. El peso 0 no se envía."""
    if gramos <= 0:
        raise ValueError("gramos")
    return (gramos + 499) // 500


def tarifa(zona: str, gramos: int) -> int:
    zona_valida(zona)
    tramos = tramo(gramos)
    base = {"local": 200, "peninsula": 350, "isla": 700}[zona]
    extra = {"local": 40, "peninsula": 80, "isla": 150}[zona]
    return base + extra * (tramos - 1)


def con_franquicia(zona: str, gramos: int, pedido_centimos: int) -> int:
    if pedido_centimos < 0:
        raise ValueError("pedido")
    if zona == "local" and pedido_centimos >= FRANQUICIA:
        return 0
    return tarifa(zona, gramos)


def plazo_dias(zona: str) -> int:
    """Días laborables prometidos. La isla no comparte el plazo de península."""
    zona_valida(zona)
    return {"local": 1, "peninsula": 3, "isla": 7}[zona]


def cabe_en_bulto(gramos: int, capacidad: int) -> bool:
    if capacidad <= 0:
        raise ValueError("capacidad")
    return 0 < gramos <= capacidad
