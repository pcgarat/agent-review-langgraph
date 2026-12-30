from __future__ import annotations

import os
from typing import Any

import pytest

from agent_review.models_registry import ModelRegistry

pytestmark = pytest.mark.live


def _registry() -> ModelRegistry:
    from agent_review.settings import get_settings

    return ModelRegistry.from_settings(get_settings())


@pytest.mark.skipif(
    not os.environ.get("LLM_API_KEY"), reason="define LLM_API_KEY para el smoke real"
)
def test_los_modelos_bindeados_existen_en_el_catalogo() -> None:
    """Todos los modelos bindeados aparecen en `GET /v1/models` del proveedor."""
    registry = _registry()
    problems = registry.probe()
    assert not problems, "\n".join(str(p) for p in problems)


@pytest.mark.skipif(
    not os.environ.get("LLM_API_KEY"), reason="define LLM_API_KEY para el smoke real"
)
def test_las_capacidades_declaradas_se_cumplen() -> None:
    """El registro declara capacidades que la API no publica: se comprueban aqui.

    Para cada modelo bindeado se pide el JSON mode que declara y se exige una
    respuesta con contenido. Un `json_schema` no soportado da 400; un razonador con
    el presupuesto justo puede dar `content: null`, que es el fallo silencioso que
    el adaptador convierte en `LlmError`.
    """
    import httpx

    from agent_review.models_config import role_dials

    settings = _settings()
    config = ModelRegistry.from_settings(settings, gated=False).config
    env = {name.upper(): str(getattr(settings, name)) for name in type(settings).model_fields}
    models = dict.fromkeys(
        model for model in role_dials(settings).values() if model and model != "off"
    )
    for model_name in models:
        model = config.models[model_name]
        provider = config.provider_of(model_name)
        key = env.get("LLM_API_KEY", "")
        # El suelo de razonamiento, como en el adaptador: un razonador con 256
        # tokens agota el tope en reasoning_content y devuelve content: null.
        budget = max(256, model.reasoning_min_max_tokens or 0)
        response = httpx.post(
            f"{provider.base_url.rstrip('/')}/chat/completions",
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
            json={
                "model": config.api_model_of(model_name),
                "messages": [{"role": "user", "content": 'Devuelve JSON valido {"ok": true}'}],
                "max_tokens": budget,
                **config.params_of(model_name),
                **(_response_format(model.json_mode) if model.json_mode else {}),
            },
            timeout=provider.timeout_s,
        )
        assert response.status_code == 200, (
            f"{model_name}: el proveedor rechazo el JSON mode declarado "
            f"({model.json_mode}): {response.text[:200]}"
        )
        data = response.json()
        content = data["choices"][0]["message"].get("content")
        assert content, (
            f"{model_name}: respuesta sin contenido (finish_reason="
            f"{data['choices'][0].get('finish_reason')}); revisa reasoning_effort/max_tokens"
        )


def _response_format(json_mode: str) -> dict[str, Any]:
    """El `response_format` que manda el adaptador para este modo (049)."""
    if json_mode == "json_object":
        return {"type": "json_object"}
    return {
        "type": "json_schema",
        "json_schema": {"name": "response", "schema": {}, "strict": False},
    }


def _settings():  # noqa: ANN202
    from agent_review.settings import get_settings

    return get_settings()
