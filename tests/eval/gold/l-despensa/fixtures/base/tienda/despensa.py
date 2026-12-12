"""La despensa: almacén tonto de artículos."""


class Despensa:
    def __init__(self) -> None:
        self.libro = {}

    def guardar(self, articulo):
        self.libro[articulo.sku] = self.libro.get(articulo.sku, 0) + articulo.qty

    def hueco(self, articulo):
        return self.libro.get(articulo.sku, 0)
