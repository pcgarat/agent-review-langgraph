"""El almacén rechaza un pedido que no encadena la versión anterior."""


class Conflicto(Exception):
    pass


class PedidoGuardado:
    def __init__(self, version: int, total: int) -> None:
        self.version = version
        self.total = total


class Repo:
    def __init__(self) -> None:
        self._pedidos: dict[str, PedidoGuardado] = {}

    def leer(self, pedido_id: str) -> PedidoGuardado | None:
        return self._pedidos.get(pedido_id)

    def guardar(self, pedido_id: str, version: int, total: int) -> None:
        previo = self._pedidos.get(pedido_id)
        if previo is not None and previo.version != version - 1:
            raise Conflicto
        self._pedidos[pedido_id] = PedidoGuardado(version, total)
