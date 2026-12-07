"""Arranca el perfil `stack` con un argv fijo y deja un log de cada paso.

Lo ejecuta `stack-status`, no `web`. El directorio y los ficheros salen del
entorno del propio proceso, que Compose fija. No hay shell y no se acepta
una orden del navegador.

Dos cosas que no son obvias:

- Compose interpola con el entorno del proceso por encima de `--env-file`.
  Por eso corre con un entorno mínimo (:func:`compose_env`): si heredara el
  `ENVIRONMENT` de `stack-status`, el valor de `data/stack.env` no llegaría a
  los servicios que lo interpolan. `PWD` se fija al directorio del proyecto:
  el Compose lo usa en los bind y dentro del contenedor no existe.
- `up` nombra solo los servicios del perfil (:func:`profile_services`). Sin
  nombres, Compose reconciliaría también el plano de control y podría
  recrear `stack-status`, que es quien está ejecutando la orden.

El log del último arranque (:class:`LaunchLog`, ADR-0058) vive en memoria. El
stdout de `config` no entra: lleva los valores interpolados. Cada línea pasa
antes por la redacción de los valores de `.env` y `data/stack.env`.

`up` va primero sin borrar nada: un contenedor caído conserva su salida para
`docker logs`. Solo si Compose dice que la red ya no existe se quitan los
parados del perfil y se repite (:func:`remove_stopped_argv`).
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import re
import secrets
import shlex
import shutil
import signal
import subprocess
import threading
import time
from collections import deque
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal
from urllib.parse import unquote, urlsplit

from agent_review.stack_file import FIELDS, read_file

logger = logging.getLogger(__name__)

_TIMEOUT_S = 300.0
PROFILE = "stack"

# Lo único del entorno de `stack-status` que necesita el cliente de Docker.
_KEEP = ("PATH", "HOME", "LANG", "LC_ALL", "TZ")
_KEEP_PREFIX = "DOCKER_"

MAX_LINES = 5000
# Un valor más corto se confundiría con texto normal de Compose.
MIN_REDACTED = 6
REDACTED = "•••"

LineKind = Literal["paso", "salida", "error"]

# Qué claves se redactan. Las de `data/stack.env` dicen si son secretas; del
# resto decide el nombre. `COMPOSE_PROJECT_NAME` no es secreto y sale en cada
# línea de Compose: taparlo dejaría el log ilegible.
_SECRET_FIELDS = {field.name: field.secret for field in FIELDS}
_SECRET_NAME = re.compile(r"TOKEN|KEY|SECRET|PASSWORD|PASSWD|CREDENTIAL|PRIVATE|BEARER", re.I)
# Lo que dice Compose cuando un contenedor parado apunta a una red recreada.
_STALE_NETWORK = re.compile(r"network\b.*\bnot found", re.I)


def is_secret_key(name: str) -> bool:
    if name in _SECRET_FIELDS:
        return _SECRET_FIELDS[name]
    return _SECRET_NAME.search(name) is not None


def _url_password(value: str) -> str:
    """La contraseña de una URL con credenciales (`postgresql://u:clave@db`). Vacío si no hay."""
    try:
        parts = urlsplit(value)
        password = parts.password if parts.scheme and parts.netloc else None
    except ValueError:
        return ""
    return password or ""


def secret_values(values: Mapping[str, str]) -> dict[str, set[str]]:
    """Valor secreto → claves de las que sale.

    Una clave secreta da su valor. Cualquier clave con una URL con credenciales
    da la contraseña, tal cual y sin el `%xx`, aunque la clave no sea secreta.
    """
    found: dict[str, set[str]] = {}
    for key, value in values.items():
        if is_secret_key(key):
            found.setdefault(value, set()).add(key)
        password = _url_password(value)
        for form in {password, unquote(password)} - {""}:
            found.setdefault(form, set()).add(f"{key} (contraseña de la URL)")
    return found


class StackLaunchError(Exception):
    """Compose no arrancó el perfil. El mensaje no lleva secretos ni el stderr."""


@dataclass(frozen=True)
class LogLine:
    seq: int
    at: str
    kind: LineKind
    text: str


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


@dataclass(frozen=True)
class Redactor:
    """Valores que no deben salir. Los más largos primero, por si uno contiene a otro."""

    secrets: tuple[str, ...]

    @classmethod
    def from_values(cls, values: Iterable[str]) -> Redactor:
        found = {value for value in values if len(value) >= MIN_REDACTED}
        return cls(tuple(sorted(found, key=len, reverse=True)))

    def merged(self, values: Iterable[str]) -> Redactor:
        return Redactor.from_values((*self.secrets, *values))

    def reveal(self, public: Iterable[str]) -> tuple[Redactor, list[str]]:
        """Quita de la lista el secreto que forma parte de un texto público.

        Es el contrato del log del arranque: si la contraseña es `reviews` y el
        proyecto vive en `…/reviews`, taparla borraría la ruta. El log de un
        contenedor no usa este método.
        """
        texts = [text for text in public if text]
        shown = [secret for secret in self.secrets if any(secret in text for text in texts)]
        kept = tuple(secret for secret in self.secrets if secret not in shown)
        return Redactor(kept), shown

    def apply(self, text: str) -> str:
        for secret in self.secrets:
            text = text.replace(secret, REDACTED)
        return text

    def mask(self, text: str, keep: Iterable[str]) -> str:
        """Tapa cada aparición salvo la que cae dentro de un nombre más largo.

        Un nombre igual al secreto no abre hueco: si el proyecto se llama como
        la contraseña, la URL seguiría llevándola en claro.
        """
        protected = _spans(text, keep)
        hits: list[tuple[int, int]] = []
        for secret in self.secrets:
            start = 0
            while True:
                found = text.find(secret, start)
                if found < 0:
                    break
                end = found + len(secret)
                start = found + 1
                if any(a <= found and end <= b and b - a > len(secret) for a, b in protected):
                    continue
                if any(found < right and end > left for left, right in hits):
                    continue
                hits.append((found, end))
        hits.sort()
        parts: list[str] = []
        cursor = 0
        for left, right in hits:
            parts.append(text[cursor:left])
            parts.append(REDACTED)
            cursor = right
        parts.append(text[cursor:])
        return "".join(parts)


def _spans(text: str, names: Iterable[str]) -> list[tuple[int, int]]:
    found: list[tuple[int, int]] = []
    for name in names:
        if not name:
            continue
        start = 0
        while True:
            at = text.find(name, start)
            if at < 0:
                break
            found.append((at, at + len(name)))
            start = at + 1
    return found


class LaunchLog:
    """Log del último arranque, compartido entre el `POST` que arranca y el `GET` que lee.

    `run` cambia con cada arranque y `seq` vuelve a 1: quien lee con un `run`
    distinto vuelve a pedir desde el principio. `boot` cambia con cada proceso:
    tras reiniciar `stack-status`, `run` vuelve a contar desde 1 y solo `boot`
    distingue el arranque nuevo del que ya vio el escritorio. `now` es la hora
    de este proceso, para que el escritorio ordene sus líneas con este reloj.
    """

    def __init__(self, max_lines: int = MAX_LINES) -> None:
        self._lock = threading.Lock()
        self._lines: deque[LogLine] = deque(maxlen=max_lines)
        self._seq = 0
        self._run = 0
        self._running = False
        self._redactor = Redactor(())
        self._boot = secrets.token_hex(8)

    def begin(self) -> bool:
        """Vacía el log y marca el arranque. Falso si ya hay uno en curso."""
        with self._lock:
            if self._running:
                return False
            self._running = True
            self._run += 1
            self._seq = 0
            self._lines.clear()
            self._redactor = Redactor(())
            return True

    def end(self) -> None:
        with self._lock:
            self._running = False

    def redact(self, values: Iterable[str]) -> None:
        """Valores que no deben salir. Los más largos primero, por si uno contiene a otro."""
        with self._lock:
            self._redactor = self._redactor.merged(values)

    def reveal(self, public: Iterable[str]) -> list[str]:
        """Deja de tapar los secretos que forman parte de un texto que sale en claro.

        Si la contraseña es `reviews` y el proyecto vive en `…/reviews`, taparla
        borraría la ruta y el nombre de cada contenedor, y el hueco señalaría el
        secreto. Devuelve los valores que dejó de tapar.
        """
        with self._lock:
            self._redactor, shown = self._redactor.reveal(public)
        return shown

    def add(self, kind: LineKind, text: str) -> None:
        with self._lock:
            text = self._redactor.apply(text)
            self._seq += 1
            self._lines.append(LogLine(self._seq, _now(), kind, text.rstrip("\r\n")))

    def step(self, text: str) -> None:
        self.add("paso", text)

    def error(self, text: str) -> None:
        self.add("error", text)

    def snapshot(self, after: int = 0) -> dict[str, object]:
        with self._lock:
            lines = [line for line in self._lines if line.seq > after]
            return {
                "boot": self._boot,
                "run": self._run,
                "now": _now(),
                "running": self._running,
                "next": self._seq,
                "lines": [
                    {"seq": line.seq, "at": line.at, "kind": line.kind, "text": line.text}
                    for line in lines
                ],
            }


LAUNCH_LOG = LaunchLog()


def base_argv(*, compose: str, directory: str, dotenv: str, stack_file: str) -> list[str]:
    argv = shlex.split(compose)
    if not argv:
        raise StackLaunchError("no hay orden de compose")
    argv.append("--project-directory")
    argv.append(directory)
    if dotenv:
        argv.extend(("--env-file", dotenv))
    argv.extend(("--env-file", stack_file, "--profile", PROFILE))
    return argv


def compose_argv(
    *, compose: str, directory: str, dotenv: str, stack_file: str, services: Sequence[str]
) -> list[str]:
    if not services:
        raise StackLaunchError("el perfil no tiene servicios")
    base = base_argv(compose=compose, directory=directory, dotenv=dotenv, stack_file=stack_file)
    return [*base, "up", "-d", "--no-build", *services]


def remove_stopped_argv(
    *, compose: str, directory: str, dotenv: str, stack_file: str, services: Sequence[str]
) -> list[str]:
    """`rm -f` sin `-s`: solo borra los contenedores parados del perfil.

    Un contenedor parado guarda el id de la red con la que se creó. Si esa red
    se recreó (`make down`/`make up`), Compose no lo recrea porque su
    configuración no cambió, y `up` falla con «network … not found». Solo se
    usa entonces: borrar siempre perdería la salida de un contenedor caído.
    Los que están en marcha no se tocan, y los volúmenes se quedan.
    """
    if not services:
        raise StackLaunchError("el perfil no tiene servicios")
    base = base_argv(compose=compose, directory=directory, dotenv=dotenv, stack_file=stack_file)
    return [*base, "rm", "-f", *services]


def compose_env(environ: Mapping[str, str], directory: str) -> dict[str, str]:
    """Entorno mínimo para Compose: sin las claves que debe dar `data/stack.env`."""
    env = {
        key: value for key, value in environ.items() if key in _KEEP or key.startswith(_KEEP_PREFIX)
    }
    env["PWD"] = directory
    return env


def profile_services(config: Mapping[str, object]) -> list[str]:
    """Los servicios de `config --format json` que están en el perfil, en orden de nombre."""
    services = config.get("services")
    if not isinstance(services, Mapping):
        return []
    found: list[str] = []
    for name, spec in services.items():
        profiles = spec.get("profiles") if isinstance(spec, Mapping) else None
        if isinstance(profiles, list) and PROFILE in profiles:
            found.append(str(name))
    return sorted(found)


def _describe_exc(exc: BaseException) -> str:
    return f"{type(exc).__name__}: {exc}"


def _run(
    argv: list[str], *, cwd: str, env: Mapping[str, str], log: LaunchLog
) -> subprocess.CompletedProcess[str]:
    log.step(f"Ejecuto: {shlex.join(argv)}")
    started = time.monotonic()
    try:
        completed = subprocess.run(
            argv,
            cwd=cwd,
            env=dict(env),
            capture_output=True,
            text=True,
            timeout=_TIMEOUT_S,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        logger.warning("no se pudo arrancar el perfil stack: %s", type(exc).__name__)
        log.error(f"No se pudo ejecutar: {_describe_exc(exc)}")
        raise StackLaunchError("no se pudo arrancar") from exc
    log.step(f"Terminó con código {completed.returncode} en {time.monotonic() - started:.1f} s")
    return completed


def _stream(
    argv: list[str], *, cwd: str, env: Mapping[str, str], log: LaunchLog
) -> tuple[int, list[str]]:
    """Como `_run`, pero cada línea de stdout y stderr entra en el log según llega.

    Corre en su propio grupo de procesos: al vencer el plazo se mata el grupo
    entero. Matar solo `docker` dejaría vivo el plugin de Compose, que sigue
    escribiendo en la tubería y no deja terminar la lectura.
    """
    log.step(f"Ejecuto: {shlex.join(argv)}")
    started = time.monotonic()
    try:
        process = subprocess.Popen(
            argv,
            cwd=cwd,
            env=dict(env),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
            start_new_session=True,
        )
    except OSError as exc:
        logger.warning("no se pudo arrancar el perfil stack: %s", type(exc).__name__)
        log.error(f"No se pudo ejecutar: {_describe_exc(exc)}")
        raise StackLaunchError("no se pudo arrancar") from exc
    expired = threading.Event()

    def kill() -> None:
        if process.poll() is not None:
            return
        expired.set()
        with contextlib.suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGKILL)

    timer = threading.Timer(_TIMEOUT_S, kill)
    timer.daemon = True
    timer.start()
    try:
        assert process.stdout is not None
        output: list[str] = []
        for line in process.stdout:
            output.append(line)
            log.add("salida", line)
        code = process.wait()
    finally:
        timer.cancel()
    elapsed = time.monotonic() - started
    # Un código negativo es la señal que lo mató. Si terminó por su cuenta
    # justo cuando vencía el plazo, cuenta su código.
    if expired.is_set() and code < 0:
        log.error(f"Sin terminar a los {_TIMEOUT_S:.0f} s: se mata el proceso")
        raise StackLaunchError("no se pudo arrancar")
    log.step(f"Terminó con código {code} en {elapsed:.1f} s")
    return code, output


def _check_file(log: LaunchLog, label: str, raw: str) -> dict[str, str]:
    """Dice si el fichero está y se puede leer, y devuelve sus valores."""
    if raw == "":
        log.step(f"{label}: no se usa")
        return {}
    path = Path(raw)
    if path.is_dir():
        log.error(f"{label}: {raw} es una carpeta, no un fichero")
        return {}
    if not path.exists():
        log.error(f"{label}: {raw} no existe")
        return {}
    try:
        values = read_file(path)
    except (OSError, UnicodeDecodeError) as exc:
        log.error(f"{label}: {raw} no se puede leer ({_describe_exc(exc)})")
        return {}
    filled = sorted(key for key, value in values.items() if value != "")
    empty = sorted(key for key, value in values.items() if value == "")
    log.step(f"{label}: {raw} ({len(values)} claves)")
    if filled:
        log.step(f"  con valor: {', '.join(filled)}")
    if empty:
        log.step(f"  vacías: {', '.join(empty)}")
    return values


def _warn_revealed(
    log: LaunchLog, shown: Sequence[str], hidden: Mapping[str, set[str]], where: str
) -> None:
    """Avisa, por el nombre de la clave, de un secreto que no se puede tapar."""
    for value in shown:
        keys = ", ".join(sorted(hidden.get(value, ())))
        log.step(
            f"Aviso: el valor de {keys} también aparece en {where}. No se tapa para que "
            "el log se pueda leer. Cámbialo por uno que no salga en otro sitio."
        )


def read_compose_config(
    *,
    compose: str | None = None,
    directory: str | None = None,
    dotenv: str | None = None,
    stack_file: str | None = None,
) -> dict[str, object]:
    """`config --format json` con los mismos ficheros y entorno que el arranque.

    La salida lleva los valores interpolados: quien la pida no la registra ni
    la devuelve (ADR-0059). Lanza `StackLaunchError` si Compose no la da.
    """
    compose_cmd = (compose if compose is not None else os.environ.get("STACK_COMPOSE", "")).strip()
    project = (
        directory if directory is not None else os.environ.get("STACK_COMPOSE_DIR", "")
    ).strip()
    env_file = (dotenv if dotenv is not None else os.environ.get("STACK_DOTENV", "")).strip()
    stack = (stack_file if stack_file is not None else os.environ.get("STACK_ENV_FILE", "")).strip()
    if project == "" or stack == "":
        raise StackLaunchError("este proceso no tiene el directorio del proyecto")
    base = base_argv(
        compose=compose_cmd or "docker compose",
        directory=project,
        dotenv=env_file,
        stack_file=stack,
    )
    try:
        completed = subprocess.run(
            [*base, "config", "--format", "json"],
            cwd=project,
            env=compose_env(os.environ, project),
            capture_output=True,
            text=True,
            timeout=60.0,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise StackLaunchError("no se pudo leer el Compose") from exc
    if completed.returncode != 0:
        raise StackLaunchError("no se pudo leer el Compose")
    try:
        config = json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise StackLaunchError("no se pudo leer el Compose") from exc
    if not isinstance(config, dict):
        raise StackLaunchError("no se pudo leer el Compose")
    return config


def launch_profile(
    *,
    compose: str | None = None,
    directory: str | None = None,
    dotenv: str | None = None,
    stack_file: str | None = None,
    log: LaunchLog | None = None,
) -> None:
    """`docker compose --profile stack up -d --no-build <servicios del perfil>`."""
    log = log if log is not None else LaunchLog()
    started = time.monotonic()
    compose_cmd = (compose if compose is not None else os.environ.get("STACK_COMPOSE", "")).strip()
    project = (
        directory if directory is not None else os.environ.get("STACK_COMPOSE_DIR", "")
    ).strip()
    env_file = (dotenv if dotenv is not None else os.environ.get("STACK_DOTENV", "")).strip()
    stack = (stack_file if stack_file is not None else os.environ.get("STACK_ENV_FILE", "")).strip()
    if compose_cmd == "":
        compose_cmd = "docker compose"
    log.step("Arranque del perfil stack")
    log.step(f"Orden de Compose (STACK_COMPOSE): {compose_cmd}")
    log.step(f"Directorio del proyecto (STACK_COMPOSE_DIR): {project or '(vacío)'}")
    if project == "" or stack == "":
        log.error("Falta STACK_COMPOSE_DIR o STACK_ENV_FILE en el entorno de stack-status")
        raise StackLaunchError("este proceso no tiene el directorio del proyecto")
    if not Path(project).is_dir():
        log.error(f"{project} no es una carpeta visible desde stack-status (¿falta el bind?)")
    hidden: dict[str, set[str]] = {}
    public = [project, Path(project).name, env_file, stack, compose_cmd]
    for label, raw in (
        ("Fichero .env (STACK_DOTENV)", env_file),
        ("Fichero del perfil (STACK_ENV_FILE)", stack),
    ):
        values = _check_file(log, label, raw)
        for value, keys in secret_values(values).items():
            hidden.setdefault(value, set()).update(keys)
        public.append(values.get("COMPOSE_PROJECT_NAME", ""))
    log.redact(hidden)
    _warn_revealed(log, log.reveal(public), hidden, "la ruta o el nombre del proyecto")

    env = compose_env(os.environ, project)
    log.step(f"Entorno de Compose (solo nombres): {', '.join(sorted(env))}")
    log.step(f"PATH={env.get('PATH', '(vacío)')}")

    argv0 = shlex.split(compose_cmd)
    if not argv0:
        log.error("STACK_COMPOSE está vacío")
        raise StackLaunchError("no hay orden de compose")
    found = shutil.which(argv0[0], path=env.get("PATH"))
    if found is None:
        log.error(f"No encuentro el ejecutable «{argv0[0]}» en el PATH de stack-status")
    else:
        log.step(f"Ejecutable: {found}")

    version = _run([*argv0, "version"], cwd=project, env=env, log=log)
    for line in (version.stdout + version.stderr).splitlines():
        log.add("salida" if version.returncode == 0 else "error", line)

    base = base_argv(compose=compose_cmd, directory=project, dotenv=env_file, stack_file=stack)
    log.step("Leo el Compose. Su salida lleva los valores interpolados y no se muestra.")
    config = _run([*base, "config", "--format", "json"], cwd=project, env=env, log=log)
    for line in config.stderr.splitlines():
        log.add("salida" if config.returncode == 0 else "error", line)
    if config.returncode != 0:
        logger.warning("compose config del perfil stack salió con %s", config.returncode)
        log.error("Compose no pudo leer la configuración: mira las líneas de arriba")
        raise StackLaunchError("no se pudo leer el Compose")
    try:
        services = profile_services(json.loads(config.stdout))
    except (json.JSONDecodeError, AttributeError) as exc:
        log.error(f"La salida de config no es JSON ({type(exc).__name__})")
        raise StackLaunchError("no se pudo leer el Compose") from exc
    if not services:
        log.error(f"Ningún servicio del Compose está en el perfil «{PROFILE}»")
    else:
        _warn_revealed(log, log.reveal(services), hidden, "el nombre de un servicio")
        log.step(f"Servicios del perfil ({len(services)}): {', '.join(services)}")
    argv = compose_argv(
        compose=compose_cmd, directory=project, dotenv=env_file, stack_file=stack, services=services
    )
    code, output = _stream(argv, cwd=project, env=env, log=log)
    if code != 0 and any(_STALE_NETWORK.search(line) for line in output):
        log.step("Un contenedor parado apunta a una red que ya no existe.")
        log.step("Quito los parados del perfil y repito up: los crea con la red de ahora")
        remove = remove_stopped_argv(
            compose=compose_cmd,
            directory=project,
            dotenv=env_file,
            stack_file=stack,
            services=services,
        )
        removed, _ = _stream(remove, cwd=project, env=env, log=log)
        if removed != 0:
            log.error(f"No se pudieron quitar los parados (código {removed}); repito up igualmente")
        code, _ = _stream(argv, cwd=project, env=env, log=log)
    elapsed = time.monotonic() - started
    if code != 0:
        logger.warning("compose del perfil stack salió con %s", code)
        log.error(f"El arranque falló (código {code}) tras {elapsed:.1f} s")
        raise StackLaunchError("no se pudo arrancar")
    log.step(f"Perfil arrancado en {elapsed:.1f} s")
