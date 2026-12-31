"""Fichero de entorno del perfil `stack`.

Lo escribe el escritorio y lo lee Compose al crear esos contenedores. No entra
en `panel_config`: el historial guardaría el secreto. `web` no lo recibe por
`environment`; lo abre cuando necesita el bearer de comprobación o el de la
consola.
"""

from __future__ import annotations

import logging
import os
import re
import secrets
import subprocess
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from agent_review.settings import is_missing

logger = logging.getLogger(__name__)

# Lo que el perfil interpola o hereda, y el escritorio puede poner.
# Un dial no está: vive en Postgres y un valor aquí no lo cambiaría.


@dataclass(frozen=True)
class StackField:
    name: str
    title: str
    help: str
    generated: bool = False
    secret: bool = True
    # Sección del escritorio que lo pinta (053 D5): `arranque` o `repositorio`.
    section: str = "arranque"
    # Valores admitidos. Vacío: cualquier línea.
    choices: tuple[str, ...] = ()


FIELDS: tuple[StackField, ...] = (
    StackField(
        "VCS_PROVIDER",
        "Proveedor",
        "Bitbucket (twg) o GitHub. Cuenta al volver a crear los contenedores.",
        secret=False,
        section="repositorio",
        choices=("twg", "github"),
    ),
    StackField(
        "TWG_BBC_TOKEN",
        "Token de Bitbucket",
        "API token de twg. Si Credenciales lo sustituye, ese fichero gana en caliente.",
        section="repositorio",
    ),
    StackField(
        "TWG_TOKEN",
        "Token de Atlassian",
        "Solo para Jira. Puede quedar vacío.",
    ),
    StackField(
        "GITHUB_TOKEN",
        "Token de GitHub",
        "PAT fine-grained: pull_requests write y contents read.",
        section="repositorio",
    ),
    StackField(
        "ANALYST_GITHUB_TOKEN",
        "Token de GitHub del analista",
        "PAT fine-grained de este repo: contents y pull_requests write. Vacío: no abre PR.",
    ),
    StackField(
        "CLAUDE_GIT_TOKEN",
        "Token de clonado de Claude",
        "Vacío: el runner clona con el token de VCS.",
    ),
    StackField(
        "LLM_API_KEY",
        "Clave del modelo",
        "La que referencia el registro de modelos.",
    ),
    StackField(
        "NAN_API_KEY",
        "Clave del clúster",
        "Solo la ve el gateway.",
    ),
    StackField(
        "SANDBOX_GIT_TOKEN",
        "Token de clonado del sandbox",
        "Solo lectura. Distinto del que publica en el repositorio.",
    ),
    StackField(
        "SANDBOX_REGISTRY_TOKEN",
        "Token del registro",
        "Para bajar la imagen del CI. Puede quedar vacío.",
    ),
    StackField("TEAMS_BOT_ID", "Id del bot", "App id de Teams. Vacío: el canal no arranca."),
    StackField("TEAMS_BOT_TENANT_ID", "Tenant del bot", "Directorio del bot de Teams."),
    StackField("TEAMS_BOT_TOKEN", "Secreto del bot", "Client secret del bot de Teams."),
    StackField(
        "LANGSMITH_API_KEY",
        "Clave de LangSmith",
        "«Tracing Only» de la organización, en su región. Vacía: no hay trazas.",
    ),
    StackField(
        "CLAUDE_RUNNER_URL",
        "URL del runner",
        "Dentro de la red. El worker la usa al arrancar.",
        secret=False,
    ),
    StackField(
        "CLAUDE_GATEWAY_URL",
        "URL del gateway",
        "Dentro de la red. Con Anthropic no se usa.",
        secret=False,
    ),
    StackField(
        "SANDBOX_RUNNER_URL",
        "URL del sandbox",
        "Dentro de la red. El worker de arreglos la exige.",
        secret=False,
    ),
    StackField(
        "TEAMS_NOTICES_KEY",
        "Cola de avisos",
        "Clave de Redis. El bot y el worker tienen que coincidir.",
        secret=False,
    ),
    StackField(
        "TEAMS_BOT_PORT",
        "Puerto del bot",
        "Dentro del contenedor.",
        secret=False,
    ),
    StackField(
        "ENVIRONMENT",
        "Entorno",
        "development o production. production exige los secretos al arrancar.",
        secret=False,
    ),
    StackField(
        "CLAUDE_RUNNER_TOKEN",
        "Bearer del runner",
        "Lo comparten el worker y claude-runner. Se genera si falta.",
        generated=True,
    ),
    StackField(
        "CLAUDE_CHECK_TOKEN",
        "Bearer de comprobación",
        "Solo abre la prueba de la sesión. El escritorio lo lee de este fichero.",
        generated=True,
    ),
    StackField(
        "SANDBOX_RUNNER_TOKEN",
        "Bearer del sandbox",
        "Autoriza verificar un parche. Se genera si falta.",
        generated=True,
    ),
    StackField(
        "SANDBOX_CONSOLE_TOKEN",
        "Bearer de la consola",
        "Solo lectura de la consola. El escritorio lo lee de este fichero.",
        generated=True,
    ),
    StackField(
        "TEAMS_BOT_SHARED_SECRET",
        "Bearer del bot",
        "Protege el health del bot. Se genera si falta.",
        generated=True,
    ),
    StackField(
        "TOOLING_WEBHOOK_SECRET",
        "Secreto del webhook",
        "Firma la salida del CI. Se genera si falta. Si lo cambias, cámbialo también en el CI.",
        generated=True,
    ),
    StackField(
        "REVIEWS_DECISION_TOKEN",
        "Token de decisión",
        "Bearer de la decisión por HTTP: quien lo tiene decide. Se genera si falta.",
        generated=True,
    ),
)

TAIL_CHARS = 4
SECRET_MIN_CHARS = 16
# Los de un bearer (RFC 6750). Uno con tilde rompe la comparación de quien lo recibe.
_BEARER = re.compile(r"[A-Za-z0-9._~+/=-]+")

NAMES = frozenset(field.name for field in FIELDS)
_GENERATED = frozenset(field.name for field in FIELDS if field.generated)
_CHOICES = {field.name: field.choices for field in FIELDS if field.choices}

DEFAULTS: dict[str, str] = {
    "VCS_PROVIDER": "github",
    "CLAUDE_RUNNER_URL": "http://claude-runner:8098",
    "CLAUDE_GATEWAY_URL": "http://nan-gateway:4000",
    "SANDBOX_RUNNER_URL": "http://sandbox-runner:8099",
    "TEAMS_NOTICES_KEY": "reviews:notices",
    "TEAMS_BOT_PORT": "3978",
    "ENVIRONMENT": "development",
}


class StackFileError(ValueError):
    """El cuerpo no es un mapa de claves conocidas, o un valor tiene un salto de línea."""


def _unquote(raw: str) -> str:
    """Como Compose: entre comillas dobles deshace `\\\\`, `\\"` y `\\$`; las simples son literales.

    Sin esto, cada guardado volvería a escapar lo que `format_line` ya escapó.
    Lo que sigue a la comilla de cierre no cuenta. Sin comillas, un `#` con un
    espacio delante abre un comentario: `A=abc  # nota` vale `abc`.
    """
    value = raw.strip()
    if value.startswith('"'):
        out: list[str] = []
        i = 1
        while i < len(value):
            char = value[i]
            if char == "\\" and i + 1 < len(value) and value[i + 1] in '\\"$':
                out.append(value[i + 1])
                i += 2
                continue
            if char == '"':
                return "".join(out)
            out.append(char)
            i += 1
        return value
    if value.startswith("'"):
        end = value.find("'", 1)
        return value[1:end] if end != -1 else value
    comment = re.search(r"\s#", value)
    return value[: comment.start()].rstrip() if comment else value


def parse_dotenv(text: str) -> dict[str, str]:
    found: dict[str, str] = {}
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        found[key.strip()] = _unquote(value)
    return found


def read_file(path: Path) -> dict[str, str]:
    if not path.is_file():
        return {}
    return parse_dotenv(path.read_text(encoding="utf-8"))


def secret_tail(value: str | None) -> str:
    """Los últimos caracteres de un secreto, para saber cuál es el que hay.

    Vacío si falta o si es tan corto que su final diría demasiado del resto.
    """
    raw = (value or "").strip()
    return raw[-TAIL_CHARS:] if len(raw) >= SECRET_MIN_CHARS and not is_missing(raw) else ""


def value_of(path: Path, name: str) -> str:
    """Una clave del fichero. Vacío si no está. No registra el valor."""
    if name not in NAMES and name not in DEFAULTS:
        return ""
    return read_file(path).get(name, "")


def describe(path: Path, *, reveal: bool = True) -> dict[str, object]:
    """Lo que puede ver el navegador: si cada clave está puesta.

    El valor solo sale si la clave no es secreta (053 D6): el selector de
    proveedor tiene que saber qué hay guardado. Con `reveal` falso (un lector)
    solo sale el de las claves con valores fijos, como `VCS_PROVIDER`: las
    direcciones internas se quedan en el servidor.

    De un secreto sale su final (`secret_tail`), solo a quien puede cambiarlo.
    """
    current = read_file(path)
    fields: list[dict[str, object]] = []
    for field in FIELDS:
        raw = current.get(field.name, "")
        item: dict[str, object] = {
            "name": field.name,
            "title": field.title,
            "help": field.help,
            "section": field.section,
            "generated": field.generated,
            "secret": field.secret,
            "set": not is_missing(raw),
        }
        if not field.secret and (reveal or field.choices):
            item["value"] = raw
        if field.secret and reveal and (tail := secret_tail(raw)):
            item["tail"] = tail
        if field.choices:
            item["choices"] = list(field.choices)
        fields.append(item)
    return {"fields": fields}


def format_line(key: str, value: str) -> str:
    """`CLAVE=valor`, entre comillas dobles y escapado si Compose lo partiría o cambiaría.

    Un `$` sin escapar sería una variable: Compose entregaría el valor vacío o cortado.
    """
    if "\n" in value or "\r" in value:
        raise StackFileError("un valor no puede ocupar más de una línea")
    if any(char in value for char in " #'\"$"):
        escaped = value.replace("\\", "\\\\").replace('"', '\\"').replace("$", "\\$")
        return f'{key}="{escaped}"'
    return f"{key}={value}"


# La pone `web` cuando crea el fichero solo con valores de fábrica y bearers
# nuevos. `make up` la busca para importar lo cifrado igualmente; cualquier
# guardado posterior la quita (051 D4).
FACTORY_MARK = (
    "# Valores de fábrica: lo creó web. `make up` le añade lo cifrado de secrets/."
    " Si lo editas a mano, borra esta línea."
)


def write_file(path: Path, values: Mapping[str, str], *, factory: bool = False) -> None:
    """Escribe en el mismo inode: conserva el dueño, aunque escriba `web` como root.

    Si el fichero no existía, se lo da al dueño de la carpeta (051 D4): `web`
    corre como root y el usuario del host tiene que poder editarlo y borrarlo.
    """
    lines = [
        "# Entorno del perfil stack. Lo escribe el escritorio.",
        "# No lo versiones: está en .gitignore.",
    ]
    if factory:
        lines.append(FACTORY_MARK)
    for field in FIELDS:
        if field.name in values:
            lines.append(format_line(field.name, values[field.name]))
    text = "\n".join(lines) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    created = not path.exists()
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, text.encode("utf-8"))
    finally:
        os.close(fd)
    path.chmod(0o600)
    if created:
        _give_to_folder_owner(path)


def _give_to_folder_owner(path: Path) -> None:
    """Un fallo no deshace lo escrito: el fichero sirve, solo queda con otro dueño."""
    folder = path.parent.stat()
    try:
        os.chown(path, folder.st_uid, folder.st_gid)
    except OSError as exc:
        logger.warning(
            "%s creado, pero no se pudo dar al dueño de la carpeta (%s:%s): %s",
            path,
            folder.st_uid,
            folder.st_gid,
            exc,
        )


def is_factory(path: Path) -> bool:
    """Lo creó `web` y nadie lo ha guardado después."""
    if not path.is_file():
        return False
    return FACTORY_MARK in path.read_text(encoding="utf-8").splitlines()


def _with_generated(values: dict[str, str]) -> dict[str, str]:
    for key, default in DEFAULTS.items():
        if is_missing(values.get(key, "")):
            values[key] = default
    for field in FIELDS:
        if field.generated and is_missing(values.get(field.name, "")):
            values[field.name] = secrets.token_urlsafe(32)
    return values


def ensure_file(
    path: Path, imported: Mapping[str, str] | None = None, *, factory: bool = False
) -> str:
    """Crea el fichero si no tiene claves. No rota lo que ya está.

    Si lo creó `web` con los valores de fábrica (`FACTORY_MARK`) y llega algo que
    importar, lo importa encima: así no importa el orden entre
    `docker compose up` y `make up`. Devuelve una frase para el resumen de `make up`.
    """
    values: dict[str, str] = {}
    for name in NAMES:
        raw = (imported or {}).get(name, "")
        if raw and not is_missing(raw):
            values[name] = raw
    current = read_file(path)
    if current:
        if not is_factory(path):
            return "Stack: el fichero de entorno ya existe"
        if not values:
            return "Stack: el fichero tiene los valores de fábrica de web; nada que importar"
        write_file(path, _with_generated({**current, **values}))
        return "Stack: el fichero que creó web se completa con lo que había cifrado"
    imported_any = bool(values)
    write_file(path, _with_generated(values), factory=factory and not imported_any)
    if imported_any:
        return "Stack: fichero creado con lo que había cifrado y bearers nuevos"
    return "Stack: fichero creado con los valores de fábrica y bearers nuevos"


def ensure_owned(path: Path) -> str:
    """`ensure_file` desde `web` al arrancar (051 D4), con la marca de fábrica.

    Por si nadie ejecutó `make up` antes de `docker compose up`. El dueño lo
    pone `write_file`; la marca deja que un `make up` posterior importe lo cifrado.
    """
    return ensure_file(path, factory=True)


def apply_updates(path: Path, updates: Mapping[str, object]) -> None:
    """Sustituye las claves que vengan. Una cadena vacía borra. Genera los bearers que falten."""
    current = read_file(path)
    for key, raw in updates.items():
        if key not in NAMES:
            raise StackFileError("hay una clave que este fichero no guarda")
        if not isinstance(raw, str):
            raise StackFileError("cada valor es un texto")
        if "\n" in raw or "\r" in raw:
            raise StackFileError("un valor no puede ocupar más de una línea")
        value = raw.strip()
        choices = _CHOICES.get(key, ())
        if choices and value != "" and value not in choices:
            raise StackFileError(f"{key} tiene que ser uno de: {', '.join(choices)}")
        if key in _GENERATED and value != "" and len(value) < SECRET_MIN_CHARS:
            # Los genera el sistema con 43: uno a mano no puede ser adivinable.
            raise StackFileError(f"{key} necesita al menos {SECRET_MIN_CHARS} caracteres")
        if key in _GENERATED and value != "" and _BEARER.fullmatch(value) is None:
            raise StackFileError(
                f"{key} solo admite letras sin tilde, números y los signos . _ ~ + / = -"
            )
        current[key] = value
    write_file(path, _with_generated(current))


def decrypt_sops(path: Path) -> dict[str, str] | None:
    """Descifra si hay sops y llave. Si no, None: el arranque sigue sin ese origen."""
    if not path.is_file():
        return None
    try:
        proc = subprocess.run(
            ["sops", "decrypt", str(path)],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if proc.returncode != 0:
        return None
    return parse_dotenv(proc.stdout)
