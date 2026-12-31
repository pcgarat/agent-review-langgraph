from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from functools import lru_cache
from typing import Annotated, Any, Literal

from pydantic import Field, field_validator
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
)

logger = logging.getLogger(__name__)

# Proveedores de VCS soportados. Un valor distinto es un error de configuracion:
# falla al construir `Settings` (arranque), no en la primera review.
_VCS_PROVIDERS = {"twg", "github"}

# Motores de review (025, ADR-0028, 036). Es un dial: lo publicado manda.
_REVIEW_ENGINES = {"llm", "claude"}

# Modelos del clúster que el CLI puede usar. El id es el alias del gateway.
CLUSTER_MODELS = frozenset({"deepseek-v4-flash", "glm5.3-flash"})

# Lo que vale `claude_model`: `claude` es Anthropic; el resto, el clúster.
CLAUDE_MODELS = frozenset({"claude", *CLUSTER_MODELS})

# Valor de un dial `llm_model_<rol>` que apaga el rol para esa review (036 D12).
# Vacío deja el `binding` del YAML.
LLM_MODEL_OFF = "off"

# Procesos que tienen contrato de secretos propio (I3). Un `required_in` con otro
# nombre es un error al construir el descriptor: un secreto que nadie exige nunca.
PROCESSES = frozenset(
    {"api", "worker", "fix-worker", "web", "teams-bot", "claude-runner", "sandbox-runner"}
)

# Condiciones de activacion del contrato (020 §5.3). Lo unico que la declaracion de
# un campo no puede capturar: el nombre se declara en el `Secret` y aqui vive como se
# evalua. `sandbox` mira el proceso porque su condicion cambia segun quien
# pregunte: el `fix-worker` habla con el runner (siempre) y el `sandbox-runner` exige
# su bearer (siempre). Escrito aqui, no escondido en una lista. Todas se usan:
# un nombre sin campo que lo declare es andamiaje muerto. La sesion del panel ya no
# es un secreto (043).
#
# Las integraciones (Teams, sandbox, LLM) no miran su interruptor, que es un dial
# (040 D9): se exigen si el despliegue trae alguno de sus secretos de terceros.
# Ninguno: la integración no se monta y no se exige nada. Alguno: se exigen todos
# (fail-closed a medias).
_FEATURES: Mapping[str, Callable[[Settings, str], bool]] = {
    "sandbox": lambda s, process: (
        process in {"fix-worker", "sandbox-runner"} or integration_present(s, "sandbox_enabled")
    ),
    "teams": lambda s, _process: integration_present(s, "teams_enabled"),
    "vcs_twg": lambda s, _process: s.vcs_provider != "github",
    "vcs_github": lambda s, _process: s.vcs_provider == "github",
    # El registro de modelos es siempre un dial (040 D7): no hay vía `LLM_*`. Se
    # exige si el despliegue trae alguno de los secretos que referencia (040 D9).
    "llm_registry": lambda s, _process: integration_present(s, "llm_reviewer_enabled"),
    # El servicio que clona y el worker la exigen siempre: el worker monta los dos
    # motores y el panel elige por review (036 D3).
    "claude_engine": lambda _s, process: process in {"claude-runner", "worker"},
    # Trazas en LangSmith (079). Solo el worker envía.
    "langsmith": lambda s, _process: integration_present(s, "langsmith_enabled"),
}

# Contrato extra por proceso que no cabe en el descriptor: el registro declarativo de
# modelos nombra sus secretos en el YAML (`${VAR}`), no en un campo de `Settings` (R6).
# Se declara aqui una vez, junto a la condicion, en vez de repetir el par
# proceso/condicion dentro del recorrido generico.
_EXTRA_BY_PROCESS: Mapping[str, tuple[str, ...]] = {
    "api": ("llm_registry",),
    "worker": ("llm_registry",),
}


@dataclass(frozen=True, kw_only=True)
class Secret:
    """Declaracion de un campo del contrato de secretos (020 D1, ADR-0022).

    Vive en el `metadata` del `Field`, asi que el inventario del modelo
    (`model_fields`) y la declaracion de seguridad son el mismo sitio y no pueden
    desincronizarse. La **unica** via de lectura es `secrets_for`; leer
    `model_fields[...].metadata` a mano se salta esta declaracion (R5).
    """

    # Quien emite el valor (037 D3). `tercero`: otro sistema (VCS, LLM, Teams,
    # registro, clúster); `make up` lo prueba y, si falla, lo pide. `interno`: lo
    # comparten nuestros servicios (bearers, webhook, sesión del panel); `make up` lo
    # genera si falta. Sin valor por defecto: un secreto nuevo obliga a decidirlo.
    origin: Literal["tercero", "interno"]
    # Procesos que pueden preguntar por este campo. Vacio = todos. No es una lista
    # de «quien lo exige»: quien decide es `feature`; esto solo acota donde aplica.
    required_in: frozenset[str] = frozenset()
    # Condicion de activacion, por nombre de la tabla `_FEATURES`. `None` = siempre.
    # Es el segundo eje del contrato: la condicion puede depender del proceso
    # (p. ej. `sandbox`, que en el `fix-worker` es siempre).
    feature: str | None = None
    # Que se espera del valor. `secret`: vacio o placeholder cuenta como «sin
    # configurar». `plain`: solo el vacio cuenta (una URL, el nombre de una cola).
    # Un unico eje: `plain` cubre los dos casos que antes se declaraban ademas con
    # `required_when_empty`.
    expect: Literal["secret", "plain"] = "secret"
    # Campo que se declara **solo** para que el inventario (I1) sea completo, con el
    # motivo por el que no entra en el contrato de arranque. `""` = si entra.
    inventory_only: str = ""

    def __post_init__(self) -> None:
        if self.origin not in {"tercero", "interno"}:
            raise ValueError(f"`origin` desconocido: {self.origin!r}")
        unknown = self.required_in - PROCESSES
        if unknown:
            raise ValueError(f"procesos desconocidos en `required_in`: {sorted(unknown)}")
        if self.expect not in {"secret", "plain"}:
            raise ValueError(f"`expect` desconocido: {self.expect!r}")
        if self.feature is not None and self.feature not in _FEATURES:
            raise ValueError(f"`feature` desconocida: {self.feature!r}")
        if self.inventory_only and (self.required_in or self.feature is not None):
            raise ValueError("un campo `inventory_only` no declara proceso ni condicion")


@dataclass(frozen=True)
class Dial:
    """Dial que el panel puede publicar (027, ADR-0031, ADR-0044).

    Vive en el `metadata` del campo, junto al default. La ayuda es el texto del
    control. Un `Secret` no puede llevar `Dial`: el panel no publica secretos.

    Un dial no se lee del entorno ni del `.env` (039 D1): su valor es el de la
    base de datos y, si falta ahí, el default del código.

    `restart` son los servicios de Compose que solo lo leen al arrancar (053 D9,
    ADR-0059). Vacío: lo relee quien lo usa, o nadie lo lee al arrancar.
    """

    section: str
    help: str
    restart: frozenset[str] = frozenset()


@dataclass(frozen=True)
class DocumentDial(Dial):
    """Dial cuyo valor es un objeto, no un escalar (040 D7).

    `loader` es `"módulo:función"`: el cargador que valida el documento al
    publicarlo. Recibe un `Mapping` y lanza si no arrancaría. Se nombra en texto
    porque los cargadores importan `settings` (ciclo de imports).
    """

    loader: str = ""

    def load(self, document: Mapping[str, Any]) -> object:
        from importlib import import_module

        module, _, function = self.loader.partition(":")
        return getattr(import_module(module), function)(document)


# Lectores de un dial de arranque (053 D9). `web` no se reinicia desde el panel.
_WORKER = frozenset({"worker"})


def _node_prompts_default() -> dict[str, Any]:
    """Fábrica viva: sistema e instrucciones del código, persona leída del fichero."""
    from agent_review.node_prompts import factory_document

    return factory_document()


def _models_registry_default() -> dict[str, Any]:
    """Fábrica viva: la siembra de 0006 con los techos de salida de 0016."""
    from agent_review.migrations import models_registry_factory

    return models_registry_factory()


def _seed(name: str) -> Callable[[], dict[str, Any]]:
    """Valor de fábrica de un dial documento: lo que siembra su migración (040 D7)."""

    def factory() -> dict[str, Any]:
        from agent_review import migrations

        return migrations.seed_copy(getattr(migrations, name))

    return factory


def dial_names() -> frozenset[str]:
    """Campos de `Settings` que llevan `Dial`."""
    return frozenset(
        name
        for name, info in Settings.model_fields.items()
        if any(isinstance(item, Dial) for item in info.metadata)
    )


# Variables que el código ya no lee. Si siguen en el entorno o en el `.env`, se
# ignoran con un aviso, como un dial (039 D1): un `.env` viejo no rompe el arranque.
RETIRED_VARIABLES: dict[str, str] = {
    "panel_config_lock": "el candado del despliegue se retiró; la interfaz manda (040 D1)",
    "max_autonomy_override": "el techo de autonomía es el dial max_autonomy (040 D2)",
    "autonomy_config": "la política es el dial autonomy_policy (040 D7)",
    "models_config": "el registro de modelos es el dial models_registry (040 D7)",
    "repo_profile_config": "el perfil del repo es el dial repo_profile (040 D7)",
    "llm_model": "el modelo de cada rol sale del dial models_registry (040 D7)",
    "llm_base_url": "el proveedor sale del dial models_registry (040 D7)",
    "panel_session_secret": "la entrada del panel es una cuenta, no un token (043)",
    "panel_session_user": "el actor es el usuario que ha entrado (043)",
    "panel_session_role": "el rol es el de la cuenta, no del despliegue (043)",
}


class _WithoutDials(PydanticBaseSettingsSource):
    """Fuente del entorno sin los diales (039 D1) ni las variables retiradas (040 D1).

    Una variable de dial que siga en el entorno se ignora y se avisa una vez por
    nombre: un `.env` viejo no rompe el arranque, pero tampoco cambia en silencio
    lo que usa una review. Una retirada (`RETIRED_VARIABLES`) ya no es un campo, así
    que se busca en las variables crudas de la fuente y solo se avisa.
    """

    _warned: set[str] = set()

    def __init__(self, settings_cls: type[BaseSettings], inner: PydanticBaseSettingsSource) -> None:
        super().__init__(settings_cls)
        self._inner = inner

    def get_field_value(self, field: Any, field_name: str) -> tuple[Any, str, bool]:
        return self._inner.get_field_value(field, field_name)

    def __call__(self) -> dict[str, Any]:
        values = self._inner()
        dials = dial_names()
        ignored = sorted(key for key in values if key in dials)
        for key in ignored:
            if key not in self._warned:
                self._warned.add(key)
                logger.warning(
                    "%s está en el entorno y se ignora: los diales viven en la base de datos",
                    key.upper(),
                )
        raw = getattr(self._inner, "env_vars", None) or {}
        for key in sorted(RETIRED_VARIABLES):
            if key in raw and key not in self._warned:
                self._warned.add(key)
                logger.warning(
                    "%s está en el entorno y se ignora: %s", key.upper(), RETIRED_VARIABLES[key]
                )
        return {key: value for key, value in values.items() if key not in dials}


# Rango que el panel acepta al publicar los techos del CLI. El entorno puede
# arrancar fuera de él: ese valor es el inicial del control y se conserva si
# no se toca. El tiempo no baja de 1 s. En turnos, 0 apaga el tope.
CLAUDE_PANEL_TURNS_MIN = 0
CLAUDE_PANEL_TURNS_MAX = 2000
CLAUDE_PANEL_TIMEOUT_MIN_S = 1.0
CLAUDE_PANEL_TIMEOUT_MAX_S = 21600.0

# Rangos de los topes del analista (090 D12). El mínimo de tiempo deja preparar el
# clon: con menos, la sesión gastaría sin llegar a medir. `web` usa los mismos mínimos
# para lo que pide quien lanza.
ANALYST_CALLS_MIN = 1
ANALYST_CALLS_MAX = 5_000
ANALYST_JUDGE_CALLS_MAX = 20_000
ANALYST_TIMEOUT_MIN_S = 300.0
ANALYST_TIMEOUT_MAX_S = 21600.0
ANALYST_DAILY_CALLS_MAX = 50_000
ANALYST_HOUR_MAX = 23


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        """Los diales solo entran por argumentos; nunca por el entorno (039 D1)."""
        return (
            init_settings,
            _WithoutDials(settings_cls, env_settings),
            _WithoutDials(settings_cls, dotenv_settings),
            file_secret_settings,
        )

    twg_bin: Annotated[
        str,
        Dial("Repositorio", "Binario de twg. Cuenta al volver a arrancar.", restart=_WORKER),
    ] = "twg"

    # Proveedor de VCS del despliegue: `twg` (Bitbucket via el CLI de Atlassian)
    # o `github` (API REST). El grafo no lo conoce; solo el `build_vcs` del worker
    # y la verificacion de repo de la API leen esta clave.
    vcs_provider: str = "github"

    # Motor de la review (025, 036). `llm` compila el grafo de personas. `claude`
    # no lo reutiliza: su grafo es otro builder. Lo publicado manda; cada review
    # conserva el suyo.
    review_engine: Annotated[
        Literal["llm", "claude"],
        Dial(
            "Motor",
            "Grafo con el que corren las reviews siguientes. llm: las personas del "
            "grafo, con los modelos de abajo. claude: la skill en claude-runner. Una "
            "review en curso o en pausa sigue con el suyo.",
        ),
    ] = "llm"
    # Reparto del diff (060 D1). `entero` es la review de hoy. `auto` reduce y,
    # si el efectivo no cabe en un lote, parte en grupos. Se copia al arrancar.
    llm_diff_strategy: Annotated[
        Literal["entero", "auto"],
        Dial(
            "Motor",
            "Cómo se reparte el diff en el motor llm. entero: cada persona lee el diff "
            "de hoy. auto: se reduce y, si no cabe en un lote, se parte en grupos. "
            "Una review ya empezada conserva el valor con el que arrancó. Con claude no se usa.",
        ),
    ] = "entero"
    # Modelo de cada rol del motor llm (036 D11, 055). Vacío: el rol no corre.
    # `off`: tampoco corre; lo escriben los pines de una review y las revisiones
    # anteriores. Otro valor: un modelo del registro, que el panel valida al publicar.
    llm_model_correctness: Annotated[
        str, Dial("Motor", "Modelo de la persona correctness (motor llm). Vacío: no corre.")
    ] = "deepseek-v4-flash"
    llm_model_security: Annotated[
        str, Dial("Motor", "Modelo de la persona security (motor llm). Vacío: no corre.")
    ] = "deepseek-v4-flash"
    llm_model_arch: Annotated[
        str, Dial("Motor", "Modelo de la persona arch (motor llm). Vacío: no corre.")
    ] = "deepseek-v4-flash"
    llm_model_project_standards: Annotated[
        str, Dial("Motor", "Modelo de la persona project_standards (motor llm).")
    ] = "deepseek-v4-flash"
    llm_model_testing: Annotated[
        str, Dial("Motor", "Modelo de la persona testing (motor llm).")
    ] = "deepseek-v4-flash"
    llm_model_maintainability: Annotated[
        str, Dial("Motor", "Modelo de la persona maintainability (motor llm).")
    ] = "deepseek-v4-flash"
    llm_model_performance: Annotated[
        str, Dial("Motor", "Modelo de la persona performance (motor llm).")
    ] = "deepseek-v4-flash"
    llm_model_api_contract: Annotated[
        str, Dial("Motor", "Modelo de la persona api_contract (motor llm).")
    ] = "deepseek-v4-flash"
    llm_model_data_migration: Annotated[
        str, Dial("Motor", "Modelo de la persona data_migration (motor llm).")
    ] = "deepseek-v4-flash"
    llm_model_reliability: Annotated[
        str, Dial("Motor", "Modelo de la persona reliability (motor llm).")
    ] = "deepseek-v4-flash"
    llm_model_adversarial: Annotated[
        str, Dial("Motor", "Modelo de la persona adversarial (motor llm).")
    ] = "deepseek-v4-flash"
    llm_model_previous_comments: Annotated[
        str, Dial("Motor", "Modelo de la persona previous_comments (motor llm).")
    ] = "deepseek-v4-flash"
    llm_model_julik_frontend_races: Annotated[
        str, Dial("Motor", "Modelo de la persona julik_frontend_races (motor llm).")
    ] = "deepseek-v4-flash"
    llm_model_swift_ios: Annotated[
        str, Dial("Motor", "Modelo de la persona swift_ios (motor llm).")
    ] = "deepseek-v4-flash"
    llm_model_agent_native: Annotated[
        str, Dial("Motor", "Modelo de la persona agent_native (motor llm).")
    ] = "deepseek-v4-flash"
    llm_model_learnings: Annotated[
        str, Dial("Motor", "Modelo de la persona learnings (motor llm).")
    ] = "deepseek-v4-flash"
    llm_model_deployment_verification: Annotated[
        str, Dial("Motor", "Modelo de la persona deployment_verification (motor llm).")
    ] = "deepseek-v4-flash"
    llm_model_verifier: Annotated[
        str,
        Dial(
            "Motor",
            "Modelo del verificador (motor llm). Vacío: no corre. "
            "No puede ser el de una persona encendida.",
        ),
    ] = "glm5.3-flash"
    # Propone qué hallazgos son el mismo defecto antes de verificar (096 D8). El valor
    # de fábrica es el modelo con el que se midió.
    llm_model_grouper: Annotated[
        str,
        Dial(
            "Motor",
            "Modelo que busca hallazgos repetidos lejos o en otro fichero, antes de "
            "verificar (motor llm). Vacío u off: solo se juntan los cercanos.",
        ),
    ] = "deepseek-v4-flash-revisor"
    llm_model_fixer: Annotated[
        str, Dial("Motor", "Modelo del fixer, que propone el parche (motor llm). Vacío: no corre.")
    ] = "off"
    # Un dial para profundidad, intención y selección (065). Vacío y `off` no
    # llaman al modelo: el roster es el de la puerta. Un documento anterior no
    # trae la clave y se queda en este default, sin migración.
    llm_model_orchestrator: Annotated[
        str,
        Dial(
            "Motor",
            "Modelo del orquestador (profundidad, intención y selección) en el motor llm. "
            "Vacío u off: no hay llamada y el roster es el de la puerta.",
        ),
    ] = "glm5.3-flash"
    llm_model_seams: Annotated[
        str,
        Dial(
            "Motor",
            "Modelo de la pasada de costuras entre grupos (motor llm, reparto auto). "
            "Vacío u off: no corre.",
        ),
    ] = ""
    # Modelo del CLI en el motor claude (036 D14, 039 D10). `claude` es Anthropic
    # con la sesión; el resto, un modelo del clúster a través del gateway. Vacío
    # se lee como `claude`.
    claude_model: Annotated[
        str,
        Dial(
            "Motor",
            "Modelo del CLI (motor claude). claude: Anthropic, con la sesión de /claude. "
            "El resto: un modelo del clúster a través del gateway.",
        ),
    ] = "deepseek-v4-flash"
    # Raiz de los artefactos ya validados del motor claude. La ruta relativa
    # (repo + pr + head_sha) la elige el worker; el CLI no escribe el fichero.
    claude_artifact_root: str = "var/claude"
    # Techos del subproceso. Una review corta no los gasta. No es un
    # presupuesto de tokens: el motor llm sigue midiendose como hasta ahora.
    # El panel los publica; el worker los manda en POST /run. Sin override,
    # el runner usa estos valores de su propio entorno.
    claude_timeout_s: Annotated[
        float,
        Dial(
            "Claude",
            "Segundos de pared del CLI y del checkout. "
            f"Entre {CLAUDE_PANEL_TIMEOUT_MIN_S:g} y {CLAUDE_PANEL_TIMEOUT_MAX_S:g}. "
            "Si se agotan, el job se parkea (ceiling) y no se reintenta.",
        ),
    ] = 21600.0
    claude_max_turns: Annotated[
        int,
        Dial(
            "Claude",
            "Turnos del CLI (--max-turns). 0 lo apaga: solo corta el tiempo. "
            f"Entre 1 y {CLAUDE_PANEL_TURNS_MAX} si está activo. "
            "Si se agotan, el job se parkea (ceiling) y no se reintenta.",
        ),
    ] = 200
    claude_bin: str = "claude"
    # Arbol de trabajo del servicio. Distinto del clon bare (`read-ws-`) y de
    # la raiz donde el worker guarda el JSON ya validado.
    claude_workspace_root: str = "var/claude-checkout"
    claude_runner_port: int = 8098
    # El worker llama a este URL antes del grafo. Vacio en el motor llm.
    claude_runner_url: Annotated[
        str,
        Secret(
            origin="interno",
            required_in=frozenset({"worker"}),
            feature="claude_engine",
            expect="plain",
        ),
    ] = ""
    # Bearer worker → claude-runner. La credencial de clonado es otra.
    claude_runner_token: Annotated[
        str,
        Secret(
            origin="interno",
            required_in=frozenset({"worker", "claude-runner"}),
            feature="claude_engine",
        ),
    ] = ""
    # Bearer de solo comprobación (`POST /session/check`, 037 D7): lo tiene el panel
    # para probar un token antes de guardarlo. No abre `POST /run`, igual que
    # `SANDBOX_CONSOLE_TOKEN` no abre `POST /verify`.
    claude_check_token: Annotated[
        str,
        Secret(origin="interno", required_in=frozenset({"web", "claude-runner"})),
    ] = ""
    # Solo el servicio que clona. Vacio: reutiliza `GITHUB_TOKEN` o `TWG_BBC_TOKEN`
    # (ADR-0032). Un valor propio sigue siendo el override de solo lectura.
    claude_git_token: Annotated[
        str,
        Secret(
            origin="tercero",
            inventory_only="vacio: el runner clona con el token de VCS ya configurado",
        ),
    ] = ""
    # URL interna del gateway (`http://nan-gateway:4000`). Vacía con Anthropic.
    claude_gateway_url: str = ""
    # Override del master key. Vacío: el runner lee el fichero que
    # `nan-gateway-token` crea al arrancar. No es la clave del clúster.
    claude_gateway_token: Annotated[
        str,
        Secret(
            origin="interno",
            inventory_only="override del master key; el stack lo genera si está vacío",
        ),
    ] = ""
    claude_gateway_token_file: str = ""
    # Pasarela del analista (090 D2). Con valor, sustituye la dirección de todos los
    # proveedores del registro: el clon de Claude no conoce al proveedor ni su clave.
    llm_gateway_url: str = ""
    # PAT fine-grained de este repo: `contents` y `pull_requests` en escritura (090 D3).
    # Aparte del de las reviews. Solo lo recibe el proceso `analista`, nunca Claude.
    analyst_github_token: Annotated[
        str,
        Secret(
            origin="tercero",
            inventory_only="sin él, el analista rechaza la sesión y dice qué falta",
        ),
    ] = ""
    # Diales del analista (090 D12). `web` los lee al lanzar y viajan dentro de la
    # sesión: publicar otros no cambia una sesión ya empezada.
    analyst_model: Annotated[
        str,
        Dial(
            "Analista",
            "Modelo del CLI de Claude en una sesión del analista. Vacío: el del CLI. "
            "No es el de las revisiones ni el del grafo que mide.",
        ),
    ] = ""
    # De la medida de AN3: con k=3 y los siete casos, el examen de una persona son de 48
    # a 210 llamadas, y el del verificador, hasta unas 2160.
    analyst_max_calls: Annotated[
        int,
        Dial(
            "Analista",
            "Llamadas al modelo del grafo que puede gastar una sesión. La pasarela corta ahí.",
        ),
    ] = 1000
    # Aparte del de Claude (090 D6, enmienda del 2026-12-28). Una pasada de los siete casos
    # son 420 llamadas; tres por lado, 2520, y unas 1800 más con cinco apartados.
    analyst_judge_max_calls: Annotated[
        int,
        Dial(
            "Analista",
            "Llamadas que puede gastar el juez al medir la rama de una sesión. Si no "
            "caben, el PR se abre sin juzgar.",
        ),
    ] = 5000
    analyst_timeout_s: Annotated[
        float,
        Dial("Analista", "Segundos que puede trabajar Claude en una sesión. Pasados, se corta."),
    ] = 7200.0
    analyst_daily_max_calls: Annotated[
        int,
        Dial(
            "Analista",
            "Llamadas que suman las sesiones creadas en el mismo día (UTC), con las del "
            "juez. A una sesión nueva solo le toca lo que queda.",
        ),
    ] = 7000
    # Qué se aplica sin una persona (090 D8). La sesión lleva el suyo y al acabar vale el
    # más bajo de los dos: bajarlo frena también a la que está en marcha.
    analyst_autonomy: Annotated[
        Literal["propone", "aplica", "aplica-todo"],
        Dial(
            "Analista",
            "Qué hace una sesión con una mejora que el juez confirma. propone: abre el PR y "
            "nada más. aplica: además publica los ajustes. aplica-todo: también acepta el PR "
            "cuando el CI está en verde.",
        ),
    ] = "propone"
    # Publicarlo autoriza el gasto de las sesiones que salgan (090 D11, D12).
    analyst_launch: Annotated[
        Literal["mano", "empeora", "noche", "empeora-y-noche"],
        Dial(
            "Analista",
            "Cuándo sale una sesión sola: nunca (mano), tras una medición que empeora, cada "
            "noche o en los dos casos. Gasta modelo sin preguntar.",
        ),
    ] = "mano"
    analyst_launch_hour: Annotated[
        int,
        Dial("Analista", "Hora UTC, de 0 a 23, a la que sale la sesión de cada noche."),
    ] = 2
    # Modelo con el que el worker sondea el gateway del clúster para soltar lo
    # aparcado como `gateway`. No elige el modelo de una review: eso es `claude_model`.
    claude_gateway_model: Annotated[
        str,
        Dial("Runner", "Modelo con el que se sondea la pasarela. No elige el de una revisión."),
    ] = "deepseek-v4-flash"
    # Fichero 0600 de la sesión. Lo escriben el panel y lo lee el runner.
    # El worker no lo abre: pregunta GET /session.
    claude_session_path: str = "var/claude-session/session.json"
    # Techo de la sesión en segundos. 0: sin caducidad local; el token vale
    # mientras una llamada real funcione (037 D7). Positivo, el runner retira el
    # fichero vencido.
    claude_session_ttl_s: Annotated[
        float,
        Dial("Runner", "Segundos de la sesión. 0: no caduca por tiempo. Cuenta al guardarla."),
    ] = Field(default=0.0, ge=0)
    # Enlace del aviso de Teams: la URL del escritorio, no la del API.
    # Vacío: el aviso sale sin URL.
    panel_public_url: Annotated[
        str,
        Dial(
            "Panel",
            "URL del escritorio en los avisos. Vacío: el aviso sale sin enlace.",
        ),
    ] = "http://localhost:5174"

    bitbucket_workspace: Annotated[
        str,
        Dial("Repositorio", "Espacio de Bitbucket. Cuenta al volver a arrancar.", restart=_WORKER),
    ] = "cqm"
    bitbucket_repo: Annotated[
        str,
        Dial(
            "Repositorio",
            "Repositorio de Bitbucket. Cuenta al volver a arrancar.",
            restart=_WORKER,
        ),
    ] = "emotivoo-v2"
    # Credencial de servicio de twg para `twg bb` (Bitbucket). Es un API token
    # scoped de un actor de servicio, no el OAuth de una persona: no caduca cada
    # hora y se revoca sin tocar a nadie. twg lo lee de `TWG_BBC_TOKEN`
    # (verificado: no necesita auth.conf si esta la variable).
    twg_bbc_token: Annotated[
        str, Secret(origin="tercero", required_in=frozenset({"api", "worker"}), feature="vcs_twg")
    ] = ""
    # Ruta del fichero que sustituye al entorno en cada uso (047). Vacía: no hay
    # sustitución. La fija Compose; no es un secreto ni un dial.
    twg_bbc_token_file: str = ""
    # Site y usuario del actor de servicio; los consume twg directamente.
    twg_site: Annotated[
        str, Dial("Repositorio", "Sitio de Atlassian. Cuenta al volver a arrancar.")
    ] = "cqm.atlassian.net"
    twg_user: Annotated[
        str, Dial("Repositorio", "Usuario de servicio de twg. Cuenta al volver a arrancar.")
    ] = "fgarat@cqmrewards.com"
    # API token de Atlassian (Jira/Confluence). Solo necesario si se usa
    # `twg jira` (escalado a workitem); twg lo lee de `TWG_TOKEN`. Fase 4: entra en
    # el inventario de secretos, no en el contrato de arranque de hoy.
    twg_token: Annotated[
        str,
        Secret(origin="tercero", inventory_only="TWG_TOKEN es de Fase 4 (`twg jira`), no de hoy"),
    ] = ""

    # GitHub (VCS_PROVIDER=github). `github_owner`/`github_repo` son la identidad
    # del repo revisado (equivalente a BITBUCKET_WORKSPACE/BITBUCKET_REPO). El
    # token es un PAT fine-grained con `pull_requests: write` + `contents: read`.
    github_owner: Annotated[
        str, Dial("Repositorio", "Cuenta de GitHub. Cuenta al volver a arrancar.", restart=_WORKER)
    ] = "pcgarat"
    github_repo: Annotated[
        str,
        Dial("Repositorio", "Repositorio de GitHub. Cuenta al volver a arrancar.", restart=_WORKER),
    ] = "agent-review-langgraph"
    github_token: Annotated[
        str,
        Secret(origin="tercero", required_in=frozenset({"api", "worker"}), feature="vcs_github"),
    ] = ""
    # Base de la API. Se cambia para GitHub Enterprise Server.
    github_api_url: Annotated[
        str,
        Dial(
            "Repositorio",
            "Dirección de la API de GitHub. Cuenta al volver a arrancar.",
            restart=_WORKER,
        ),
    ] = "https://api.github.com"

    # Interruptor del canal de Teams (040 D9). Con `true`, el worker encola los
    # avisos en la outbox (`TEAMS_NOTICES_KEY`) y el bot los publica (C10). Es un
    # dial: el worker lo lee al tomar cada job. No decide qué secretos exige el
    # arranque; publicar `true` sin los secretos de Teams responde `400`.
    teams_enabled: Annotated[
        bool,
        Dial(
            "Operación",
            "Avisos y decisiones por el canal de Teams. Se aplica al siguiente job. "
            "Solo se puede encender si el despliegue tiene los secretos del bot.",
        ),
    ] = False
    # Id base del canal donde el bot publica y acepta decisiones. Vacío: la
    # primera actividad de tipo `channel` se queda el canal. Con valor, solo ese
    # id se recuerda y solo ese acepta acciones; una captura distinta se sustituye
    # cuando llega una actividad de este id (ADR-0043).
    teams_channel_id: Annotated[
        str,
        Dial(
            "Teams", "Canal fijo. Vacío: vale el primero que escriba. Cuenta en el siguiente aviso."
        ),
    ] = ""
    # Outbox de avisos al canal (C10). El worker encola aqui; el bot la consume.
    # No es un secreto: se exige por estar VACIA, y `reviews:notices` (su valor por
    # defecto) es legitimo. El placeholder no debe contar aqui.
    teams_notices_key: Annotated[
        str,
        Secret(
            origin="interno",
            required_in=frozenset({"api", "worker"}),
            feature="teams",
            expect="plain",
        ),
    ] = "reviews:notices"
    # Espera de la lectura bloqueante de la outbox por parte del bot. Vencida, el
    # bucle vuelve a intentarlo (no distingue "sin avisos" de un Redis caido).
    teams_bot_poll_s: Annotated[
        float,
        Dial(
            "Teams", "Segundos entre lecturas de la cola de avisos. Cuenta en el siguiente ciclo."
        ),
    ] = 5.0
    # Identidad y secreto del bot (T6). El SDK elige el metodo de auth: con
    # `client_secret` usa *client secret*; sin el, identidad gestionada. Los lee
    # SOLO el proceso `teams-bot`.
    teams_bot_id: Annotated[
        str, Secret(origin="tercero", required_in=frozenset({"teams-bot"}), feature="teams")
    ] = ""
    teams_bot_tenant_id: Annotated[
        str, Secret(origin="tercero", required_in=frozenset({"teams-bot"}), feature="teams")
    ] = ""
    teams_bot_token: Annotated[
        str, Secret(origin="tercero", required_in=frozenset({"teams-bot"}), feature="teams")
    ] = ""
    # Puerto del *messaging endpoint* (`POST /api/messages`) dentro del contenedor.
    teams_bot_port: int = 3978
    # Bearer del **ingress interno** del bot (T7): protege `/healthz` y la
    # observabilidad. El egress no lo usa (va por la outbox). El `change-me` es un
    # valor por defecto del campo (no duplica la lista `PLACEHOLDER_VALUES`): su
    # forma documenta que es un secreto y el fichero versionado trae un valor.
    teams_bot_shared_secret: Annotated[
        str, Secret(origin="interno", required_in=frozenset({"teams-bot"}), feature="teams")
    ] = "change-me"

    redis_url: str = "redis://localhost:6379/0"
    database_url: str = "postgresql://reviews:reviews@localhost:5432/reviews"

    log_level: Annotated[
        str, Dial("Entorno", "Detalle de los logs. Cuenta al volver a arrancar.", restart=_WORKER)
    ] = "INFO"

    # Progreso del worker (iniciativa 019, W10): cierra D16 («el latido mide vida,
    # no avance»). Con `progress_enabled`, cada nodo deja en Redis el nodo en curso
    # y su `started_at`, que es lo que el panel lee. Sin el, el worker se comporta
    # igual que antes: `NullProgress`, sin tocar Redis por progreso (W2).
    progress_enabled: Annotated[
        bool,
        Dial(
            "Panel",
            "Anota el paso en curso para el panel. Cuenta al volver a arrancar.",
            restart=_WORKER,
        ),
    ] = True
    # TTL de la marca de progreso: por encima del peor caso de un nodo con
    # reintentos. Una marca caducada no se confunde con un trabajo vivo.
    progress_ttl_s: Annotated[
        float, Dial("Panel", "Segundos que un paso en curso cuenta como vivo.")
    ] = 3600.0
    # Razonamiento de los revisores en vivo (021): con `reasoning_stream_enabled` el
    # worker escribe en `reviews:reasoning:<review_key>` lo que el modelo razona en
    # cada lote, y el panel lo muestra. Se conserva `reasoning_ttl_s` (10 dias) con
    # un tope aproximado de `reasoning_max_bytes` (10 MB) por review.
    reasoning_stream_enabled: Annotated[
        bool,
        Dial(
            "Panel",
            "El panel enseña lo que el modelo piensa. Cuenta al volver a arrancar.",
            restart=_WORKER,
        ),
    ] = True
    reasoning_ttl_s: Annotated[
        float, Dial("Panel", "Segundos que se guarda el razonamiento de una revisión.")
    ] = 10 * 24 * 3600.0
    reasoning_max_bytes: Annotated[
        int, Dial("Panel", "Bytes de razonamiento que se guardan por revisión.")
    ] = 10 * 1024 * 1024
    # TTL de la marca de cancelacion `reviews:cancel:<review_key>` (019 §5.4). La
    # marca sobrevive al aborto como *tombstone*: cualquier job rezagado de la misma
    # review (la reanudacion del fix-worker, una decision encolada) se aborta al
    # desencolar en vez de re-ejecutar la review desde cero. Debe superar el plazo
    # mas largo en que puede llegar un rezagado: `DECISION_TTL_S` (7 dias).
    cancel_ttl_s: Annotated[
        float,
        Dial("Panel", "Segundos que una revisión cancelada sigue rechazando un trabajo rezagado."),
    ] = 7 * 24 * 3600.0
    # Clave del hash de progreso (019 §5.2). Un campo por nodo en curso.
    progress_key: Annotated[
        str,
        Dial(
            "Panel",
            "Clave de Redis donde se guarda el paso en curso. Cuenta al volver a arrancar.",
            restart=frozenset({"worker", "web"}),
        ),
    ] = "reviews:active"

    # Panel de operacion (iniciativa 019). El servicio `web` arranca con el resto
    # (037). `panel_enabled` solo lo mira el diagnóstico: la entrada es una cuenta
    # (043), no un secreto.
    panel_enabled: Annotated[
        bool,
        Dial(
            "Panel",
            "Marca que este despliegue tiene panel. Lo usa el diagnóstico. "
            "Cuenta al volver a arrancar.",
        ),
    ] = True
    # Puerto del panel dentro del contenedor; lo publica el perfil `panel`.
    panel_port: int = 8090
    # El panel pregunta a `stack-status` (ADR-0051). Vacío: Servidores enseña los
    # textos y «Sin lectura», sin abrir una conexión. El socket no se monta aquí.
    stack_status_url: str = ""
    # Los usa el proceso que lee Docker, no el panel.
    stack_status_port: int = 8097
    stack_status_socket: str = "/var/run/docker.sock"
    # Fichero del perfil `stack` (050). Vacío: no hay bearers que leer en caliente.
    # Compose lo fija en el contenedor; no es un secreto, es la ruta.
    stack_env_file: str = ""
    # Tope de la consola en vivo por verificacion (lineas del buffer del runner).
    sandbox_console_buffer_lines: Annotated[
        int,
        Dial(
            "Sandbox",
            "Líneas de una verificación que se guardan para la consola. Cuenta en la siguiente.",
        ),
    ] = 2000

    # Interruptor de la verificación de parches en el sandbox (040 D9). Dial: el
    # worker lo lee al tomar cada job. Un fix en vuelo termina aunque se apague;
    # el siguiente no se verifica.
    sandbox_enabled: Annotated[
        bool,
        Dial(
            "Operación",
            "Verificar los parches en el sandbox-runner. Apagado, un fix queda "
            "NOT_VERIFIABLE. Un fix en vuelo termina; se aplica al siguiente job. Solo "
            "se puede encender si el despliegue tiene los secretos del sandbox.",
        ),
    ] = False
    sandbox_registry_user: Annotated[
        str,
        Dial(
            "Sandbox",
            "Usuario del registro. Vacío: no se hace login. Cuenta en la siguiente verificación.",
        ),
    ] = ""

    # Trazas de la review en LangSmith (079). Interruptor de integración (040 D9):
    # el worker lo lee al tomar cada job y publicar `true` sin la clave responde
    # `400`. El resto son diales del mismo job.
    langsmith_enabled: Annotated[
        bool,
        Dial(
            "Trazas",
            "Enviar la traza de cada review a LangSmith. Se aplica al siguiente job. Solo "
            "se puede encender si el despliegue tiene LANGSMITH_API_KEY.",
        ),
    ] = False
    langsmith_project: Annotated[
        str,
        Dial("Trazas", "Proyecto de LangSmith donde caen las trazas. Se aplica al siguiente job."),
    ] = "agent-review"
    # La clave solo vale en la región de su organización (079 Q1: la UE).
    langsmith_endpoint: Annotated[
        str,
        Dial(
            "Trazas",
            "API de LangSmith de la región de la organización; la clave solo vale en la "
            "suya. Se aplica al siguiente job.",
        ),
    ] = "https://eu.api.smith.langchain.com"
    langsmith_payloads: Annotated[
        Literal["completo", "metadatos"],
        Dial(
            "Trazas",
            "completo: prompts, respuestas y estado recortado, con los secretos tapados. "
            "metadatos: solo el árbol, los tiempos y los tokens. Se aplica al siguiente job.",
        ),
    ] = "completo"
    # La clave es de solo escritura y no puede pedir los UUID a la API (079 D9).
    langsmith_project_url: Annotated[
        str,
        Dial(
            "Trazas",
            "URL del proyecto en la interfaz de LangSmith, con los identificadores de la "
            "organización y del proyecto. Vacía: la ficha no enlaza a la traza.",
        ),
    ] = ""
    # Clave «Tracing Only»: de la organización y de solo escritura (079 D3).
    langsmith_api_key: Annotated[
        str,
        Secret(origin="tercero", required_in=frozenset({"worker"}), feature="langsmith"),
    ] = ""
    # Host para el que está emitido `SANDBOX_REGISTRY_TOKEN`. No es un dial: el
    # perfil publicado elige tag y digest, no el registro que recibe la credencial.
    # Vacío y con usuario: el pull falla sin hacer `docker login`.
    sandbox_registry_host: Annotated[
        str,
        Dial(
            "Sandbox",
            "Host para el que vale el token del registro. Cuenta en la siguiente verificación.",
        ),
    ] = ""
    # Credencial del registro de la imagen del CI. La usa el runner para el `pull`;
    # entra en el inventario, no en el contrato de arranque de hoy.
    sandbox_registry_token: Annotated[
        str,
        Secret(
            origin="tercero",
            inventory_only="lo usa el runner para el `pull`, no lo exige el arranque",
        ),
    ] = ""
    # Token de Bitbucket de SOLO LECTURA que usa el runner para clonar. Distinto
    # del de `twg` del worker: aunque un PR malicioso lo viera, no da push (Q3).
    sandbox_git_token: Annotated[
        str, Secret(origin="tercero", required_in=frozenset({"api", "worker"}), feature="sandbox")
    ] = ""
    # Binario de Docker del runner (rootless en el host del runner).
    sandbox_docker_bin: Annotated[
        str,
        Dial("Sandbox", "Binario de Docker del runner. Cuenta en la siguiente verificación."),
    ] = "docker"
    # URL interna del `sandbox-runner` (Fase 3). Con `SANDBOX_ENABLED=true` y esta
    # URL, el nodo `fix` puede verificar parches; sin ellas, queda `NOT_VERIFIABLE`.
    # No es un secreto: es una URL que el fix-worker necesita SIEMPRE para arrancar.
    # Solo su contrato la exige (el worker de reviews la usa, pero no la exige).
    sandbox_runner_url: Annotated[
        str, Secret(origin="interno", required_in=frozenset({"fix-worker"}), expect="plain")
    ] = ""
    sandbox_runner_token: Annotated[
        str,
        Secret(
            origin="interno",
            required_in=frozenset({"api", "worker", "fix-worker", "sandbox-runner"}),
            feature="sandbox",
        ),
    ] = ""
    # Bearer de **solo lectura** de la consola en vivo del runner (019 OP24): lo
    # recibe el panel para reenviar el SSE. Solo abre `GET /verify/{run_key}/console`;
    # no sirve para `POST /verify` ni para los workspaces, asi que el panel no puede
    # lanzar verificaciones. Vacio: la consola solo acepta `SANDBOX_RUNNER_TOKEN`.
    # Es una guarda de **peticion**: entra en el inventario, no en el arranque.
    sandbox_console_token: Annotated[
        str,
        Secret(
            origin="interno",
            inventory_only="guarda de peticion de la consola del runner (019 OP24)",
        ),
    ] = ""
    # Techo de una verificacion en el sandbox, si el perfil no lo declara. Vive en
    # el perfil (`sandbox.timeout_s`); esto es el fallback sin perfil.
    sandbox_timeout_s: Annotated[
        float,
        Dial(
            "Sandbox",
            "Segundos de una verificación si el perfil no pone los suyos. Cuenta en la siguiente.",
        ),
    ] = 1200.0
    # Workspace de lectura (iniciativa 016): clon *bare* que el runner sirve para
    # que un modelo lea ficheros y haga `grep` sin ejecutar codigo del PR. TTL de un
    # workspace abierto y tope de abiertos a la vez (reaper perezoso).
    sandbox_workspace_ttl_s: Annotated[
        float,
        Dial(
            "Sandbox",
            "Segundos que una copia de lectura sigue abierta. Cuenta en la siguiente apertura.",
        ),
    ] = 1800.0
    sandbox_max_workspaces: Annotated[
        int,
        Dial("Sandbox", "Copias de lectura abiertas a la vez. Cuenta en la siguiente apertura."),
    ] = 4
    # Formato de entrega del parche verificado: `diff` (fallback seguro) o
    # `suggestion` (si Bitbucket lo renderiza). E6.
    fix_delivery: Annotated[
        Literal["diff", "suggestion"],
        Dial(
            "Operación",
            "Cómo se entrega un parche verificado. diff: bloque de diff. suggestion: "
            "sugerencia aplicable, si el VCS la pinta.",
        ),
    ] = "diff"
    # Nombres de recipe del perfil que ejecuta la verificacion, en orden.
    fix_recipes: Annotated[
        str,
        Dial(
            "Sandbox",
            "Comprobaciones, en orden, si el perfil no las declara. "
            "Cuenta en la siguiente revisión.",
        ),
    ] = "typecheck,arch,lint,targeted,tests"
    # Tope de lineas de un parche (guard espejo de autonomy.yaml).
    max_fix_lines: Annotated[
        int,
        Dial("Operación", "Líneas que puede tocar como mucho un parche que propone el fixer."),
    ] = 30
    # Ventana del fichero que recibe el corrector, centrada en la línea (048 D7).
    fixer_window_lines: Annotated[
        int,
        Dial(
            "Operación",
            "Líneas del fichero que ve el corrector alrededor de la línea del hallazgo, "
            "cada una con su número.",
        ),
    ] = 400

    # Perfil del repo revisado: recipes, imagen del CI, `scope`, `context_docs`...
    # Es el contrato que ejecuta el sandbox. El runner no lee la base de datos: el
    # perfil le llega en cada petición (040 D7).
    repo_profile: Annotated[
        dict[str, Any],
        DocumentDial(
            "Operación",
            "Perfil del repo: imagen del CI, preparación, checks, orden de verificación, "
            "alcance y documentos de contexto. Sus órdenes corren en el sandbox.",
            loader="agent_review.profile:parse_profile",
        ),
    ] = Field(default_factory=_seed("REPO_PROFILE_SEED"))
    # Reglas de la política de autonomía: acción por defecto, gate de severidad,
    # reglas y `guards` (040 D7). El techo es otro dial.
    autonomy_policy: Annotated[
        dict[str, Any],
        DocumentDial(
            "Política",
            "Reglas de la política: acción por defecto, gate de severidad, reglas en "
            "orden (gana la primera que casa) y guardas de los fixes.",
            loader="agent_review.policy.engine:validate_policy_document",
        ),
    ] = Field(default_factory=_seed("AUTONOMY_POLICY_FACTORY"))
    # Techo global de autonomía (040 D2): una sola fuente, el dial. La política
    # (`autonomy_policy`) conserva las reglas, el gate y los `guards`.
    max_autonomy: Annotated[
        Literal["report", "fix_with_approval", "fix_auto"],
        Dial(
            "Política",
            "Techo global de autonomía: report (solo informa), fix_with_approval "
            "(propone el arreglo y espera aprobación) o fix_auto (aplica el arreglo).",
        ),
    ] = "report"
    # Plantilla del artefacto con la salida de la herramienta estatica por review.
    # Placeholders: {tool}, {pr_id}, {head_sha}. Debe coincidir con la ruta que
    # publica el CI (emotivoo-v2: var/tooling/<pr_id>/<commit>/phpstan.json).
    tooling_output_template: Annotated[
        str, Dial("Ingesta", "Ruta donde se espera la salida de cada herramienta.")
    ] = "var/tooling/{pr_id}/{head_sha}/{tool}.json"
    # Directorio raiz bajo el que se resuelve la plantilla (compartido api/worker).
    tooling_output_root: Annotated[
        str, Dial("Ingesta", "Carpeta desde la que se resuelve la ruta del artefacto.")
    ] = "."
    # Secreto para firmar el POST del CI que deposita el artefacto (HMAC-SHA256).
    # El `change-me` es el valor por defecto del campo, no una copia de la lista.
    tooling_webhook_secret: Annotated[
        str, Secret(origin="interno", required_in=frozenset({"api", "worker"}))
    ] = "change-me"
    # Bearer del canal de decision (CLI/API). En `development` se relaja como el
    # secreto de tooling: con el valor de ejemplo, el endpoint no exige token.
    reviews_decision_token: Annotated[
        str, Secret(origin="interno", required_in=frozenset({"api", "worker"}))
    ] = "change-me"
    # Entorno de despliegue. En `production` se exige que los secretos no sean el
    # valor de ejemplo (fallo ruidoso al arrancar, no un agujero silencioso).
    environment: str = "development"
    # TTL de la ingesta diferida: cuanto se espera a los artefactos del CI.
    ingest_ttl_ready_s: Annotated[
        float, Dial("Ingesta", "Segundos que se espera un artefacto que ya se anunció.")
    ] = 1200.0
    ingest_ttl_pending_s: Annotated[
        float, Dial("Ingesta", "Segundos que se espera un artefacto que aún no llegó.")
    ] = 24 * 3600.0
    # TTL de una decision pendiente (Fase 2): pasado, el barrido reanuda la review
    # como `expired` (se publica "sin decision"), nunca se deja colgada.
    decision_ttl_s: Annotated[
        float,
        Dial(
            "Operación",
            "Segundos que una review espera una decisión humana. Pasados, se publica "
            "sin decisión. Cuenta para las pausas que empiezan después de guardar.",
        ),
    ] = 7 * 24 * 3600.0
    # Fase 3-E7: TTL del handoff del fix. Una wave que el worker de fixes no
    # resuelve en este plazo se reanuda con `outcome="error"` (el fix queda
    # `NOT_VERIFIABLE`, publicado); nunca se deja colgada esperando al runner.
    fix_verify_ttl_s: Annotated[
        float,
        Dial("Ingesta", "Segundos de una verificación. Pasados, el parche queda sin verificar."),
    ] = 2 * 3600.0
    # Reintentos del job de fix ante un fallo transitorio del runner antes de
    # mandarlo a su DLQ. Ortogonal al reintento de nodo del runner.
    max_fix_attempts_job: Annotated[
        int,
        Dial(
            "Operación",
            "Intentos de verificar una tanda de fixes ante un fallo transitorio del "
            "sandbox antes de mandarla a su DLQ.",
        ),
    ] = 3
    # Cadencia del poll y el barrido del worker de fixes.
    fix_poll_s: Annotated[
        float,
        Dial(
            "Ingesta",
            "Segundos entre lecturas de la cola de parches. Cuenta en el siguiente ciclo.",
        ),
    ] = 5.0
    fix_sweep_s: Annotated[
        float, Dial("Ingesta", "Segundos entre barridos del worker. Cuenta en el siguiente ciclo.")
    ] = 30.0
    # Retencion de checkpoints de hilos COMPLETADOS (Fase 2). Un hilo pausado
    # nunca se poda, aunque supere la retencion.
    checkpoint_retention_days: Annotated[
        float,
        Dial(
            "Operación",
            "Días que se guardan el hilo y el histórico de una review terminada. "
            "Un hilo en pausa no se poda nunca.",
        ),
    ] = 30.0
    # Fase 3-E7: retencion de hilos pausados en `fix_wait` (F21). Un hilo en
    # `fix_wait` no espera a nadie (su wave se resolvio o vencio y la review quedo
    # publicada), asi que se poda pasado este plazo. Debe ser holgadamente mayor
    # que `FIX_VERIFY_TTL_S` para no podar una wave aun viva. `0` desactiva.
    fix_wait_max_age_s: Annotated[
        float, Dial("Ingesta", "Segundos que se guarda un parche cuya revisión ya se publicó.")
    ] = 3 * 24 * 3600.0
    # Herramientas cuya salida espera la review antes de ejecutarse.
    expected_tools: Annotated[
        str, Dial("Ingesta", "Herramientas, separadas por comas, cuya salida espera la revisión.")
    ] = "phpstan"
    # Patrones extra (coma-separados) de ficheros que el scope ignora, ademas de
    # los por defecto (lockfiles, generados, vendor...).
    scope_ignore: Annotated[
        str,
        Dial(
            "Política",
            "Patrones extra, separados por comas, de ficheros que el alcance ignora "
            "además de lockfiles, generados y vendor.",
        ),
    ] = ""
    # Reintentos de una review ante un fallo transitorio (twg, Teams). Agotados,
    # el job se descarta con el `review_key` en el log para reencolarlo a mano.
    max_review_attempts: Annotated[
        int,
        Dial(
            "Operación",
            "Intentos de una review ante un fallo transitorio (VCS, Teams) antes de "
            "mandarla a la DLQ.",
        ),
    ] = 3
    # Reintentos por nodo dentro de una misma invocacion (fallo transitorio de twg
    # o de Teams). Es ortogonal al reintento de job: aquel reencola la review
    # entera (unidad de idempotencia: la marca del PR); este reintenta la llamada
    # concreta sin sacar el job de la cola. `node_retry_max_attempts=1` lo
    # desactiva. El LLM no pasa por aqui: `LlmReviewer` captura su fallo y degrada
    # la persona a 0 hallazgos, para que una caida del proveedor no tumbe la review.
    node_retry_max_attempts: Annotated[
        int,
        Dial(
            "Operación",
            "Intentos de un paso del grafo ante un fallo transitorio, sin sacar el job "
            "de la cola. 1 no reintenta.",
        ),
    ] = 3
    node_retry_initial_interval_s: Annotated[
        float, Dial("Operación", "Segundos de espera antes del primer reintento de un paso.")
    ] = 0.5
    node_retry_backoff_factor: Annotated[
        float, Dial("Operación", "Factor por el que crece la espera entre reintentos de un paso.")
    ] = 2.0
    node_retry_max_interval_s: Annotated[
        float, Dial("Operación", "Espera máxima, en segundos, entre reintentos de un paso.")
    ] = 8.0
    # Techo de una llamada a `twg`. Sin el, un twg colgado bloquea el nodo para
    # siempre (el timeout de nodo de LangGraph no aplica a nodos sincronos).
    twg_timeout_s: Annotated[
        float, Dial("Repositorio", "Segundos antes de cortar una llamada a twg que no vuelve.")
    ] = 60.0
    # Limite del cuerpo del POST de tooling, para rechazar payloads enormes (413).
    max_tooling_payload_bytes: Annotated[
        int, Dial("Ingesta", "Bytes del POST que deposita un artefacto. Por encima, se rechaza.")
    ] = 5 * 1024 * 1024

    # Personas LLM, verificador y fixer. Es un dial (040 D9): el worker monta el
    # registro si tiene sus secretos y lo usa en cada review nueva solo si esto está
    # encendido. El modelo de cada rol sale del registro (`models_registry`).
    llm_reviewer_enabled: Annotated[
        bool,
        Dial(
            "Operación",
            "Personas LLM, verificador y fixer del motor llm. Apagado, solo corren las "
            "personas deterministas. Se aplica a las reviews nuevas. Solo se puede "
            "encender si el despliegue tiene los secretos de los modelos.",
        ),
    ] = True
    # Registro declarativo de proveedores y modelos (040 D7). El modelo de cada
    # rol es el dial `llm_model_<rol>`.
    # secretos no van aquí: `api_key` es una referencia `${VAR}` a un campo
    # `Secret` de estos `Settings` (040 D8).
    models_registry: Annotated[
        dict[str, Any],
        DocumentDial(
            "Motor",
            "Registro de modelos: proveedores y modelos con sus capacidades. "
            "La clave de un proveedor es una referencia ${VAR} a un secreto "
            "del entorno, nunca la clave.",
            loader="agent_review.models_config:validate_registry_document",
        ),
    ] = Field(default_factory=_models_registry_default)
    # Sistema y prefijo del prompt de cada rol (041). El payload y el protocolo
    # de herramientas los añade el código detrás de este texto.
    node_prompts: Annotated[
        dict[str, Any],
        DocumentDial(
            "Nodos",
            "Documento de persona de cada rol, más el sistema y el prompt que el "
            "código sigue enviando. El diff, el hallazgo, el fichero y el protocolo "
            "de herramientas los añade el código.",
            loader="agent_review.node_prompts:validate_node_prompts",
        ),
    ] = Field(default_factory=_node_prompts_default)
    # Clave del proveedor LLM. La exige el registro si la referencia
    # (`${LLM_API_KEY}`); ese contrato lo resuelve `_unresolved_registry_secrets`.
    llm_api_key: Annotated[
        str,
        Secret(
            origin="tercero",
            inventory_only="la exige el registro de modelos si la referencia (${LLM_API_KEY})",
        ),
    ] = ""
    llm_max_findings: Annotated[
        int,
        Dial(
            "Presupuesto y lotes",
            "Tope de hallazgos que una persona LLM puede emitir en la review.",
        ),
    ] = 10
    llm_budget_tokens_per_pr: Annotated[
        int,
        Dial(
            "Presupuesto y lotes",
            "Tope de tokens de esa review, compartido por las personas y el "
            "orquestador. El verificador tiene su propio contador "
            "(`verifier_budget_tokens`). Al llegar, lo que falte queda "
            "budget_exhausted.",
        ),
    ] = 2000000
    # Tamano maximo de un lote del `LlmReviewer`, en caracteres de diff (012 C2): se
    # revisan ficheros enteros por lotes; uno que solo no cabe se declara `too_large`.
    # 20 000 con razonamiento (021 R12/R15): con 60 000 el proveedor corta antes de
    # que el modelo responda, y con 30 000 una llamada puede pasar del tope de
    # duracion del stream (~3 min). Un fichero mayor se trocea por hunks (R16).
    llm_batch_max_chars: Annotated[
        int,
        Dial(
            "Presupuesto y lotes",
            "Tamaño de un lote, en caracteres de diff. Un fichero que no cabe se trocea por hunks.",
        ),
    ] = 20000
    scope_moved_min_lines: Annotated[
        int,
        Dial(
            "Presupuesto y lotes",
            "Líneas mínimas para tratar un bloque como movido al reducir el diff (reparto auto).",
        ),
    ] = 8
    scope_group_max_batches: Annotated[
        int,
        Dial(
            "Presupuesto y lotes",
            "Lotes de un grupo antes de partirlo por directorio (reparto auto).",
        ),
    ] = 4
    scope_map_max_chars: Annotated[
        int,
        Dial(
            "Presupuesto y lotes",
            "Caracteres del mapa del cambio. Lo que no cabe se cede y se dice.",
        ),
    ] = 8000
    large_review_max_chars: Annotated[
        int,
        Dial(
            "Presupuesto y lotes",
            "Diff efectivo por encima del cual el resumen propone partir el PR por los grupos.",
        ),
    ] = 200_000
    llm_max_concurrent_calls: Annotated[
        int,
        Dial(
            "Presupuesto y lotes",
            "Llamadas al mismo proveedor a la vez en este proceso. También con el reparto entero.",
        ),
    ] = 4
    # Reintentos de un lote ante un fallo transitorio (021 R14): se repite ese lote,
    # no la persona entera; agotados, el lote sale `failed` y se sigue.
    llm_batch_retries: Annotated[
        int,
        Dial(
            "Presupuesto y lotes",
            "Reintentos de un lote si el proveedor corta, cierra vacío o cierra sin "
            "JSON. Agotados, el lote sale failed y la review sigue.",
        ),
    ] = 4
    # Tope de caracteres del bloque L1 (fichero completo + docs del perfil) por
    # lote (008 CX8 / D12). El diff del lote no se recorta; lo que no cabe se omite.
    llm_context_max_chars: Annotated[
        int,
        Dial(
            "Presupuesto y lotes",
            "Tope del bloque de contexto (fichero completo y documentos del perfil) "
            "por lote. El diff no se recorta.",
        ),
    ] = 40000
    llm_context_safety_margin: Annotated[
        float,
        Dial(
            "Presupuesto y lotes",
            "Margen sobre la estimación de tokens al comprobar si el prompt cabe en la "
            "ventana del modelo. 0 compara el estimado crudo.",
        ),
    ] = Field(default=0.10, ge=0, le=1)

    # Verificador adversarial L2 (009 V8/V11): topes por review y por bucle.
    # Sin binding `verifier` el nodo es paso directo y estos ajustes no se usan.
    verifier_max_findings: Annotated[
        int,
        Dial(
            "Verificador",
            "Cuántos sitios del código comprueba el verificador por review, los más "
            "graves primero. Los hallazgos a cinco líneas o menos son un solo sitio y "
            "entran todos. El resto queda unverified.",
        ),
    ] = 20
    # 080 D3: candidatos que `verify` lleva a la vez. Todos siguen bajo
    # `llm_max_concurrent_calls`; con 1, el nodo va en serie y no abre hilos.
    verifier_max_concurrent: Annotated[
        int,
        Dial(
            "Verificador",
            "Sitios que el verificador comprueba a la vez. 1 los comprueba de uno "
            "en uno. El orden del resultado no depende de este valor.",
        ),
    ] = 3
    verifier_max_tool_calls: Annotated[
        int,
        Dial("Verificador", "Llamadas a herramientas del verificador por sitio."),
    ] = 80
    verifier_max_context_bytes: Annotated[
        int,
        Dial("Verificador", "Bytes de contexto que el verificador puede pedir por sitio."),
    ] = 60_000
    # 073 D1: el verificador no comparte el contador de las personas. Con las
    # personas agotadas (3,19 M en el PR 107) `verify` no leía nada; su propio
    # contador (`budget:verify:*`) le deja leer siempre que le quede saldo.
    verifier_budget_tokens: Annotated[
        int,
        Dial(
            "Verificador",
            "Tope de tokens del verificador por review, en su propio contador. "
            "Separado de `llm_budget_tokens_per_pr`: las personas no pueden "
            "gastarlo.",
        ),
    ] = 800_000
    # Umbral de candidatos mientras 011 no declare `severity_gate` (Q10). Lista
    # separada por comas; el nodo prefiere la clave de la política si existe.
    verifier_require_verified_for: Annotated[
        str,
        Dial(
            "Verificador",
            "Severidades que exigen veredicto positivo. Si autonomy.yaml declara "
            "severity_gate.require_verified_for, manda el YAML.",
        ),
    ] = "P0,P1,P2,P3"

    # Revisor con herramientas de lectura (014 H4/H5): opt-in por rol. Vacío =
    # una llamada por lote como en 008 (cero cambio de coste). Topes por lote del
    # bucle *ReAct*; el primero que se activa al medir es `correctness` (Q1).
    review_tools_roles: Annotated[
        str,
        Dial(
            "Bucle de lectura",
            "Roles LLM que pueden leer y hacer grep mientras revisan. "
            "Vacío: una llamada por lote, sin herramientas.",
        ),
    ] = (
        "correctness,project_standards,performance,reliability,"
        "julik_frontend_races,learnings,deployment_verification,swift_ios,"
        "adversarial,api_contract,testing,security,arch,maintainability,"
        "data_migration,previous_comments,agent_native"
    )
    review_tools_max_turns: Annotated[
        int,
        Dial(
            "Bucle de lectura",
            "Turnos con herramientas por lote, sin contar el turno final forzado.",
        ),
    ] = 40
    review_tools_max_calls: Annotated[
        int, Dial("Bucle de lectura", "Peticiones de herramientas por lote.")
    ] = 8
    review_tools_max_bytes: Annotated[int, Dial("Bucle de lectura", "Bytes servidos por lote.")] = (
        60_000
    )
    # Palancas del bucle de lectura (023 F1). Ninguna cambia lo que el *prompt*
    # anuncia que existe (E11): deciden coste y forma de servir. Con todas en su
    # default, el comportamiento servido es el de hoy.
    # Modo por defecto de `grep`: `literal` sirve lo de hoy; `regex` interpreta el
    # patrón (con el subconjunto portable de G1).
    review_tools_grep_mode: Annotated[
        Literal["literal", "regex"],
        Dial(
            "Bucle de lectura",
            "Modo por defecto de grep: literal o regex. Un regex pedido explícito "
            "se atiende igual con el default literal.",
        ),
    ] = "regex"
    # Habilita `mode="outline"` en `read_file` (R1). Apagado, pedirlo se sirve como
    # `full` y se avisa: el modelo no gasta una llamada en balde sin saberlo.
    review_tools_read_outline: Annotated[
        bool,
        Dial(
            "Bucle de lectura",
            "Permite mode=outline en read_file. Apagado, ese modo se sirve como full y se avisa.",
        ),
    ] = True
    # Bloque de lecturas de la review en el bucle (S1). Apagado, no viaja al prompt;
    # las citas se siguen validando con el registro.
    review_tools_read_state: Annotated[
        bool,
        Dial(
            "Bucle de lectura",
            "Incluye en el prompt el bloque de lecturas ya hechas en la review.",
        ),
    ] = True
    # Aviso de corte con el tamaño real (R1). Apagado, el corte se aplica igual pero
    # no se anuncia: solo válido para reproducir el *prompt* viejo.
    review_tools_truncation_notice: Annotated[
        bool,
        Dial(
            "Bucle de lectura",
            "Al cortar un fichero, el aviso incluye el tamaño real.",
        ),
    ] = True
    # S1: una petición no atendida recibe un error explícito. Apagado, el excedente
    # se descarta con un AVISO (comportamiento de hoy).
    review_tools_strict_calls: Annotated[
        bool,
        Dial(
            "Bucle de lectura",
            "Una petición no atendida es un error. Apagado, se descarta con un aviso.",
        ),
    ] = False
    # Peticiones por turno (P1/E14). Se sube junto con `review_tools_max_calls`: con 5
    # por turno y 8 totales el lote se agota en dos turnos.
    review_tools_calls_per_turn: Annotated[
        int, Dial("Bucle de lectura", "Peticiones atendidas en un mismo turno.")
    ] = 3
    # Precarga L1 en el bucle (C1/E8). Apagada, el *prompt* base del lote baja y el
    # modelo debe leer lo que necesite (cuesta turnos).
    review_tools_precache_context: Annotated[
        bool,
        Dial(
            "Bucle de lectura",
            "Precarga el contexto L1 en el bucle. "
            "Apagado, el modelo tiene que leerlo y gasta turnos.",
        ),
    ] = True
    # Caché de E/S por review (C1/E13). Ahorra E/S, no *prompt*.
    review_tools_io_cache: Annotated[
        bool,
        Dial(
            "Bucle de lectura",
            "Reutiliza lecturas de la misma review. Ahorra lectura del repo, no tokens del prompt.",
        ),
    ] = True
    # Cuaderno y página de diff (042). El cuaderno lo reciben todas las personas
    # LLM; la página solo se anuncia si el rol tiene herramientas y el cupo por
    # lote es mayor que 0. Un 0 apaga esa pieza.
    review_tools_notebook_chars: Annotated[
        int,
        Dial(
            "Bucle de lectura",
            "Caracteres del cuaderno de lotes ya cerrados. 0 no lo añade. "
            "Lo reciben todas las personas, tengan herramientas o no.",
        ),
    ] = 4_000
    review_tools_diff_page_chars: Annotated[
        int,
        Dial(
            "Bucle de lectura",
            "Caracteres de una página de read_diff. Un hunk que no cabe se corta "
            "y la línea incompleta no se sirve.",
        ),
    ] = 8_000
    review_tools_diff_pages_per_batch: Annotated[
        int,
        Dial(
            "Bucle de lectura",
            "Páginas de read_diff que un lote puede servir. 0 no anuncia la herramienta.",
        ),
    ] = 1
    review_tools_diff_pages_per_review: Annotated[
        int,
        Dial(
            "Bucle de lectura",
            "Páginas de read_diff que una persona puede servir en toda la revisión.",
        ),
    ] = 4

    @property
    def fix_recipes_list(self) -> list[str]:
        return [item.strip() for item in self.fix_recipes.split(",") if item.strip()]

    @property
    def verifier_require_verified_for_list(self) -> list[str]:
        return [
            item.strip() for item in self.verifier_require_verified_for.split(",") if item.strip()
        ]

    @property
    def review_tools_roles_list(self) -> list[str]:
        return [item.strip() for item in self.review_tools_roles.split(",") if item.strip()]

    @field_validator("review_tools_grep_mode", mode="before")
    @classmethod
    def _normalize_grep_mode(cls, value: object) -> object:
        """Normaliza el modo de `grep` y falla en el arranque si no es válido."""
        if isinstance(value, str):
            normalized = value.strip().lower()
            if normalized not in {"literal", "regex"}:
                raise ValueError(
                    f"review_tools_grep_mode debe ser `literal` o `regex`, no {value!r}"
                )
            return normalized
        return value

    @field_validator("claude_gateway_model", mode="before")
    @classmethod
    def _normalize_claude_gateway_model(cls, value: object) -> object:
        if isinstance(value, str):
            normalized = value.strip()
            if normalized and normalized not in CLUSTER_MODELS:
                raise ValueError(
                    "CLAUDE_GATEWAY_MODEL debe ser "
                    + " o ".join(sorted(CLUSTER_MODELS))
                    + f", no {value!r}"
                )
            return normalized or "deepseek-v4-flash"
        return value

    @field_validator("claude_model", mode="before")
    @classmethod
    def _normalize_claude_model(cls, value: object) -> object:
        if isinstance(value, str):
            normalized = value.strip()
            if normalized and normalized not in CLAUDE_MODELS:
                raise ValueError(
                    f"claude_model debe ser uno de {sorted(CLAUDE_MODELS)}, no {value!r}"
                )
            return normalized or "claude"
        return value

    @field_validator("review_engine", mode="before")
    @classmethod
    def _normalize_review_engine(cls, value: object) -> object:
        """Normaliza el motor. Un valor desconocido aborta el arranque."""
        if isinstance(value, str):
            normalized = value.strip().lower()
            if normalized not in _REVIEW_ENGINES:
                raise ValueError(
                    f"review_engine debe ser uno de {sorted(_REVIEW_ENGINES)}, no {value!r}"
                )
            return normalized
        return value

    @field_validator("vcs_provider", mode="before")
    @classmethod
    def _normalize_vcs_provider(cls, value: object) -> object:
        """Normaliza y valida el proveedor. Un valor desconocido es un error de
        configuracion que debe fallar en el arranque, no en la primera review."""
        if isinstance(value, str):
            normalized = value.strip().lower()
            if normalized not in _VCS_PROVIDERS:
                raise ValueError(
                    f"VCS_PROVIDER debe ser uno de {sorted(_VCS_PROVIDERS)}, no {value!r}"
                )
            return normalized
        return value

    def configured_repo(self) -> str:
        """Identidad `owner/repo` de este despliegue, o "" si no esta configurada.

        El formato es el mismo en los dos proveedores (`workspace/repo` en
        Bitbucket, `owner/repo` en GitHub). El panel la usa para rechazar la URL
        de otro repo sin tener el token; el worker, para no revisar el PR con el
        mismo numero del repo configurado.
        """
        if self.vcs_provider == "github":
            owner = self.github_owner.strip()
            name = self.github_repo.strip()
        else:
            owner = self.bitbucket_workspace.strip()
            name = self.bitbucket_repo.strip()
        if not (owner and name):
            return ""
        return f"{owner}/{name}"


@lru_cache
def get_settings() -> Settings:
    return Settings()


# Valores de ejemplo que no deben llegar a produccion: con ellos la firma del
# webhook se omite y cualquiera podria inyectar artefactos. Es la unica definicion de
# la lista: `api`, `web` y el `sandbox_runner` la importan de aqui (020 D5).
PLACEHOLDER_VALUES = frozenset({"change-me", "changeme"})


def _is_placeholder(value: str) -> bool:
    """¿Sigue en uno de los placeholders historicos de la plantilla?"""
    return value.strip() in PLACEHOLDER_VALUES


def is_missing(value: str) -> bool:
    """¿Vacío o en el placeholder (`change-me`)? Igual de ausente.

    El fichero versionado (`secrets/dev.env`, iniciativa 035) ya no usa
    placeholders, pero un `.env` viejo o una plantilla de fuera sí pueden traer
    `change-me`: no puede contar como «configurado», ni en el contrato ni en
    los puntos donde el vacío desactiva algo (p. ej. el login del registro). Vacío
    es el caso más probable (una variable sin asignar, `VAR=`), así que también
    cuenta. Usar siempre este predicado, nunca `_is_placeholder` a secas: si no,
    el mismo secreto se juzga distinto según el proceso.
    """
    return not value.strip() or _is_placeholder(value)


def _secret_of(field_info: object) -> Secret | None:
    """El `Secret` declarado en el `metadata` del campo, si lo hay."""
    metadata = getattr(field_info, "metadata", ())
    return next((item for item in metadata if isinstance(item, Secret)), None)


def _is_unset(value: str, secret: Secret) -> bool:
    """¿El campo cuenta como «sin configurar» segun lo que se espera de el?

    `secret`: vacio o placeholder. `plain`: solo el vacio (una URL, el nombre de una
    cola de Redis).
    """
    if secret.expect == "secret":
        return is_missing(value)
    return not value.strip()


def secret_declarations() -> dict[str, Secret]:
    """Declaración de cada secreto de `Settings`, por nombre de variable de entorno.

    La leen los scripts de arranque (037): qué se prueba (`tercero`) y qué se genera
    (`interno`) sale de aquí, no de una lista aparte. El contrato de arranque de los
    procesos sigue siendo `secrets_for`.
    """
    declaraciones: dict[str, Secret] = {}
    for name, field_info in Settings.model_fields.items():
        secret = _secret_of(field_info)
        if secret is not None:
            declaraciones[name.upper()] = secret
    return declaraciones


def secrets_for(settings: Settings, process: str) -> list[str]:
    """Nombres de los secretos sin configurar que este proceso exige al arrancar.

    Un unico recorrido de `model_fields`, no una lista a mano (020 D4, ADR-0022):
    anadir un campo secreto y olvidar su comprobacion deja de ser posible porque el
    contrato se deriva de la declaracion. El orden es el de `model_fields`, estable.

    `process` se valida contra el conjunto cerrado `PROCESSES` (I3): un nombre
    desconocido es un error, no un contrato vacio. Sin esta comprobacion, un punto de
    arranque nuevo (o un `"fix_worker"` en vez de `"fix-worker"`) pasaria produccion
    con cero comprobaciones y los tests en verde.

    La unica rama que no sale del descriptor es el registro declarativo de modelos:
    los secretos que exige los nombra el YAML (`unresolved_secrets`), no un campo de
    `Settings` (R6); el proceso con ese contrato extra lo declara `_EXTRA_BY_PROCESS`.
    """
    if process not in PROCESSES:
        raise ValueError(f"proceso desconocido: {process!r}; esperado uno de {sorted(PROCESSES)}")
    insecure: list[str] = []
    for name, field_info in Settings.model_fields.items():
        secret = _secret_of(field_info)
        if secret is None or secret.inventory_only:
            continue
        if secret.required_in and process not in secret.required_in:
            continue
        if secret.feature is not None and not _FEATURES[secret.feature](settings, process):
            continue
        if _is_unset(getattr(settings, name), secret):
            insecure.append(name.upper())
    for feature in _EXTRA_BY_PROCESS.get(process, ()):
        if _FEATURES[feature](settings, process):
            insecure.extend(_unresolved_registry_secrets(settings))
    missing_clone = _missing_clone_credential(settings, process)
    if missing_clone:
        insecure.append(missing_clone)
    return insecure


def clone_token(settings: Settings) -> str:
    """Credencial con la que el runner hace el fetch.

    `CLAUDE_GIT_TOKEN` gana si está puesto: es el override de solo lectura.
    Si no, con GitHub vale `GITHUB_TOKEN`. Con twg, el fichero de sustitución
    gana al `TWG_BBC_TOKEN` del entorno. El subproceso `claude` no lo hereda.
    """
    if not is_missing(settings.claude_git_token):
        return settings.claude_git_token.strip()
    if settings.vcs_provider == "github":
        return settings.github_token.strip()
    from agent_review.vcs_token import read_token

    override = read_token(settings.twg_bbc_token_file)
    if override is not None:
        return override
    return settings.twg_bbc_token.strip()


def _missing_clone_credential(settings: Settings, process: str) -> str | None:
    """Nombre del token de entorno que falta para poder arrancar.

    El fichero de sustitución no cuenta: sin el secreto en el entorno el
    proceso no arranca, aunque el panel haya escrito el fichero.
    """
    if process != "claude-runner":
        return None
    if not is_missing(settings.claude_git_token):
        return None
    if settings.vcs_provider == "github":
        if is_missing(settings.github_token):
            return "GITHUB_TOKEN"
        return None
    if is_missing(settings.twg_bbc_token):
        return "TWG_BBC_TOKEN"
    return None


def _unresolved_registry_secrets(settings: Settings) -> list[str]:
    """Secretos sin resolver que el registro declarativo de modelos referencia.

    El secreto lo nombra el registro (`${VAR}`), no un campo: por eso no cabe en
    la declaracion y se resuelve aqui. Al arrancar, `settings` no trae lo
    publicado: se mira el registro de fábrica (040 D7). Uno publicado con otra
    referencia se valida al publicarlo (D8).
    """
    from agent_review.models_config import env_for, load_models_config, unresolved_secrets

    try:
        config = load_models_config(settings.models_registry)
    except Exception:
        # Un registro ilegible ya falla al construir el worker con un error mas
        # util; aqui no se duplica.
        return []
    return unresolved_secrets(config, env_for(settings))


def _registry_references(settings: Settings) -> list[str]:
    """Variables `${VAR}` que referencia el registro de fábrica (vacío si no se lee)."""
    from agent_review.models_config import _REFERENCE, load_models_config

    try:
        config = load_models_config(settings.models_registry)
    except Exception:
        return []
    names: list[str] = []
    for provider in config.providers.values():
        reference = _REFERENCE.match(provider.api_key.strip())
        if reference is not None:
            names.append(reference.group(1))
    return names


# Interruptores de integración (040 D9) → condiciones de `_FEATURES` cuyos secretos
# necesitan. El LLM solo tiene el registro declarativo (040 D7).
INTEGRATION_SWITCHES: Mapping[str, tuple[str, ...]] = {
    "teams_enabled": ("teams",),
    "sandbox_enabled": ("sandbox",),
    "llm_reviewer_enabled": ("llm_registry",),
    "langsmith_enabled": ("langsmith",),
}


def _integration_fields(switch: str) -> list[tuple[str, Secret]]:
    """Campos del contrato que declaran alguna condición de esta integración."""
    features = INTEGRATION_SWITCHES[switch]
    found: list[tuple[str, Secret]] = []
    for name, field_info in Settings.model_fields.items():
        secret = _secret_of(field_info)
        if secret is None or secret.inventory_only or secret.feature not in features:
            continue
        found.append((name, secret))
    return found


def integration_present(settings: Settings, switch: str) -> bool:
    """¿El despliegue trae la integración? Alguno de sus secretos de terceros (040 D9).

    No mira el interruptor: es un dial y cambia sin reiniciar. Con alguno de los
    secretos, el arranque exige el resto (fail-closed a medias); sin ninguno, la
    integración no se monta y publicar `true` responde `400`.
    """
    if switch == "llm_reviewer_enabled":
        # Los secretos los nombra el registro (`${VAR}`), no un campo: está si el
        # entorno declara alguno de los que referencia el registro de fábrica. Un
        # valor de ejemplo cuenta como declarado, para que el arranque lo rechace.
        env = {name.upper(): str(getattr(settings, name)) for name in type(settings).model_fields}
        return any(env.get(name, "").strip() for name in _registry_references(settings))
    return any(
        secret.origin == "tercero" and not _is_unset(getattr(settings, name), secret)
        for name, secret in _integration_fields(switch)
    )


def integration_missing(settings: Settings, switch: str) -> list[str]:
    """Variables que faltan para poder encender la integración. Vacío: se puede.

    Lo calcula el worker, que tiene el entorno entero, y lo anuncia; el panel no ve
    los secretos y valida contra ese anuncio (040 D9).
    """
    if switch == "llm_reviewer_enabled":
        return _unresolved_registry_secrets(settings)
    missing = [
        name.upper()
        for name, secret in _integration_fields(switch)
        if _is_unset(getattr(settings, name), secret)
    ]
    if switch == "sandbox_enabled" and not settings.sandbox_runner_url.strip():
        missing.append("SANDBOX_RUNNER_URL")
    return missing


def integrations_status(settings: Settings) -> dict[str, list[str]]:
    """Lo que falta para cada interruptor de integración, por nombre del dial."""
    return {switch: integration_missing(settings, switch) for switch in INTEGRATION_SWITCHES}


def insecure_secrets(settings: Settings, process: str = "worker") -> list[str]:
    """Nombres de secretos que siguen en su valor de ejemplo o sin rellenar (D4).

    Cubre el contrato completo del proceso `api` o `worker`, no solo la firma del
    webhook: un despliegue en produccion sin credencial de Bitbucket arranca pero
    falla en la primera review, que es exactamente el fallo silencioso que se quiere
    evitar. El contrato se deriva de la declaracion de cada campo (020, ADR-0022).
    El del worker incluye el runner de Claude (036 D3); el de la API, no.
    """
    return secrets_for(settings, process)


def panel_insecure_secrets(settings: Settings) -> list[str]:
    """Contrato del proceso `web` (019 W7).

    Mucho menor que el del worker: el panel no recibe credencial de VCS ni clave
    del LLM. La sesión ya no es un secreto (043): hasta que exista un usuario, solo
    responde el alta.
    """
    return secrets_for(settings, "web")


def fix_worker_insecure_secrets(settings: Settings) -> list[str]:
    """Secretos que necesita el worker de fixes y siguen sin configurar (E7).

    Su contrato es mucho menor que el del worker de reviews: solo habla con Redis y
    con el runner. No recibe credencial de VCS, token de decision ni clave del LLM
    (vive aislado), asi que exigirle el contrato completo lo tumbaria en produccion.
    """
    return secrets_for(settings, "fix-worker")


def teams_bot_insecure_secrets(settings: Settings) -> list[str]:
    """Secretos que necesita el servicio `teams-bot` y siguen sin configurar (T6).

    Contrato propio: el bot recibe el trafico del Bot Framework (valida su JWT con
    la identidad del bot) y publica proactivamente, pero **no** tiene credencial de
    VCS ni clave del LLM. Solo si el despliegue trae los secretos de Teams
    (040 D9): sin ellos no hay canal, asi que su ausencia no es un fallo.
    """
    return secrets_for(settings, "teams-bot")


def is_production(settings: Settings) -> bool:
    return settings.environment.strip().lower() in {"production", "prod"}


def require_production_secrets(settings: Settings, process: str = "worker") -> None:
    """Falla el arranque en produccion si un secreto sigue en el valor de ejemplo.

    En local/test se permite (el secreto `change-me` relaja la firma a proposito);
    en produccion, arrancar con el valor por defecto seria un agujero silencioso.
    """
    if not is_production(settings):
        return
    _raise_if_insecure(insecure_secrets(settings, process))


def require_fix_worker_secrets(settings: Settings) -> None:
    """Como `require_production_secrets`, con el contrato del worker de fixes."""
    if not is_production(settings):
        return
    _raise_if_insecure(fix_worker_insecure_secrets(settings))


def require_panel_secrets(settings: Settings) -> None:
    """Como `require_production_secrets`, con el contrato del panel (019 W7).

    El proceso `web` no exige un token de sesión: quien entra es una cuenta (043).
    Sigue exigiendo lo que el panel sí necesita para arrancar, y no el contrato del
    worker (VCS, LLM), que no recibe.
    """
    if not is_production(settings):
        return
    _raise_if_insecure(panel_insecure_secrets(settings))


def require_teams_bot_secrets(settings: Settings) -> None:
    """Como `require_production_secrets`, con el contrato del bot de Teams (T6)."""
    if not is_production(settings):
        return
    _raise_if_insecure(teams_bot_insecure_secrets(settings))


def require_claude_runner_secrets(settings: Settings) -> None:
    """Contrato del servicio que clona y ejecuta el CLI (025 R4).

    Exige el bearer y la credencial de clonado. No exige el token con el que
    el worker publica en el PR: ese proceso no lo recibe.
    """
    if not is_production(settings):
        return
    _raise_if_insecure(secrets_for(settings, "claude-runner"))


def require_sandbox_runner_secrets(settings: Settings) -> None:
    """Contrato del proceso que ejecuta Docker (el sandbox-runner).

    Exige su bearer en produccion siempre: `SANDBOX_ENABLED` es un dial que este
    proceso no lee, y sin el token `/verify` no pide credencial.
    No exige el token de clonado: vacio, el clon es anonimo.
    """
    if not is_production(settings):
        return
    _raise_if_insecure(secrets_for(settings, "sandbox-runner"))


def _raise_if_insecure(insecure: list[str]) -> None:
    if insecure:
        raise RuntimeError(
            "Secretos sin configurar en produccion: "
            + ", ".join(insecure)
            + ". Fija un valor real antes de arrancar."
        )
