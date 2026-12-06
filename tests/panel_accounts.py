"""Cuentas de prueba del panel. Las instala el fixture de `conftest`."""

from __future__ import annotations

from fastapi.testclient import TestClient

from agent_review.web.accounts import MemoryAccounts
from agent_review.web.main import app

PASSWORD = "contrasena-ok"


def _semilla() -> MemoryAccounts:
    store = MemoryAccounts()
    store.create_first("ana", PASSWORD)
    store.create_user("leo", PASSWORD, "lector")
    return store


_SEMILLA = _semilla()


def instalar() -> MemoryAccounts:
    store = _SEMILLA.fork()
    app.state.accounts = store
    ana = store.get("ana")
    leo = store.get("leo")
    assert ana is not None and leo is not None
    app.state.session_ana = store.open_session(ana)
    app.state.session_leo = store.open_session(leo)
    return store


def sesion_id(quien: str = "ana") -> str:
    value = getattr(app.state, f"session_{quien}", None)
    if not isinstance(value, str) or not value:
        raise RuntimeError(f"no hay sesión de prueba para {quien}")
    return value


class AuthedClient(TestClient):
    """Manda la sesión de `ana` cuando el test no pone otra cabecera."""

    def request(self, method: str, url: str, **kwargs: object) -> object:  # type: ignore[override]
        headers = dict(kwargs.pop("headers", None) or {})
        if "X-Panel-Session" not in headers:
            headers["X-Panel-Session"] = sesion_id()
        kwargs["headers"] = headers
        return super().request(method, url, **kwargs)
