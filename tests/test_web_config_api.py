"""Contrato HTTP de la configuración de diales (027, 029 P9).

`test_panel_config.py` prueba la semántica pura (validación, diff contra el inicial,
conflicto de revisión, candado). Aquí se prueba lo que ve un cliente de la API: los
códigos y el cuerpo de `GET /api/config` y `POST /config`. Nació al retirar
`tests/test_web_ui.py` en el bloque R de la 029: esas comprobaciones se hacían sobre
el HTML y su equivalente es la API, no el formulario.

Los fakes se inyectan en `app.state`, como en `test_web.py`: ni Redis ni Postgres.
"""

from __future__ import annotations

import pytest
from panel_accounts import AuthedClient, sesion_id

from agent_review.config_store import ConfigReadError, MemoryConfigStore
from agent_review.output_budgets import output_budgets
from agent_review.panel_config import initial_values
from agent_review.settings import get_settings
from agent_review.web.main import app

client = AuthedClient(app)


class _Pins:
    """Read model mínimo: `GET /api/config` solo le pide las revisiones fijadas."""

    def dial_pins(self) -> list[tuple[str, int]]:
        return []


@pytest.fixture
def store(monkeypatch: pytest.MonkeyPatch) -> MemoryConfigStore:
    memory = MemoryConfigStore()
    monkeypatch.setattr(app.state, "config_store", memory, raising=False)
    # Sin esto, la dependencia del read model intenta un pool de Postgres real.
    monkeypatch.setattr(app.state, "read_model", _Pins(), raising=False)
    return memory


# --- Lectura ---------------------------------------------------------------------


def test_el_documento_vacio_trae_los_defaults_del_codigo(store: MemoryConfigStore) -> None:
    body = client.get("/api/config").json()

    assert body["revision"] == 0
    assert body["values"] == {}
    assert body["initial"]["llm_max_findings"] == 10
    assert body["factory"] == body["initial"]
    assert body["output_budgets"] == output_budgets()


def test_el_inicial_es_lo_publicado_y_fabrica_el_default(store: MemoryConfigStore) -> None:
    store.publish(expected=0, overrides={"llm_max_findings": 4}, actor="ana")

    body = client.get("/api/config").json()

    assert body["initial"]["llm_max_findings"] == 4
    assert body["factory"]["llm_max_findings"] == 10


# --- Escritura -------------------------------------------------------------------


def test_guardar_publica_el_documento_entero(store: MemoryConfigStore) -> None:
    values = initial_values(get_settings(), {})
    values["llm_max_findings"] = values["llm_max_findings"] + 1

    response = client.post("/config", json={"revision": 0, "values": values})

    assert response.status_code == 200
    assert response.json() == {"revision": 1}
    saved = store.read().overrides
    assert saved["llm_max_findings"] == values["llm_max_findings"]
    assert set(saved) == set(values)


def test_una_revision_vieja_no_escribe(store: MemoryConfigStore) -> None:
    values = initial_values(get_settings(), {})
    store.publish(expected=0, overrides={"scope_ignore": "vendor/"}, actor="ana")

    response = client.post("/config", json={"revision": 0, "values": values})

    assert response.status_code == 409
    assert response.json()["detail"]["revision"] == 1
    assert store.read().overrides == {"scope_ignore": "vendor/"}


def test_un_formulario_pintado_con_otros_iniciales_pide_recargar(
    store: MemoryConfigStore,
) -> None:
    """Un default cambiado con la página abierta no se convierte en override."""
    values = initial_values(get_settings(), {})
    painted = dict(values)
    painted["llm_max_findings"] = values["llm_max_findings"] + 5

    response = client.post("/config", json={"revision": 0, "values": values, "initial": painted})

    assert response.status_code == 409
    assert response.json()["detail"]["stale"] is True
    assert store.read().revision == 0


def test_un_entero_vacio_es_400_y_no_publica_cero(store: MemoryConfigStore) -> None:
    values = initial_values(get_settings(), {})
    values["llm_max_findings"] = ""

    response = client.post("/config", json={"revision": 0, "values": values})

    assert response.status_code == 400
    assert response.json()["detail"]["field"] == "llm_max_findings"
    assert store.read().revision == 0


@pytest.mark.parametrize(
    "url", ["javascript:alert(1)", "eu.smith.langchain.com/o/1", "ftp://smith.langchain.com"]
)
def test_la_url_del_proyecto_de_langsmith_que_no_es_http_es_400(
    store: MemoryConfigStore, url: str
) -> None:
    """079 D9: la ficha la pone en un `href`; solo vale una URL `http(s)` con host."""
    values = initial_values(get_settings(), {})
    values["langsmith_project_url"] = url

    response = client.post("/config", json={"revision": 0, "values": values})

    assert response.status_code == 400
    assert response.json()["detail"]["field"] == "langsmith_project_url"
    assert store.read().revision == 0


@pytest.mark.parametrize(
    "endpoint", ["", "https://attacker.example", "http://eu.api.smith.langchain.com"]
)
def test_el_endpoint_de_langsmith_que_no_es_su_api_es_400(
    store: MemoryConfigStore, endpoint: str
) -> None:
    """El endpoint recibe `LANGSMITH_API_KEY` y los prompts: solo la API de LangSmith."""
    values = initial_values(get_settings(), {})
    values["langsmith_endpoint"] = endpoint

    response = client.post("/config", json={"revision": 0, "values": values})

    assert response.status_code == 400
    assert response.json()["detail"]["field"] == "langsmith_endpoint"
    assert store.read().revision == 0


def test_un_cuerpo_que_no_es_objeto_es_400_no_422(store: MemoryConfigStore) -> None:
    """Un array da `422` con pydantic; el resto de comandos del panel da `400`."""
    assert client.post("/config", json=[1, 2, 3]).status_code == 400


# --- Rol y candado ---------------------------------------------------------------


def test_el_lector_lee_la_configuracion_y_no_puede_guardar(store: MemoryConfigStore) -> None:
    headers = {"X-Panel-Session": sesion_id("leo")}

    assert client.get("/api/config", headers=headers).status_code == 200
    rejected = client.post("/config", json={"revision": 0, "values": {}}, headers=headers)

    assert rejected.status_code == 403


def test_no_hay_candado_y_cualquier_dial_se_publica(store: MemoryConfigStore) -> None:
    """040 D1: `/api/config` ya no trae `locked` y ningún dial lo fija el despliegue."""
    settings = get_settings()
    initial = initial_values(settings, {})

    body = client.get("/api/config").json()
    assert "locked" not in body

    values = dict(initial)
    values["llm_max_findings"] = initial["llm_max_findings"] + 1
    saved = client.post("/config", json={"revision": 0, "values": values})
    assert saved.status_code == 200
    assert store.read().overrides["llm_max_findings"] == values["llm_max_findings"]


# --- Postgres caído --------------------------------------------------------------


class _Caido:
    def read(self) -> object:
        raise ConfigReadError("caido")

    def publish(self, **kwargs: object) -> object:
        del kwargs
        raise ConfigReadError("caido")

    def history(self) -> object:
        return ()


def test_si_el_almacen_no_contesta_es_503_y_no_400(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Un Postgres caído es infraestructura, no un formulario mal rellenado."""
    monkeypatch.setattr(app.state, "config_store", _Caido(), raising=False)
    values = initial_values(get_settings(), {})
    values["llm_max_findings"] = values["llm_max_findings"] + 1

    assert client.get("/api/config").status_code == 503
    assert client.post("/config", json={"revision": 0, "values": values}).status_code == 503


# --- Diales documento (040 D7, D8) ----------------------------------------------


def test_los_diales_documento_se_leen_como_objetos(store: MemoryConfigStore) -> None:
    body = client.get("/api/config").json()

    assert body["documents"] == [
        "autonomy_policy",
        "models_registry",
        "node_prompts",
        "repo_profile",
    ]
    for name in body["documents"]:
        assert isinstance(body["initial"][name], dict)
        assert isinstance(body["factory"][name], dict)
    assert body["factory"]["repo_profile"]["repo"] == "cqm/emotivoo-v2"
    assert "bindings" not in body["factory"]["models_registry"]
    assert body["factory"]["llm_model_verifier"] == "deepseek-v4-flash-revisor"
    assert "max_autonomy" not in body["factory"]["autonomy_policy"]


def test_un_documento_se_publica_como_texto_yaml_o_como_objeto(
    store: MemoryConfigStore,
) -> None:
    values = initial_values(get_settings(), {})
    painted = dict(values)
    values["repo_profile"] = "repo: acme/app\nverify: [lint]\nchecks:\n  lint: make lint\n"

    response = client.post("/config", json={"revision": 0, "values": values, "initial": painted})

    assert response.status_code == 200, response.json()
    assert store.read().overrides["repo_profile"] == {
        "repo": "acme/app",
        "verify": ["lint"],
        "checks": {"lint": "make lint"},
    }
    # El inicial pintado como objeto se compara con lo publicado (no hay 409).
    body = client.get("/api/config").json()
    again = dict(body["initial"])
    again["repo_profile"] = {**body["initial"]["repo_profile"], "verify": ["checks"]}
    again["repo_profile"]["checks"] = {"checks": "make check"}
    response = client.post(
        "/config", json={"revision": 1, "values": again, "initial": body["initial"]}
    )
    assert response.status_code == 200, response.json()
    assert store.read().overrides["repo_profile"]["verify"] == ["checks"]


def test_un_yaml_que_no_parsea_es_400_con_la_linea(store: MemoryConfigStore) -> None:
    values = initial_values(get_settings(), {})
    values["autonomy_policy"] = "version: 1\nrules:\n  - when: {severity: [P0\n"

    response = client.post("/config", json={"revision": 0, "values": values})

    assert response.status_code == 400
    detail = response.json()["detail"]
    assert detail["field"] == "autonomy_policy"
    assert "línea" in detail["detail"]
    assert store.read().revision == 0


def test_un_documento_que_no_cumple_su_cargador_es_400(store: MemoryConfigStore) -> None:
    cases = {
        "autonomy_policy": {"rules": [{"when": {"color": "rojo"}, "action": "report"}]},
        "repo_profile": {"verify": ["lint"]},
        "models_registry": {"version": 1, "bindings": {"correctness": "fantasma"}},
    }
    for name, document in cases.items():
        values = initial_values(get_settings(), {})
        values[name] = document
        response = client.post("/config", json={"revision": 0, "values": values})
        assert response.status_code == 400, name
        detail = response.json()["detail"]
        assert detail["field"] == name
        if name == "models_registry":
            assert "0017" in detail["detail"]
            assert "Nodos" in detail["detail"]
    # El techo de autonomía es otro dial: no se cuela por la política.
    values = initial_values(get_settings(), {})
    values["autonomy_policy"] = {**values["autonomy_policy"], "max_autonomy": "fix_auto"}
    response = client.post("/config", json={"revision": 0, "values": values})
    assert response.status_code == 400
    assert "max_autonomy" in response.json()["detail"]["detail"]
    assert store.read().revision == 0


def test_una_clave_del_registro_que_no_resuelve_es_400(store: MemoryConfigStore) -> None:
    """040 D8: `api_key` es una referencia `${VAR}` a un secreto del entorno."""
    for api_key in ("${NO_EXISTE}", "sk-en-claro", "${PANEL_SESSION_SECRET}"):
        values = initial_values(get_settings(), {})
        registry = values["models_registry"]
        assert isinstance(registry, dict)
        values["models_registry"] = {
            **registry,
            "providers": {"nan": {**registry["providers"]["nan"], "api_key": api_key}},
        }
        response = client.post("/config", json={"revision": 0, "values": values})
        assert response.status_code == 400, api_key
        assert response.json()["detail"]["field"] == "models_registry"
    assert store.read().revision == 0


def test_publicar_un_techo_o_un_presupuesto_incoherente_es_400(store: MemoryConfigStore) -> None:
    """049 D2 y D6: el mensaje nombra el modelo y los valores."""
    values = initial_values(get_settings(), {})
    registry = values["models_registry"]
    assert isinstance(registry, dict)
    models = {name: dict(spec) for name, spec in registry["models"].items()}
    models["gemma4"] = {
        **models["gemma4"],
        "max_output_tokens": 1000,
        "reasoning_min_max_tokens": 2000,
    }
    values["models_registry"] = {**registry, "models": models}
    response = client.post("/config", json={"revision": 0, "values": values})
    assert response.status_code == 400
    detail = response.json()["detail"]["detail"]
    assert "gemma4" in detail
    assert "2000" in detail
    assert "1000" in detail

    values = initial_values(get_settings(), {})
    registry = values["models_registry"]
    assert isinstance(registry, dict)
    models = {name: dict(spec) for name, spec in registry["models"].items()}
    models["qwen3.8-flash"] = {
        **models["qwen3.8-flash"],
        "output_budget_param": "max_completion_tokens",
        "params": {"reasoning_effort": "high"},
    }
    values["models_registry"] = {**registry, "models": models}
    response = client.post("/config", json={"revision": 0, "values": values})
    assert response.status_code == 400
    detail = response.json()["detail"]["detail"]
    assert "qwen3.8-flash" in detail
    assert "high" in detail
    assert "reasoning_min_max_tokens" in detail
    assert store.read().revision == 0


def test_un_modelo_de_rol_se_valida_contra_el_registro_que_se_publica(
    store: MemoryConfigStore,
) -> None:
    """Los diales `llm_model_<rol>` siguen funcionando con el registro como dial."""
    values = initial_values(get_settings(), {})
    values["llm_model_security"] = "glm5.3"
    assert client.post("/config", json={"revision": 0, "values": values}).status_code == 200

    # Quitar del registro un modelo que usa un rol no se publica.
    values = initial_values(get_settings(), store.read().overrides)
    registry = values["models_registry"]
    assert isinstance(registry, dict)
    models = {name: spec for name, spec in registry["models"].items() if name != "glm5.3"}
    values["models_registry"] = {**registry, "models": models}
    response = client.post("/config", json={"revision": 1, "values": values})
    assert response.status_code == 400
    assert response.json()["detail"]["field"] == "llm_model_security"

    # Un modelo nuevo en el registro se puede elegir en el mismo guardado.
    models = {**registry["models"], "nuevo": {"provider": "nan", "kind": "chat"}}
    values["models_registry"] = {**registry, "models": models}
    values["llm_model_arch"] = "nuevo"
    assert client.post("/config", json={"revision": 1, "values": values}).status_code == 200


def test_la_vista_de_la_guia_no_guarda(store: MemoryConfigStore) -> None:
    response = client.post(
        "/api/config/node-prompts/correctness/preview",
        json={"guide": "Caza el fallo de la cuenta."},
    )

    assert response.status_code == 200
    names = [section["name"] for section in response.json()["sections"]]
    sections = response.json()["sections"]
    assert names == ["normas", "contrato", "protocolo", "contexto", "material", "guia"]
    assert sections[5]["channel"] == "user"
    assert "Caza el fallo de la cuenta." in sections[5]["text"]
    # De fábrica correctness lee con herramientas: el protocolo va en la vista.
    assert "SOLO LECTURA" in sections[2]["text"]
    assert "<diff del lote>" in sections[3]["text"]
    assert store.read().revision == 0
    denied = client.post("/api/config/node-prompts/verifier/preview", json={"guide": "x"})
    assert denied.status_code == 400
    empty = client.post("/api/config/node-prompts/correctness/preview", json={"guide": "  "})
    assert empty.status_code == 400


def test_la_vista_usa_los_diales_publicados_y_el_tope_de_la_guia(
    store: MemoryConfigStore,
) -> None:
    from agent_review.node_prompts import MAX_PERSONA_CHARS

    store.publish(
        expected=0,
        overrides={
            "review_tools_roles": "correctness",
            "llm_max_findings": 3,
            "review_tools_max_turns": 6,
            "review_tools_max_calls": 9,
            "review_tools_calls_per_turn": 2,
            "review_tools_read_state": True,
            "review_tools_diff_pages_per_batch": 1,
        },
        actor="ana",
    )
    response = client.post(
        "/api/config/node-prompts/correctness/preview",
        json={"guide": "Caza el fallo de la cuenta."},
    )
    assert response.status_code == 200
    sections = {section["name"]: section["text"] for section in response.json()["sections"]}
    assert "SOLO LECTURA" in sections["protocolo"]
    assert "git_blame" not in sections["protocolo"]
    assert "LECTURAS" in sections["protocolo"]
    assert "read_diff" in sections["protocolo"]
    assert sections["protocolo"].count("SOLO LECTURA") == 1
    assert "6 turns, 9 tool requests and 2 requests per turn" in sections["contrato"]
    assert "Como máximo 3 hallazgos." in sections["contrato"]

    plain = client.post(
        "/api/config/node-prompts/security/preview",
        json={"guide": "Caza el fallo de la cuenta."},
    )
    assert plain.status_code == 200
    plain_sections = {section["name"]: section["text"] for section in plain.json()["sections"]}
    assert plain_sections["protocolo"] == ""
    assert "You have no tools." in plain_sections["contrato"]

    too_long = client.post(
        "/api/config/node-prompts/correctness/preview",
        json={"guide": "x" * (MAX_PERSONA_CHARS + 1)},
    )
    assert too_long.status_code == 400
    assert store.read().revision == 1


def test_la_vista_nombra_git_solo_si_hay_runner(
    store: MemoryConfigStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = get_settings()
    monkeypatch.setattr(
        "agent_review.web.config_api.get_settings",
        lambda: base.model_copy(update={"sandbox_runner_url": "http://runner:8099"}),
    )
    store.publish(expected=0, overrides={"review_tools_roles": "correctness"}, actor="ana")
    response = client.post(
        "/api/config/node-prompts/correctness/preview",
        json={"guide": "Caza el fallo de la cuenta."},
    )
    assert response.status_code == 200
    protocol = next(
        section["text"] for section in response.json()["sections"] if section["name"] == "protocolo"
    )
    assert "git_blame" in protocol
    assert "git_log" in protocol
    assert "git_show" in protocol

    monkeypatch.setattr(
        "agent_review.web.config_api.get_settings",
        lambda: base.model_copy(update={"sandbox_runner_url": "   "}),
    )
    bare = client.post(
        "/api/config/node-prompts/correctness/preview",
        json={"guide": "Caza el fallo de la cuenta."},
    )
    bare_protocol = next(
        section["text"] for section in bare.json()["sections"] if section["name"] == "protocolo"
    )
    assert "git_blame" not in bare_protocol
