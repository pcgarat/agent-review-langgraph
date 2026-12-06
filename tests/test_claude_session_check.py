"""Sesión de Claude sin caducidad ciega (037 D7, §4.3).

Un token vale si una llamada real con él funciona. Se comprueba al guardarlo (panel
y `make up`) y cuando una review falla sin motivo clasificado.
"""

from __future__ import annotations

import io
import json
import logging
import stat
import sys
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from panel_accounts import sesion_id

from agent_review import claude_session
from agent_review.adapters.claude_artifact import ClaudeArtifactStore
from agent_review.adapters.claude_cli import TokenCheck, check_argv, check_token
from agent_review.adapters.claude_client import HttpClaudeRunner
from agent_review.claude_runner import main as runner_main
from agent_review.claude_runner.main import build_app
from agent_review.claude_session import (
    clear_session,
    load_token,
    session_active,
    write_session,
)
from agent_review.domain.models import ReviewRequest
from agent_review.ports.claude import ClaudeProcessCrashed, ClaudeSessionRejected
from agent_review.queue import InMemoryReviewQueue
from agent_review.settings import Settings
from agent_review.web.main import (
    ClaudeCheckUnavailable,
    ClaudeLogin,
    app,
    runner_token_check,
)
from agent_review.worker.main import _consume

_TOKEN = "sk-ant-oat01-token-de-prueba"

# Lo que imprime el CLI 2.1 con un token rechazado: ojo al `subtype: success`.
_RECHAZO = {
    "type": "result",
    "subtype": "success",
    "is_error": True,
    "api_error_status": 401,
    "result": "Failed to authenticate. API Error: 401 OAuth access token is invalid.",
}
_EXITO = {"type": "result", "subtype": "success", "is_error": False, "result": "ok"}


# --- fichero de sesión -----------------------------------------------------------


def test_sin_ttl_la_sesion_no_caduca(tmp_path: Path) -> None:
    path = tmp_path / "session.json"
    write_session(path, _TOKEN, ttl_s=0, now=0)
    assert "expires_at" not in json.loads(path.read_text(encoding="utf-8"))
    assert session_active(path, now=10**12)
    assert load_token(path, now=10**12) == _TOKEN
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_un_ttl_positivo_sigue_siendo_un_techo(tmp_path: Path) -> None:
    path = tmp_path / "session.json"
    write_session(path, _TOKEN, ttl_s=10, now=0)
    assert session_active(path, now=5)
    assert not session_active(path, now=11)
    assert not path.exists()


def test_ttl_negativo_o_token_vacio_no_se_escriben(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="negativa"):
        write_session(tmp_path / "s.json", _TOKEN, ttl_s=-1)
    with pytest.raises(ValueError, match="vacio"):
        write_session(tmp_path / "s.json", "  ", ttl_s=0)


def test_el_ttl_por_defecto_es_cero() -> None:
    assert Settings(_env_file=None).claude_session_ttl_s == 0.0
    with pytest.raises(ValueError):
        Settings(_env_file=None, claude_session_ttl_s=-5)


def test_clear_session_retira_el_fichero(tmp_path: Path) -> None:
    path = tmp_path / "session.json"
    write_session(path, _TOKEN, ttl_s=0)
    clear_session(path)
    clear_session(path)  # idempotente
    assert not path.exists()


def test_clear_session_con_only_if_no_borra_otro_token(tmp_path: Path) -> None:
    """Quien comprobó un token viejo no borra el que el panel acaba de guardar."""
    path = tmp_path / "session.json"
    write_session(path, "token-nuevo-123", ttl_s=0)
    assert clear_session(path, only_if=_TOKEN) is False
    assert load_token(path) == "token-nuevo-123"
    assert clear_session(path, only_if="token-nuevo-123") is True
    assert not path.exists()
    assert clear_session(path, only_if=_TOKEN) is False


# --- orden `python -m agent_review.claude_session` --------------------------------


def _stdin(monkeypatch: pytest.MonkeyPatch, texto: str) -> None:
    monkeypatch.setattr(sys, "stdin", io.StringIO(texto))


def test_write_lee_el_token_de_stdin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "s" / "session.json"
    monkeypatch.setenv("CLAUDE_SESSION_PATH", str(path))
    monkeypatch.setenv("CLAUDE_SESSION_TTL_S", "0")
    from agent_review.settings import get_settings

    get_settings.cache_clear()
    _stdin(monkeypatch, _TOKEN + "\n")
    try:
        assert claude_session.main(["write"]) == 0
    finally:
        get_settings.cache_clear()
    assert load_token(path) == _TOKEN
    assert _TOKEN not in capsys.readouterr().out


def test_write_sin_token_no_escribe(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _stdin(monkeypatch, "\n")
    assert claude_session.main(["write"]) == 2


def test_check_sale_con_cero_solo_si_vale(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    vistos: list[str] = []

    def runner(token: str) -> dict[str, object]:
        vistos.append(token)
        return {"valid": token == _TOKEN, "detail": "pista"}

    monkeypatch.setattr(claude_session, "_check_via_runner", runner)
    _stdin(monkeypatch, _TOKEN)
    assert claude_session.main(["check"]) == 0
    _stdin(monkeypatch, "otro")
    assert claude_session.main(["check"]) == 1
    # Vacío: el runner prueba el guardado.
    _stdin(monkeypatch, "")
    claude_session.main(["check"])
    assert vistos == [_TOKEN, "otro", ""]
    salida = capsys.readouterr().out
    assert json.loads(salida.splitlines()[1]) == {"valid": False, "detail": "pista"}


def test_check_sin_runner_no_vale(monkeypatch: pytest.MonkeyPatch) -> None:
    def caido(token: str) -> dict[str, object]:
        raise httpx.ConnectError("sin runner")

    monkeypatch.setattr(claude_session, "_check_via_runner", caido)
    _stdin(monkeypatch, "")
    assert claude_session.main(["check"]) == 1


def test_orden_desconocida() -> None:
    assert claude_session.main(["leer"]) == 2


# --- llamada real (CLI falso) -----------------------------------------------------


def _cli(tmp_path: Path, *, salida: dict[str, object] | str, codigo: int) -> Path:
    script = tmp_path / "claude"
    texto = salida if isinstance(salida, str) else json.dumps(salida)
    script.write_text(
        "#!/bin/sh\n"
        'printf "%s\\n" "$CLAUDE_CODE_OAUTH_TOKEN" > "$(dirname "$0")/visto"\n'
        f"cat <<'EOF'\n{texto}\nEOF\n"
        f"exit {codigo}\n",
        encoding="utf-8",
    )
    script.chmod(0o755)
    return script


def test_el_argv_de_la_comprobacion_es_un_turno_sin_herramientas() -> None:
    argv = check_argv(["claude"])
    assert argv[argv.index("--max-turns") + 1] == "1"
    prohibidas = argv[argv.index("--disallowedTools") + 1].split(",")
    assert {"Bash", "Read", "Edit", "Write", "WebFetch"} <= set(prohibidas)
    assert argv[argv.index("--output-format") + 1] == "json"


def test_un_token_que_funciona_vale(tmp_path: Path) -> None:
    cli = _cli(tmp_path, salida=_EXITO, codigo=0)
    resultado = check_token(
        argv_prefix=[str(cli)], extra_env={"CLAUDE_CODE_OAUTH_TOKEN": _TOKEN}, environ={}
    )
    assert resultado.valid, resultado.detail
    assert (tmp_path / "visto").read_text(encoding="utf-8").strip() == _TOKEN


def test_el_rechazo_del_cli_no_vale_aunque_diga_success(tmp_path: Path) -> None:
    cli = _cli(tmp_path, salida=_RECHAZO, codigo=1)
    resultado = check_token(argv_prefix=[str(cli)], extra_env={}, environ={})
    assert not resultado.valid
    assert resultado.conclusive
    assert "401" in resultado.detail


def test_is_error_con_salida_cero_tampoco_vale(tmp_path: Path) -> None:
    cli = _cli(tmp_path, salida=_RECHAZO, codigo=0)
    assert check_token(argv_prefix=[str(cli)], extra_env={}, environ={})[0] is False


def test_una_salida_sin_result_no_vale_y_el_token_no_sale(tmp_path: Path) -> None:
    cli = _cli(tmp_path, salida=f"error raro con {_TOKEN}", codigo=1)
    resultado = check_token(argv_prefix=[str(cli)], extra_env={}, environ={}, redact=[_TOKEN])
    assert not resultado.valid
    # Sin evento `result` no se sabe si fue el token: no concluye.
    assert not resultado.conclusive
    assert _TOKEN not in resultado.detail


def test_sin_binario_o_colgado_no_vale_ni_concluye(tmp_path: Path) -> None:
    sin_binario = check_token(argv_prefix=[str(tmp_path / "nada")], extra_env={})
    assert not sin_binario.valid and not sin_binario.conclusive
    lento = tmp_path / "lento"
    lento.write_text("#!/bin/sh\nsleep 5\n", encoding="utf-8")
    lento.chmod(0o755)
    colgado = check_token(argv_prefix=[str(lento)], extra_env={}, timeout_s=0.2)
    assert not colgado.valid and not colgado.conclusive
    assert "no respondio" in colgado.detail


@pytest.mark.parametrize(
    "error",
    [
        {"api_error_status": 529, "result": "API Error: 529 Overloaded"},
        {"api_error_status": 500, "result": "API Error: 500 Internal server error"},
        {"api_error_status": 429, "result": "API Error: 429 rate_limit_error"},
        {"result": "Claude AI usage limit reached"},
    ],
)
def test_un_error_de_la_api_o_del_cupo_no_habla_del_token(
    tmp_path: Path, error: dict[str, object]
) -> None:
    salida = {"type": "result", "subtype": "success", "is_error": True, **error}
    resultado = check_token(
        argv_prefix=[str(_cli(tmp_path, salida=salida, codigo=1))], extra_env={}, environ={}
    )
    assert not resultado.valid
    assert not resultado.conclusive


# --- runner: POST /session/check --------------------------------------------------


def _settings(tmp_path: Path, **extra: object) -> Settings:
    valores: dict[str, object] = {
        "claude_session_path": str(tmp_path / "session" / "session.json"),
        "claude_workspace_root": str(tmp_path / "ws"),
        "claude_runner_token": "bearer-del-runner",
        "claude_check_token": "bearer-de-comprobacion",
        **extra,
    }
    return Settings(_env_file=None, **valores)  # type: ignore[arg-type]


def _fake_check(
    monkeypatch: pytest.MonkeyPatch, *, valid: bool, conclusive: bool = True
) -> list[str]:
    vistos: list[str] = []

    def check(settings: Settings, token: str) -> TokenCheck:
        del settings
        vistos.append(token)
        return TokenCheck(valid, "pista del cli", conclusive)

    monkeypatch.setattr(runner_main, "check_session_token", check)
    return vistos


@pytest.mark.parametrize(
    ("bearer", "codigo"),
    [
        ("bearer-del-runner", 200),
        ("bearer-de-comprobacion", 200),
        ("otro", 401),
        (None, 401),
    ],
)
def test_check_abre_con_el_bearer_del_runner_o_el_de_comprobacion(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, bearer: str | None, codigo: int
) -> None:
    _fake_check(monkeypatch, valid=True)
    headers = {"Authorization": f"Bearer {bearer}"} if bearer else {}
    with TestClient(build_app(_settings(tmp_path))) as client:
        respuesta = client.post("/session/check", json={"token": _TOKEN}, headers=headers)
    assert respuesta.status_code == codigo


def test_el_bearer_de_comprobacion_no_abre_run(tmp_path: Path) -> None:
    with TestClient(build_app(_settings(tmp_path))) as client:
        respuesta = client.post(
            "/run",
            json={"repo": "acme/app", "pr_id": 1, "head_sha": "abc", "base_sha": "def"},
            headers={"Authorization": "Bearer bearer-de-comprobacion"},
        )
    assert respuesta.status_code == 401


def test_check_prueba_el_del_cuerpo_o_el_guardado(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    vistos = _fake_check(monkeypatch, valid=False)
    settings = _settings(tmp_path)
    headers = {"Authorization": "Bearer bearer-del-runner"}
    with TestClient(build_app(settings)) as client:
        sin_nada = client.post("/session/check", json={}, headers=headers)
        write_session(Path(settings.claude_session_path), "guardado-1234567", ttl_s=0)
        guardado = client.post("/session/check", json={}, headers=headers)
        del_cuerpo = client.post("/session/check", json={"token": _TOKEN}, headers=headers)
    assert sin_nada.json() == {"valid": False, "detail": "no hay token guardado"}
    assert guardado.json() == {"valid": False, "detail": "pista del cli"}
    assert vistos == ["guardado-1234567", _TOKEN]
    assert _TOKEN not in del_cuerpo.text
    # Comprobar no borra: quien pregunta decide.
    assert Path(settings.claude_session_path).exists()


# --- runner: caída sin motivo → se comprueba el token ------------------------------


class _Cae:
    def __init__(self, **kwargs: object) -> None:
        del kwargs

    def run(self, **kwargs: object) -> str:
        del kwargs
        raise ClaudeProcessCrashed("claude salio con 1")


def _post_run_que_cae(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> httpx.Response:
    monkeypatch.setattr(runner_main, "prepare_checkout", lambda *args, **kwargs: "fork")
    monkeypatch.setattr(runner_main, "ensure_bundled_skill", lambda *args, **kwargs: None)
    monkeypatch.setattr(runner_main, "SubprocessClaudeRunner", _Cae)
    with TestClient(build_app(settings)) as client:
        return client.post(
            "/run",
            json={"repo": "acme/app", "pr_id": 1, "head_sha": "abc", "base_sha": "def"},
            headers={"Authorization": "Bearer bearer-del-runner"},
        )


def test_caida_con_token_rechazado_responde_409_y_retira_la_sesion(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _settings(tmp_path)
    write_session(Path(settings.claude_session_path), _TOKEN, ttl_s=0)
    vistos = _fake_check(monkeypatch, valid=False)
    respuesta = _post_run_que_cae(settings, monkeypatch)
    assert respuesta.status_code == 409
    assert "pista del cli" in respuesta.text
    assert _TOKEN not in respuesta.text
    assert vistos == [_TOKEN]
    assert not Path(settings.claude_session_path).exists()


def test_caida_con_token_valido_sigue_siendo_una_caida(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _settings(tmp_path)
    write_session(Path(settings.claude_session_path), _TOKEN, ttl_s=0)
    _fake_check(monkeypatch, valid=True)
    assert _post_run_que_cae(settings, monkeypatch).status_code == 502
    assert Path(settings.claude_session_path).exists()


def test_caida_con_comprobacion_sin_respuesta_conserva_la_sesion(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Un tiempo agotado o la API caída al comprobar no borran un token bueno (D7)."""
    settings = _settings(tmp_path)
    write_session(Path(settings.claude_session_path), _TOKEN, ttl_s=0)
    vistos = _fake_check(monkeypatch, valid=False, conclusive=False)
    assert _post_run_que_cae(settings, monkeypatch).status_code == 502
    assert vistos == [_TOKEN]
    assert load_token(Path(settings.claude_session_path)) == _TOKEN


def test_caida_con_token_rechazado_no_borra_el_que_se_guardo_despues(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Mientras se comprobaba el viejo, el panel guardó otro: ese se queda."""
    settings = _settings(tmp_path)
    path = Path(settings.claude_session_path)
    write_session(path, _TOKEN, ttl_s=0)

    def check(settings_: Settings, token: str) -> TokenCheck:
        del settings_
        write_session(path, "token-nuevo-del-panel", ttl_s=0)
        return TokenCheck(False, "pista del cli", True)

    monkeypatch.setattr(runner_main, "check_session_token", check)
    assert _post_run_que_cae(settings, monkeypatch).status_code == 502
    assert load_token(path) == "token-nuevo-del-panel"


def test_con_el_cluster_una_caida_no_comprueba_el_token(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _settings(
        tmp_path,
        claude_model="deepseek-v4-flash",
        claude_gateway_url="http://nan-gateway:4000",
        claude_gateway_token="master-key-del-gateway",
    )
    write_session(Path(settings.claude_session_path), _TOKEN, ttl_s=0)
    vistos = _fake_check(monkeypatch, valid=False)
    assert _post_run_que_cae(settings, monkeypatch).status_code == 502
    assert vistos == []
    assert Path(settings.claude_session_path).exists()


# --- cliente y worker ---------------------------------------------------------------


def test_el_cliente_traduce_el_409_como_sesion_rechazada() -> None:
    transport = httpx.MockTransport(
        lambda request: httpx.Response(409, json={"detail": "sesion de Claude rechazada"})
    )
    runner = HttpClaudeRunner(
        url="http://runner", token="t", timeout_s=5, client=httpx.Client(transport=transport)
    )
    with pytest.raises(ClaudeSessionRejected):
        runner.run(repo="acme/app", pr_id=1, head_sha="abc", base_sha="def")


class _Runner:
    def run(self, **kwargs: object) -> str:
        del kwargs
        raise ClaudeSessionRejected("el token de Claude no vale")


class _Graph:
    calls = 0

    def invoke(self, state, config=None):  # noqa: ANN001
        del config
        self.calls += 1
        return {"request": state["request"]}


def test_el_worker_aparca_como_sesion_sin_gastar_intento(tmp_path: Path) -> None:
    queue = InMemoryReviewQueue()
    graph = _Graph()
    request = ReviewRequest(repo="acme/app", pr_id=1, head_sha="abc", pipeline_id="7")
    _consume(
        queue,
        graph,
        request,
        max_attempts=3,
        claude_runner=_Runner(),  # type: ignore[arg-type]
        claude_store=ClaudeArtifactStore(root=tmp_path),
    )
    assert graph.calls == 0
    assert queue.dequeue() is None
    assert queue.dead_letters() == []
    parked = queue.parked()
    assert [item.head_sha for item in parked] == ["abc"]
    assert parked[0].attempts == 0
    assert queue.release_parked(reason="session")


# --- panel: comprueba antes de guardar ---------------------------------------------


@pytest.fixture
def spa_vacia(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from agent_review.web import spa

    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<!doctype html>", encoding="utf-8")
    monkeypatch.setattr(spa, "spa_directory", lambda: dist)


def _guardar(login: ClaudeLogin, token: str) -> httpx.Response:
    with TestClient(app) as client:
        app.state.claude_login = login
        return client.post(
            "/api/claude/session",
            headers={"X-Panel-Session": sesion_id()},
            json={"token": token},
        )


@pytest.mark.usefixtures("spa_vacia")
def test_el_panel_no_guarda_un_token_que_no_funciona(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    queue = InMemoryReviewQueue()
    queue.park(ReviewRequest(repo="a/b", pr_id=1, head_sha="x", pipeline_id="7"), reason="session")
    login = ClaudeLogin(
        path=tmp_path / "session.json",
        queue=queue,
        ttl_s=0,
        check=lambda token: (False, "401 OAuth access token is invalid"),
    )
    caplog.set_level(logging.DEBUG)
    respuesta = _guardar(login, _TOKEN)
    assert respuesta.status_code == 400
    assert "401 OAuth access token is invalid" in respuesta.json()["detail"]
    assert not (tmp_path / "session.json").exists()
    assert len(queue.parked()) == 1
    assert _TOKEN not in caplog.text


@pytest.mark.usefixtures("spa_vacia")
def test_el_panel_sin_runner_no_guarda_a_ciegas(tmp_path: Path) -> None:
    def caido(token: str) -> tuple[bool, str]:
        raise ClaudeCheckUnavailable("connection refused")

    login = ClaudeLogin(
        path=tmp_path / "session.json", queue=InMemoryReviewQueue(), ttl_s=0, check=caido
    )
    respuesta = _guardar(login, _TOKEN)
    assert respuesta.status_code == 503
    assert not (tmp_path / "session.json").exists()


@pytest.mark.usefixtures("spa_vacia")
def test_get_sesion_dice_si_hay_fichero_y_no_el_token(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "session.json"
    write_session(path, _TOKEN, ttl_s=0)
    settings = Settings(_env_file=None, claude_session_path=str(path))
    monkeypatch.setattr("agent_review.web.main.get_settings", lambda: settings)
    with TestClient(app) as client:
        lector = client.get("/api/claude/session", headers={"X-Panel-Session": sesion_id("leo")})
    assert lector.status_code == 200
    assert lector.json() == {"active": True}
    assert _TOKEN not in lector.text
    path.unlink()
    with TestClient(app) as client:
        vacia = client.get("/api/claude/session", headers={"X-Panel-Session": sesion_id("leo")})
    assert vacia.json() == {"active": False}


@pytest.mark.usefixtures("spa_vacia")
def test_el_panel_guarda_el_token_que_funciona(tmp_path: Path) -> None:
    vistos: list[str] = []

    def check(token: str) -> tuple[bool, str]:
        vistos.append(token)
        return True, "el token funciona"

    login = ClaudeLogin(
        path=tmp_path / "session.json", queue=InMemoryReviewQueue(), ttl_s=0, check=check
    )
    respuesta = _guardar(login, _TOKEN)
    assert respuesta.status_code == 200
    assert vistos == [_TOKEN]
    assert load_token(tmp_path / "session.json") == _TOKEN


def test_el_cliente_del_panel_usa_el_bearer_de_comprobacion(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    vistos: list[httpx.Request] = []

    def post(url: str, **kwargs: object) -> httpx.Response:
        request = httpx.Request("POST", url, headers=kwargs.get("headers"))  # type: ignore[arg-type]
        vistos.append(request)
        return httpx.Response(200, json={"valid": True, "detail": "ok"}, request=request)

    monkeypatch.setattr("agent_review.web.main.httpx.post", post)
    check = runner_token_check("http://claude-runner:8098/", "bearer-de-comprobacion")
    assert check(_TOKEN) == (True, "ok")
    assert str(vistos[0].url) == "http://claude-runner:8098/session/check"
    assert vistos[0].headers["Authorization"] == "Bearer bearer-de-comprobacion"

    def caido(url: str, **kwargs: object) -> httpx.Response:
        raise httpx.ConnectError("refused")

    monkeypatch.setattr("agent_review.web.main.httpx.post", caido)
    with pytest.raises(ClaudeCheckUnavailable):
        check(_TOKEN)
