"""Fichero de entorno del perfil `stack`.

Lo escribe el escritorio y lo lee Compose al crear esos contenedores. No entra
en `panel_config`: el historial guardaría el secreto. `web` no lo recibe por
`environment`; lo abre cuando necesita el bearer de comprobación o el de la
consola.
"""

from __future__ import annotations

import os
import secrets
import subprocess
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from agent_review.settings import is_missing

# Lo que el perfil interpola o hereda, y el escritorio puede poner.
# Un dial no está: vive en Postgres y un valor aquí no lo cambiaría.


@dataclass(frozen=True)
class StackField:
    name: str
    title: str
    help: str
    generated: bool = False
    secret: bool = True


FIELDS: tuple[StackField, ...] = (
    StackField(
        "VCS_PROVIDER",
        "Proveedor",
        "twg o github. Lo leen el worker y el runner al arrancar.",
        secret=False,
    ),
    StackField(
        "TWG_BBC_TOKEN",
        "Token de Bitbucket",
        "API token de twg. Si Credenciales lo sustituye, ese fichero gana en caliente.",
    ),
    StackField(
        "TWG_TOKEN",
        "Token de Atlassian",
        "Solo para Jira. Puede quedar vacío.",
    ),
    StackField(
        "GITHUB_TOKEN",
        "Token de GitHub",
        "PAT del repositorio cuando el proveedor es github.",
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
        "Firma la salida del CI. Se genera si falta.",
        generated=True,
    ),
    StackField(
        "REVIEWS_DECISION_TOKEN",
        "Token de decisión",
        "Bearer de la decisión por HTTP. Se genera si falta.",
        generated=True,
    ),
)

NAMES = frozenset(field.name for field in FIELDS)

DEFAULTS: dict[str, str] = {
    "VCS_PROVIDER": "twg",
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
    """Como Compose: entre comillas dobles deshace `\\\\` y `\\"`; las simples son literales.

    Sin esto, cada guardado volvería a escapar lo que `format_line` ya escapó.
    """
    value = raw.strip()
    if len(value) >= 2 and value[0] == value[-1] == '"':
        out: list[str] = []
        body = value[1:-1]
        i = 0
        while i < len(body):
            char = body[i]
            if char == "\\" and i + 1 < len(body) and body[i + 1] in '\\"':
                out.append(body[i + 1])
                i += 2
                continue
            out.append(char)
            i += 1
        return "".join(out)
    if len(value) >= 2 and value[0] == value[-1] == "'":
        return value[1:-1]
    return value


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


def value_of(path: Path, name: str) -> str:
    """Una clave del fichero. Vacío si no está. No registra el valor."""
    if name not in NAMES and name not in DEFAULTS:
        return ""
    return read_file(path).get(name, "")


def describe(path: Path) -> dict[str, object]:
    """Lo que puede ver el navegador: si cada clave está puesta, nunca el valor."""
    current = read_file(path)
    fields = [
        {
            "name": field.name,
            "title": field.title,
            "help": field.help,
            "generated": field.generated,
            "secret": field.secret,
            "set": not is_missing(current.get(field.name, "")),
        }
        for field in FIELDS
    ]
    return {"fields": fields}


def format_line(key: str, value: str) -> str:
    """`CLAVE=valor`, entre comillas dobles y escapado si Compose lo partiría."""
    if "\n" in value or "\r" in value:
        raise StackFileError("un valor no puede ocupar más de una línea")
    if any(char in value for char in " #'\""):
        escaped = value.replace("\\", "\\\\").replace('"', '\\"')
        return f'{key}="{escaped}"'
    return f"{key}={value}"


def write_file(path: Path, values: Mapping[str, str]) -> None:
    """Escribe en el mismo inode: conserva el dueño, aunque escriba `web` como root."""
    lines = [
        "# Entorno del perfil stack. Lo escribe el escritorio.",
        "# No lo versiones: está en .gitignore.",
    ]
    for field in FIELDS:
        if field.name in values:
            lines.append(format_line(field.name, values[field.name]))
    text = "\n".join(lines) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, text.encode("utf-8"))
    finally:
        os.close(fd)
    path.chmod(0o600)


def _with_generated(values: dict[str, str]) -> dict[str, str]:
    for key, default in DEFAULTS.items():
        if is_missing(values.get(key, "")):
            values[key] = default
    for field in FIELDS:
        if field.generated and is_missing(values.get(field.name, "")):
            values[field.name] = secrets.token_urlsafe(32)
    return values


def ensure_file(path: Path, imported: Mapping[str, str] | None = None) -> str:
    """Crea el fichero si no tiene claves. No rota lo que ya está.

    Devuelve una frase para el resumen de `make up`.
    """
    current = read_file(path)
    if current:
        return "Stack: el fichero de entorno ya existe"
    values: dict[str, str] = {}
    if imported:
        for name in NAMES:
            raw = imported.get(name, "")
            if raw and not is_missing(raw):
                values[name] = raw
    write_file(path, _with_generated(values))
    if imported:
        return "Stack: fichero creado con lo que había cifrado y bearers nuevos"
    return "Stack: fichero creado con los valores de fábrica y bearers nuevos"


def ensure_owned(path: Path) -> str:
    """`ensure_file`, y lo que crea queda del dueño de la carpeta (051 D4).

    Lo llama `web` al arrancar, por si nadie ejecutó `make up` antes de
    `docker compose up`. `web` corre como root: sin el `chown`, el usuario del
    host no podría editar ni borrar el fichero.
    """
    existed = bool(read_file(path))
    phrase = ensure_file(path)
    if not existed:
        folder = path.parent.stat()
        os.chown(path, folder.st_uid, folder.st_gid)
    return phrase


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
        current[key] = raw.strip()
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
