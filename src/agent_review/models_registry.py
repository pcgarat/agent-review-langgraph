from __future__ import annotations

import json
import logging
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from agent_review import tracing
from agent_review.adapters.openai_llm import OpenAiCompatibleLlm
from agent_review.models_config import (
    ModelsConfig,
    ModelsConfigError,
    ProviderSpec,
    env_for,
    load_models_config,
    resolved_api_key,
)
from agent_review.ports.llm import JsonMode, LlmPort, LlmReply
from agent_review.settings import Settings

logger = logging.getLogger(__name__)

# Respuestas de `GET /models` que significan "la clave no vale", no "no hay red".
_AUTH_REJECTED = frozenset({401, 403})


@dataclass(frozen=True)
class Problem:
    """Un problema detectado en el registro. No es una excepcion: se acumulan.

    `fatal` lo decide quien lo detecta, no quien lo lee: un modelo que el proveedor
    no lista es configuracion rota; un proveedor que no responde es la red, y no
    debe impedir el arranque. Una credencial rechazada (401/403) tampoco lo impide
    desde 037: el worker sirve tambien al motor `claude`, y una clave del LLM que
    el operador salto en `make up` no debe tumbarlo entero.
    """

    where: str
    message: str
    fatal: bool = True

    def __str__(self) -> str:
        return f"{self.where}: {self.message}"


class ModelRegistry:
    """Modelos de cada rol resueltos a puertos.

    Sale del dial `models_registry` (040 D7) y el rol, del dial `llm_model_<rol>`
    (055). Quien lo construye en un proceso es `RegistryProvider`, que lo rehace
    cuando cambia lo publicado o uno de esos diales. El codigo que construye
    personas y fixer pide `port_for(rol)` y nunca conoce un nombre de modelo.
    """

    def __init__(
        self,
        config: ModelsConfig,
        *,
        env: dict[str, str],
        safety_margin: float = 0.10,
        roles: Mapping[str, str] | None = None,
    ) -> None:
        self._config = config
        self._env = env
        # El dial `llm_context_safety_margin`. El adaptador no lee `Settings`:
        # quien construye el registro se lo pasa, y cada puerto lo hereda.
        self._safety_margin = safety_margin
        self._roles = {role: model for role, model in (roles or {}).items() if model}
        # Cache por modelo: dos roles con el mismo modelo comparten instancia, de
        # modo que el `last_estimated_tokens` de un puerto no se duplica sin motivo.
        self._ports: dict[str, LlmPort] = {}

    @classmethod
    def from_settings(cls, settings: Settings, *, gated: bool = True) -> ModelRegistry:
        """Registro de unos `Settings` (lo publicado, si son los efectivos).

        Respeta la puerta que ya existe: sin `LLM_REVIEWER_ENABLED` no hay registro,
        aunque el dial lo declare (la persona LLM sigue siendo opt-in). Con
        `gated=False` monta el registro sin mirar el interruptor: es un dial (040
        D9) y el worker lo aplica en cada review, no al arrancar. Los roles salen
        de los diales, no del documento.
        """
        from agent_review.models_config import resolve_roles, role_dials

        margin = settings.llm_context_safety_margin
        if gated and not settings.llm_reviewer_enabled:
            return cls(ModelsConfig(), env=env_for(settings), safety_margin=margin)
        config = load_models_config(settings.models_registry)
        roles = {
            role: model for role, model in resolve_roles(role_dials(settings)).items() if model
        }
        return cls(config, env=env_for(settings), safety_margin=margin, roles=roles)

    def for_review(self, roles: Mapping[str, str | None]) -> ModelRegistry:
        """Registro de una review con estos roles (055 D6).

        Mismos proveedores y modelos. Un modelo no declarado, uno que no es
        `chat` o un verificador con el modelo de una persona fallan igual que
        al publicar (`ModelsConfigError`). Comparte la caché de puertos.
        """
        chosen = {role: model for role, model in roles.items() if model}
        self._check_roles(chosen)
        view = ModelRegistry(
            self._config, env=self._env, safety_margin=self._safety_margin, roles=chosen
        )
        view._ports = self._ports
        return view

    def _check_roles(self, chosen: Mapping[str, str]) -> None:
        from agent_review.models_config import REVIEW_ROLES, ROLES

        for role, model_name in chosen.items():
            if role not in ROLES:
                raise ModelsConfigError(
                    f"rol desconocido {role!r}; los validos son {sorted(ROLES)}"
                )
            if model_name not in self._config.models:
                raise ModelsConfigError(
                    f"el rol {role!r} apunta al modelo {model_name!r}, que no esta declarado"
                )
            kind = self._config.models[model_name].kind
            if kind != "chat":
                raise ModelsConfigError(
                    f"el rol {role!r} apunta al modelo {model_name!r}, que es {kind!r} y no 'chat'"
                )
        verifier_model = chosen.get("verifier")
        if verifier_model is None:
            return
        for role in REVIEW_ROLES:
            if chosen.get(role) == verifier_model:
                raise ModelsConfigError(
                    f"el rol 'verifier' no puede usar el mismo modelo que {role!r} "
                    f"({verifier_model!r}); haria de sello de goma (009 V2)"
                )

    @property
    def config(self) -> ModelsConfig:
        return self._config

    @property
    def roles(self) -> Mapping[str, str]:
        """Rol con modelo. Vacío u `off` no está."""
        return self._roles

    def model_for(self, role: str) -> str | None:
        """Nombre del modelo del rol, o `None` si no corre."""
        return self._roles.get(role)

    def port_for(self, role: str) -> LlmPort | None:
        """Puerto del modelo bindeado al rol, o `None` si el rol no esta bindeado."""
        model_name = self.model_for(role)
        if model_name is None:
            return None
        if model_name not in self._ports:
            self._ports[model_name] = self._build(model_name)
        return self._ports[model_name]

    def _base_url(self, provider: ProviderSpec) -> str:
        """A quién se llama: la pasarela del analista si la hay (090 D2), o el proveedor."""
        return self._env.get("LLM_GATEWAY_URL", "").strip() or provider.base_url

    def _build(self, model_name: str) -> LlmPort:
        model = self._config.models[model_name]
        provider = self._config.provider_of(model_name)
        port = OpenAiCompatibleLlm(
            api_key=resolved_api_key(provider, self._env),
            model=self._config.api_model_of(model_name),
            base_url=self._base_url(provider),
            timeout_s=provider.timeout_s,
            defaults=self._config.params_of(model_name),
            json_mode=model.json_mode,
            reasoning_min_max_tokens=model.reasoning_min_max_tokens,
            context_window=model.context_window,
            max_output_tokens=model.max_output_tokens,
            output_budget_param=model.output_budget_param,
            safety_margin=self._safety_margin,
        )
        # Siempre envuelto (079): fuera de un contexto de traza no emite nada.
        return TracedLlm(
            port,
            name=model_name,
            provider=model.provider,
            api_model=self._config.api_model_of(model_name),
        )

    def probe(self, *, client: Any | None = None) -> list[Problem]:
        """Contrasta los modelos bindeados contra `GET /v1/models`.

        Detecta el fallo que hoy no se ve hasta la primera review: un `LLM_MODEL`
        con typo o retirado por el proveedor. Un problema no es fatal por si mismo
        (el endpoint puede estar caido); `validate_models` decide cual lo es.
        Se consulta una vez por proveedor, no una vez por modelo.
        """
        problems: list[Problem] = []
        missing = [name for name in self._roles.values() if name not in self._config.models]
        if missing:
            problems.append(
                Problem(
                    "registro",
                    "el modelo "
                    + ", ".join(repr(name) for name in missing)
                    + " no esta en el registro",
                )
            )
        known = [name for name in self._roles.values() if name in self._config.models]
        for provider_name in dict.fromkeys(self._config.models[name].provider for name in known):
            provider = self._config.providers[provider_name]
            base_url = self._base_url(provider)
            listed, status = self._list_models(provider, client=client)
            if listed is None:
                if status in _AUTH_REJECTED:
                    problems.append(
                        Problem(
                            provider_name,
                            f"{base_url}/models rechazo la credencial (HTTP {status}); "
                            "el motor llm no esta disponible hasta renovarla (`make up`)",
                            fatal=False,
                        )
                    )
                else:
                    problems.append(
                        Problem(
                            provider_name,
                            f"no se pudo consultar {base_url}/models",
                            fatal=False,
                        )
                    )
                continue
            for model_name in dict.fromkeys(known):
                if self._config.models[model_name].provider != provider_name:
                    continue
                api_model = self._config.api_model_of(model_name)
                if api_model not in listed:
                    shown = model_name if api_model == model_name else f"{model_name} ({api_model})"
                    problems.append(
                        Problem(
                            provider_name,
                            f"el modelo {shown!r} no aparece en {base_url}/models",
                        )
                    )
        return problems

    def _list_models(
        self, provider: ProviderSpec, *, client: Any | None
    ) -> tuple[set[str] | None, int | None]:
        """Modelos que lista el proveedor y el HTTP status si la consulta fallo."""
        import httpx

        url = f"{self._base_url(provider).rstrip('/')}/models"
        headers = {"Authorization": f"Bearer {resolved_api_key(provider, self._env)}"}
        try:
            if client is not None:
                response = client.get(url, headers=headers, timeout=provider.timeout_s)
            else:
                response = httpx.get(url, headers=headers, timeout=provider.timeout_s)
            response.raise_for_status()
            data = response.json()
            entries = data.get("data") if isinstance(data, dict) else None
            if not isinstance(entries, list):
                return None, None
            return {str(item.get("id")) for item in entries if isinstance(item, dict)}, None
        except httpx.HTTPStatusError as exc:
            logger.warning("No se pudo consultar %s: %s", url, exc)
            return None, exc.response.status_code
        except Exception as exc:
            logger.warning("No se pudo consultar %s: %s", url, exc)
            return None, None


class TracedLlm:
    """`LlmPort` que deja un *run* `llm` por llamada en LangSmith (079, decisión 4).

    Entrada: `system` y `prompt`; salida: el texto, el `finish_reason` y el `usage`
    traducido a `usage_metadata`. Sin coste: `nan.builders` cobra tarifa plana. Un
    `LlmError` cierra el *run* con error y se relanza tal cual. No toca los
    argumentos: las grabaciones del gold set (ADR-0017) ven la misma llamada.

    Fuera de un contexto de traza solo cuesta mirar un `contextvar`, así que el
    registro envuelve siempre y no hay un segundo camino de construcción.
    """

    def __init__(self, inner: LlmPort, *, name: str, provider: str, api_model: str) -> None:
        self._inner = inner
        self._name = name
        self._metadata = {"ls_provider": provider, "ls_model_name": api_model}

    @property
    def inner(self) -> LlmPort:
        return self._inner

    def __getattr__(self, name: str) -> Any:
        # Lo que el adaptador exponga además de `complete` (`last_tokens`…) sigue
        # visible a quien lo mira con `getattr`.
        if name == "_inner":
            raise AttributeError(name)
        return getattr(self._inner, name)

    def complete(
        self,
        *,
        system: str,
        prompt: str,
        max_tokens: int,
        json_mode: JsonMode | None = None,
        response_schema: dict[str, Any] | None = None,
        on_reasoning: Callable[[str], None] | None = None,
    ) -> LlmReply:
        # Solo se pasa si alguien escucha (021 R2), como hacen los llamadores.
        extra = {"on_reasoning": on_reasoning} if on_reasoning is not None else {}
        metadata = {**self._metadata, "ls_max_tokens": max_tokens}
        if json_mode is not None:
            metadata["json_mode"] = json_mode
        with tracing.boundary_run(
            self._name,
            run_type="llm",
            inputs=tracing.llm_inputs(system, prompt),
            metadata=metadata,
        ) as run:
            reply = self._inner.complete(
                system=system,
                prompt=prompt,
                max_tokens=max_tokens,
                json_mode=json_mode,
                response_schema=response_schema,
                **extra,
            )
            run.finish(tracing.llm_outputs(reply), usage_metadata=tracing.usage_metadata(reply))
        return reply


class RegistryProvider:
    """Único proveedor del registro de modelos de un proceso (040 D7).

    El registro es un dial: lo que manda es lo publicado. El worker lo pide al
    montar cada review (`for_settings`, con los `Settings` efectivos) y el anuncio
    de motores lo pide con `current`, que lee lo publicado. El registro se
    reconstruye solo si cambia el documento:
    otra revisión con el mismo registro conserva los puertos y su caché.

    Es seguro entre hilos: el anunciador corre en uno aparte.
    """

    def __init__(self, settings: Settings, store: Any = None) -> None:
        self._settings = settings
        self._store = store
        self._lock = threading.Lock()
        self._key: str | None = None
        self._registry: ModelRegistry | None = None

    def for_settings(self, settings: Settings) -> ModelRegistry:
        """Registro de unos `Settings` efectivos; el mismo objeto si no cambió.

        La identidad incluye el documento, el margen y los diales de rol: el
        margen va en cada puerto al construirlo, y el mapa de roles sale de los
        diales, así que un cambio de cualquiera de los dos no puede reutilizar
        el registro anterior.
        """
        from agent_review.models_config import role_dials

        key = json.dumps(
            {
                "models_registry": settings.models_registry,
                "llm_context_safety_margin": settings.llm_context_safety_margin,
                "roles": role_dials(settings),
            },
            sort_keys=True,
            default=str,
        )
        with self._lock:
            if self._registry is not None and key == self._key:
                return self._registry
        # Sin mirar el interruptor del LLM: es un dial y lo aplica cada review, y
        # un hilo que ya fijó modelos los necesita aunque se apague (040 D4, D9).
        registry = ModelRegistry.from_settings(settings, gated=False)
        with self._lock:
            self._key, self._registry = key, registry
        if registry.config.models:
            logger.info(
                "Registro de modelos: %s",
                ", ".join(f"{role}={model}" for role, model in sorted(registry.roles.items()))
                or "sin modelo en los diales",
            )
        return registry

    def current(self) -> ModelRegistry:
        """Registro de lo publicado ahora. Sin lectura, el de los `Settings` base."""
        from agent_review.config_store import ConfigReadError
        from agent_review.panel_config import apply_document

        effective = self._settings
        if self._store is not None:
            try:
                effective = apply_document(self._settings, self._store.read().overrides)
            except ConfigReadError:
                logger.warning("No se pudo leer el registro publicado; uso el último montado")
                with self._lock:
                    if self._registry is not None:
                        return self._registry
        return self.for_settings(effective)
