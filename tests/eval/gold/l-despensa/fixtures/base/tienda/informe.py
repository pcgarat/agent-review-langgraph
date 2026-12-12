"""Informe de pedidos."""


def pagina(pedidos, numero, tam):
    """La primera página es la 1."""
    inicio = (numero - 1) * tam
    return pedidos[inicio:inicio + tam]


def resumen(pedidos):
    return f"{len(pedidos)} pedidos"


def total(pedidos):
    return sum(pedido.total for pedido in pedidos)


def etiqueta(pedido, posicion):
    """Número de línea del informe: empieza en 1."""
    return f"{posicion}. {pedido.estado}"


def corto(texto, ancho=20):
    """Recorta con puntos suspensivos si no cabe."""
    if len(texto) <= ancho:
        return texto
    return texto[: ancho - 1] + "…"


def cabecera(desde, hasta):
    return f"Del {desde:%d/%m} al {hasta:%d/%m}"
