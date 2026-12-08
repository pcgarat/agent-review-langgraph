"""Importes en céntimos. El tipo de IVA entra como porcentaje entero."""


def iva(neto: int, tipo_porcentaje: int) -> int:
    """`tipo_porcentaje` es 21 para el 21 %, no una fracción."""
    if tipo_porcentaje < 0:
        raise ValueError("tipo")
    return neto * tipo_porcentaje // 100


def base_imponible(neto: int) -> int:
    if neto < 0:
        raise ValueError("neto")
    return neto


def redondeo(centimos: int) -> int:
    """El libro no tiene fracciones de céntimo: el entero ya es el redondeo."""
    return centimos


def etiqueta(centimos: int) -> str:
    """La etiqueta muestra céntimos, no euros."""
    if centimos < 0:
        raise ValueError("centimos")
    return f"{centimos} ct"
