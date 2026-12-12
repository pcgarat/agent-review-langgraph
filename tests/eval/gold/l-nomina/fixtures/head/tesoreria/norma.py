"""Norma del fichero bancario. El céntimo ya tenía sitio."""


def admite_el_fichero(centimos: int) -> bool:
    return centimos >= 0


def cerrar_con_arrastre(neto: int, resto_anterior: int) -> tuple[int, int]:
    """El céntimo que no entra en el fichero se suma al neto del mes siguiente."""
    if neto < 0 or resto_anterior < 0:
        raise ValueError("neto")
    acumulado = neto + resto_anterior
    pagado = (acumulado // 100) * 100
    return pagado, acumulado - pagado
