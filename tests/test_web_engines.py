"""El panel publica motor y modelos que el worker puede montar (036, bloque D).

`test_engines.py` prueba la regla pura (`check_choice`); aquí, lo que ve la API:
el anuncio en `GET /api/config`, el `400` con `field` y lo que se suelta del
aparcamiento al cambiar de destino.
"""

from __future__ import annotations

from typing import Any

import pytest
from panel_accounts import AuthedClient

from agent_review.config_store import MemoryConfigStore
from agent_review.panel_config import initial_values
from agent_review.settings import get_settings
from agent_review.web.main import app

client = AuthedClient(app)

_ENGINES: dict[str, Any] = {
    "llm": {
        "available": True,
        "reason": "",
        "models": ["modelo-a", "modelo-b"],
    },
    "claude": {
        "available": True,
        "reason": "",
        "models": {
            "claude": {"available": True, "reason": "", "warning": ""},
            "deepseek-v4-flash": {"available": True, "reason": "", "warning": ""},
            "glm5.3-flash": {
                "available": False,
                "reason": "nan-gateway no responde",
                "warning": "",
            },
        },
    },
    "updated_at": "2026-12-04T10:00:00+00:00",
}


class _Pins:
    def dial_pins(self) -> list[tuple[str, int]]:
        return []


class _Login:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def release_for_cluster(self) -> int:
        self.calls.append("cluster")
        return 0

    def release_for_anthropic(self) -> int:
        self.calls.append("anthropic")
        return 0


@pytest.fixture
def login(monkeypatch: pytest.MonkeyPatch) -> _Login:
    fake = _Login()
    monkeypatch.setattr(app.state, "config_store", MemoryConfigStore(), raising=False)
    monkeypatch.setattr(app.state, "read_model", _Pins(), raising=False)
    monkeypatch.setattr(app.state, "engines_reader", lambda: _ENGINES, raising=False)
    monkeypatch.setattr(app.state, "claude_login", fake, raising=False)
    settings = get_settings()
    monkeypatch.setattr(settings, "review_engine", "llm")
    monkeypatch.setattr(settings, "claude_model", "claude")
    # `correctness` se queda en el de fábrica: con el motor llm tiene que quedar
    # una persona. El resto se apaga para que el anuncio de prueba no herede nada.
    for role in ("security", "arch", "verifier", "fixer"):
        monkeypatch.setattr(settings, f"llm_model_{role}", "")
    return fake


def _save(**changes: object) -> Any:
    values = initial_values(get_settings(), {})
    values.update(changes)
    return client.post("/config", json={"revision": 0, "values": values})


def test_la_configuracion_trae_el_anuncio_del_worker(login: _Login) -> None:
    body = client.get("/api/config").json()
    assert body["engines"] == _ENGINES


def test_sin_anuncio_engines_es_null(login: _Login, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(app.state, "engines_reader", lambda: None, raising=False)
    assert client.get("/api/config").json()["engines"] is None


def test_un_modelo_del_cli_sin_gateway_no_se_publica(login: _Login) -> None:
    response = _save(claude_model="glm5.3-flash")
    assert response.status_code == 400
    assert response.json()["detail"]["field"] == "claude_model"
    assert "nan-gateway" in response.json()["detail"]["detail"]


def test_el_verificador_con_el_modelo_de_una_persona_no_se_publica(login: _Login) -> None:
    response = _save(llm_model_verifier="modelo-a")
    assert response.status_code == 400
    assert response.json()["detail"]["field"] == "llm_model_verifier"


def test_sin_anuncio_no_se_publica_el_motor_claude(
    login: _Login, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(app.state, "engines_reader", lambda: None, raising=False)
    response = _save(review_engine="claude")
    assert response.status_code == 400
    assert response.json()["detail"]["field"] == "review_engine"


def test_sin_anuncio_se_publica_un_dial_que_no_es_del_motor(
    login: _Login, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(app.state, "engines_reader", lambda: None, raising=False)
    values = initial_values(get_settings(), {})
    response = _save(llm_max_findings=values["llm_max_findings"] + 1)
    assert response.status_code == 200
    assert login.calls == []


def test_pasar_el_cli_al_cluster_suelta_lo_que_esperaba_a_anthropic(login: _Login) -> None:
    assert _save(claude_model="deepseek-v4-flash").status_code == 200
    assert login.calls == ["cluster"]


def test_volver_a_claude_suelta_lo_que_esperaba_al_cluster(
    login: _Login, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "claude_model", "deepseek-v4-flash")
    assert _save(claude_model="claude").status_code == 200
    assert login.calls == ["anthropic"]


def test_pasar_a_llm_suelta_todo_lo_aparcado_por_el_cli(
    login: _Login, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "review_engine", "claude")
    assert _save(review_engine="llm").status_code == 200
    assert sorted(login.calls) == ["anthropic", "cluster"]


def test_pasar_a_claude_con_el_mismo_modelo_no_suelta_nada(login: _Login) -> None:
    assert _save(review_engine="claude").status_code == 200
    assert login.calls == []


# --- Cuadro de mando (ME12) ----------------------------------------------------


def test_las_filas_del_cuadro_llevan_motor_y_modelos() -> None:
    import fakeredis

    from agent_review.domain.models import ReviewRequest
    from agent_review.review_meta_store import RedisReviewMetaStore
    from agent_review.web.read_model import RedisPanelReadModel

    redis_client = fakeredis.FakeRedis(decode_responses=True)
    queued = ReviewRequest(
        repo="acme/app",
        pr_id=1,
        head_sha="",
        pipeline_id="panel-claude",
        launch=True,
        engine="claude",
    )
    mounted = ReviewRequest(repo="acme/app", pr_id=2, head_sha="abc", pipeline_id="7")
    redis_client.rpush("reviews:jobs", queued.model_dump_json(), mounted.model_dump_json())
    RedisReviewMetaStore(url="redis://x", client=redis_client).save(
        mounted.review_key,
        pr_id=2,
        pr_title="",
        engine="llm",
        models={"correctness": "modelo-a"},
    )
    model = RedisPanelReadModel(url="redis://x", budget_total=1000, client=redis_client)

    rows = {item.pr_id: item for item in model.state().queue}

    assert (rows[1].engine, rows[1].models) == ("claude", {})
    assert (rows[2].engine, rows[2].models) == ("llm", {"correctness": "modelo-a"})
    assert model.review_choice(mounted.review_key) == ("llm", {"correctness": "modelo-a"})
    assert model.review_choice(queued.review_key) is None
