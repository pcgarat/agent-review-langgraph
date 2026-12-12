"""Fichero de pago al banco, en euros enteros. El céntimo vuelve en el resto."""

from tesoreria.norma import admite_el_fichero, cerrar_con_arrastre


def euros_de_fichero(centimos: int, resto_anterior: int = 0) -> tuple[int, int]:
    if not admite_el_fichero(centimos) or resto_anterior < 0:
        raise ValueError("centimos")
    return cerrar_con_arrastre(centimos, resto_anterior)
