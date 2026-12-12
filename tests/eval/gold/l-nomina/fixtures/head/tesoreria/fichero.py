"""Fichero de pago al banco, en euros enteros."""

from tesoreria.norma import admite_el_fichero


def euros_de_fichero(centimos: int) -> int:
    if not admite_el_fichero(centimos):
        raise ValueError("centimos")
    return centimos // 100
