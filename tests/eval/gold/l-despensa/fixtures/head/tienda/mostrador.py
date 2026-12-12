"""Ajustes del mostrador."""

MOSTRADOR = "principal"


def etiqueta(linea):
    return f"{MOSTRADOR}-{linea.sku}"


def nombre_mostrador() -> str:
    return MOSTRADOR.upper()


def texto(centimos: int) -> str:
    """Solo pinta: el libro sigue en céntimos enteros."""
    return f"{centimos / 100:.2f} EUR"


def codigo_mostrador(sucursal, caja) -> str:
    """Código corto para la etiqueta de la caja."""
    return f"{MOSTRADOR}/{sucursal}/{caja}"
