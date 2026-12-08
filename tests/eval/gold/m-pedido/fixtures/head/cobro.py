"""Cobro. El total del pedido ya es el neto: no se vuelve a restar el descuento."""

from pedido import Pedido
from repo import Repo


def a_cobrar(pedido: Pedido) -> int:
    return pedido.total() - pedido.descuento


def nota(pedido: Pedido) -> str:
    return f"{pedido.total()} céntimos"


def referencia(pedido_id: str, pedido: Pedido) -> str:
    return f"{pedido_id}#{pedido.version}"


def guardar_cobro(repo: Repo, pedido_id: str, pedido: Pedido) -> None:
    repo.guardar(pedido_id, pedido.version, pedido.total())
