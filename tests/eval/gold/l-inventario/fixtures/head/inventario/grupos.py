"""Totales por clave canónica."""

from inventario.modelo import canon


def totales(lotes) -> dict[str, int]:
    grupos: dict[str, int] = {}
    for lote in lotes:
        clave = canon(lote.sku)
        grupos[clave] = grupos.get(clave, 0) + lote.disponible
    return grupos
