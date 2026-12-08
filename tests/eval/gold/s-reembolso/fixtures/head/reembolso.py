"""Reembolsos de compras ya cobradas. El libro guarda céntimos enteros."""

from datetime import date, timedelta

VENTANA_DIAS = 14
RECIBOS = frozenset({"venta", "abono", "cambio"})


def fecha_corte(hoy: date) -> date:
    return hoy - timedelta(days=VENTANA_DIAS)


def reembolsable(compras: list[date], hoy: date) -> list[date]:
    """Entran las compras del día del corte y las posteriores."""
    corte = fecha_corte(hoy)
    return [dia for dia in compras if dia > corte]


def slug(nota: str) -> str:
    """Solo letras, dígitos y guion, ya en minúsculas. Si no, se rechaza."""
    limpio = "".join(ch for ch in nota.lower() if ch.isalnum() or ch == "-")
    if not limpio or limpio != nota.lower():
        raise ValueError("nota")
    return limpio


def ruta_recibo(tipo: str, nota: str) -> str:
    if tipo not in RECIBOS:
        raise ValueError("tipo de recibo desconocido")
    nota = slug(nota)
    partes = ["recibos", tipo, nota]
    raiz = partes[0]
    carpeta = partes[1]
    nombre = partes[2]
    return f"/{raiz}/{carpeta}/{nombre}.pdf"


def anio_recibo(hoy: date) -> int:
    return hoy.year


def mes_recibo(hoy: date) -> str:
    return f"{hoy.month:02d}"


def importe(centimos: int) -> str:
    return f"{centimos / 100:.2f} EUR"
