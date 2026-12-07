"""`GET /api/models/catalog` (054). La fuente es un fixture: no hay red."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from panel_accounts import AuthedClient, sesion_id
from test_model_catalog import _Cliente, _Reloj

from agent_review.catalog.models_dev import ModelsDevCatalog
from agent_review.config_store import ConfigReadError, MemoryConfigStore
from agent_review.web.catalog_api import (
    REASON_UNAVAILABLE,
    REASON_UNKNOWN_MODEL,
    REASON_UNKNOWN_URL,
)
from agent_review.web.main import app

authed = AuthedClient(app)

_FIXTURE = json.loads(
    (Path(__file__).parent / "fixtures" / "models_dev_api.json").read_text(encoding="utf-8")
)
_REGISTRY = {
    "version": 1,
    "providers": {
        "nan": {
            "protocol": "openai",
            "base_url": "https://api.nan.builders/v1/",
            "api_key": "${LLM_API_KEY}",
        },
        "propio": {
            "protocol": "openai",
            "base_url": "https://gateway.interno/v1",
            "api_key": "",
        },
    },
    "models": {
        "deepseek-v4-flash-revisor": {
            "provider": "nan",
            "api_model": "deepseek-v4-flash",
            "context_window": 1048576,
            "max_output_tokens": 393216,
        },
        "hy4-flash": {"provider": "nan", "context_window": 1},
        "local": {"provider": "propio"},
    },
}


class _Caido:
    def read(self) -> object:
        raise ConfigReadError("caido")


@pytest.fixture(autouse=True)
def sin_red(monkeypatch: pytest.MonkeyPatch) -> None:
    def prohibido(*args: object, **kwargs: object) -> None:
        del args, kwargs
        raise AssertionError("el test no sale a la red")

    monkeypatch.setattr(httpx, "get", prohibido)


@pytest.fixture
def store(monkeypatch: pytest.MonkeyPatch) -> MemoryConfigStore:
    memory = MemoryConfigStore()
    monkeypatch.setattr(app.state, "config_store", memory, raising=False)
    return memory


@pytest.fixture
def fuente(monkeypatch: pytest.MonkeyPatch) -> tuple[ModelsDevCatalog, _Cliente]:
    cliente = _Cliente(_FIXTURE)
    catalogo = ModelsDevCatalog(client=cliente, now=_Reloj())
    monkeypatch.setattr(app.state, "model_catalog", catalogo, raising=False)
    return catalogo, cliente


def test_el_post_lee_el_borrador_y_no_escribe(
    store: MemoryConfigStore, fuente: tuple[ModelsDevCatalog, _Cliente]
) -> None:
    store.publish(expected=0, overrides={"models_registry": {"version": 1}}, actor="ana")
    _catalogo, cliente = fuente
    draft = json.loads(json.dumps(_REGISTRY))
    draft["models"]["recien-dado-de-alta"] = {
        "provider": "nan",
        "api_model": "deepseek-v4-flash",
    }

    response = authed.post("/api/models/catalog", json={"models_registry": draft})

    assert response.status_code == 200
    nan = {row["model"]: row for row in response.json()["providers"]["nan"]}
    assert nan["recien-dado-de-alta"]["catalog"]["context_window"] == 1000000
    assert nan["recien-dado-de-alta"]["api_model"] == "deepseek-v4-flash"
    assert store.read().revision == 1
    assert store.read().overrides["models_registry"] == {"version": 1}
    assert cliente.calls == 1


def test_el_post_rechaza_un_borrador_que_no_carga(
    store: MemoryConfigStore, fuente: tuple[ModelsDevCatalog, _Cliente]
) -> None:
    del store, fuente
    broken = {"models_registry": {"version": 1, "models": []}}
    response = authed.post("/api/models/catalog", json=broken)
    assert response.status_code == 400
    assert authed.post("/api/models/catalog", json={}).status_code == 400
    anonymous = TestClient(app).post(
        "/api/models/catalog", json={"models_registry": {"version": 1}}
    )
    assert anonymous.status_code == 401


def test_exige_sesion(store: MemoryConfigStore, fuente: tuple[ModelsDevCatalog, _Cliente]) -> None:
    del store, fuente
    assert TestClient(app).get("/api/models/catalog").status_code == 401


def test_el_lector_puede_leer(
    store: MemoryConfigStore, fuente: tuple[ModelsDevCatalog, _Cliente]
) -> None:
    store.publish(expected=0, overrides={"models_registry": _REGISTRY}, actor="ana")

    response = authed.get("/api/models/catalog", headers={"X-Panel-Session": sesion_id("leo")})

    assert response.status_code == 200


def test_sirve_la_sugerencia_del_alias_y_el_motivo(
    store: MemoryConfigStore, fuente: tuple[ModelsDevCatalog, _Cliente]
) -> None:
    store.publish(expected=0, overrides={"models_registry": _REGISTRY}, actor="ana")
    catalogo, cliente = fuente

    body = authed.get("/api/models/catalog").json()

    assert body["available"] is True
    assert body["source"] == "https://models.dev/api.json"
    assert body["read_at"] == "2026-12-07T10:00:00Z"
    nan = {row["model"]: row for row in body["providers"]["nan"]}
    alias = nan["deepseek-v4-flash-revisor"]
    assert alias["api_model"] == "deepseek-v4-flash"
    assert alias["declared"] == {"context_window": 1048576, "max_output_tokens": 393216}
    assert alias["catalog"] == {
        "context_window": 1000000,
        "max_output_tokens": 384000,
        "kind": "chat",
        "reasoning": True,
        "structured_output": True,
    }
    assert "reason" not in alias
    assert nan["hy4-flash"]["catalog"] is None
    assert nan["hy4-flash"]["reason"] == REASON_UNKNOWN_MODEL
    propio = body["providers"]["propio"]
    assert propio[0]["model"] == "local"
    assert propio[0]["catalog"] is None
    assert propio[0]["reason"] == REASON_UNKNOWN_URL
    assert cliente.calls == 1
    assert catalogo.read_at is not None


def test_dos_lecturas_una_descarga(
    store: MemoryConfigStore, fuente: tuple[ModelsDevCatalog, _Cliente]
) -> None:
    store.publish(expected=0, overrides={"models_registry": _REGISTRY}, actor="ana")
    _catalogo, cliente = fuente

    assert authed.get("/api/models/catalog").status_code == 200
    assert authed.get("/api/models/catalog").status_code == 200

    assert cliente.calls == 1


def test_la_fuente_caida_responde_200(
    store: MemoryConfigStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    store.publish(expected=0, overrides={"models_registry": _REGISTRY}, actor="ana")
    catalogo = ModelsDevCatalog(
        client=_Cliente(_FIXTURE, error=httpx.HTTPError("caido")), now=_Reloj()
    )
    monkeypatch.setattr(app.state, "model_catalog", catalogo, raising=False)

    response = authed.get("/api/models/catalog")

    assert response.status_code == 200
    body = response.json()
    assert body["available"] is False
    assert body["read_at"] is None
    assert body["source"] == "https://models.dev/api.json"
    for rows in body["providers"].values():
        for row in rows:
            assert row["catalog"] is None
            assert row["reason"] == REASON_UNAVAILABLE


def test_si_el_almacen_no_contesta_es_503(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(app.state, "config_store", _Caido(), raising=False)

    assert authed.get("/api/models/catalog").status_code == 503


def test_un_puerto_ilegible_del_registro_deja_el_resto(
    store: MemoryConfigStore, fuente: tuple[ModelsDevCatalog, _Cliente]
) -> None:
    registry = json.loads(json.dumps(_REGISTRY))
    registry["providers"]["propio"]["base_url"] = "https://gateway.interno:99999/v1"
    store.publish(expected=0, overrides={"models_registry": registry}, actor="ana")
    _catalogo, cliente = fuente

    response = authed.get("/api/models/catalog")

    assert response.status_code == 200
    body = response.json()
    assert body["available"] is True
    nan = {row["model"]: row for row in body["providers"]["nan"]}
    assert nan["deepseek-v4-flash-revisor"]["catalog"]["context_window"] == 1000000
    propio = body["providers"]["propio"][0]
    assert propio["catalog"] is None
    assert propio["reason"] == REASON_UNKNOWN_URL
    assert cliente.calls == 1


def test_un_registro_invalido_es_503(store: MemoryConfigStore) -> None:
    store.publish(
        expected=0,
        overrides={
            "models_registry": {
                "version": 1,
                "providers": {
                    "nan": {
                        "protocol": "openai",
                        "base_url": "https://api.nan.builders/v1",
                        "api_key": "${LLM_API_KEY}",
                    }
                },
                "models": {"huerfano": {"provider": "no-existe"}},
            }
        },
        actor="ana",
    )

    response = authed.get("/api/models/catalog")

    assert response.status_code == 503
    assert response.json()["detail"] == "el registro de modelos publicado no se puede leer"
