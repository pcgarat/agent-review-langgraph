"""Reintentos de un fallo transitorio, y lectura de un socket ajeno."""

import socket


class Temporal(Exception):
    pass


class Resultado:
    def __init__(self, ok: bool, error: BaseException | None = None) -> None:
        self.ok = ok
        self.error = error


def leer(sock: socket.socket, n: int) -> bytes:
    """El socket lo cierra quien lo abrió. Aquí solo se lee."""
    if n < 0:
        raise ValueError("n")
    datos = sock.recv(n)
    return datos


def ejecutar(op, intentos: int) -> Resultado:
    """Si todos los intentos fallan, el resultado no es ok."""
    ultimo: Temporal | None = None
    for _ in range(intentos):
        try:
            op()
            return Resultado(True)
        except Temporal as exc:
            ultimo = exc
    agotado = ultimo is not None
    return Resultado(agotado, ultimo)
