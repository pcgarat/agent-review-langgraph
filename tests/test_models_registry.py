from __future__ import annotations

from pathlib import Path

import httpx
import yaml
from dials import SIN_MODELOS

from agent_review.models_registry import ModelRegistry
from agent_review.settings import Settings

_CONFIG = """\
version: 1
providers:
  nan:
    base_url: https://api.nan.builders/v1
    api_key: ${LLM_API_KEY}
    timeout_s: 30
    defaults:
      reasoning_effort: none
models:
  modelo-a: {provider: nan, kind: chat, json_mode: json_object}
  modelo-b: {provider: nan, kind: chat, json_mode: json_schema}
  modelo-c: {provider: nan, kind: chat}
"""


def _settings(tmp_path: Path, text: str = _CONFIG, **overrides) -> Settings:
    """El registro es el dial `models_registry` (040 D7)."""
    del tmp_path
    base = {
        **SIN_MODELOS,
        "llm_reviewer_enabled": True,
        "models_registry": yaml.safe_load(text),
        "llm_model_correctness": "modelo-a",
        "llm_model_security": "modelo-a",
        "llm_model_fixer": "modelo-b",
        "llm_model_verifier": "",
        "llm_api_key": "sk-test",
    }
    base.update(overrides)
    return Settings(**base)


def test_cada_rol_resuelve_su_modelo(tmp_path: Path) -> None:
    registry = ModelRegistry.from_settings(_settings(tmp_path))
    assert registry.model_for("correctness") == "modelo-a"
    assert registry.model_for("fixer") == "modelo-b"
    # El rol sin binding no tiene puerto (la persona no se construye).
    assert registry.model_for("arch") is None
    assert registry.port_for("arch") is None
    assert registry.model_for("verifier") is None


def test_verifier_independiente_resuelve_su_puerto(tmp_path: Path) -> None:
    registry = ModelRegistry.from_settings(_settings(tmp_path, llm_model_verifier="modelo-c"))
    assert registry.model_for("verifier") == "modelo-c"
    assert registry.port_for("verifier") is not None
    assert registry.port_for("verifier") is not registry.port_for("correctness")


def test_roles_con_el_mismo_modelo_comparten_puerto(tmp_path: Path) -> None:
    registry = ModelRegistry.from_settings(_settings(tmp_path))
    # `correctness` y `security` apuntan al mismo modelo: una sola instancia.
    assert registry.port_for("correctness") is registry.port_for("security")
    assert registry.port_for("correctness") is not registry.port_for("fixer")


def test_desactivado_no_hay_registro(tmp_path: Path) -> None:
    registry = ModelRegistry.from_settings(_settings(tmp_path, llm_reviewer_enabled=False))
    assert registry.port_for("correctness") is None
    assert registry.config.models == {}


def test_probe_detecta_un_modelo_inexistente(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == "Bearer sk-test"
        return httpx.Response(200, json={"data": [{"id": "modelo-a"}, {"id": "otro"}]})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    registry = ModelRegistry.from_settings(_settings(tmp_path))
    problems = registry.probe(client=client)
    # `modelo-b` (el del fixer) no esta en el catalogo: el fallo que hoy se
    # descubriria en la primera review, no en el arranque.
    assert len(problems) == 1
    assert "modelo-b" in str(problems[0])
    assert problems[0].fatal, "un modelo que no existe es configuracion rota"


def test_probe_un_dial_que_no_esta_en_el_registro_es_fatal(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError(request.url)

    registry = ModelRegistry.from_settings(
        _settings(
            tmp_path,
            llm_model_correctness="fantasma",
            llm_model_security="",
            llm_model_fixer="",
            llm_model_verifier="",
        )
    )
    problems = registry.probe(client=httpx.Client(transport=httpx.MockTransport(handler)))
    assert len(problems) == 1
    assert "fantasma" in str(problems[0])
    assert "no esta en el registro" in str(problems[0])
    assert problems[0].fatal


def test_probe_sin_problemas_si_todo_esta(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"data": [{"id": "modelo-a"}, {"id": "modelo-b"}]})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    registry = ModelRegistry.from_settings(_settings(tmp_path))
    assert registry.probe(client=client) == []


def test_probe_soporta_un_proveedor_caido(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, text="boom")

    client = httpx.Client(transport=httpx.MockTransport(handler))
    registry = ModelRegistry.from_settings(_settings(tmp_path))
    problems = registry.probe(client=client)
    assert len(problems) == 1
    assert "no se pudo consultar" in str(problems[0])
    assert not problems[0].fatal, "la red caida no debe impedir el arranque"


def test_probe_una_credencial_rechazada_avisa_sin_tumbar_el_arranque(tmp_path: Path) -> None:
    """037 AR11: el worker sirve tambien al motor `claude`; una clave del LLM que no
    vale deja el motor `llm` sin servicio, no el worker entero."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, text="unauthorized")

    client = httpx.Client(transport=httpx.MockTransport(handler))
    registry = ModelRegistry.from_settings(_settings(tmp_path))
    problems = registry.probe(client=client)
    assert len(problems) == 1
    assert not problems[0].fatal
    assert "401" in str(problems[0])
    assert "motor llm" in str(problems[0])


_ALIAS = """\
version: 1
providers:
  nan:
    base_url: https://api.nan.builders/v1
    api_key: ${LLM_API_KEY}
    defaults:
      temperature: 0
      reasoning_effort: none
models:
  real: {provider: nan, kind: chat, json_mode: json_object}
  real-revisor:
    provider: nan
    api_model: real
    kind: chat
    json_mode: json_object
    reasoning_min_max_tokens: 65536
    params:
      reasoning_effort: high
"""


def test_alias_de_modelo_con_parametros_propios(tmp_path: Path) -> None:
    # 021 R10: el revisor y el fixer usan el mismo modelo real; solo el revisor
    # razona. Los `params` del modelo pisan los `defaults` del proveedor.
    registry = ModelRegistry.from_settings(
        _settings(
            tmp_path,
            _ALIAS,
            llm_model_correctness="real-revisor",
            llm_model_fixer="real",
            llm_model_security="",
        )
    )
    reviewer = registry.port_for("correctness")
    fixer = registry.port_for("fixer")

    assert reviewer is not fixer
    assert reviewer._model == "real"  # type: ignore[union-attr]
    assert reviewer._defaults == {"temperature": 0, "reasoning_effort": "high"}  # type: ignore[union-attr]
    assert fixer._model == "real"  # type: ignore[union-attr]
    assert fixer._defaults == {"temperature": 0, "reasoning_effort": "none"}  # type: ignore[union-attr]


def test_probe_contrasta_el_nombre_de_api_del_alias(tmp_path: Path) -> None:
    # El proveedor lista `real`, no `real-revisor`: el alias no es un modelo inexistente.
    registry = ModelRegistry.from_settings(
        _settings(
            tmp_path,
            _ALIAS,
            llm_model_correctness="real-revisor",
            llm_model_fixer="real",
            llm_model_security="",
        )
    )
    transport = httpx.MockTransport(
        lambda request: httpx.Response(200, json={"data": [{"id": "real"}]})
    )
    assert registry.probe(client=httpx.Client(transport=transport)) == []


class _Store:
    """Almacén de diales mínimo: lo publicado y cuántas veces se leyó."""

    def __init__(self, overrides: dict[str, object]) -> None:
        self.overrides = overrides
        self.revision = 1

    def read(self) -> object:
        from agent_review.config_store import Publication

        return Publication(self.revision, dict(self.overrides), "ana", None)


def test_el_proveedor_rehace_el_registro_cuando_cambia_lo_publicado(tmp_path: Path) -> None:
    """040 D7: un único proveedor; el registro sigue a la revisión publicada."""
    from agent_review.models_registry import RegistryProvider

    store = _Store({"models_registry": yaml.safe_load(_CONFIG)})
    provider = RegistryProvider(_settings(tmp_path), store)
    first = provider.current()
    assert first.model_for("correctness") == "modelo-a"
    # Otra revisión con el mismo registro conserva el objeto (y su caché de puertos).
    store.revision, store.overrides = 2, {**store.overrides, "llm_max_findings": 3}
    assert provider.current() is first
    # Una revisión con otro dial de rol lo rehace. El documento no elige el modelo.
    store.revision, store.overrides = (
        3,
        {
            **store.overrides,
            "llm_model_correctness": "modelo-c",
        },
    )
    second = provider.current()
    assert second is not first
    assert second.model_for("correctness") == "modelo-c"
    # El worker lo pide con los `Settings` efectivos de la review: el mismo objeto.
    from agent_review.panel_config import apply_document

    effective = apply_document(_settings(tmp_path), store.overrides)
    assert provider.for_settings(effective) is second


_CAPACIDADES = """\
version: 1
providers:
  nan:
    base_url: https://api.nan.builders/v1
    api_key: ${LLM_API_KEY}
    defaults:
      reasoning_effort: none
models:
  modelo-a:
    provider: nan
    kind: chat
    context_window: 8192
    max_output_tokens: 2048
    output_budget_param: max_completion_tokens
  modelo-b: {provider: nan, kind: chat}
"""


def test_el_registro_pasa_ventana_techo_parametro_y_margen(tmp_path: Path) -> None:
    registry = ModelRegistry.from_settings(
        _settings(tmp_path, _CAPACIDADES, llm_context_safety_margin=0.25)
    )
    port = registry.port_for("correctness")
    assert port is not None
    assert port._context_window == 8192  # type: ignore[attr-defined]
    assert port._max_output_tokens == 2048  # type: ignore[attr-defined]
    assert port._output_budget_param == "max_completion_tokens"  # type: ignore[attr-defined]
    assert port._safety_margin == 0.25  # type: ignore[attr-defined]

    view = registry.for_review({"security": "modelo-a", "fixer": "modelo-b"})
    assert view._safety_margin == 0.25
    assert view.port_for("security") is port
    fixer = view.port_for("fixer")
    assert fixer is not None
    assert fixer._safety_margin == 0.25  # type: ignore[attr-defined]
    assert fixer._context_window is None  # type: ignore[attr-defined]
    assert fixer._max_output_tokens is None  # type: ignore[attr-defined]
    assert fixer._output_budget_param == "max_tokens"  # type: ignore[attr-defined]


def test_el_registro_construido_a_mano_usa_el_margen_de_fabrica() -> None:
    from agent_review.models_config import ModelsConfig

    assert ModelRegistry(ModelsConfig(), env={})._safety_margin == 0.10


def test_un_cambio_del_margen_rehace_el_registro(tmp_path: Path) -> None:
    from agent_review.models_registry import RegistryProvider

    store = _Store({"models_registry": yaml.safe_load(_CONFIG)})
    provider = RegistryProvider(_settings(tmp_path), store)
    first = provider.current()
    assert first._safety_margin == 0.10
    store.revision = 2
    store.overrides = {**store.overrides, "llm_context_safety_margin": 0.0}
    second = provider.current()
    assert second is not first
    assert second._safety_margin == 0.0


def test_sin_lectura_el_proveedor_sigue_con_el_ultimo_registro(tmp_path: Path) -> None:
    from agent_review.config_store import ConfigReadError
    from agent_review.models_registry import RegistryProvider

    store = _Store({"models_registry": yaml.safe_load(_CONFIG)})
    provider = RegistryProvider(_settings(tmp_path), store)
    first = provider.current()

    def _caido() -> object:
        raise ConfigReadError("postgres caído")

    store.read = _caido  # type: ignore[method-assign]
    assert provider.current() is first


def test_con_pasarela_se_llama_y_se_sondea_solo_a_ella(tmp_path: Path) -> None:
    """090 D2: el clon del analista no conoce la dirección del proveedor."""
    asked: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        asked.append(str(request.url))
        return httpx.Response(200, json={"data": [{"id": "modelo-a"}]})

    settings = _settings(tmp_path, llm_gateway_url="http://analista-gateway:4100/v1")
    registry = ModelRegistry.from_settings(settings)
    problems = registry.probe(client=httpx.Client(transport=httpx.MockTransport(handler)))
    assert asked == ["http://analista-gateway:4100/v1/models"]
    assert "http://analista-gateway:4100/v1/models" in str(problems[0])
    # También en la vista de una review, que reutiliza el entorno.
    view = registry.for_review({"correctness": "modelo-c"})
    for port in (registry.port_for("fixer"), view.port_for("correctness")):
        assert port.inner._base_url == "http://analista-gateway:4100/v1"


def test_sin_pasarela_se_llama_al_proveedor(tmp_path: Path) -> None:
    for vacia in ("", "  "):
        registry = ModelRegistry.from_settings(_settings(tmp_path, llm_gateway_url=vacia))
        assert registry.port_for("fixer").inner._base_url == "https://api.nan.builders/v1"
