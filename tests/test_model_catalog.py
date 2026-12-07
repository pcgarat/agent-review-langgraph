"""Adaptador de models.dev contra un fixture congelado (054). Ningún test sale a la red."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest

from agent_review.catalog.models_dev import ModelsDevCatalog

_FIXTURE = Path(__file__).parent / "fixtures" / "models_dev_api.json"
_NAN = "https://api.nan.builders/v1"


class _Reloj:
    def __init__(self) -> None:
        self.ahora = datetime(2026, 12, 7, 10, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.ahora


class _Respuesta:
    def __init__(self, body: object) -> None:
        self._body = body

    def raise_for_status(self) -> None:
        return None

    def json(self) -> object:
        if isinstance(self._body, str):
            raise json.JSONDecodeError("mal", self._body, 0)
        return self._body


class _Cliente:
    def __init__(self, body: object | None = None, *, error: Exception | None = None) -> None:
        self.body = body
        self.error = error
        self.calls = 0

    def get(self, url: str, *, timeout: float) -> _Respuesta:
        del url, timeout
        self.calls += 1
        if self.error is not None:
            raise self.error
        return _Respuesta(self.body)


@pytest.fixture(autouse=True)
def sin_red(monkeypatch: pytest.MonkeyPatch) -> None:
    def prohibido(*args: object, **kwargs: object) -> None:
        del args, kwargs
        raise AssertionError("el test no sale a la red")

    monkeypatch.setattr(httpx, "get", prohibido)


def _catalogo(
    body: object | None = None, *, error: Exception | None = None
) -> tuple[ModelsDevCatalog, _Cliente, _Reloj]:
    reloj = _Reloj()
    cliente = _Cliente(_FIXTURE_BODY if body is None else body, error=error)
    return ModelsDevCatalog(client=cliente, now=reloj), cliente, reloj


_FIXTURE_BODY = json.loads(_FIXTURE.read_text(encoding="utf-8"))


def test_nan_casa_con_y_sin_barra_final() -> None:
    catalogo, cliente, _reloj = _catalogo()

    for url in (_NAN, f"{_NAN}/", "HTTPS://API.nan.builders:443/v1"):
        sugeridos = {item.model_id: item for item in catalogo.suggestions(url)}
        flash = sugeridos["deepseek-v4-flash"]
        assert flash.context_window == 1_000_000
        assert flash.max_output_tokens == 384_000
        assert flash.kind == "chat"
        assert flash.reasoning is True
        assert flash.structured_output is True

    assert cliente.calls == 1
    assert catalogo.knows(_NAN) is True
    assert catalogo.knows("https://gateway.interno/v1") is False
    assert catalogo.suggestions("https://gateway.interno/v1") == []
    assert cliente.calls == 1


def test_un_base_url_desconocido_no_vuelve_a_la_red() -> None:
    catalogo, cliente, _reloj = _catalogo()

    assert catalogo.suggestions("https://gateway.interno/v1") == []
    assert catalogo.suggestions("https://gateway.interno/v1/") == []

    assert cliente.calls == 1
    assert catalogo.read_at is not None


def test_omite_sin_limites_y_traduce_el_tipo() -> None:
    catalogo, _cliente, _reloj = _catalogo()

    nan = {item.model_id: item for item in catalogo.suggestions(_NAN)}
    assert "sin-limites" not in nan
    assert nan["solo-contexto"].max_output_tokens is None
    assert nan["solo-contexto"].context_window == 8192
    assert nan["qwen3.6"].reasoning is False

    voz = {item.model_id: item for item in catalogo.suggestions("https://voz.example/v1")}
    assert voz["habla"].kind == "tts"
    assert voz["oye"].kind == "stt"
    assert voz["dibuja"].kind is None
    assert catalogo.knows("https://roto.example/v1") is True
    assert catalogo.suggestions("https://roto.example/v1") == []


def test_la_cache_de_24_h_descarga_una_vez() -> None:
    catalogo, cliente, reloj = _catalogo()

    catalogo.suggestions(_NAN)
    reloj.ahora += timedelta(hours=24) - timedelta(seconds=1)
    catalogo.suggestions(_NAN)
    assert cliente.calls == 1

    reloj.ahora += timedelta(seconds=1)
    catalogo.suggestions(_NAN)
    assert cliente.calls == 2


def test_un_fallo_no_se_reintenta_durante_60_s() -> None:
    catalogo, cliente, reloj = _catalogo(error=httpx.HTTPError("caido"))

    assert catalogo.suggestions(_NAN) == []
    assert catalogo.read_at is None
    assert catalogo.knows(_NAN) is False
    reloj.ahora += timedelta(seconds=59)
    assert catalogo.suggestions(_NAN) == []
    assert cliente.calls == 1

    reloj.ahora += timedelta(seconds=1)
    assert catalogo.suggestions(_NAN) == []
    assert cliente.calls == 2


def test_un_puerto_ilegible_no_apaga_el_resto() -> None:
    body = {
        "nan": _FIXTURE_BODY["nan"],
        "fuera": {"api": "https://host:99999/v1", "models": {"x": {"limit": {"context": 1}}}},
        "letra": {"api": "https://host:abc/v1", "models": {"y": {"limit": {"context": 1}}}},
    }
    catalogo, cliente, reloj = _catalogo(body)

    ids = {item.model_id for item in catalogo.suggestions(_NAN)}
    assert "deepseek-v4-flash" in ids
    assert catalogo.read_at is not None
    assert catalogo.suggestions("https://host:99999/v1") == []
    assert catalogo.knows("https://host:99999/v1") is False
    assert catalogo.suggestions("https://host:abc/v1") == []
    assert catalogo.knows("https://otro:no/v1") is False
    reloj.ahora += timedelta(seconds=30)
    catalogo.suggestions(_NAN)
    assert cliente.calls == 1


def test_dos_proveedores_con_la_misma_url_se_unen() -> None:
    shared = "https://api.llmgateway.io/v1"
    body = {
        "primero": {
            "api": shared,
            "models": {
                "alfa": {"limit": {"context": 10, "output": 2}},
                "compartido": {"limit": {"context": 1, "output": 1}},
            },
        },
        "segundo": {
            "api": f"{shared}/",
            "models": {
                "beta": {"limit": {"context": 20, "output": 3}},
                "compartido": {"limit": {"context": 99, "output": 99}},
            },
        },
    }
    catalogo, _cliente, _reloj = _catalogo(body)

    found = {item.model_id: item for item in catalogo.suggestions(shared)}
    assert set(found) == {"alfa", "beta", "compartido"}
    assert found["compartido"].context_window == 1
    assert found["beta"].max_output_tokens == 3
    assert catalogo.knows(shared) is True


def test_un_json_invalido_o_que_no_es_objeto_deja_el_catalogo_apagado() -> None:
    invalido, llamadas, _reloj = _catalogo(body="{")
    assert invalido.suggestions(_NAN) == []
    assert invalido.read_at is None
    assert llamadas.calls == 1

    lista, otras, _otro = _catalogo(body=[])
    assert lista.suggestions(_NAN) == []
    assert lista.read_at is None
    assert otras.calls == 1


def test_solo_el_panel_importa_el_catalogo() -> None:
    root = Path(__file__).resolve().parents[1] / "src" / "agent_review"
    permitidos = {"web/catalog_api.py", "web/main.py"}
    hits = [
        path.relative_to(root).as_posix()
        for path in root.rglob("*.py")
        if "catalog" not in path.relative_to(root).parts
        and path.relative_to(root).as_posix() not in permitidos
        and "agent_review.catalog" in path.read_text(encoding="utf-8")
    ]
    assert hits == []
