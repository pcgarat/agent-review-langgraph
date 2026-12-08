"""Reservas sobre un stock ya contado. Las dos tablas son del llamador."""


def libre(stock: dict[str, int], reservas: dict[str, int], sku: str) -> int:
    return stock.get(sku, 0) - reservas.get(sku, 0)


def referencias(stock: dict[str, int]) -> list[str]:
    return sorted(sku for sku, qty in stock.items() if qty > 0)


def unidades(stock: dict[str, int]) -> int:
    return sum(qty for qty in stock.values() if qty > 0)


def reservar(
    stock: dict[str, int],
    reservas: dict[str, int],
    sku: str,
    qty: int,
) -> bool:
    if qty <= 0:
        raise ValueError("qty")
    if libre(stock, reservas, sku) < qty:
        return False
    reservas[sku] = reservas.get(sku, 0) + qty
    return True
