"""Ajustes del mostrador."""

MOSTRADOR = "principal"


def etiqueta(linea):
    return f"{MOSTRADOR}-{linea.sku}"


def nombre_mostrador() -> str:
    return MOSTRADOR
