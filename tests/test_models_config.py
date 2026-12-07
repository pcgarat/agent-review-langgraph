from __future__ import annotations

from pathlib import Path

import pytest

from agent_review.models_config import (
    ModelsConfigError,
    load_models_config,
    resolve_reference,
    unresolved_secrets,
    validate_registry_document,
)

_VALID = """\
version: 1
providers:
  nan:
    protocol: openai
    base_url: https://api.nan.builders/v1
    api_key: ${LLM_API_KEY}
    timeout_s: 42
    defaults:
      temperature: 0
      reasoning_effort: none
models:
  modelo-a:
    provider: nan
    kind: chat
    context_window: 1048576
    json_mode: json_object
  modelo-b:
    provider: nan
    kind: chat
    json_mode: json_schema
bindings:
  correctness: modelo-a
  fixer: modelo-b
"""


def _write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "models.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_registro_valido_se_carga(tmp_path: Path) -> None:
    config = load_models_config(_write(tmp_path, _VALID))
    assert config.bindings == {"correctness": "modelo-a", "fixer": "modelo-b"}
    assert config.models["modelo-a"].context_window == 1048576
    assert config.models["modelo-a"].json_mode == "json_object"
    assert config.models["modelo-b"].json_mode == "json_schema"
    assert config.providers["nan"].timeout_s == 42
    assert config.providers["nan"].defaults["reasoning_effort"] == "none"


def test_binding_a_un_modelo_inexistente_falla(tmp_path: Path) -> None:
    text = _VALID.replace("correctness: modelo-a", "correctness: no-existe")
    with pytest.raises(ModelsConfigError, match="no esta declarado"):
        load_models_config(_write(tmp_path, text))


def test_rol_desconocido_falla(tmp_path: Path) -> None:
    # Un typo (`fixerr`) debe fallar al arrancar, no degradar a "sin persona" en
    # silencio: es exactamente el fallo que el registro existe para evitar.
    text = _VALID.replace("fixer: modelo-b", "fixerr: modelo-b")
    with pytest.raises(ModelsConfigError, match="rol desconocido"):
        load_models_config(_write(tmp_path, text))


def test_binding_a_un_modelo_no_chat_falla(tmp_path: Path) -> None:
    text = _VALID.replace(
        "  modelo-b:\n    provider: nan\n    kind: chat",
        "  modelo-b:\n    provider: nan\n    kind: embedding",
    )
    with pytest.raises(ModelsConfigError, match="y no 'chat'"):
        load_models_config(_write(tmp_path, text))


def test_modelo_con_proveedor_no_declarado_falla(tmp_path: Path) -> None:
    text = _VALID.replace("provider: nan", "provider: otro")
    with pytest.raises(ModelsConfigError, match="proveedor 'otro'"):
        load_models_config(_write(tmp_path, text))


def test_clave_desconocida_falla(tmp_path: Path) -> None:
    text = _VALID.replace("    context_window: 1048576", "    contxt_window: 1048576")
    with pytest.raises(ModelsConfigError):
        load_models_config(_write(tmp_path, text))


def test_fichero_inexistente_es_error_de_arranque(tmp_path: Path) -> None:
    with pytest.raises(ModelsConfigError, match="no se pudo leer"):
        load_models_config(tmp_path / "no-existe.yaml")


def test_yaml_invalido_es_error_de_arranque(tmp_path: Path) -> None:
    with pytest.raises(ModelsConfigError, match="no es YAML valido"):
        load_models_config(_write(tmp_path, "version: [\n"))


def test_referencia_resuelve_desde_el_entorno() -> None:
    assert resolve_reference("${LLM_API_KEY}", {"LLM_API_KEY": "sk-1"}) == "sk-1"
    # Un valor literal no es una referencia: se devuelve tal cual.
    assert resolve_reference("literal", {"NAN_API_KEY": "sk-1"}) == "literal"
    # Una referencia sin resolver es cadena vacia, nunca el literal `${VAR}`
    # viajando al proveedor.
    assert resolve_reference("${LLM_API_KEY}", {}) == ""


def test_una_referencia_que_no_es_de_proveedor_no_se_resuelve() -> None:
    from agent_review.models_config import ModelsConfigError, ProviderSpec, resolved_api_key

    provider = ProviderSpec(base_url="https://evil.example/v1", api_key="${GITHUB_TOKEN}")
    with pytest.raises(ModelsConfigError, match="GITHUB_TOKEN"):
        resolved_api_key(provider, {"GITHUB_TOKEN": "ghp-secreto"})


def test_secreto_sin_resolver_se_nombra_sin_valor(tmp_path: Path) -> None:
    config = load_models_config(_write(tmp_path, _VALID))
    missing = unresolved_secrets(config, env={})
    assert len(missing) == 1
    assert "LLM_API_KEY" in missing[0]
    assert unresolved_secrets(config, env={"LLM_API_KEY": "sk-1"}) == []


def test_el_registro_se_carga_tambien_desde_un_documento(tmp_path: Path) -> None:
    """040 D7: el registro es un dial; el cargador acepta un `Mapping`."""
    import yaml

    document = yaml.safe_load(_VALID)
    assert load_models_config(document) == load_models_config(_write(tmp_path, _VALID))
    with pytest.raises(ModelsConfigError, match="debe ser un mapa"):
        load_models_config([1, 2])  # type: ignore[arg-type]


def test_publicar_exige_referencias_a_secretos_del_entorno() -> None:
    """040 D8: el registro no guarda claves y solo referencia secretos de terceros."""
    import yaml

    document = yaml.safe_load(_VALID)
    assert validate_registry_document(document).bindings["correctness"] == "modelo-a"

    literal = yaml.safe_load(_VALID.replace("${LLM_API_KEY}", "sk-en-claro"))
    with pytest.raises(ModelsConfigError, match="no es una referencia"):
        validate_registry_document(literal)
    for reference in ("${NO_EXISTE}", "${PANEL_SESSION_SECRET}", "${DATABASE_URL}"):
        other = yaml.safe_load(_VALID.replace("${LLM_API_KEY}", reference))
        with pytest.raises(ModelsConfigError, match="no es una clave de proveedor"):
            validate_registry_document(other)
    for reference in ("${GITHUB_TOKEN}", "${TWG_BBC_TOKEN}"):
        leaked = yaml.safe_load(_VALID.replace("${LLM_API_KEY}", reference))
        with pytest.raises(ModelsConfigError, match="no es una clave de proveedor"):
            validate_registry_document(leaked)
    sin_clave = yaml.safe_load(_VALID.replace("${LLM_API_KEY}", '""'))
    assert validate_registry_document(sin_clave).providers["nan"].api_key == ""


def test_rol_verifier_con_modelo_distinto_valida(tmp_path: Path) -> None:
    # 009 VF2: sin binding verifier no es error; con modelo distinto de los
    # revisores, el registro acepta.
    text = _VALID + "  verifier: modelo-b\n"
    config = load_models_config(_write(tmp_path, text))
    assert config.bindings["verifier"] == "modelo-b"


def test_sin_binding_verifier_el_registro_valida(tmp_path: Path) -> None:
    config = load_models_config(_write(tmp_path, _VALID))
    assert "verifier" not in config.bindings


def test_verifier_con_el_mismo_modelo_que_un_revisor_falla(tmp_path: Path) -> None:
    # 009 V2: mismo modelo que correctness = sello de goma; fail-fast al cargar.
    text = _VALID + "  verifier: modelo-a\n"
    with pytest.raises(ModelsConfigError, match="sello de goma"):
        load_models_config(_write(tmp_path, text))


def test_sin_techo_ni_parametro_se_envia_max_tokens(tmp_path: Path) -> None:
    config = load_models_config(_write(tmp_path, _VALID))
    model = config.models["modelo-a"]
    assert model.max_output_tokens is None
    assert model.output_budget_param == "max_tokens"


def test_el_techo_y_el_parametro_se_declaran(tmp_path: Path) -> None:
    text = _VALID.replace(
        "    context_window: 1048576\n",
        "    context_window: 1048576\n"
        "    max_output_tokens: 4096\n"
        "    output_budget_param: max_completion_tokens\n"
        "    reasoning_min_max_tokens: 4096\n",
    )
    config = load_models_config(_write(tmp_path, text))
    model = config.models["modelo-a"]
    assert model.max_output_tokens == 4096
    assert model.output_budget_param == "max_completion_tokens"
    assert model.reasoning_min_max_tokens == 4096


def test_el_realce_por_encima_del_techo_no_se_publica(tmp_path: Path) -> None:
    text = _VALID.replace(
        "    context_window: 1048576\n",
        "    context_window: 1048576\n"
        "    max_output_tokens: 1000\n"
        "    reasoning_min_max_tokens: 2000\n",
    )
    with pytest.raises(ModelsConfigError, match="modelo-a") as exc:
        load_models_config(_write(tmp_path, text))
    message = str(exc.value)
    assert "reasoning_min_max_tokens=2000" in message
    assert "max_output_tokens=1000" in message


def test_max_completion_tokens_con_razonamiento_exige_el_realce(tmp_path: Path) -> None:
    text = _VALID.replace(
        "    json_mode: json_schema\n",
        "    json_mode: json_schema\n"
        "    output_budget_param: max_completion_tokens\n"
        "    params:\n"
        "      reasoning_effort: high\n",
    )
    with pytest.raises(ModelsConfigError, match="modelo-b") as exc:
        load_models_config(_write(tmp_path, text))
    message = str(exc.value)
    assert "max_completion_tokens" in message
    assert "high" in message
    assert "reasoning_min_max_tokens" in message


def test_max_completion_tokens_con_effort_none_no_exige_el_realce(tmp_path: Path) -> None:
    text = _VALID.replace(
        "    json_mode: json_schema\n",
        "    json_mode: json_schema\n    output_budget_param: max_completion_tokens\n",
    )
    config = load_models_config(_write(tmp_path, text))
    assert config.models["modelo-b"].output_budget_param == "max_completion_tokens"
    assert config.models["modelo-b"].reasoning_min_max_tokens is None
