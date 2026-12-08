"""Ficha de proveedor. El código se guarda en mayúsculas y sin espacios."""


def codigo(texto: str) -> str:
    limpio = "".join(texto.split()).upper()
    if not limpio or not limpio.isalnum():
        raise ValueError("codigo")
    return limpio


class Ficha:
    def __init__(self, bruto: str, nombre: str, activo: bool = True) -> None:
        if not nombre.strip():
            raise ValueError("nombre")
        self.codigo = codigo(bruto)
        self.nombre = nombre.strip()
        self.activo = activo

    def visible(self) -> bool:
        return self.activo


def activos(fichas: list[Ficha]) -> list[Ficha]:
    return [ficha for ficha in fichas if ficha.visible()]


def por_codigo(fichas: list[Ficha], bruto: str) -> Ficha | None:
    clave = codigo(bruto)
    for ficha in fichas:
        if ficha.codigo == clave:
            return ficha
    return None
