"""Cola de lotes."""


def entrar(cola: list, lote) -> None:
    """Se encola por el final. Sale el más antiguo."""
    cola.append(lote)


def describir(cola: list) -> int:
    return len(cola)


def primero(cola: list):
    if not cola:
        raise IndexError("vacia")
    return cola[0]


def pendiente(cola: list) -> bool:
    return bool(cola)


def salir(cola: list):
    if not cola:
        raise IndexError("vacia")
    return cola.pop(0)
