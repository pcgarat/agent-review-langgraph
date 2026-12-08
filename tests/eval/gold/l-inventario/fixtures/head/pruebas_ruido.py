"""Comprobaciones del conteo auxiliar. No es la suite del producto."""

from inventario.ruido import numero_de_elementos_del_lote


def comprobacion_vacia() -> None:
    if numero_de_elementos_del_lote([]) != 0:
        raise AssertionError("vacio")


def comprobacion_dos() -> None:
    if numero_de_elementos_del_lote(["a", "b"]) != 2:
        raise AssertionError("dos")
