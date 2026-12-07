from __future__ import annotations

import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from agent_review.reviewer_prompts import PERSONA_ROLES
from agent_review.settings import Settings, is_missing

# `kind` de un modelo declarado. Solo `chat` es utilizable hoy; el resto se declara
# para poder *detectarlo* y fallar con un mensaje claro, en vez de descubrir en la
# primera review que un binding apunta a un modelo de embeddings.
ModelKind = Literal["chat", "embedding", "rerank", "tts", "stt"]
JsonMode = Literal["json_object", "json_schema"]
# Nombre del parámetro con el que viaja el presupuesto de salida (049 D4).
# Sin declararlo, `max_tokens`: limita la respuesta visible. `max_completion_tokens`
# incluye el razonamiento en el mismo tope (los Qwen de nan).
OutputBudgetParam = Literal["max_tokens", "max_completion_tokens"]

# Roles que el worker puede bindear. Es un conjunto cerrado a proposito: un typo
# (`fixerr`) no debe degradar a "sin persona" en silencio, sino fallar al arrancar.
ROLES = (*PERSONA_ROLES, "fixer", "verifier")

# Roles de revision: el verificador adversarial debe usar un modelo distinto de
# todos ellos (009 V2). Sin esa independencia seria un sello de goma.
REVIEW_ROLES = PERSONA_ROLES

# `${VAR}`: la unica forma de referenciar un secreto. El valor nunca esta en el YAML.
_REFERENCE = re.compile(r"^\$\{([A-Za-z_][A-Za-z0-9_]*)\}$")

# Lo único que puede viajar como Bearer a un `base_url` publicado. El resto de
# secretos de tercero (el token del repo, el del registro, Teams) se queda en
# el proceso: el operador elige el host, no la credencial que sale.
PROVIDER_API_KEYS = frozenset({"LLM_API_KEY"})


class ModelsConfigError(ValueError):
    """El registro declarativo no es valido. Falla el arranque, no la review."""


class ProviderSpec(BaseModel):
    """Proveedor LLM. `protocol` es la puerta a otros formatos; hoy solo openai."""

    model_config = ConfigDict(extra="forbid")

    protocol: Literal["openai"] = "openai"
    base_url: str
    # Referencia (`${VAR}`) o valor literal. Se resuelve contra `Settings`.
    api_key: str = ""
    timeout_s: float = 60.0
    # Se fusiona con cada modelo del proveedor si el modelo no lo redefine.
    defaults: dict[str, Any] = Field(default_factory=dict)


class ModelSpec(BaseModel):
    """Un modelo concreto y lo que *sabe hacer*.

    Las capacidades se declaran aqui porque `/v1/models` no las expone: un
    `json_schema` pedido a un modelo que no lo soporta es un 400 **permanente**
    (la `RetryPolicy` no lo recupera y la persona degrada a 0 hallazgos).
    """

    model_config = ConfigDict(extra="forbid")

    provider: str
    kind: ModelKind = "chat"
    context_window: int | None = None
    # Techo de salida del modelo. El adaptador recorta `max_tokens` a este valor,
    # incluido el realce de `reasoning_min_max_tokens` (049 D2).
    max_output_tokens: int | None = None
    # Sin declararlo se envía `max_tokens` (049 D4).
    output_budget_param: OutputBudgetParam = "max_tokens"
    json_mode: JsonMode | None = None
    # Con razonamiento activo la API puede subir `max_tokens` por su cuenta: si se
    # declara, la estimacion de coste deja de mentir.
    reasoning_min_max_tokens: int | None = None
    # Nombre del modelo en la API. Por defecto, la clave del registro; declararlo
    # permite dos entradas sobre el mismo modelo real con parametros distintos
    # (p. ej. un revisor que razona y un fixer que no; 021 R10).
    api_model: str | None = None
    # Parametros de peticion del modelo (`reasoning_effort`, `temperature`...). Se
    # fusionan **encima** de los `defaults` del proveedor: el modelo manda.
    params: dict[str, Any] = Field(default_factory=dict)


class ModelsConfig(BaseModel):
    """Registro completo: proveedores, modelos y bindings de rol."""

    model_config = ConfigDict(extra="forbid")

    version: Literal[1] = 1
    providers: dict[str, ProviderSpec] = Field(default_factory=dict)
    models: dict[str, ModelSpec] = Field(default_factory=dict)
    bindings: dict[str, str] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _check_contract(self) -> ModelsConfig:
        for name, model in self.models.items():
            if model.provider not in self.providers:
                raise ValueError(
                    f"el modelo {name!r} referencia el proveedor {model.provider!r}, "
                    f"que no esta declarado"
                )
        for role, model_name in self.bindings.items():
            if role not in ROLES:
                raise ValueError(f"rol desconocido {role!r}; los validos son {sorted(ROLES)}")
            if model_name not in self.models:
                raise ValueError(
                    f"el rol {role!r} apunta al modelo {model_name!r}, que no esta declarado"
                )
            if self.models[model_name].kind != "chat":
                raise ValueError(
                    f"el rol {role!r} apunta al modelo {model_name!r}, que es "
                    f"{self.models[model_name].kind!r} y no 'chat'"
                )
        self._check_verifier_independence()
        self._check_output_budget()
        return self

    def _check_output_budget(self) -> None:
        """El techo de salida cabe el realce, y el razonamiento no se come el tope (049 D2, D6)."""
        for name, model in self.models.items():
            ceiling = model.max_output_tokens
            floor = model.reasoning_min_max_tokens
            if ceiling is not None and floor is not None and floor > ceiling:
                raise ValueError(
                    f"el modelo {name!r} declara reasoning_min_max_tokens={floor} "
                    f"por encima de max_output_tokens={ceiling}"
                )
            if model.output_budget_param != "max_completion_tokens" or floor is not None:
                continue
            effort = self.params_of(name).get("reasoning_effort")
            if effort == "none":
                continue
            shown = "sin declarar" if effort is None else repr(effort)
            raise ValueError(
                f"el modelo {name!r} declara output_budget_param=max_completion_tokens "
                f"con reasoning_effort={shown} y sin reasoning_min_max_tokens"
            )

    def _check_verifier_independence(self) -> None:
        """Fail-fast de 009 V2: `verifier` no puede compartir modelo con un revisor.

        Sin binding `verifier` no hay error (paso directo del nodo). Con binding,
        coincidir con cualquier rol de `REVIEW_ROLES` rompe el arranque: un sello
        de goma silencioso es peor que un worker que no arranca.
        """
        verifier_model = self.bindings.get("verifier")
        if verifier_model is None:
            return
        for role in REVIEW_ROLES:
            if self.bindings.get(role) == verifier_model:
                raise ValueError(
                    f"el rol 'verifier' no puede usar el mismo modelo que {role!r} "
                    f"({verifier_model!r}); haria de sello de goma (009 V2)"
                )

    def provider_of(self, model_name: str) -> ProviderSpec:
        return self.providers[self.models[model_name].provider]

    def api_model_of(self, model_name: str) -> str:
        """Nombre que se manda a la API: `api_model` si se declara, o la clave."""
        return self.models[model_name].api_model or model_name

    def params_of(self, model_name: str) -> dict[str, Any]:
        """`defaults` del proveedor con los `params` del modelo encima (021 R10)."""
        return {**self.provider_of(model_name).defaults, **self.models[model_name].params}


def resolve_bindings(
    yaml_bindings: Mapping[str, str], dials: Mapping[str, str]
) -> dict[str, str | None]:
    """Modelo de cada rol en una review: el dial del panel encima del YAML (036 D12).

    Un dial vacío deja el `binding` del YAML; `off` apaga el rol (`None`); otro
    valor lo sustituye. Devuelve todos los `ROLES`, con `None` si no hay modelo.
    Que el modelo exista y que el verificador sea independiente lo comprueba
    `ModelsConfig` al construir el registro de la review (`with_bindings`).

    Si el YAML encendía alguna persona y los diales las apagan todas, es un error:
    una review sin personas no revisa nada.
    """
    from agent_review.settings import LLM_MODEL_OFF

    resolved: dict[str, str | None] = {}
    for role in ROLES:
        choice = str(dials.get(role, "") or "").strip()
        if not choice:
            resolved[role] = yaml_bindings.get(role)
        elif choice == LLM_MODEL_OFF:
            resolved[role] = None
        else:
            resolved[role] = choice
    had_reviewer = any(yaml_bindings.get(role) for role in REVIEW_ROLES)
    if had_reviewer and not any(resolved[role] for role in REVIEW_ROLES):
        raise ModelsConfigError("todas las personas quedan sin modelo; la review no revisaría nada")
    return resolved


def role_dials(settings: Settings) -> dict[str, str]:
    """Valores de los diales `llm_model_<rol>` de unos `Settings` ya efectivos."""
    return {role: str(getattr(settings, f"llm_model_{role}", "") or "") for role in ROLES}


def resolve_reference(value: str, env: Mapping[str, str]) -> str:
    """Resuelve una referencia `${VAR}` contra el entorno.

    Un valor que no es una referencia se devuelve tal cual. Una referencia sin
    resolver devuelve cadena vacia: quien la consume la trata como secreto ausente,
    nunca como el literal `"${VAR}"` viajando al proveedor.
    """
    match = _REFERENCE.match(value.strip())
    if match is None:
        return value
    return str(env.get(match.group(1), "")).strip()


def env_for(settings: Settings) -> dict[str, str]:
    """Entorno con el que se resuelven las referencias del YAML.

    Se limita a los campos de `Settings` (que ya incorporan el `.env`): el YAML no
    puede leer un secreto arbitrario del proceso, solo los declarados como ajuste
    del agente. Las claves van en mayusculas, como las variables de entorno: la
    referencia `${LLM_API_KEY}` del YAML resuelve al campo `llm_api_key`. Anadir un
    proveedor con un secreto nuevo es anadir su campo, igual que con
    `TWG_BBC_TOKEN` o `GITHUB_TOKEN` (ADR-0013).
    """
    return {name.upper(): str(getattr(settings, name)) for name in type(settings).model_fields}


def load_models_config(source: str | Path | Mapping[str, Any]) -> ModelsConfig:
    """Lee y valida el registro: un documento ya cargado o la ruta de un YAML.

    El registro vive en el dial `models_registry` (040 D7); la ruta queda para
    los tests y las herramientas. Lanza `ModelsConfigError` si no existe, no es un
    mapa o no cumple el contrato: un registro mal escrito no se publica ni monta
    una review.
    """
    where = "el registro de modelos"
    raw: object
    if isinstance(source, Mapping):
        raw = dict(source)
    elif not isinstance(source, (str, Path)):
        raw = source
    else:
        file = Path(source)
        where = f"el registro de modelos en {file}"
        try:
            raw = yaml.safe_load(file.read_text(encoding="utf-8"))
        except OSError as exc:
            raise ModelsConfigError(f"no se pudo leer {where}: {exc}") from exc
        except yaml.YAMLError as exc:
            raise ModelsConfigError(f"{where} no es YAML valido: {exc}") from exc
    if not isinstance(raw, dict):
        raise ModelsConfigError(f"{where} debe ser un mapa")
    try:
        return ModelsConfig.model_validate(raw)
    except Exception as exc:
        raise ModelsConfigError(f"{where} no cumple el contrato: {exc}") from exc


def secret_references(config: ModelsConfig) -> list[str]:
    """Problemas de las claves del registro al publicarlo (040 D8).

    `api_key` vacía (un proveedor sin clave) o una referencia `${VAR}` a una clave
    de proveedor (`PROVIDER_API_KEYS`). Un literal es una clave en la base de
    datos. Una referencia a otro secreto de tercero (`GITHUB_TOKEN`,
    `TWG_BBC_TOKEN`, el del registro, Teams) saldría como Bearer hacia el
    `base_url` que el operador acaba de publicar. Que la variable tenga valor no
    se puede comprobar aquí: quien publica (`web`) no ve los secretos del worker.
    """
    problems: list[str] = []
    for name, provider in config.providers.items():
        key = provider.api_key.strip()
        if not key:
            continue
        reference = _REFERENCE.match(key)
        if reference is None:
            problems.append(
                f"providers.{name}.api_key no es una referencia ${{VAR}}: "
                "las claves no se guardan en el registro"
            )
        elif reference.group(1) not in PROVIDER_API_KEYS:
            problems.append(
                f"providers.{name}.api_key referencia {reference.group(1)}, que no es una "
                "clave de proveedor"
            )
    return problems


def validate_registry_document(document: Mapping[str, Any]) -> ModelsConfig:
    """Cargador del dial `models_registry`: contrato y referencias (040 D7, D8)."""
    config = load_models_config(document)
    problems = secret_references(config)
    if problems:
        raise ModelsConfigError("; ".join(problems))
    return config


def unresolved_secrets(config: ModelsConfig, env: Mapping[str, str]) -> list[str]:
    """Referencias de secreto sin resolver. Se integra en `insecure_secrets()`.

    Nombra la variable, nunca el valor: es lo que hace falta para arreglarlo.
    """
    missing: list[str] = []
    for name, provider in config.providers.items():
        reference = _REFERENCE.match(provider.api_key.strip())
        if reference is not None and is_missing(str(env.get(reference.group(1), ""))):
            missing.append(f"MODELS_API_KEY de {name} ({reference.group(1)})")
    return missing


def resolved_api_key(provider: ProviderSpec, env: Mapping[str, str]) -> str:
    """Clave del proveedor ya resuelta (cadena vacía si la referencia falta).

    Una referencia que no es clave de proveedor no se resuelve: un registro ya
    publicado con `${GITHUB_TOKEN}` no debe salir como Bearer en la siguiente toma.
    """
    reference = _REFERENCE.match(provider.api_key.strip())
    if reference is not None and reference.group(1) not in PROVIDER_API_KEYS:
        raise ModelsConfigError(
            f"api_key referencia {reference.group(1)}, que no es una clave de proveedor"
        )
    return resolve_reference(provider.api_key, env)
