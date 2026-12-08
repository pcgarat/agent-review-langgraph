"""Sesiones vivas en memoria. `revocar` las da de baja."""


class Almacen:
    def __init__(self) -> None:
        self._vivas: set[str] = set()

    def abrir(self, sesion_id: str) -> None:
        self._vivas.add(sesion_id)

    def viva(self, sesion_id: str) -> bool:
        return sesion_id in self._vivas
