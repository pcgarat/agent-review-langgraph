from __future__ import annotations

import datetime
import logging
import os
import re
import selectors
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
from dataclasses import dataclass
from urllib.parse import quote

from agent_review.errors import PermanentError, TransientError
from agent_review.git_merge_base import DeepenFailed, deepen_to_merge_base
from agent_review.git_remote import clone_remote, credential_env, require_sha
from agent_review.globs import path_matches
from agent_review.outline import outline_text
from agent_review.ports.context import (
    GIT_BLAME_MAX_LINES,
    GIT_LOG_MAX_COMMITS,
    GrepMode,
    ReadMode,
    ReadResult,
    Ref,
    ToolError,
    ToolResult,
    diff_block_denied,
    is_denied,
    portable_pattern,
    slice_lines,
    truncate_bytes,
    unsafe_repo_path,
)

logger = logging.getLogger(__name__)

# Por encima del tope de un `git show` (200_000): un PR que GitHub ya rechazó
# por líneas tiene que caber, y un stdout sin techo se come el proceso.
_DIFF_MAX_BYTES = 32 * 1024 * 1024

# Prefijo del clon *bare* (ADR-0018). El checkout de Claude no puede usarlo:
# un arbol de trabajo y un clon sin arbol son contratos distintos.
BARE_CLONE_PREFIX = "read-ws-"

# Limite de log que viaja al worker: suficiente para diagnosticar, nunca el volcado.
_TAIL_CHARS = 4000
# Coincidencias por defecto de un `grep`: acota la salida y el coste (016 R4).
_DEFAULT_MAX_MATCHES = 200
_DEFAULT_MAX_FILE_BYTES = 200_000


class ReadWorkspaceError(PermanentError):
    """Peticion de lectura que no se puede atender (ruta vetada, workspace ausente)."""


class PathDenied(ReadWorkspaceError):
    """La ruta esta vetada por el `context_denylist` del perfil (016 W7 -> 403)."""


class ReadWorkspaceUnavailable(TransientError):
    """El clon no se pudo preparar por un fallo recuperable (red, remoto caido)."""


@dataclass(frozen=True)
class WorkspaceInfo:
    workspace_id: str
    expires_at: float


class ReadWorkspace:
    """Clon *bare* de `repo@head_sha` leido con `git show`/`git grep`/`git ls-tree`.

    Sin arbol de trabajo ni `checkout`: no hay *hooks* ni filtros y ningun *symlink*
    puede apuntar fuera. El clon vive fuera de lo que se monta en los contenedores
    de `/verify` (ADR-0018).
    """

    def __init__(
        self,
        directory: str,
        *,
        repo: str,
        head_sha: str,
        base_sha: str = "",
        git_bin: str = "git",
        git_token: str = "",
        denylist: tuple[str, ...] = (),
        timeout_s: float = 60.0,
        max_matches: int = _DEFAULT_MAX_MATCHES,
        max_file_bytes: int = _DEFAULT_MAX_FILE_BYTES,
    ) -> None:
        self.directory = directory
        self.repo = repo
        self.head_sha = head_sha
        self.base_sha = base_sha
        self._git = git_bin
        self._token = git_token.strip()
        self._denylist = denylist
        self._timeout = timeout_s
        self._max_matches = max_matches
        self._max_bytes = max_file_bytes
        self._change_commits: tuple[str, ...] | None = None

    def deny(self, patterns: tuple[str, ...]) -> None:
        """Suma rutas vetadas (040 D7). Un workspace compartido nunca veta menos."""
        self._denylist = tuple(dict.fromkeys((*self._denylist, *patterns)))

    def show_file(
        self,
        path: str,
        *,
        ref: Ref = "head",
        start: int | None = None,
        end: int | None = None,
        mode: ReadMode = "full",
    ) -> ReadResult | None:
        """`git show <sha>:<path>`; `None` si la ruta no existe en ese commit.

        El rango se aplica **antes** del recorte: pedir `start=900` de un fichero
        grande no puede devolver vacio porque el tope se gasto en las primeras
        lineas. `total_bytes` es el tamaño del blob completo, ya leido por `git`.
        """
        _reject_denied(path, self._denylist)
        sha = self._sha(ref)
        if sha is None:
            return None
        result = self._run(["show", f"{sha}:{path}"])
        if result is None or result.returncode != 0:
            return None
        text = result.stdout
        total_bytes = len(text.encode("utf-8"))
        if mode == "outline":
            index = outline_text(path, text)
            if index is None:
                raise ToolError(f"no se puede indexar {path}; pide `start`/`end` tras un `grep`")
            return ReadResult(content=index, total_bytes=total_bytes)
        if mode != "full":
            raise ToolError(f"mode={mode!r} no existe; usa `full` u `outline`")
        content, served_range = slice_lines(text, start, end)
        content, truncated = truncate_bytes(content, self._max_bytes)
        return ReadResult(
            content=content,
            total_bytes=total_bytes,
            truncated=truncated,
            served_range=served_range,
        )

    def grep(
        self,
        pattern: str,
        *,
        glob: str | None = None,
        path: str | None = None,
        ref: Ref = "head",
        mode: GrepMode = "literal",
        files_only: bool = False,
    ) -> ToolResult:
        """`git grep -F`/`-E` sobre el lado pedido; vetadas fuera y tope.

        En `regex` el patron pasa por el dialecto portable (ADR-0027) **antes** de
        llegar a `git grep -E`: la cadena canonica es la misma que compilan el
        fixture y el VCS. Un patron invalido o no portable es `ToolError`, nunca
        «sin coincidencias» (el codigo 2 de `git grep` tampoco se traga).
        """
        if not pattern:
            return ToolResult()
        effective = portable_pattern(pattern) if mode == "regex" else pattern
        sha = self._sha(ref)
        if sha is None:
            raise ValueError(f"la ref {ref!r} no esta disponible en este workspace")
        flag = "-E" if mode == "regex" else "-F"
        args = ["grep", "-n", "-I", flag, "--no-color", "-e", effective, sha]
        result = self._run(args)
        if result is None:
            raise ToolError(
                "el grep excedio el tiempo del workspace; acota con `path`/`glob` "
                "o usa `files_only`"
            )
        if result.returncode not in (0, 1):
            # 1 es «sin coincidencias»; cualquier otro codigo es un fallo real y
            # decirlo es mejor que devolver una lista vacia que parece un resultado.
            detail = _redact((result.stderr or "").strip()[:300], self._token)
            detail = detail or f"codigo {result.returncode}"
            raise ToolError(f"git grep no pudo buscar: {detail}")
        prefix = f"{sha}:"
        path_prefix = _normalize_dir(path)
        matches: list[str] = []
        all_files: set[str] = set()
        listed: set[str] = set()
        total = 0
        for line in result.stdout.splitlines():
            # `git grep <sha>` prefija cada linea con `<sha>:` y no deja espacio tras
            # la linea (`path:line:texto`). Se normaliza a `path:line: texto` para que
            # la cita sea la misma en los tres adaptadores (contrato del puerto).
            normalized = line[len(prefix) :] if line.startswith(prefix) else line
            file_path, _, rest = normalized.partition(":")
            if (
                path_prefix
                and file_path != path_prefix
                and not file_path.startswith(f"{path_prefix}/")
            ):
                continue
            # `glob` se mide contra la ruta relativa a `path` y lo aplica este lado:
            # el de `git` (pathspec) no es el mismo glob (`*` cruza directorios).
            if glob and not path_matches(_under(file_path, path_prefix), glob):
                continue
            line_number, _, text = rest.partition(":")
            if is_denied(file_path, self._denylist):
                continue
            if files_only:
                all_files.add(file_path)
                if file_path in listed:
                    continue
                listed.add(file_path)
                if len(matches) < self._max_matches:
                    matches.append(file_path)
                continue
            total += 1
            if len(matches) < self._max_matches:
                matches.append(f"{file_path}:{line_number}: {text.strip()}")
        if files_only:
            total = len(all_files)
        return ToolResult(
            items=tuple(matches),
            total=total,
            truncated=total > len(matches),
        )

    def tree(
        self,
        path: str = "",
        *,
        glob: str | None = None,
        depth: int = 1,
    ) -> ToolResult:
        """`git ls-tree` del directorio, con profundidad y glob acotados."""
        if depth < 1:
            raise ToolError(f"`depth` debe ser >= 1 (recibido {depth})")
        sha = self.head_sha
        target = f"{sha}:{path}" if path else sha
        # Con `depth > 1`, `-r -t` incluye los subarboles: el listado es el mismo
        # arbol logico que sirven el fixture y el VCS, no solo las hojas.
        args = ["ls-tree", "-r", "-t", target] if depth > 1 else ["ls-tree", target]
        result = self._run(args)
        if result is None:
            raise ToolError(
                "git ls-tree excedio el tiempo; "
                f"acota con `depth` o lista el padre de {path or '.'}"
            )
        if result.returncode != 0:
            # `ls-tree` falla igual para un fichero y para una ruta ausente; el
            # tipo lo dice. Vacio e inexistente no son lo mismo (L1).
            if path and self._is_file(target):
                raise ToolError(f"`{path}` es un fichero, no un directorio; usa `read_file`")
            raise ToolError(
                f"no se pudo listar `{path or '.'}`: {_redact(_tail(result), self._token)}"
            )
        prefix = _normalize_dir(path)
        names: list[str] = []
        for line in result.stdout.splitlines():
            entry = _ls_tree_entry(line)
            if not entry:
                continue
            # `ls-tree <sha>:<dir>` devuelve rutas relativas a `<dir>`; sobre la
            # raiz (`<sha>`) las devuelve completas.
            under = bool(prefix) and entry.startswith(f"{prefix}/")
            relative = entry[len(prefix) + 1 :] if under else entry
            if len(relative.split("/")) > depth:
                continue
            full = entry if under else (f"{prefix}/{relative}" if prefix else relative)
            if is_denied(full, self._denylist):
                continue
            if glob and not path_matches(relative, glob):
                continue
            names.append(relative)
        items = tuple(sorted(names))
        return ToolResult(items=items, total=len(items))

    def blame(self, path: str, *, start: int, end: int) -> ReadResult | None:
        """`git blame -L` del rango `base..head`. El borde no lleva autor ni fecha.

        Culpar solo `head` atribuye a un ancestro del merge-base si ese commit
        sigue en el clon. El rango marca `boundary` esas líneas. Más de
        `GIT_BLAME_MAX_LINES` es un error. Sin merge-base no hay historia.
        """
        cleaned = _repo_path(path, self._denylist)
        _reject_span(start, end, GIT_BLAME_MAX_LINES)
        if not self.base_sha:
            return _no_base()
        result = self._run(
            [
                *_LITERAL_PATHSPECS,
                "blame",
                "-L",
                f"{start},{end}",
                "--porcelain",
                f"{self.base_sha}..{self.head_sha}",
                "--",
                cleaned,
            ]
        )
        if result is None:
            raise ToolError("git blame excedio el tiempo; pide un rango mas pequeno")
        if result.returncode != 0:
            if _missing_path(result.stderr):
                return None
            detail = _redact((result.stderr or "").strip()[:300], self._token)
            raise ToolError(f"git blame no pudo leer {cleaned}: {detail or result.returncode}")
        text = _render_blame(result.stdout, self.base_sha)
        return _clip_text(text, self._max_bytes)

    def file_log(self, path: str) -> ReadResult:
        """Commits entre el merge-base y `head` que tocan `path`. Tope de 20.

        El rango lo pone el clon (`base..head`), nunca un sha escrito por el modelo.
        """
        cleaned = _repo_path(path, self._denylist)
        if not self.base_sha:
            return _no_base()
        result = self._run(
            [
                *_LITERAL_PATHSPECS,
                "log",
                f"-n{GIT_LOG_MAX_COMMITS + 1}",
                "--format=%H%x09%ad%x09%an%x09%s",
                "--date=short",
                f"{self.base_sha}..{self.head_sha}",
                "--",
                cleaned,
            ]
        )
        if result is None:
            raise ToolError("git log excedio el tiempo")
        if result.returncode != 0:
            detail = _redact((result.stderr or "").strip()[:300], self._token)
            raise ToolError(f"git log no pudo leer {cleaned}: {detail or result.returncode}")
        rows = [line for line in result.stdout.splitlines() if line.strip()]
        truncated = len(rows) > GIT_LOG_MAX_COMMITS
        shown = rows[:GIT_LOG_MAX_COMMITS]
        text = "\n".join(_render_log_row(row) for row in shown)
        reading = _clip_text(text, self._max_bytes)
        if truncated and not reading.truncated:
            return ReadResult(
                content=reading.content,
                total_bytes=reading.total_bytes,
                truncated=True,
            )
        return reading

    def show_commit(self, sha: str) -> ReadResult:
        """Mensaje y ficheros de un commit del rango, sin el parche.

        Un sha de fuera es error y no se muestra. Solo entra en el argv un sha
        que ya está en `base..head`.
        """
        if not self.base_sha:
            return _no_base()
        full = self._commit_in_change(sha)
        result = self._run(
            [
                "show",
                "--name-only",
                "--format=%H%n%ad%n%an%n%s%n%b%x00",
                "--date=short",
                full,
            ]
        )
        if result is None:
            raise ToolError("git show excedio el tiempo")
        if result.returncode != 0:
            raise ToolError("git show no pudo leer ese commit")
        text = _show_without_denied(result.stdout, self._denylist)
        return _clip_text(text, self._max_bytes)

    def diff(self, base: str, head: str) -> str:
        """`git diff` entre dos sha. Los dos pasan por `require_sha` antes del argv.

        Una ruta vetada no sale en el texto. Sin merge-base el llamador no llega
        aquí: esta fuente no sirve si no hay ancestro.
        """
        left = require_sha(base)
        right = require_sha(head)
        stdout, code = self._run_bounded(["diff", "--no-color", left, right], _DIFF_MAX_BYTES)
        if code != 0:
            raise ToolError(f"git diff no pudo comparar esos commits: {code}")
        return _diff_without_denied(stdout, self._denylist)

    def _commit_in_change(self, sha: str) -> str:
        candidate = sha.strip().lower()
        if _SHA.fullmatch(candidate) is None:
            raise ToolError("sha invalido: tiene que ser hexadecimal, de un commit de este cambio")
        matches = [item for item in self._commits_of_change() if item.startswith(candidate)]
        if len(matches) != 1:
            raise ToolError("el sha no esta en el rango de este cambio")
        return matches[0]

    def _commits_of_change(self) -> tuple[str, ...]:
        if self._change_commits is not None:
            return self._change_commits
        result = self._run(["rev-list", f"{self.base_sha}..{self.head_sha}"])
        if result is None or result.returncode != 0:
            raise ToolError("no se pudo leer la historia de este cambio")
        self._change_commits = tuple(
            line.strip().lower() for line in result.stdout.splitlines() if line.strip()
        )
        return self._change_commits

    def _is_file(self, target: str) -> bool:
        probe = self._run(["cat-file", "-t", target])
        return probe is not None and probe.returncode == 0 and probe.stdout.strip() == "blob"

    def cleanup(self) -> None:
        shutil.rmtree(self.directory, ignore_errors=True)

    def _sha(self, ref: Ref) -> str | None:
        if ref == "base":
            return self.base_sha or None
        return self.head_sha

    def _run_bounded(self, args: list[str], max_bytes: int) -> tuple[str, int]:
        """Lee stdout a trozos y mata el proceso al pasar `max_bytes` o el tiempo.

        No se captura el cuerpo entero para recortarlo después: un diff que no
        cabe no es un diff truncado, es un fallo de la fuente.
        """
        proc = subprocess.Popen(
            [self._git, *args],
            cwd=self.directory,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
        if proc.stdout is None:
            proc.kill()
            raise ToolError("git diff no pudo arrancar")
        selector = selectors.DefaultSelector()
        selector.register(proc.stdout, selectors.EVENT_READ)
        data = bytearray()
        deadline = time.monotonic() + self._timeout
        try:
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    proc.kill()
                    raise ToolError("git diff excedio el tiempo")
                if not selector.select(remaining):
                    proc.kill()
                    raise ToolError("git diff excedio el tiempo")
                chunk = proc.stdout.read(65536)
                if chunk == b"":
                    break
                if len(data) + len(chunk) > max_bytes:
                    proc.kill()
                    raise ToolError("git diff supero el tope de bytes")
                data.extend(chunk)
        finally:
            selector.close()
            proc.wait(timeout=5)
        return data.decode("utf-8", "replace"), proc.returncode or 0

    def _run(self, args: list[str]) -> subprocess.CompletedProcess[str] | None:
        try:
            return subprocess.run(
                [self._git, *args],
                cwd=self.directory,
                capture_output=True,
                text=True,
                errors="replace",
                check=False,
                timeout=self._timeout,
            )
        except subprocess.TimeoutExpired:
            logger.warning("workspace de lectura: git %s excedio el timeout", args[0])
            return None
        except FileNotFoundError:
            logger.error("workspace de lectura: no se encontro el binario %r", self._git)
            return None


class ReadWorkspaceManager:
    """Abre y sirve workspaces de lectura, idempotente por `(repo, head_sha)` (016 W6).

    El estado vive en la memoria del runner: un TTL (`ttl_s`) y un tope de abiertos
    (`max_workspaces`) con *reaper* perezoso. Una pausa HITL de dias no deja clones
    vivos, y dos consumidores no coordinan quien lo abre: el mismo `(repo, head_sha)`
    devuelve el mismo workspace.
    """

    def __init__(
        self,
        *,
        git_bin: str = "git",
        git_token: str = "",
        ttl_s: float = 1800.0,
        max_workspaces: int = 4,
        denylist: tuple[str, ...] = (),
        timeout_s: float = 60.0,
        provider: str = "twg",
        url_template: str = "",
    ) -> None:
        self._git = git_bin
        self._token = git_token.strip()
        self._ttl = ttl_s
        self._max = max(1, max_workspaces)
        self._denylist = denylist
        self._timeout = timeout_s
        # `provider` (`VCS_PROVIDER`) elige el host del clon. `url_template` solo lo
        # usan los tests, para clonar de un repo local.
        self._provider = provider
        self._url_template = url_template
        # Con plantilla (tests, repo local) la URL la pone quien llama. En
        # producción el remoto no lleva el token: vive el TTL del clon.
        self._credential_env = {} if url_template else credential_env(self._token)
        self._open: dict[str, tuple[ReadWorkspace, float]] = {}
        self._by_key: dict[tuple[str, str], str] = {}
        self._cloning: dict[tuple[str, str], threading.Event] = {}
        self._lock = threading.Lock()
        self._clock = time.monotonic

    def open(
        self,
        *,
        repo: str,
        head_sha: str,
        base_sha: str = "",
        denylist: tuple[str, ...] | None = None,
        ttl_s: float | None = None,
        max_workspaces: int | None = None,
    ) -> WorkspaceInfo:
        """Devuelve el workspace de `(repo, head_sha)`, clonandolo si no existe.

        `denylist` es el veto del perfil publicado que manda quien abre (040 D7);
        `None`, el del gestor. Si el workspace ya existe, el veto se suma: dos
        reviews del mismo commit con perfiles distintos ven el más estricto.

        El SHA se valida antes de tocar git. El `repo` lo valida quien arma la
        URL (`clone_remote`); con `url_template` el llamador pone la ruta.

        El clon (hasta tres procesos `git` con `timeout_s` cada uno) corre **fuera**
        del lock: con el lock tomado, cada `get()` de las demas reviews esperaria a
        un clon ajeno y agotaria su timeout de cliente. Una marca por clave
        (`_cloning`) mantiene la idempotencia: una segunda apertura del mismo par
        espera al clon en curso en vez de lanzar otro.
        """
        head_sha = require_sha(head_sha)
        base_sha = require_sha(base_sha, required=False)
        if ttl_s is not None and ttl_s > 0:
            self._ttl = ttl_s
        if max_workspaces is not None and max_workspaces > 0:
            self._max = max_workspaces
        key = (repo, head_sha)
        while True:
            with self._lock:
                self._reap_locked()
                existing = self._by_key.get(key)
                if existing is not None:
                    workspace, _ = self._open[existing]
                    if denylist is not None:
                        workspace.deny(denylist)
                    expires = self._clock() + self._ttl
                    self._open[existing] = (workspace, expires)
                    return WorkspaceInfo(workspace_id=existing, expires_at=expires)
                in_progress = self._cloning.get(key)
                if in_progress is None:
                    done = threading.Event()
                    self._cloning[key] = done
                    break
            # Otro hilo clona este par: al terminar, la vuelta lo encuentra abierto,
            # o, si su clon fallo, este hilo lo intenta.
            in_progress.wait()

        try:
            workspace = self._clone(
                repo=repo,
                head_sha=head_sha,
                base_sha=base_sha,
                denylist=self._denylist if denylist is None else denylist,
            )
        except BaseException:
            with self._lock:
                self._cloning.pop(key, None)
            done.set()
            raise
        with self._lock:
            self._cloning.pop(key, None)
            self._evict_locked()
            workspace_id = uuid.uuid4().hex[:12]
            expires = self._clock() + self._ttl
            self._open[workspace_id] = (workspace, expires)
            self._by_key[key] = workspace_id
        done.set()
        logger.info("workspace de lectura %s abierto para %s@%s", workspace_id, repo, head_sha)
        return WorkspaceInfo(workspace_id=workspace_id, expires_at=expires)

    def get(self, workspace_id: str) -> ReadWorkspace:
        with self._lock:
            self._reap_locked()
            entry = self._open.get(workspace_id)
            if entry is None:
                raise ReadWorkspaceError(f"el workspace {workspace_id} no existe o caduco")
            return entry[0]

    def delete(self, workspace_id: str) -> bool:
        with self._lock:
            return self._drop_locked(workspace_id)

    def _drop_locked(self, workspace_id: str) -> bool:
        """Borra un workspace dando por hecho que el lock ya se tiene.

        `_evict_locked` y `_reap_locked` corren con el lock tomado: llamar a
        `delete()` desde ahi volveria a pedirlo y bloquearia el gestor (el lock no
        es reentrante).
        """
        entry = self._open.pop(workspace_id, None)
        if entry is None:
            return False
        for key, value in list(self._by_key.items()):
            if value == workspace_id:
                del self._by_key[key]
        entry[0].cleanup()
        logger.info("workspace de lectura %s borrado", workspace_id)
        return True

    def close(self) -> None:
        with self._lock:
            for workspace, _ in self._open.values():
                workspace.cleanup()
            self._open.clear()
            self._by_key.clear()

    def _clone(
        self, *, repo: str, head_sha: str, base_sha: str, denylist: tuple[str, ...]
    ) -> ReadWorkspace:
        directory = tempfile.mkdtemp(prefix=BARE_CLONE_PREFIX)
        url = (
            self._url_template.format(token=self._token, repo=repo)
            if self._url_template
            else clone_remote(repo, self._token, provider=self._provider)
        )
        self._init_bare(directory, url)
        self._fetch(directory, head_sha, required=True)
        base = ""
        # El `base_sha` puede no estar en el remoto (squash, force-push): su
        # ausencia no invalida el workspace, solo deja `ref="base"` sin servir.
        if base_sha and self._fetch(directory, base_sha, required=False):
            base = self._merge_base(directory, head_sha=head_sha, base_sha=base_sha)
        return ReadWorkspace(
            directory,
            repo=repo,
            head_sha=head_sha,
            base_sha=base,
            git_bin=self._git,
            git_token=self._token,
            denylist=denylist,
            timeout_s=self._timeout,
        )

    def _init_bare(self, directory: str, url: str) -> None:
        init = self._run(directory, ["init", "-q", "--bare"])
        if init is None or init.returncode != 0:
            shutil.rmtree(directory, ignore_errors=True)
            raise ReadWorkspaceUnavailable(f"git init fallo: {_redact(_tail(init), self._token)}")
        # La URL no lleva el token. La contraseña, si hace falta, la pide
        # `GIT_ASKPASS` en el `fetch` y no se escribe en este config.
        remote = self._run(directory, ["remote", "add", "origin", url])
        if remote is None or remote.returncode != 0:
            shutil.rmtree(directory, ignore_errors=True)
            raise ReadWorkspaceUnavailable(
                f"git remote fallo: {_redact(_tail(remote), self._token)}"
            )

    def _fetch(self, directory: str, sha: str, *, required: bool) -> bool:
        result = self._run(directory, ["fetch", "-q", "--depth", "1", "origin", sha])
        if result is None or result.returncode != 0:
            if required:
                shutil.rmtree(directory, ignore_errors=True)
                raise ReadWorkspaceUnavailable(
                    f"git fetch de {sha} fallo: {_redact(_tail(result), self._token)}"
                )
            logger.info(
                "workspace de lectura: base_sha %s no disponible; ref=base no se sirve", sha
            )
            return False
        return True

    def _merge_base(self, directory: str, *, head_sha: str, base_sha: str) -> str:
        """El lado `base` es la bifurcación, no la punta viva de destino.

        Leer a la punta enseñaría como «antes del PR» lo que entró en destino
        después. Sin merge-base, `ref="base"` no se sirve.
        """
        try:
            merge_base = deepen_to_merge_base(
                lambda args: self._run(directory, args), head_sha=head_sha, base_sha=base_sha
            )
        except DeepenFailed as exc:
            # El remoto lleva el token en la URL: el `stderr` puede citarlo.
            detail = _redact(str(exc).strip()[-_TAIL_CHARS:], self._token)
            logger.info(
                "workspace de lectura: fetch --deepen fallo (%s); ref=base no se sirve", detail
            )
            return ""
        if merge_base is None:
            logger.info(
                "workspace de lectura: sin merge-base entre %s y %s; ref=base no se sirve",
                head_sha[:12],
                base_sha[:12],
            )
            return ""
        return merge_base

    def _run(self, cwd: str, args: list[str]) -> subprocess.CompletedProcess[str] | None:
        try:
            env = {**os.environ, **self._credential_env} if self._credential_env else None
            return subprocess.run(
                [self._git, *args],
                cwd=cwd,
                capture_output=True,
                text=True,
                errors="replace",
                check=False,
                timeout=self._timeout,
                env=env,
            )
        except subprocess.TimeoutExpired:
            return None
        except FileNotFoundError:
            logger.error("workspace de lectura: no se encontro el binario %r", self._git)
            return None

    def _reap_locked(self) -> None:
        now = self._clock()
        expired = [wid for wid, (_, expires) in self._open.items() if expires <= now]
        for workspace_id in expired:
            self._drop_locked(workspace_id)
            logger.info("workspace de lectura %s caducado y borrado", workspace_id)

    def _evict_locked(self) -> None:
        while len(self._open) >= self._max:
            oldest = min(self._open.items(), key=lambda item: item[1][1])
            self._drop_locked(oldest[0])


def _reject_denied(path: str, denylist: tuple[str, ...]) -> None:
    if is_denied(path, denylist):
        raise PathDenied(f"la ruta {path} esta vetada para lectura")


def _normalize_dir(path: str | None) -> str:
    normalized = (path or "").strip()
    while normalized.startswith(("./", "/")):
        normalized = normalized[2:] if normalized.startswith("./") else normalized[1:]
    return normalized.rstrip("/")


def _under(relative: str, prefix: str) -> str:
    """Ruta `relative` vista desde `prefix`; el glob se mide ahi (ADR-0027)."""
    return relative[len(prefix) + 1 :] if prefix else relative


def _ls_tree_entry(line: str) -> str:
    """Ruta de una linea `<modo> <tipo> <sha>\\t<ruta>` de `git ls-tree`."""
    _, _, entry = line.partition("\t")
    return entry


def _tail(result: subprocess.CompletedProcess[str] | None) -> str:
    if result is None:
        return "git no respondio (timeout o binario ausente)"
    return (result.stderr or result.stdout).strip()[-_TAIL_CHARS:] or "sin detalle"


# Delante del subcomando: un pathspec mágico no se interpreta aunque la
# ruta haya pasado el filtro de caracteres.
_LITERAL_PATHSPECS = ("--literal-pathspecs",)

_SHA = re.compile(r"^[0-9a-f]{7,40}$")
_BLAME_HEADER = re.compile(r"^([0-9a-f]{40}) (\d+) (\d+)(?: (\d+))?$")
_NO_BASE = "no hay base"


@dataclass
class _BlameCommit:
    author: str = ""
    timestamp: int = 0
    tz: str = ""
    summary: str = ""
    boundary: bool = False


def _repo_path(path: str, denylist: tuple[str, ...]) -> str:
    """Ruta relativa que puede entrar en un argv detrás de `--`."""
    cleaned = (path or "").strip()
    if not cleaned or cleaned.startswith("-") or unsafe_repo_path(cleaned):
        raise ToolError(f"ruta invalida: {path!r}")
    _reject_denied(cleaned, denylist)
    return cleaned


def _reject_span(start: int, end: int, limit: int) -> None:
    if start < 1 or end < 1 or end < start:
        raise ToolError(f"rango invalido: {start}..{end}")
    if end - start + 1 > limit:
        raise ToolError(f"el rango pide {end - start + 1} lineas; el maximo es {limit}")


def _no_base() -> ReadResult:
    return ReadResult(content=_NO_BASE, total_bytes=len(_NO_BASE.encode("utf-8")))


def _diff_without_denied(diff: str, denylist: tuple[str, ...]) -> str:
    if not denylist or not diff:
        return diff
    from agent_review.scope import split_diff

    return "".join(
        block for path, block in split_diff(diff) if not diff_block_denied(path, block, denylist)
    )


def _show_without_denied(stdout: str, denylist: tuple[str, ...]) -> str:
    """Mensaje del commit y las rutas que la denylist deja leer.

    El separador nulo parte el formato del listado. Sin él, se sirve el
    mensaje tal cual: un `git` viejo no debe vaciar la respuesta.
    """
    message, separator, names = stdout.partition("\0")
    body = message.strip("\n")
    if not separator:
        return body
    kept = [
        line.strip()
        for line in names.splitlines()
        if line.strip() and not is_denied(line.strip(), denylist)
    ]
    if not kept:
        return body
    return f"{body}\n\n" + "\n".join(kept)


def _clip_text(text: str, max_bytes: int) -> ReadResult:
    total = len(text.encode("utf-8"))
    content, truncated = truncate_bytes(text, max_bytes)
    return ReadResult(content=content, total_bytes=total, truncated=truncated)


def _missing_path(stderr: str) -> bool:
    lowered = stderr.lower()
    return "no such path" in lowered or "does not exist in" in lowered


def _render_blame(stdout: str, merge_base: str) -> str:
    commits: dict[str, _BlameCommit] = {}
    current = ""
    result_line = 0
    rendered: list[str] = []
    base = merge_base.lower()
    for raw in stdout.splitlines():
        header = _BLAME_HEADER.match(raw)
        if header:
            current = header.group(1)
            result_line = int(header.group(3))
            commits.setdefault(current, _BlameCommit())
            continue
        if raw.startswith("\t"):
            rendered.append(
                _blame_line(result_line, current, commits.get(current, _BlameCommit()), base)
            )
            continue
        info = commits.setdefault(current, _BlameCommit())
        if raw == "boundary":
            info.boundary = True
        elif raw.startswith("author "):
            info.author = raw[len("author ") :]
        elif raw.startswith("author-time "):
            info.timestamp = int(raw.split()[1])
        elif raw.startswith("author-tz "):
            info.tz = raw.split()[1]
        elif raw.startswith("summary "):
            info.summary = raw[len("summary ") :]
    return "\n".join(rendered)


def _blame_line(number: int, sha: str, info: _BlameCommit, merge_base: str) -> str:
    if info.boundary or (merge_base and sha == merge_base):
        shown = (merge_base or sha)[:7]
        return f"{number} ^merge  anterior a este cambio (merge-base {shown})"
    date = _author_date(info.timestamp, info.tz) if info.timestamp else ""
    return f"{number} {sha[:7]} {date} {info.author} {info.summary}".rstrip()


def _author_date(timestamp: int, tz: str) -> str:
    offset = 0
    if len(tz) == 5 and tz[0] in "+-" and tz[1:].isdigit():
        sign = 1 if tz[0] == "+" else -1
        offset = sign * (int(tz[1:3]) * 3600 + int(tz[3:5]) * 60)
    moment = datetime.datetime.fromtimestamp(timestamp + offset, datetime.UTC)
    return moment.date().isoformat()


def _render_log_row(row: str) -> str:
    sha, date, author, subject = (row.split("\t", 3) + ["", "", "", ""])[:4]
    return f"{sha[:7]} {date} {author} {subject}".rstrip()


def _redact(text: str, token: str) -> str:
    if not token:
        return text
    cleaned = text
    for form in (quote(token, safe=""), token):
        cleaned = cleaned.replace(form, "***")
    return cleaned
