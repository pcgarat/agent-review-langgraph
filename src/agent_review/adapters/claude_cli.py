"""Subproceso `claude` (025 R2).

El ejecutable es inyectable. El argv lleva el tope de turnos y solo
herramientas de lectura. El entorno del hijo es una lista cerrada: filtrar
por denegación deja pasar el secreto que nadie recordó nombrar.
"""

from __future__ import annotations

import contextlib
import json
import os
import subprocess
import threading
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import NamedTuple

from agent_review.ports.claude import (
    ClaudeCeiling,
    ClaudeClusterLimited,
    ClaudeProcessCrashed,
    ClaudeQuotaExceeded,
)

# Lo que el hijo puede heredar. Un token de VCS o de Teams no está aquí.
CHILD_ENV_ALLOW = frozenset(
    {
        "PATH",
        "HOME",
        "LANG",
        "LC_ALL",
        "LC_CTYPE",
        "TMPDIR",
        "TZ",
        "SSL_CERT_FILE",
        "SSL_CERT_DIR",
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "NO_PROXY",
        "http_proxy",
        "https_proxy",
        "no_proxy",
    }
)

# Bash entra en las permitidas: en dontAsk, denegarlo entero quita también
# el git de lectura. La red y la escritura las cierra el sandbox, no esta lista.
_READ_TOOLS = "Read,Grep,Glob,Bash"
_DENIED_TOOLS = "Edit,Write,NotebookEdit,WebFetch,WebSearch"

# El hijo no corre como root. Un proceso sin privilegios no puede abrir
# `/proc/1/environ` (es `400 root`), asi que los tokens del runner no dependen de
# que el CLI respete una regla de lectura.
CHILD_USER = "nobody"

_QUOTA_MARKERS = (
    "quota",
    "rate limit",
    "rate_limit",
    "usage limit",
    "credit balance",
    "insufficient credit",
)

# El desenlace del CLI es un evento `result` con su `subtype`. El estado de
# agotamiento es ese campo, no una mención en prosa: el informe de una review
# puede citar `error_max_turns` o `quota` sin haberlos agotado.
_CEILING_SUBTYPES = frozenset({"error_max_turns"})


def redact_text(text: str, secrets: Sequence[str]) -> str:
    """Sustituye secretos en texto que puede salir del proceso o del checkout."""
    cleaned = text
    for secret in secrets:
        token = secret.strip()
        if len(token) < 8:
            continue
        cleaned = cleaned.replace(token, "***")
    return cleaned


def child_env(parent: Mapping[str, str]) -> dict[str, str]:
    """Entorno del subproceso: solo claves de la lista cerrada."""
    return {key: value for key, value in parent.items() if key in CHILD_ENV_ALLOW}


def review_prompt(base_sha: str, *, instructions: str | None = None) -> str:
    """La skill revisa el PR. Un peer externo no entra en esta pasada.

    `instructions` es el texto publicado del rol `cli`. Vacío, el de fábrica.
    La frase que prohíbe sacar el diff la añade `assemble_cli` detrás.
    """
    from agent_review.node_prompts import assemble_cli

    return assemble_cli(base_sha, instructions)


def claude_argv(
    prefix: Sequence[str],
    *,
    max_turns: int,
    base_sha: str,
    instructions: str | None = None,
) -> list[str]:
    """Argv del CLI. `prefix` es el ejecutable inyectable, con sus argumentos.

    `max_turns` 0 no manda `--max-turns`: el único tope es el tiempo de pared.
    """
    if max_turns < 0:
        raise ValueError("el tope de turnos no puede ser negativo")
    turns = ["--max-turns", str(max_turns)] if max_turns else []
    return [
        *prefix,
        "-p",
        *turns,
        "--allowedTools",
        _READ_TOOLS,
        "--disallowedTools",
        _DENIED_TOOLS,
        "--permission-mode",
        "dontAsk",
        "--setting-sources",
        "user",
        "--output-format",
        "stream-json",
        "--verbose",
        review_prompt(base_sha, instructions=instructions),
    ]


def _demote() -> Callable[[], None] | None:
    """Baja a un uid sin privilegios justo antes de `execve`, o `None` si no
    procede. En un test o en un portátil no se puede (y no hace falta): solo se
    baja cuando el proceso es root, que es donde el kernel expone
    `/proc/<pid>/environ` de los demás."""
    if os.geteuid() != 0:
        return None
    try:
        import pwd
    except ImportError:  # pragma: no cover - no ocurre en las imágenes
        return None
    try:
        entry = pwd.getpwnam(CHILD_USER)
    except KeyError as exc:  # pragma: no cover - la imagen declara el usuario
        raise ClaudeProcessCrashed(
            f"el usuario {CHILD_USER!r} no existe: el hijo correria como root"
        ) from exc

    def demote() -> None:
        # El orden importa: los grupos se sueltan antes de cambiar el uid, porque
        # después ya no se tienen los privilegios para `setgroups`.
        os.setgroups([entry.pw_gid])
        os.setgid(entry.pw_gid)
        os.setuid(entry.pw_uid)

    return demote


class SubprocessClaudeRunner:
    """Lanza el ejecutable y devuelve stdout. No valida el esquema."""

    def __init__(
        self,
        *,
        argv_prefix: Sequence[str],
        max_turns: int,
        timeout_s: float,
        environ: Mapping[str, str] | None = None,
        extra_env: Mapping[str, str] | None = None,
        cwd: str | Path | None = None,
        redact: Sequence[str] = (),
        user: str | None = None,
        quota_is_cluster: bool = False,
    ) -> None:
        if timeout_s <= 0:
            raise ValueError("el tiempo de pared tiene que ser positivo")
        self._prefix = tuple(argv_prefix)
        self._max_turns = max_turns
        self._timeout = timeout_s
        # `extra_env` se añade después del filtro: es una inyección deliberada
        # (el token de sesión), no una herencia del proceso padre.
        self._environ = child_env(os.environ if environ is None else environ)
        if extra_env:
            self._environ.update(extra_env)
        self._cwd = None if cwd is None else str(cwd)
        self._redact = tuple(redact)
        self._user = user
        # Con el clúster un 429 no es el cupo de la suscripción: se espera.
        self._quota_is_cluster = quota_is_cluster

    def run(
        self,
        *,
        repo: str,
        pr_id: int,
        head_sha: str,
        base_sha: str,
        on_line: Callable[[str], None] | None = None,
        instructions: str | None = None,
    ) -> str:
        del repo, pr_id, head_sha
        argv = claude_argv(
            self._prefix,
            max_turns=self._max_turns,
            base_sha=base_sha,
            instructions=instructions,
        )
        try:
            process = subprocess.Popen(
                argv,
                cwd=self._cwd,
                env=self._environ,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                # `preexec_fn` corre en el hijo entre `fork` y `exec`: es el único
                # punto donde soltar el uid no afecta a este proceso.
                preexec_fn=_demote() if self._user else None,
            )
        except FileNotFoundError as exc:
            raise ClaudeProcessCrashed("no se encontro el ejecutable de claude") from exc
        captured = _LiveStdout(on_line)
        stderr: list[str] = []
        threads = (
            threading.Thread(target=_read_stream, args=(process.stdout, captured.add, None)),
            threading.Thread(target=_read_stream, args=(process.stderr, stderr.append, on_line)),
        )
        for thread in threads:
            thread.start()
        try:
            code = process.wait(timeout=self._timeout)
        except subprocess.TimeoutExpired as exc:
            process.kill()
            process.wait()
            for thread in threads:
                thread.join(timeout=2)
            raise ClaudeCeiling(f"claude excedio {self._timeout}s") from exc
        for thread in threads:
            thread.join(timeout=2)
        out = redact_text(captured.text(), self._redact)
        err = redact_text("".join(stderr), self._redact)
        if captured.ceiling() or _hit_turn_ceiling(err):
            raise ClaudeCeiling("claude llego al tope de turnos")
        if code != 0:
            detail = (err or out).strip()
            # Con desenlace estructurado se cree al CLI; sin él (caída antes del
            # evento `result`) queda el texto de stderr para reconocer el cupo.
            if not captured.outcome and _is_quota(detail):
                if self._quota_is_cluster:
                    raise ClaudeClusterLimited("el cluster limito la llamada")
                raise ClaudeQuotaExceeded("cupo de claude agotado")
            raise ClaudeProcessCrashed(detail[-500:] or f"claude salio con {code}")
        return out


def _read_stream(
    stream: object,
    keep: Callable[[str], None],
    on_line: Callable[[str], None] | None,
) -> None:
    if stream is None or not hasattr(stream, "readline"):
        return
    while True:
        line = stream.readline()
        if not line:
            break
        keep(line)
        if on_line is None:
            continue
        with contextlib.suppress(Exception):
            on_line(line.rstrip("\n"))


class _LiveStdout:
    """Separa el JSON final de los eventos que cuentan qué está haciendo Claude."""

    def __init__(self, on_line: Callable[[str], None] | None) -> None:
        self._raw: list[str] = []
        self._result: str | None = None
        self._saw = False
        self._on_line = on_line
        # Desenlace estructurado del CLI: `subtype` del último evento `result`.
        self.outcome: str | None = None

    def add(self, line: str) -> None:
        self._raw.append(line)
        text = line.strip()
        if not text.startswith("{"):
            return
        try:
            event = json.loads(text)
        except json.JSONDecodeError:
            return
        if not isinstance(event, dict) or not isinstance(event.get("type"), str):
            return
        self._saw = True
        if self._on_line is not None:
            with contextlib.suppress(Exception):
                self._on_line(text)
        if event.get("type") != "result":
            return
        if isinstance(event.get("subtype"), str):
            self.outcome = event["subtype"]
        if isinstance(event.get("result"), str):
            self._result = event["result"]

    def text(self) -> str:
        if self._saw and self._result is not None:
            return self._result
        return "".join(self._raw)

    def ceiling(self) -> bool:
        """El CLI dijo que agotó los turnos. Su desenlace manda en los dos casos:
        el código de salida de un techo es 1, igual que el de una caída."""
        return self.outcome in _CEILING_SUBTYPES


def _hit_turn_ceiling(text: str) -> bool:
    """Busca el desenlace estructurado en un texto de líneas. Una mención en
    prosa no cuenta: el stderr de un CLI que cita el marcador no agotó turnos."""
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped.startswith("{"):
            continue
        try:
            event = json.loads(stripped)
        except json.JSONDecodeError:
            continue
        if isinstance(event, dict) and event.get("subtype") in _CEILING_SUBTYPES:
            return True
    return False


def _is_quota(text: str) -> bool:
    lowered = text.lower()
    return any(marker in lowered for marker in _QUOTA_MARKERS)


# Comprobación de un token (037 §4.3): un turno, sin herramientas, prompt trivial.
_CHECK_PROMPT = "Responde solo con la palabra: ok"
_ALL_TOOLS = f"{_READ_TOOLS},{_DENIED_TOOLS}"


def check_argv(prefix: Sequence[str]) -> list[str]:
    """Argv de la comprobación: `json` da un único evento `result` al final."""
    return [
        *prefix,
        "-p",
        "--max-turns",
        "1",
        "--disallowedTools",
        _ALL_TOOLS,
        "--permission-mode",
        "dontAsk",
        "--output-format",
        "json",
        _CHECK_PROMPT,
    ]


class TokenCheck(NamedTuple):
    """Desenlace de :func:`check_token`.

    `valid` responde a «¿funciona?» (037 §4.3): solo un `result` sin error.
    `conclusive` dice si el «no» habla del token o de que no se pudo preguntar:
    tiempo agotado, sin binario, sin evento `result`, cupo, o un 429 o 5xx de la
    API. Solo un «no» concluyente autoriza a borrar la sesión (D7).
    """

    valid: bool
    detail: str
    conclusive: bool = True


def check_token(
    *,
    argv_prefix: Sequence[str],
    extra_env: Mapping[str, str],
    timeout_s: float = 120.0,
    environ: Mapping[str, str] | None = None,
    cwd: str | Path | None = None,
    user: str | None = None,
    redact: Sequence[str] = (),
) -> TokenCheck:
    """¿Funciona una llamada real con este entorno?

    Vale si el CLI sale con 0 y su `result` no es un error. No se reconoce el
    formato del rechazo de autenticación: cualquier otro desenlace es «no vale», y
    la pista es lo que dijo el CLI (con el 401 dentro, si fue eso). Ojo: con un
    token rechazado el CLI 2.1 devuelve `subtype: success` con `is_error: true`.
    Lo que sí se distingue es el «no» que no habla del token (`conclusive`).
    """
    env = child_env(os.environ if environ is None else environ)
    env.update(extra_env)
    try:
        completed = subprocess.run(
            check_argv(argv_prefix),
            cwd=None if cwd is None else str(cwd),
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout_s,
            preexec_fn=_demote() if user else None,
            check=False,
        )
    except FileNotFoundError:
        return TokenCheck(False, "no se encontro el ejecutable de claude", conclusive=False)
    except subprocess.TimeoutExpired:
        return TokenCheck(False, f"claude no respondio en {timeout_s:.0f}s", conclusive=False)
    stdout = redact_text(completed.stdout, redact)
    stderr = redact_text(completed.stderr, redact)
    event = _last_result(stdout)
    if event is None:
        detail = (stderr or stdout).strip() or f"claude salio con {completed.returncode}"
        return TokenCheck(False, detail[-300:], conclusive=False)
    message = event.get("result")
    text = message.strip() if isinstance(message, str) else ""
    ok = (
        completed.returncode == 0
        and event.get("is_error") is False
        and event.get("subtype") == "success"
    )
    if ok:
        return TokenCheck(True, "el token funciona")
    detail = (text or stderr.strip() or f"claude salio con {completed.returncode}")[-300:]
    return TokenCheck(False, detail, conclusive=not _not_about_token(event, text))


def _not_about_token(event: Mapping[str, object], text: str) -> bool:
    """El error es de la API o del cupo, no del token: 429, 5xx o texto de cupo."""
    status = event.get("api_error_status")
    if (
        isinstance(status, int)
        and not isinstance(status, bool)
        and (status == 429 or status >= 500)
    ):
        return True
    return _is_quota(text)


def _last_result(text: str) -> dict[str, object] | None:
    """Último objeto JSON con `type: result`, venga en una línea o en varias."""
    found: dict[str, object] | None = None
    candidates = [text.strip(), *text.splitlines()]
    for raw in candidates:
        stripped = raw.strip()
        if not stripped.startswith("{"):
            continue
        try:
            event = json.loads(stripped)
        except json.JSONDecodeError:
            continue
        if isinstance(event, dict) and event.get("type") == "result":
            found = event
    return found
