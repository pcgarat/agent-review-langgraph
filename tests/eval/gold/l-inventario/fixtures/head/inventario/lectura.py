"""Instantánea para leer sin compartir la tabla del almacén."""


def foto(stock: dict[str, int]) -> dict[str, int]:
    """Copia. Quien la lee no comparte estado, así que no hay cerrojo."""
    return dict(stock)
