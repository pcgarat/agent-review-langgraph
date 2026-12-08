"""Al cerrar la petición se rota el CSRF y se tira su cookie."""


class Middleware:
    def __init__(self) -> None:
        self.csrf = "inicial"

    def cerrar_sesion(self, respuesta) -> None:
        self.csrf = "rotado"
        respuesta.borrar_cookie("csrf")
