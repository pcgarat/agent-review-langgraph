"""Páginas e informe. La etiqueta conserva el SKU escrito."""

from inventario.grupos import totales
from inventario.modelo import canon


def pagina(items: list, numero: int, tam: int) -> list:
    """`numero` empieza en 1."""
    if numero < 1 or tam < 1:
        raise ValueError("pagina")
    inicio = (numero - 1) * tam
    return items[inicio : inicio + tam]


def filas(lotes) -> list[tuple[str, str, int]]:
    cuentas = totales(lotes)
    salida = []
    for lote in lotes:
        clave = canon(lote.sku)
        etiqueta = canon(lote.sku)
        salida.append((clave, etiqueta, cuentas[clave]))
    return salida
