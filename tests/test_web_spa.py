"""`web` sirve la API y no un HTML de interfaz (058, PC13).

El escritorio lo sirve nginx en su puerto. Aquí se conserva la garantía de que
una ruta de API que no existe sigue siendo `404` JSON: no hay un *fallback* de
`index.html` que convierta `/api/*` o `/healthz` en un `200` con HTML.
"""

from __future__ import annotations

from fastapi.testclient import TestClient

from agent_review.web.main import app

client = TestClient(app)


def test_una_ruta_de_api_que_no_existe_sigue_siendo_404() -> None:
    response = client.get("/api/inexistente")

    assert response.status_code == 404
    assert response.headers["content-type"].startswith("application/json")
    assert "text/html" not in response.headers["content-type"]


def test_un_comando_a_un_endpoint_que_no_existe_es_404_y_no_405() -> None:
    assert client.post("/api/inexistente", json={}).status_code == 404


def test_healthz_no_lo_captura_un_fallback() -> None:
    assert client.get("/healthz").json() == {"status": "ok"}
    assert client.get("/healthz/otra").status_code == 404


def test_la_ruta_publicada_manda() -> None:
    """Un endpoint real de `/api` sigue respondiendo lo suyo."""
    response = client.get("/api/session")

    assert response.status_code == 401
    assert response.headers["content-type"].startswith("application/json")
    assert response.json()["detail"]


def test_la_raiz_de_web_no_sirve_html() -> None:
    """La interfaz vive en el escritorio. `web` no entrega un `index.html`."""
    response = client.get("/")

    assert response.status_code == 404
    assert response.headers["content-type"].startswith("application/json")
