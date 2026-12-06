"""Sesión con rol del panel (iniciativa 019, sustituida en la entrada por la 043).

Cancelar es una acción con consecuencias. El bearer de servicio de la API autoriza a
un servicio, no identifica a una persona, así que el panel usa una cabecera propia,
`X-Panel-Session`; **no** reutiliza `REVIEWS_DECISION_TOKEN`.

La cabecera o la cookie llevan el id de una fila de `panel_sessions`, no una
contraseña ni un secreto del entorno. El nombre y el rol salen de esa cuenta.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, cast
from urllib.parse import urlsplit

from fastapi import Cookie, Depends, Header, HTTPException, Request, Response, status
from pydantic import BaseModel

from agent_review.settings import Settings
from agent_review.web.accounts import SESSION_MAX_AGE_S, Accounts

# Nombre de la cookie que lleva la sesión en el navegador. Los endpoints JSON
# aceptan las dos vías (cabecera y cookie) porque `curl` y los tests mandan cabecera
# y una navegación normal, solo cookie.
SESSION_COOKIE = "panel_session"
# Valores de `Sec-Fetch-Site` que no delatan una petición cruzada: el propio origen,
# o una acción directa del usuario (barra de direcciones, marcador).
_SAME_SITE_FETCH = {"same-origin", "none"}


class Role(StrEnum):
    """Qué puede hacer una sesión del panel: mirar (`lector`) o mandar (`operador`)."""

    LECTOR = "lector"
    OPERADOR = "operador"


class Session(BaseModel):
    """Identidad autenticada del panel: quién es y qué rol tiene."""

    user: str
    role: Role

    def can_command(self) -> bool:
        return self.role is Role.OPERADOR


def accounts_of(request: Request) -> Accounts:
    """Almacén de cuentas del proceso. Sin él no hay sesión: no se relaja."""
    store = getattr(request.app.state, "accounts", None)
    if store is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Falta la sesion del panel")
    return cast(Accounts, store)


def require_session(
    request: Request,
    x_panel_session: str | None = Header(default=None),
    panel_session: str | None = Cookie(default=None),
) -> Session:
    """Dependencia FastAPI: exige y valida la sesión del panel.

    Acepta la cabecera `X-Panel-Session` (CLI, `curl`, tests) o la cookie
    `panel_session` (navegador: una navegación normal no puede mandar cabeceras).
    El id se resuelve contra `panel_sessions`. Caducada o desconocida, `401`.
    """
    token = (x_panel_session or panel_session or "").strip()
    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Falta la sesion del panel")
    user = accounts_of(request).resolve(token)
    if user is None or user.role not in {item.value for item in Role}:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sesion del panel invalida")
    return Session(user=user.username, role=Role(user.role))


def cookie_secure(settings: Settings) -> bool:
    """`Secure` cuando el panel se sirve por HTTPS.

    Se mira `PANEL_PUBLIC_URL` y no el esquema de la petición: detrás de un proxy
    TLS el `web` ve `http` y marcaría la cookie como insegura, con lo que el
    navegador la aceptaría y el despliegue creería estar protegido.
    """
    return settings.panel_public_url.strip().lower().startswith("https://")


def set_session_cookie(response: Response, settings: Settings, session_id: str) -> None:
    """Deja la cookie de sesión en la respuesta.

    `HttpOnly` para que el JavaScript del panel no pueda leerla (el rol se
    pregunta por `GET /api/session`), `SameSite=Lax` porque el panel no se embebe
    en otro sitio, y `Secure` si el despliegue es HTTPS. Caduca a los 7 días,
    igual que la fila.
    """
    response.set_cookie(
        SESSION_COOKIE,
        session_id,
        httponly=True,
        samesite="lax",
        secure=cookie_secure(settings),
        path="/",
        max_age=SESSION_MAX_AGE_S,
    )


def clear_session_cookie(response: Response, settings: Settings) -> None:
    """Retira la cookie con las mismas marcas con las que se dejó.

    Sin `Secure` y `SameSite`, el navegador conserva la cookie que sí se marcó
    `Secure` y el cierre de sesión no sale del cliente.
    """
    response.delete_cookie(
        SESSION_COOKIE,
        path="/",
        secure=cookie_secure(settings),
        httponly=True,
        samesite="lax",
    )


def session_payload(session: Session) -> dict[str, str]:
    """Lo que la SPA necesita para saber quién es y qué puede.

    Nunca lleva la contraseña ni el id de sesión: es la identidad, no la credencial.
    """
    return {"user": session.user, "role": session.role.value}


def require_operador(session: Annotated[Session, Depends(require_session)]) -> Session:
    """Dependencia FastAPI de los comandos: rechaza al rol `lector` con `403`."""
    if not session.can_command():
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            f"El rol {session.role.value} no puede ejecutar comandos",
        )
    return session


def require_command_session(
    request: Request,
    session: Annotated[Session, Depends(require_operador)],
) -> Session:
    """Dependencia FastAPI de los comandos: `require_operador` + defensa CSRF.

    La cookie `panel_session` la manda el navegador **solo**, también en un `POST`
    que dispare otra web (un formulario autoenviado); sin esta guarda, visitar esa
    web bastaría para cancelar o reanudar una review. Con la cabecera
    `X-Panel-Session` no hay riesgo (otro origen no puede ponerla sin un *preflight*
    de CORS, que el panel no concede), así que solo se endurece la vía de la cookie:

    - `Content-Type: application/json`, que un formulario no puede mandar y que un
      `fetch` de otro origen solo manda tras un *preflight* que falla;
    - `Origin` (si viene) del mismo host, y `Sec-Fetch-Site` (si viene) del mismo
      origen. Es lo que ya hace la UI (`fetch` con `credentials: "same-origin"`).

    Se compara el host y no el esquema: detrás de un proxy TLS el panel ve `http`.
    """
    if request.headers.get("x-panel-session") is not None:
        return session
    content_type = request.headers.get("content-type", "")
    if content_type.split(";", 1)[0].strip().lower() != "application/json":
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Un comando por cookie debe enviarse como JSON"
        )
    fetch_site = request.headers.get("sec-fetch-site")
    if fetch_site is not None and fetch_site.lower() not in _SAME_SITE_FETCH:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Comando desde otro origen")
    origin = request.headers.get("origin")
    if origin is not None and urlsplit(origin).netloc != request.headers.get("host", ""):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Comando desde otro origen")
    return session
