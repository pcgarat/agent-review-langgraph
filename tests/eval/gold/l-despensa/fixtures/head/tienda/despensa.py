"""La despensa: almacén tonto de artículos.

No valida nada: quién decide qué entra es el pedido que la usa.
"""


class Despensa:
    def __init__(self) -> None:
        self.libro = {}

    def guardar(self, articulo):
        self.libro[articulo.sku] = self.libro.get(articulo.sku, 0) + articulo.qty

    def hueco(self, articulo):
        return self.libro.get(articulo.sku, 0)

    def retirar(self, articulo):
        self.libro[articulo.sku] = self.libro.get(articulo.sku, 0) - articulo.qty

    def caducados(self, hoy):
        return [sku for sku, qty in self.libro.items() if qty <= 0]
