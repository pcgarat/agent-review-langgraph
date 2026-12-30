"""Lo que sigue en el entorno, para el menú Despliegue.

Los diales de esas secciones se editan y viven en Postgres. Aquí queda lo que
no puede salir del arranque: secretos, Postgres, Redis, puertos y las rutas que
Compose fija dentro del contenedor. Un secreto no viaja. El worker anuncia la
foto; el panel no rellena con defaults que él no tiene.
"""

from __future__ import annotations

import json
import logging
import os
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from agent_review.settings import Settings, dial_names, is_missing, secret_declarations

logger = logging.getLogger(__name__)

# Misma cadencia que el anuncio de motores: si el worker muere, la ficha deja
# de enseñar valores que ya nadie sostiene.
DEPLOYMENT_KEY = "reviews:worker:deployment"
# Lo que publican los diales y leen los procesos que no tienen Postgres
# (bot, fix-worker). El worker lo reescribe con lo publicado.
KNOBS_KEY = "reviews:worker:knobs"
ANNOUNCE_TTL_S = 180

KNOB_NAMES = (
    "teams_bot_poll_s",
    "teams_channel_id",
    "fix_poll_s",
    "fix_sweep_s",
    "sandbox_console_buffer_lines",
    "sandbox_docker_bin",
    "sandbox_timeout_s",
    "sandbox_workspace_ttl_s",
    "sandbox_max_workspaces",
    "sandbox_registry_host",
    "sandbox_registry_user",
)

# Tope de filas por bloque. El mismo que usa el escritorio en Lectura y Operación.
MAX_PER_GROUP = 7

# El worker no las tiene: Compose las pone en el servicio que las usa.
_FROM_PANEL = frozenset(
    {
        "stack_status_url",
        "stack_status_port",
        "stack_status_socket",
        "stack_env_file",
    }
)

# La URL lleva la contraseña. Se enseña el destino, no la credencial.
_REDACT_URL = frozenset({"redis_url", "database_url"})

SECTION_ORDER = (
    "entorno",
    "repositorio",
    "panel",
    "teams",
    "runner",
    "sandbox",
    "ingesta",
    "trazas",
)


@dataclass(frozen=True)
class Slot:
    """Una variable, en la sección y el bloque donde se lee junta a las suyas."""

    name: str
    section: str
    group: str
    label: str
    help: str
    # Si no es campo de `Settings` (la lee Compose o un script). Vacío: el campo.
    env: str = ""


# El orden de esta tupla es el orden de la ficha. Un bloque no pasa de
# `MAX_PER_GROUP` filas y sus filas van seguidas: lo comprueba el test.
CATALOG: tuple[Slot, ...] = (
    Slot(
        "vcs_provider",
        "repositorio",
        "Proveedor",
        "Proveedor",
        "twg es Bitbucket. github es GitHub. El runner también lo lee y no consulta la base.",
    ),
    Slot(
        "environment",
        "entorno",
        "Proceso",
        "Entorno de arranque",
        "En desarrollo se toleran valores de ejemplo. "
        "En producción, si falta un secreto, no arranca.",
    ),
    Slot(
        "redis_url",
        "entorno",
        "Datos",
        "Redis",
        "Dónde están las colas y el estado. Si la dirección lleva contraseña, no se muestra.",
    ),
    Slot(
        "database_url",
        "entorno",
        "Datos",
        "Base de datos",
        "Postgres de las revisiones y de lo publicado. La contraseña no se muestra.",
    ),
    Slot(
        "postgres_password",
        "entorno",
        "Datos",
        "Contraseña de Postgres",
        "La usa el contenedor de la base. Aquí solo se ve si está puesta.",
        env="POSTGRES_PASSWORD",
    ),
    Slot(
        "reviews_url",
        "entorno",
        "Datos",
        "URL de la API",
        "La usan los scripts del host. Los contenedores no la leen.",
        env="REVIEWS_URL",
    ),
    Slot(
        "llm_api_key",
        "entorno",
        "Modelo",
        "Clave del modelo",
        "La referencia el registro de modelos. El valor no se muestra.",
    ),
    Slot(
        "llm_gateway_url",
        "entorno",
        "Modelo",
        "Pasarela del modelo",
        "Solo la pone el analista en el clon de Claude. Vacía: se llama al proveedor del registro.",
    ),
    Slot(
        "twg_bbc_token",
        "repositorio",
        "Bitbucket",
        "Token de Bitbucket",
        "Credencial de twg para leer y comentar. El valor no se muestra.",
    ),
    Slot(
        "twg_bbc_token_file",
        "repositorio",
        "Bitbucket",
        "Fichero del token",
        "Si existe, sustituye al del arranque en cada llamada. "
        "Compose lo fija. Vacío: no hay sustitución.",
    ),
    Slot(
        "twg_token",
        "repositorio",
        "Bitbucket",
        "Token de Jira",
        "Solo si un hallazgo se escala a Jira. El valor no se muestra.",
    ),
    Slot(
        "github_token",
        "repositorio",
        "GitHub",
        "Token",
        "Permite leer el repositorio y comentar. El valor no se muestra.",
    ),
    Slot(
        "analyst_github_token",
        "repositorio",
        "GitHub",
        "Token del analista",
        "Sube la rama del analista y abre su PR. El valor no se muestra.",
    ),
    Slot(
        "panel_port",
        "panel",
        "Sesión",
        "Puerto",
        "Puerto del panel dentro del contenedor.",
    ),
    Slot(
        "stack_status_url",
        "panel",
        "Contenedores",
        "Lector del estado",
        "A quién pregunta Servidores. Vacío: no lee Docker. Lo fija Compose en el panel.",
    ),
    Slot(
        "stack_status_port",
        "panel",
        "Contenedores",
        "Puerto del lector",
        "Puerto del proceso que lee Docker. El panel no lo abre.",
    ),
    Slot(
        "stack_status_socket",
        "panel",
        "Contenedores",
        "Socket de Docker",
        "Lo monta el lector, no el panel.",
    ),
    Slot(
        "stack_env_file",
        "panel",
        "Contenedores",
        "Fichero del perfil",
        "Ruta de data/stack.env. La fija Compose. Las claves se editan en Arranque.",
    ),
    Slot(
        "teams_notices_key",
        "teams",
        "Canal",
        "Cola de avisos",
        "El worker deja aquí los avisos y el bot los publica.",
    ),
    Slot(
        "teams_bot_port",
        "teams",
        "Canal",
        "Puerto del bot",
        "Puerto del endpoint de mensajes, dentro del contenedor.",
    ),
    Slot(
        "teams_bot_id",
        "teams",
        "Bot",
        "Identidad",
        "Identificador de la aplicación del bot. El valor no se muestra.",
    ),
    Slot(
        "teams_bot_tenant_id",
        "teams",
        "Bot",
        "Tenant",
        "Directorio del bot. También filtra quién pulsa una tarjeta. El valor no se muestra.",
    ),
    Slot(
        "teams_bot_token",
        "teams",
        "Bot",
        "Secreto del bot",
        "Credencial con la que el bot entra. El valor no se muestra.",
    ),
    Slot(
        "teams_bot_shared_secret",
        "teams",
        "Bot",
        "Acceso interno",
        "Protege la comprobación de salud del bot. El valor no se muestra.",
    ),
    Slot(
        "claude_runner_port",
        "runner",
        "Proceso",
        "Puerto",
        "Puerto del runner dentro del contenedor.",
    ),
    Slot(
        "claude_runner_url",
        "runner",
        "Proceso",
        "Dirección",
        "Dónde llama el worker antes de revisar con Claude.",
    ),
    Slot(
        "claude_bin",
        "runner",
        "Proceso",
        "Comando",
        "Binario del CLI. Compose lo fija en el runner, que no consulta la base.",
    ),
    Slot(
        "claude_artifact_root",
        "runner",
        "Proceso",
        "Artefactos",
        "Ruta del JSON ya validado. Compose la cambia dentro del contenedor.",
    ),
    Slot(
        "claude_workspace_root",
        "runner",
        "Proceso",
        "Copia de trabajo",
        "Árbol del runner. La ruta de dentro del contenedor no es la del fichero.",
    ),
    Slot(
        "claude_session_path",
        "runner",
        "Proceso",
        "Fichero de sesión",
        "Lo montan el panel y el runner. La ruta la fija Compose.",
    ),
    Slot(
        "claude_gateway_token",
        "runner",
        "Pasarela",
        "Token",
        "Sustituye al fichero. El valor no se muestra.",
    ),
    Slot(
        "nan_api_key",
        "runner",
        "Pasarela",
        "Clave del clúster",
        "Compose la quita del worker. La tiene la pasarela, no este proceso.",
        env="NAN_API_KEY",
    ),
    Slot(
        "claude_gateway_url",
        "runner",
        "Pasarela",
        "Dirección",
        "Pasarela del clúster. La lee el runner, que no consulta la base.",
    ),
    Slot(
        "claude_gateway_token_file",
        "runner",
        "Pasarela",
        "Fichero del token",
        "Compose lo deja en /run/gateway/token. No es un valor de la base.",
    ),
    Slot(
        "claude_runner_token",
        "runner",
        "Acceso",
        "Token del runner",
        "Autoriza a lanzar una revisión. El valor no se muestra.",
    ),
    Slot(
        "claude_check_token",
        "runner",
        "Acceso",
        "Token de prueba",
        "Solo sirve para probar una sesión antes de guardarla. El valor no se muestra.",
    ),
    Slot(
        "claude_git_token",
        "runner",
        "Acceso",
        "Token para clonar",
        "Vacío: el runner reutiliza el del repositorio. El valor no se muestra.",
    ),
    Slot(
        "sandbox_runner_url",
        "sandbox",
        "Ejecución",
        "Dirección",
        "Dónde se verifican los parches.",
    ),
    Slot(
        "sandbox_runner_token",
        "sandbox",
        "Acceso",
        "Token del sandbox",
        "Autoriza a lanzar una verificación. El valor no se muestra.",
    ),
    Slot(
        "sandbox_console_token",
        "sandbox",
        "Acceso",
        "Token de la consola",
        "Solo deja leer la consola. El navegador no lo recibe y el valor no se muestra.",
    ),
    Slot(
        "sandbox_git_token",
        "sandbox",
        "Acceso",
        "Token para clonar",
        "Solo lectura, distinto del de twg. El valor no se muestra.",
    ),
    Slot(
        "sandbox_registry_token",
        "sandbox",
        "Acceso",
        "Token del registro",
        "Para bajar la imagen de CI. El valor no se muestra.",
    ),
    Slot(
        "tooling_webhook_secret",
        "ingesta",
        "Artefactos",
        "Firma del CI",
        "Quien deposita el artefacto firma con esto. El valor no se muestra.",
    ),
    Slot(
        "reviews_decision_token",
        "ingesta",
        "Decisión",
        "Token de decisión",
        "Autoriza una decisión por la API. El valor no se muestra.",
    ),
    Slot(
        "langsmith_api_key",
        "trazas",
        "LangSmith",
        "Clave de LangSmith",
        "Clave de la organización que solo escribe trazas; no sirve para leerlas. "
        "El valor no se muestra.",
    ),
)


def deployment_snapshot(settings: Settings) -> dict[str, object]:
    """Foto que anuncia el worker. Ningún secreto aparece en el texto."""
    secrets = secret_declarations()
    items: list[dict[str, object]] = []
    for slot in CATALOG:
        native = _native(settings, slot)
        item: dict[str, object] = {
            "name": slot.name,
            "label": slot.label,
            "help": slot.help,
            "section": slot.section,
            "group": slot.group,
        }
        secret = secrets.get(slot.env or slot.name.upper())
        if slot.env and slot.name in {"postgres_password", "nan_api_key"}:
            secret_value = True
        else:
            secret_value = secret is not None and secret.expect == "secret"
        if secret_value:
            item["kind"] = "secret"
            item["configured"] = not is_missing(_text(native))
        else:
            item["kind"] = "value"
            item["value"] = (
                _redact_url(_text(native)) if slot.name in _REDACT_URL else _format(native)
            )
        items.append(item)
    return {"announced": True, "items": items}


def deployment_for_panel(raw: Mapping[str, Any] | None, settings: Settings) -> dict[str, object]:
    """Lo que ve el escritorio. Sin anuncio, no rellena con los defaults del panel.

    `stack_status_*` y `stack_env_file` las pone Compose en el panel, no en el
    worker: si el anuncio trae el campo, se sustituye por el valor de este proceso.
    """
    if not isinstance(raw, Mapping) or raw.get("announced") is not True:
        return {"announced": False, "items": []}
    items_in = raw.get("items")
    if not isinstance(items_in, list):
        return {"announced": False, "items": []}
    items: list[dict[str, object]] = []
    for item in items_in:
        if not isinstance(item, Mapping):
            continue
        copied = {
            str(key): value
            for key, value in item.items()
            if key != "value" or item.get("kind") != "secret"
        }
        name = copied.get("name")
        if (
            isinstance(name, str)
            and name in _FROM_PANEL
            and copied.get("kind") == "value"
            and name in Settings.model_fields
        ):
            copied["value"] = _format(getattr(settings, name))
        if copied.get("kind") == "secret":
            copied.pop("value", None)
        items.append(copied)
    return {"announced": True, "items": items}


def knobs_from(settings: Settings) -> dict[str, object]:
    """Valores publicados que los otros procesos aplican sin leer la base."""
    return {name: getattr(settings, name) for name in KNOB_NAMES}


def announce_knobs(client: Any, knobs: Mapping[str, object]) -> None:
    try:
        client.set(KNOBS_KEY, json.dumps(knobs), ex=ANNOUNCE_TTL_S)
    except Exception:
        logger.warning("No se pudo anunciar los parámetros de runtime", exc_info=True)


def knobs_reader(url: str) -> Any:
    """Lector del anuncio. Sin Redis, devuelve siempre vacío."""
    if not url.strip():
        return lambda: {}
    from agent_review.redis_utils import build_redis_client

    client = build_redis_client(url)
    return lambda: read_knobs(client)


def read_knobs(client: Any) -> dict[str, Any]:
    """El anuncio vigente, o vacío si el worker no lo ha dejado."""
    if client is None:
        return {}
    try:
        raw = client.get(KNOBS_KEY)
    except Exception:
        logger.warning("No se pudo leer los parámetros de runtime", exc_info=True)
        return {}
    if raw is None:
        return {}
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def announce_deployment(client: Any, snapshot: Mapping[str, object]) -> None:
    """Escribe la foto con TTL. Un Redis caído no tumba el worker."""
    try:
        client.set(DEPLOYMENT_KEY, json.dumps(snapshot, ensure_ascii=False), ex=ANNOUNCE_TTL_S)
    except Exception:
        logger.warning("No se pudo anunciar el entorno", exc_info=True)


def read_deployment(client: Any) -> dict[str, Any] | None:
    """La foto vigente, o `None` si el worker no la ha dejado."""
    if client is None:
        return None
    try:
        raw = client.get(DEPLOYMENT_KEY)
    except Exception:
        logger.warning("No se pudo leer el anuncio del entorno", exc_info=True)
        return None
    if raw is None:
        return None
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def catalog_names() -> frozenset[str]:
    """Campos de `Settings` que el catálogo cubre. Los extras no están aquí."""
    return frozenset(slot.name for slot in CATALOG if not slot.env)


def env_only_names() -> frozenset[str]:
    """Claves que no son campos de `Settings` y aun así se enseñan."""
    return frozenset(slot.env for slot in CATALOG if slot.env)


def non_dial_fields() -> frozenset[str]:
    """Campos de `Settings` que no son diales: tienen que estar en el catálogo."""
    return frozenset(Settings.model_fields) - dial_names()


def _native(settings: Settings, slot: Slot) -> object:
    if slot.env:
        return os.environ.get(slot.env, "")
    return getattr(settings, slot.name)


def _text(value: object) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None:
        return ""
    return str(value)


def _format(value: object) -> str:
    if isinstance(value, bool):
        return "Sí" if value else "No"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, str) and value in {"true", "false"}:
        return "Sí" if value == "true" else "No"
    text = str(value).strip()
    return text


def _redact_url(url: str) -> str:
    """Quita la contraseña de una URL. Sin esquema reconocible, no la enseña."""
    text = url.strip()
    if not text:
        return ""
    parts = urlsplit(text)
    if not parts.scheme or parts.password is None:
        return text if parts.password is None else ""
    user = parts.username or ""
    host = parts.hostname or ""
    port = f":{parts.port}" if parts.port is not None else ""
    auth = f"{user}:***@" if user else "***@"
    netloc = f"{auth}{host}{port}"
    return urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))
