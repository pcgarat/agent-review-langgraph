"""Sesión del panel por HTTP (043).

La cookie es el id de una fila, no la contraseña. El alta solo funciona con la
tabla vacía. Un nombre que no existe y una clave mala responden igual.
"""

from __future__ import annotations

import threading

import pytest
from fastapi.testclient import TestClient

from agent_review.settings import get_settings
from agent_review.web.accounts import AccountRejected, MemoryAccounts
from agent_review.web.auth import SESSION_COOKIE, cookie_secure
from agent_review.web.main import app

_CLAVE = "contrasena-nueva"


@pytest.fixture()
def vacio() -> TestClient:
    app.state.accounts = MemoryAccounts()
    return TestClient(app)


@pytest.fixture()
def cliente(vacio: TestClient) -> TestClient:
    alta = vacio.post("/api/setup", json={"username": "Ana", "password": _CLAVE})
    assert alta.status_code == 201
    vacio.cookies.clear()
    return vacio


def test_el_alta_vacia_entra_como_operador(vacio: TestClient) -> None:
    assert vacio.get("/api/setup").json() == {"required": True}
    response = vacio.post("/api/setup", json={"username": "Ana", "password": _CLAVE})

    assert response.status_code == 201
    assert response.json() == {"user": "ana", "role": "operador"}
    cookie = response.headers["set-cookie"]
    assert cookie.startswith(f"{SESSION_COOKIE}=")
    assert "HttpOnly" in cookie
    assert "Max-Age=" in cookie
    assert _CLAVE not in response.text
    assert _CLAVE not in cookie
    assert vacio.get("/api/session").status_code == 200


def test_un_segundo_alta_es_409(vacio: TestClient) -> None:
    assert vacio.post("/api/setup", json={"username": "ana", "password": _CLAVE}).status_code == 201
    otra = vacio.post("/api/setup", json={"username": "bob", "password": _CLAVE})
    assert otra.status_code == 409
    assert vacio.get("/api/setup").json() == {"required": False}


def test_dos_altas_concurrentes_dejan_una_fila() -> None:
    store = MemoryAccounts()
    codigos: list[int] = []
    barrera = threading.Barrier(2)

    def alta() -> None:
        barrera.wait()
        try:
            store.create_first("ana", _CLAVE)
            codigos.append(201)
        except AccountRejected as exc:
            codigos.append(exc.status_code)

    hilos = [threading.Thread(target=alta) for _ in range(2)]
    for hilo in hilos:
        hilo.start()
    for hilo in hilos:
        hilo.join()
    assert sorted(codigos) == [201, 409]


def test_el_nombre_o_la_clave_cortos_son_400(vacio: TestClient) -> None:
    corto = vacio.post("/api/setup", json={"username": "ab", "password": _CLAVE})
    assert corto.status_code == 400
    debil = vacio.post("/api/setup", json={"username": "ana", "password": "corta"})
    assert debil.status_code == 400


def test_entrar_deja_la_cookie_y_no_la_clave(cliente: TestClient) -> None:
    response = cliente.post("/api/session", json={"username": "ana", "password": _CLAVE})
    assert response.status_code == 200
    assert response.json() == {"user": "ana", "role": "operador"}
    assert _CLAVE not in response.text
    assert "samesite=lax" in response.headers["set-cookie"].lower()
    assert cliente.get("/api/session").status_code == 200


def test_nombre_inexistente_y_clave_mala_dicen_lo_mismo(cliente: TestClient) -> None:
    mala = cliente.post("/api/session", json={"username": "ana", "password": "no-es-la-clave"})
    nadie = cliente.post("/api/session", json={"username": "nadie", "password": _CLAVE})
    assert mala.status_code == nadie.status_code == 401
    assert mala.json() == nadie.json()
    assert "set-cookie" not in mala.headers


def test_sin_usuario_o_sin_clave_es_400(cliente: TestClient) -> None:
    assert cliente.post("/api/session", json={}).status_code == 400
    assert cliente.post("/api/session", json={"username": "ana"}).status_code == 400
    assert cliente.post("/api/session", json={"password": _CLAVE}).status_code == 400
    assert cliente.post("/api/session", content=b"no soy json").status_code == 400


def test_get_sin_sesion_es_401(cliente: TestClient) -> None:
    assert cliente.get("/api/session").status_code == 401


def test_delete_borra_la_fila(cliente: TestClient) -> None:
    cliente.post("/api/session", json={"username": "ana", "password": _CLAVE})
    cookie = cliente.cookies.get(SESSION_COOKIE)
    assert cookie
    assert cliente.delete("/api/session").status_code == 204
    assert cliente.get("/api/session").status_code == 401
    # La misma cookie, en otro cliente, tampoco vale: la fila ya no está.
    otro = TestClient(app)
    otro.cookies.set(SESSION_COOKIE, cookie)
    assert otro.get("/api/session").status_code == 401


def test_delete_sin_sesion_tambien_es_204(cliente: TestClient) -> None:
    assert cliente.delete("/api/session").status_code == 204


def test_un_operador_crea_un_lector_y_el_lector_no_puede(cliente: TestClient) -> None:
    cliente.post("/api/session", json={"username": "ana", "password": _CLAVE})
    alta = cliente.post(
        "/api/users",
        json={"username": "bea", "password": _CLAVE, "role": "lector"},
    )
    assert alta.status_code == 201
    assert alta.json() == {"user": "bea", "role": "lector"}
    repetida = cliente.post(
        "/api/users", json={"username": "bea", "password": _CLAVE, "role": "operador"}
    )
    assert repetida.status_code == 409

    cliente.cookies.clear()
    entrada = cliente.post("/api/session", json={"username": "bea", "password": _CLAVE})
    assert entrada.status_code == 200
    response = cliente.post("/api/reviews/cqm/repo:1:abc:7/cancel")
    assert response.status_code == 403
    assert "lector" in response.text


def test_secure_solo_con_https(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "panel_public_url", "https://panel.example")
    assert cookie_secure(get_settings()) is True
    monkeypatch.setattr(get_settings(), "panel_public_url", "http://localhost:8090")
    assert cookie_secure(get_settings()) is False


def test_la_cookie_lleva_secure_cuando_el_despliegue_es_https(cliente: TestClient) -> None:
    class _Leido:
        overrides = {"panel_public_url": "https://panel.example"}

    class _Almacen:
        def read(self) -> _Leido:
            return _Leido()

    anterior = getattr(app.state, "config_store", None)
    app.state.config_store = _Almacen()
    try:
        response = cliente.post("/api/session", json={"username": "ana", "password": _CLAVE})
        assert "secure" in response.headers["set-cookie"].lower()
        salida = cliente.delete("/api/session")
        assert "secure" in salida.headers["set-cookie"].lower()
    finally:
        app.state.config_store = anterior
