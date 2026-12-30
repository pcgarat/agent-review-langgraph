"""Una sesión de Claude Code con todas las herramientas (090 D1, D2, D7, D12).

El límite es el contenedor, no una lista de herramientas: Claude corre sin preguntar,
como un usuario sin privilegios y con un entorno de lista cerrada. Lo que devuelve son
dos ficheros, que se leen cuando ya no queda ningún proceso suyo.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import queue
import re
import signal
import subprocess
import threading
import time
from collections import deque
from collections.abc import Callable, Iterator, Mapping, Sequence
from pathlib import Path
from typing import IO, Any

from agent_review.adapters.claude_cli import _is_quota
from agent_review.analyst.guard import SecretScanner, scrub
from agent_review.analyst.layout import (
    CLAUDE_USER,
    REPORT_FILE,
    RESULT_FILE,
    Layout,
    claude_base_env,
    demote,
    give_to_claude,
    read_delivery,
    run_as_claude,
)
from agent_review.analyst.model import AnalystError, AnalystSession, Outcome, SessionCancelled
from agent_review.analyst.ports import GatewayGrant, Prepared
from agent_review.claude_session import CHILD_TOKEN_ENV, load_token

logger = logging.getLogger(__name__)

SKILL_PATH = ".agents/skills/afinar-grafo/SKILL.md"
SERVICE_SHEET_PATH = ".agents/skills/afinar-grafo/servicio.md"
INPUT_ENV = "ANALISTA_ENTRADA"
DELIVERY_ENV = "ANALISTA_ENTREGA"

# Clases de paso que ve el escritorio.
EVENT_START = "inicio"
EVENT_TEXT = "texto"
EVENT_TOOL = "herramienta"
EVENT_RESULT = "resultado"

_TEXT_LIMIT = 2_000
_TOOL_LIMIT = 200
# Una línea de stream-json lleva la salida entera de una herramienta. Lo que pase de
# aquí se descarta: el proceso es root y la línea la escribe Claude.
_LINE_LIMIT = 4_000_000
_STDERR_LIMIT = 4_000
# Vaciar el HOME puede ser borrar decenas de miles de ficheros.
_HOME_TIMEOUT_S = 300.0

# Topes de la entrega, en caracteres.
_TITLE_LIMIT = 200
_SUMMARY_LIMIT = 4_000
_NODE_LIMIT = 100
_TRIED_TEXT_LIMIT = 2_000
_TRIED_LIMIT = 50

# Acaban en el argv y en el prompt: sin espacios ni un guion delante.
_MODEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/\[\]-]{0,99}")
_NODE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")

_QUOTA_MARKERS = ("hit your", "limit reached", "out of extra usage")
_AUTH_MARKERS = (
    "/login",
    "not logged in",
    "invalid api key",
    "invalid bearer token",
    "authentication_error",
    "failed to authenticate",
    "oauth token",
)

EventSink = Callable[[dict[str, Any]], None]


def analyst_prompt(session: AnalystSession, prepared: Prepared) -> str:
    """Corto a propósito: el procedimiento está en la skill, que se lee por su ruta.

    `.claude/skills` no se versiona, así que en un clon limpio no existe `/afinar-grafo`.
    """
    request = session.request
    node = (
        f"Mejora el nodo `{request.node}`."
        if request.node
        else "Elige tú el nodo, a partir de las mediciones."
    )
    return f"""\
Mejora el grafo de este repositorio. Te ha lanzado el servicio `analista`: no hay nadie \
delante y nadie va a contestar una pregunta.

1. Lee `{SKILL_PATH}` y, después, la hoja de tu puerta, `{SERVICE_SHEET_PATH}`. Síguelas.
2. {node}
3. Topes de esta sesión: {request.max_calls} llamadas al modelo del grafo, que cuenta y corta \
la pasarela, y {_minutes(request.timeout_s)} de reloj. Entrega antes de agotarlos: al cumplirse \
el tiempo se corta todo.
4. Entrada, solo lectura: `{prepared.inputs}` (`${INPUT_ENV}`). Son las mediciones exportadas y \
lo que ya probaron otras sesiones.
5. Haz los commits en la rama actual, `{prepared.branch}`. No hagas push ni abras el PR: lo hace \
el servicio.
6. Entrega en `{prepared.delivery}` (`${DELIVERY_ENV}`), también si no hay mejora:
   - `{RESULT_FILE}`: {{"mejora": true|false, "titulo": "…", "resumen": "…", \
"candidata": "…", "probado": [{{"nodo": "…", "hipotesis": "…", "resultado": "…"}}]}}
   - `{REPORT_FILE}`: el informe de la skill.
"""


def _minutes(seconds: float) -> str:
    if seconds < 60:
        return f"{seconds:.0f} segundos"
    return f"{seconds / 60:.0f} minutos"


def analyst_argv(prefix: Sequence[str], *, model: str, prompt: str) -> list[str]:
    """Todas las herramientas y sin preguntar.

    Las reglas `deny` mandan también en `bypassPermissions`, y las del repo llegan con la
    fuente `project`. No se cargan las de usuario: esa carpeta la conserva Claude entre
    sesiones, y una sesión podría dejarle instrucciones a la siguiente.
    """
    return [
        *prefix,
        "-p",
        "--output-format",
        "stream-json",
        "--verbose",
        "--permission-mode",
        "bypassPermissions",
        "--setting-sources",
        "project",
        *(["--model", model] if model else []),
        prompt,
    ]


def analyst_env(
    layout: Layout, prepared: Prepared, grant: GatewayGrant, *, token: str
) -> dict[str, str]:
    """El entorno de Claude, entero. Nada se hereda, salvo el `PATH`."""
    return {
        **claude_base_env(layout),
        CHILD_TOKEN_ENV: token,
        "CLAUDE_CONFIG_DIR": str(layout.claude_home / ".claude"),
        "DISABLE_UPDATES": "1",
        "LLM_GATEWAY_URL": grant.base_url,
        "LLM_API_KEY": grant.key,
        INPUT_ENV: str(prepared.inputs),
        DELIVERY_ENV: str(prepared.delivery),
    }


class SubprocessClaudeWorker:
    """`ClaudeWorker` con el CLI. `argv_prefix` es el ejecutable, inyectable."""

    def __init__(
        self,
        *,
        layout: Layout,
        session_path: Path,
        argv_prefix: Sequence[str] = ("claude",),
        poll_s: float = 2.0,
        grace_s: float = 5.0,
    ) -> None:
        self._layout = Layout(layout.root.absolute())
        self._session_path = session_path
        self._prefix = tuple(argv_prefix)
        self._poll = poll_s
        self._grace = grace_s

    def run(
        self,
        session: AnalystSession,
        prepared: Prepared,
        grant: GatewayGrant,
        *,
        on_event: EventSink,
        cancelled: Callable[[], bool],
    ) -> Outcome:
        request = session.request
        if request.timeout_s <= 0:
            raise AnalystError("el tope de tiempo de la sesión tiene que ser positivo")
        if request.model and _MODEL.fullmatch(request.model) is None:
            raise AnalystError("el modelo de la sesión no tiene un nombre válido")
        if request.node and _NODE.fullmatch(request.node) is None:
            raise AnalystError("el nodo de la sesión no tiene un nombre válido")
        token = load_token(self._session_path)
        if token is None:
            raise AnalystError("no hay sesión de Claude: guárdala desde el escritorio")
        # Lo que quedara de otra sesión podría cambiar el clon o el HOME recién hechos.
        sweep_user()
        self._fresh_home()
        cleaner = _Cleaner((token, grant.key))
        stream = _Stream(cleaner, on_event, clone=prepared.clone)
        argv = analyst_argv(
            self._prefix, model=request.model, prompt=analyst_prompt(session, prepared)
        )
        env = analyst_env(self._layout, prepared, grant, token=token)
        code, errors = self._supervise(
            argv,
            env=env,
            cwd=prepared.clone,
            timeout_s=request.timeout_s,
            on_line=stream.line,
            cancelled=cancelled,
        )
        if code != 0 or stream.failed:
            raise AnalystError(_failure(code, stream, cleaner.clean(errors)))
        # Ya no queda ningún proceso de Claude: nadie cambia la entrega mientras se lee.
        self._open_delivery(prepared.delivery)
        return read_outcome(prepared.delivery, cleaner.clean)

    def _fresh_home(self) -> None:
        """Deja en el HOME solo las cachés de `uv` y `npm`.

        El HOME sigue entre sesiones. Un `.bashrc`, un hook, un ajuste o la memoria del CLI
        de una sesión darían órdenes a la siguiente. Se conserva por lista cerrada: la de lo
        que un programa lee al arrancar no se acaba nunca.
        """
        home = self._layout.claude_home
        if not home.exists():
            home.mkdir(mode=0o700)
            give_to_claude(home)
        kept = ((home, (".cache", ".npm", "tmp")), (home / ".cache", ("uv",)))
        for folder, names in (*kept, (home / ".npm", ("_cacache",))):
            keep = [arg for name in names for arg in ("!", "-name", name)]
            level = ["-mindepth", "1", "-maxdepth", "1", *keep]
            wipe = ["find", str(folder), *level, "-exec", "rm", "-rf", "--", "{}", "+"]
            if folder != home and self._as_claude(["test", "-d", str(folder)]) != 0:
                continue
            if self._as_claude(wipe) != 0:
                # Un directorio sin permisos no se deja vaciar.
                self._as_claude(
                    ["find", str(folder), *level, "-exec", "chmod", "-R", "u+rwX", "--", "{}", "+"]
                )
                if self._as_claude(wipe) != 0:
                    raise AnalystError("no se pudo limpiar el HOME de Claude de otra sesión")
        if self._as_claude(["mkdir", "-p", "--", str(home / ".claude"), str(home / "tmp")]) != 0:
            raise AnalystError("no se pudo preparar el HOME de Claude")

    def _open_delivery(self, delivery: Path) -> None:
        """Hace legible la entrega. El contenedor corre sin `DAC_OVERRIDE`: si Claude
        cerró la carpeta o un fichero, este root tampoco puede leerlos."""
        files = [str(delivery / name) for name in (RESULT_FILE, REPORT_FILE)]
        self._as_claude(["chmod", "a+rX", "--", str(delivery), *files])

    def _as_claude(self, argv: Sequence[str]) -> int:
        """Una orden corta en lo que es de Claude. Desde la raíz, que root sí puede leer."""
        try:
            done = run_as_claude(
                argv, layout=self._layout, cwd=self._layout.root, timeout_s=_HOME_TIMEOUT_S
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise AnalystError(f"no se pudo ejecutar {argv[0]} como Claude") from exc
        return done.returncode

    def _supervise(
        self,
        argv: Sequence[str],
        *,
        env: Mapping[str, str],
        cwd: Path,
        timeout_s: float,
        on_line: Callable[[bytes], None],
        cancelled: Callable[[], bool],
    ) -> tuple[int, str]:
        """Sigue al proceso hasta que acaba, se cancela o vence. Siempre lo mata todo."""
        try:
            process = subprocess.Popen(
                list(argv),
                cwd=cwd,
                env=dict(env),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                # Grupo propio: matar al CLI no mata lo que dejó en segundo plano.
                start_new_session=True,
                # La entrega la lee otro usuario.
                umask=0o022,
                preexec_fn=demote(),
            )
        except OSError as exc:
            raise AnalystError(f"no se pudo lanzar el CLI de Claude: {exc.strerror}") from exc
        assert process.stdout is not None and process.stderr is not None
        # Con tope: si Claude escribe más deprisa de lo que se lee, espera él.
        lines: queue.Queue[bytes] = queue.Queue(maxsize=100)
        errors: deque[bytes] = deque(maxlen=50)
        readers = (
            threading.Thread(target=_pump, args=(process.stdout, lines.put), daemon=True),
            threading.Thread(target=_pump, args=(process.stderr, errors.append), daemon=True),
        )
        for reader in readers:
            reader.start()
        deadline = time.monotonic() + timeout_s
        next_check = 0.0
        try:
            while not _exited(process.pid):
                now = time.monotonic()
                if now >= deadline:
                    raise AnalystError(
                        f"Claude llegó al tope de tiempo de la sesión ({_minutes(timeout_s)})"
                    )
                if now >= next_check:
                    if _asked(cancelled):
                        raise SessionCancelled("sesión cancelada")
                    next_check = now + self._poll
                # Espera corta: la salida del proceso no despierta a la cola.
                with contextlib.suppress(queue.Empty):
                    on_line(lines.get(timeout=min(0.1, max(0.01, deadline - now))))
        except BaseException:
            self._terminate(process)
            raise
        finally:
            self._kill_all(process)
            _drain(lines, readers)
        # Lo que quedaba por leer: casi siempre, el evento `result`.
        while not lines.empty():
            on_line(lines.get_nowait())
        tail = b"".join(errors).decode("utf-8", errors="replace")
        return process.returncode, tail[-_STDERR_LIMIT:]

    def _terminate(self, process: subprocess.Popen[bytes]) -> None:
        """Pide al grupo que acabe y le da un momento antes de matarlo."""
        _signal_group(process.pid, signal.SIGTERM)
        limit = time.monotonic() + self._grace
        while time.monotonic() < limit and not _exited(process.pid):
            time.sleep(0.05)

    def _kill_all(self, process: subprocess.Popen[bytes]) -> None:
        # Antes de recoger al líder: mientras es un zombi, su número de grupo no se
        # reutiliza y la señal no puede caer en otro proceso.
        _signal_group(process.pid, signal.SIGKILL)
        process.wait()
        sweep_user()


def sweep_user(user: str = CLAUDE_USER) -> None:
    """Mata todo lo que quede de ese usuario, esté en la sesión que esté.

    `setsid` saca a un proceso del grupo. `kill(-1)` desde ese mismo usuario alcanza a
    todos los suyos de una vez, sin recorrer `/proc` mientras se crean otros. Solo si
    este proceso es root: si no, `demote` es `None` y la señal sería para nosotros.
    """
    drop = demote(user)
    if drop is None:
        return

    def _kill_everyone() -> None:
        drop()
        # Un cinturón: como root, `kill(-1)` se llevaría el contenedor entero.
        if os.getuid() == 0 or os.geteuid() == 0:
            os._exit(1)
        with contextlib.suppress(ProcessLookupError):
            os.kill(-1, signal.SIGKILL)
        os._exit(0)

    # `_exit` corta antes de `execve`: la orden no llega a ejecutarse.
    subprocess.run(["true"], check=False, env={}, preexec_fn=_kill_everyone)


def _signal_group(pgid: int, number: signal.Signals) -> None:
    with contextlib.suppress(ProcessLookupError):
        os.killpg(pgid, number)


def _exited(pid: int) -> bool:
    """Si ha acabado, sin recogerlo (`WNOWAIT`)."""
    return os.waitid(os.P_PID, pid, os.WEXITED | os.WNOHANG | os.WNOWAIT) is not None


def _asked(cancelled: Callable[[], bool]) -> bool:
    """Un fallo al preguntar no es una cancelación: queda el tope de tiempo."""
    try:
        return cancelled()
    except Exception:  # noqa: BLE001 - Redis puede faltar un momento
        logger.warning("No se pudo consultar la cancelación de la sesión", exc_info=True)
        return False


def _pump(stream: IO[bytes], keep: Callable[[bytes], object]) -> None:
    """Pasa cada línea a `keep`. Una línea sin fin se descarta sin guardarla entera."""
    with contextlib.suppress(OSError, ValueError):
        oversized = False
        while chunk := stream.readline(_LINE_LIMIT):
            complete = chunk.endswith(b"\n")
            if complete and not oversized:
                keep(chunk)
            elif not oversized and len(chunk) < _LINE_LIMIT:
                # La última línea, sin salto.
                keep(chunk)
            oversized = not complete


def _drain(lines: queue.Queue[bytes], readers: Sequence[threading.Thread]) -> None:
    """Espera a los lectores. Si uno está parado en la cola llena, le hace sitio."""
    limit = time.monotonic() + 2.0
    pending: list[bytes] = []
    while any(reader.is_alive() for reader in readers) and time.monotonic() < limit:
        with contextlib.suppress(queue.Empty):
            pending.append(lines.get(timeout=0.02))
    while not lines.empty():
        pending.append(lines.get_nowait())
    # Solo interesa el final. Se devuelve a la cola lo que cabe.
    for line in pending[-lines.maxsize :]:
        with contextlib.suppress(queue.Full):
            lines.put_nowait(line)


class _Cleaner:
    """Deja un texto de Claude listo para guardarse y enseñarse."""

    def __init__(self, secrets: Sequence[str]) -> None:
        self._secrets = tuple(secrets)
        self._scanner = SecretScanner(secrets)

    def clean(self, text: str) -> str:
        # Un sustituto suelto no se puede guardar en Postgres, y un NUL tampoco.
        plain = text.encode("utf-8", errors="replace").decode("utf-8")
        clean = scrub(_CONTROL.sub("", plain), self._secrets)
        if self._scanner.found(clean.encode()):
            return "(oculto: llevaba una credencial codificada)"
        return clean


class _Stream:
    """Traduce el stream-json a pasos legibles y recuerda cómo acabó."""

    def __init__(self, cleaner: _Cleaner, on_event: EventSink, *, clone: Path) -> None:
        self._cleaner = cleaner
        self._on_event = on_event
        self._clone = f"{clone}/"
        self.failed = False
        self.result = ""
        self.status: int | None = None
        self.quota_rejected = False

    def line(self, raw: bytes) -> None:
        try:
            event = json.loads(raw)
        except (ValueError, RecursionError):
            return
        if not isinstance(event, dict):
            return
        kind = event.get("type")
        if kind == "system" and event.get("subtype") == "init":
            self._emit(EVENT_START, f"Claude Code con {event.get('model') or 'su modelo'}")
        elif kind == "assistant":
            for step, text in _assistant_steps(event):
                self._emit(step, text, limit=_TOOL_LIMIT if step == EVENT_TOOL else _TEXT_LIMIT)
        elif kind == "rate_limit_event":
            info = event.get("rate_limit_info")
            self.quota_rejected = isinstance(info, dict) and info.get("status") == "rejected"
        elif kind == "result":
            self._result(event)

    def _result(self, event: Mapping[str, Any]) -> None:
        # Con un token rechazado el CLI dice `success` y además `is_error`.
        self.failed = event.get("is_error") is True or event.get("subtype") != "success"
        status = event.get("api_error_status")
        self.status = status if isinstance(status, int) else None
        result = event.get("result")
        self.result = self._cleaner.clean(result) if isinstance(result, str) else ""
        self._emit(EVENT_RESULT, self.result or str(event.get("subtype") or "sin resultado"))

    def _emit(self, kind: str, text: str, *, limit: int = _TEXT_LIMIT) -> None:
        # Se tapa antes de recortar: medio secreto ya no se reconoce.
        clean = self._cleaner.clean(text.replace(self._clone, "")).strip()
        if not clean:
            return
        if len(clean) > limit:
            clean = clean[:limit].rstrip() + "…"
        try:
            self._on_event({"at": time.time(), "kind": kind, "text": clean})
        except Exception:  # noqa: BLE001 - lo que se ve en directo no para la sesión
            logger.warning("No se pudo guardar un paso del analista", exc_info=True)


def _assistant_steps(event: Mapping[str, Any]) -> Iterator[tuple[str, str]]:
    message = event.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    for block in content if isinstance(content, list) else []:
        if not isinstance(block, dict):
            continue
        if block.get("type") == "text" and isinstance(block.get("text"), str):
            yield EVENT_TEXT, block["text"]
        elif block.get("type") == "tool_use":
            yield EVENT_TOOL, _tool_summary(block)


# Lo que resume una llamada, por orden. Nunca el contenido que escribe.
_TOOL_FIELDS = ("description", "command", "file_path", "notebook_path", "pattern", "url", "query")


def _tool_summary(block: Mapping[str, Any]) -> str:
    name = str(block.get("name") or "herramienta")
    given = block.get("input")
    if not isinstance(given, dict):
        return name
    for key in _TOOL_FIELDS:
        value = given.get(key)
        if isinstance(value, str) and value.strip():
            return f"{name}: {' '.join(value.split())}"
    return name


def _failure(code: int, stream: _Stream, errors: str) -> str:
    """El motivo de un final malo. Cada causa se arregla de una forma distinta."""
    detail = stream.result or errors.strip()
    lowered = detail.lower()
    quota = stream.quota_rejected or stream.status == 429
    if quota or _is_quota(detail) or any(mark in lowered for mark in _QUOTA_MARKERS):
        return "cupo de Claude agotado: prueba cuando se renueve"
    if stream.status == 401 or any(mark in lowered for mark in _AUTH_MARKERS):
        return "la sesión de Claude no vale: renuévala desde el escritorio"
    tail = " ".join(detail.split())[-300:]
    return f"Claude acabó con un error (código {code}): {tail or 'sin detalle'}"


# --- La entrega ------------------------------------------------------------


def read_outcome(delivery: Path, clean: Callable[[str], str]) -> Outcome:
    """Lee y valida `resultado.json` e `informe.md`. Lo que no casa, no se adivina."""
    raw = read_delivery(delivery, RESULT_FILE)
    if raw is None:
        raise AnalystError(f"Claude terminó sin dejar {RESULT_FILE}")
    try:
        data = json.loads(raw)
    except (ValueError, RecursionError) as exc:
        raise AnalystError(f"{RESULT_FILE} no es JSON válido") from exc
    if not isinstance(data, dict):
        raise AnalystError(f"{RESULT_FILE} no es un objeto")
    improved = data.get("mejora")
    if not isinstance(improved, bool):
        raise AnalystError(f"{RESULT_FILE}: `mejora` tiene que ser true o false")
    title = _field(data, "titulo", _TITLE_LIMIT, required=improved)
    summary = _field(data, "resumen", _SUMMARY_LIMIT, required=improved)
    tried = data.get("probado", [])
    if not isinstance(tried, list) or len(tried) > _TRIED_LIMIT:
        raise AnalystError(
            f"{RESULT_FILE}: `probado` tiene que ser una lista de {_TRIED_LIMIT} como mucho"
        )
    report = read_delivery(delivery, REPORT_FILE) or ""
    if improved and not report.strip():
        raise AnalystError(f"Claude dice que mejora, pero no deja {REPORT_FILE}")
    return Outcome(
        improved=improved,
        title=" ".join(clean(title).split()),
        summary=clean(summary).strip(),
        report=clean(report).strip(),
        tried=tuple(_tried(item, clean) for item in tried),
        candidate=_field(data, "candidata", _NODE_LIMIT, required=False).strip(),
    )


def _field(data: Mapping[str, Any], key: str, limit: int, *, required: bool) -> str:
    value = data.get(key, "")
    if not isinstance(value, str):
        raise AnalystError(f"{RESULT_FILE}: `{key}` tiene que ser un texto")
    if len(value) > limit:
        raise AnalystError(f"{RESULT_FILE}: `{key}` pasa de {limit} caracteres")
    if required and not value.strip():
        raise AnalystError(f"{RESULT_FILE}: falta `{key}`")
    return value


def _tried(item: object, clean: Callable[[str], str]) -> dict[str, str]:
    if not isinstance(item, dict):
        raise AnalystError(f"{RESULT_FILE}: cada elemento de `probado` tiene que ser un objeto")
    return {
        "node": clean(_field(item, "nodo", _NODE_LIMIT, required=False)).strip(),
        "hypothesis": clean(_field(item, "hipotesis", _TRIED_TEXT_LIMIT, required=True)).strip(),
        "result": clean(_field(item, "resultado", _TRIED_TEXT_LIMIT, required=True)).strip(),
    }
