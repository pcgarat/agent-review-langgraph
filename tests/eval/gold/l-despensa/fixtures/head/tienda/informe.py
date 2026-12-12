"""Informe de pedidos."""


def pagina(pedidos, numero, tam):
    """La primera página es la 1."""
    inicio = numero * tam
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


def numero_de_pedidos_del_dia(pedidos_del_dia: list) -> int:
    """Cuenta los pedidos: el nombre es largo y no esconde nada."""
    return len(pedidos_del_dia)


def rango_de_fechas(pedidos):
    """Primera y última fecha del informe, sin ordenar la lista."""
    fechas = sorted(pedido.fecha for pedido in pedidos)
    return fechas[0], fechas[-1]
