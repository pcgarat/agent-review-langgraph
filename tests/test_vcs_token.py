"""Sustitución en caliente de `TWG_BBC_TOKEN` (047)."""

from __future__ import annotations

import stat
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient
from panel_accounts import sesion_id

from agent_review.adapters.twg_vcs import TwgVcsAdapter
from agent_review.config_store import MemoryConfigStore
from agent_review.settings import Settings, secrets_for
from agent_review.vcs_token import (
    BitbucketRejected,
    BitbucketUnavailable,
    clear_token,
    probe_bitbucket,
    read_token,
    write_token,
)
from agent_review.web.main import app

_ROOT = Path(__file__).resolve().parents[1]
_TOKEN = "bbc-token-de-prueba"
_VIEJO = "bbc-token-del-entorno"


def test_el_fichero_es_0600_y_una_linea(tmp_path: Path) -> None:
    path = tmp_path / "twg-bbc-token"
    write_token(path, f"  {_TOKEN}\n")
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert read_token(str(path)) == _TOKEN
    assert not path.with_name(path.name + ".tmp").exists()
    with pytest.raises(ValueError):
        write_token(path, "dos palabras")
    assert read_token(str(path)) == _TOKEN


def test_sin_fichero_no_hay_sustitucion(tmp_path: Path) -> None:
    assert read_token("") is None
    assert read_token(str(tmp_path / "no-esta")) is None
    clear_token(tmp_path / "no-esta")


def test_la_prueba_no_arrastra_el_token() -> None:
    def get(url: str, headers: dict[str, str]) -> int:
        assert _TOKEN not in url
        assert headers["Authorization"] == f"Bearer {_TOKEN}"
        return 401

    with pytest.raises(BitbucketRejected) as exc:
        probe_bitbucket(workspace="cqm", repo="app", token=_TOKEN, user="", get=get)
    assert _TOKEN not in str(exc.value)


def test_un_401_con_usuario_reintenta_en_basic() -> None:
    vistos: list[str] = []

    def get(url: str, headers: dict[str, str]) -> int:
        del url
        vistos.append(headers["Authorization"].split(" ", 1)[0])
        return 401 if len(vistos) == 1 else 200

    probe_bitbucket(workspace="cqm", repo="app", token=_TOKEN, user="bot", get=get)
    assert vistos == ["Bearer", "Basic"]


def test_un_5xx_no_se_guarda_como_rechazo() -> None:
    with pytest.raises(BitbucketUnavailable):
        probe_bitbucket(
            workspace="cqm",
            repo="app",
            token=_TOKEN,
            user="",
            get=lambda url, headers: 503,
        )


def test_el_hijo_de_twg_recibe_el_fichero(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "twg-bbc-token"
    write_token(path, _TOKEN)
    monkeypatch.setenv("TWG_BBC_TOKEN", _VIEJO)
    captured: dict[str, str] = {}

    def fake_run(cmd, **kwargs):  # noqa: ANN001, ANN003
        del cmd
        captured.update(kwargs["env"])

        class Result:
            returncode = 0
            stdout = "{}"
            stderr = ""

        return Result()

    monkeypatch.setattr("agent_review.adapters.twg_vcs.subprocess.run", fake_run)
    TwgVcsAdapter(workspace="cqm", repo="app", token_file=str(path))._run(["prs", "get", "1"])
    assert captured["TWG_BBC_TOKEN"] == _TOKEN


def test_sin_fichero_el_hijo_conserva_el_entorno(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TWG_BBC_TOKEN", _VIEJO)
    captured: dict[str, str] = {}

    def fake_run(cmd, **kwargs):  # noqa: ANN001, ANN003
        del cmd
        captured.update(kwargs["env"])

        class Result:
            returncode = 0
            stdout = "{}"
            stderr = ""

        return Result()

    monkeypatch.setattr("agent_review.adapters.twg_vcs.subprocess.run", fake_run)
    TwgVcsAdapter(workspace="cqm", repo="app")._run(["prs", "get", "1"])
    assert captured["TWG_BBC_TOKEN"] == _VIEJO


def test_el_fetch_usa_el_fichero_y_el_arranque_sigue_exigiendo_el_entorno(tmp_path: Path) -> None:
    from agent_review.settings import clone_token

    path = tmp_path / "twg-bbc-token"
    write_token(path, _TOKEN)
    settings = Settings(
        _env_file=None,
        environment="production",
        twg_bbc_token="",
        twg_bbc_token_file=str(path),
    )
    assert clone_token(settings) == _TOKEN
    assert "TWG_BBC_TOKEN" in secrets_for(settings, "claude-runner")
    con_git = settings.model_copy(update={"claude_git_token": "solo-lectura"})
    assert clone_token(con_git) == "solo-lectura"


def test_compose_monta_el_volumen_solo_donde_se_usa() -> None:
    text = (_ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    services = yaml.safe_load(text)["services"]
    assert "vcs_token:/var/vcs-token:ro" in services["worker"]["volumes"]
    assert "vcs_token:/var/vcs-token:ro" in services["claude-runner"]["volumes"]
    assert "vcs_token:/var/vcs-token" in services["web"]["volumes"]
    assert not any("vcs_token" in str(item) for item in services["api"].get("volumes", []))
    for name in ("worker", "web", "claude-runner"):
        assert services[name]["environment"]["TWG_BBC_TOKEN_FILE"] == "/var/vcs-token/twg-bbc-token"


@pytest.fixture
def spa_vacia(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from agent_review.web import spa

    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<!doctype html>", encoding="utf-8")
    monkeypatch.setattr(spa, "spa_directory", lambda: dist)


@pytest.mark.usefixtures("spa_vacia")
def test_guardar_rechazado_no_crea_el_fichero(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "twg-bbc-token"
    _settings(monkeypatch, path)
    store = _repo()

    def rechaza(**kwargs: object) -> None:
        assert kwargs["token"] == _TOKEN
        raise BitbucketRejected("Bitbucket rechazo el token")

    monkeypatch.setattr("agent_review.web.main.probe_bitbucket", rechaza)
    with TestClient(app) as client:
        app.state.config_store = store
        respuesta = client.post(
            "/api/credentials/twg",
            headers={"X-Panel-Session": sesion_id()},
            json={"token": _TOKEN},
        )
        lector = client.post(
            "/api/credentials/twg",
            headers={"X-Panel-Session": sesion_id("leo")},
            json={"token": _TOKEN},
        )
    assert respuesta.status_code == 400
    assert _TOKEN not in respuesta.text
    assert not path.exists()
    assert lector.status_code == 403


@pytest.mark.usefixtures("spa_vacia")
def test_guardar_aceptado_y_volver_al_arranque(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    path = tmp_path / "twg-bbc-token"
    _settings(monkeypatch, path)
    monkeypatch.setattr("agent_review.web.main.probe_bitbucket", lambda **kwargs: None)
    caplog.set_level("DEBUG")
    with TestClient(app) as client:
        app.state.config_store = _repo()
        guardado = client.post(
            "/api/credentials/twg",
            headers={"X-Panel-Session": sesion_id()},
            json={"token": _TOKEN},
        )
        assert read_token(str(path)) == _TOKEN
        estado = client.get("/api/credentials/twg", headers={"X-Panel-Session": sesion_id("leo")})
        borrado = client.delete("/api/credentials/twg", headers={"X-Panel-Session": sesion_id()})
    assert guardado.status_code == 200
    assert guardado.json() == {"override": True}
    assert _TOKEN not in guardado.text
    assert _TOKEN not in caplog.text
    assert estado.json() == {"override": True}
    assert borrado.json() == {"override": False}
    assert read_token(str(path)) is None


def _settings(monkeypatch: pytest.MonkeyPatch, path: Path) -> None:
    from agent_review.settings import get_settings

    settings = get_settings().model_copy(
        update={
            "twg_bbc_token_file": str(path),
            "vcs_provider": "twg",
            "database_url": "",
        }
    )
    monkeypatch.setattr("agent_review.web.main.get_settings", lambda: settings)


def _repo() -> MemoryConfigStore:
    store = MemoryConfigStore()
    store.publish(
        expected=0,
        overrides={"bitbucket_workspace": "cqm", "bitbucket_repo": "app", "twg_user": "bot"},
        actor="test",
    )
    return store
