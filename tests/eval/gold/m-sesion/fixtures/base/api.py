"""Cookies de la petición. Cerrar la petición no es cerrar la sesión."""

from almacen import Almacen
from middleware import Middleware


class Respuesta:
    def __init__(self) -> None:
        self.cookies: dict[str, str] = {}

    def poner_cookie(self, nombre: str, valor: str) -> None:
        self.cookies[nombre] = valor

    def borrar_cookie(self, nombre: str) -> None:
        self.cookies.pop(nombre, None)


def entrar(respuesta: Respuesta, almacen: Almacen, sesion_id: str) -> None:
    almacen.abrir(sesion_id)
    respuesta.poner_cookie("sesion", sesion_id)


def renovar(respuesta: Respuesta, sesion_id: str) -> None:
    respuesta.poner_cookie("sesion", sesion_id)


def recordar(respuesta: Respuesta) -> bool:
    return "sesion" in respuesta.cookies


