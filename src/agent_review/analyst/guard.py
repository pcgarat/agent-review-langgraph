"""La comprobación de la rama antes de que salga del contenedor (090 D3, D5).

Todo lo que llega aquí lo ha escrito Claude: el *bundle*, los nombres de fichero, los
mensajes y los autores. Se importa en un bare de root y se lee con git endurecido. No se
usa `git diff` para mirar el contenido: un `.gitattributes` puede declarar binario un
fichero y dejar el parche vacío. Se leen los blobs.

Se mira **cada** commit, no el resultado: un secreto que un commit pone y el siguiente
quita también se publica.

Lo que no ve: un secreto cifrado, troceado entre ficheros o escrito al revés. Contra eso
está que Claude no recibe ninguno, salvo su propia sesión y la clave de la pasarela.
"""

from __future__ import annotations

import base64
import contextlib
import os
import re
import shutil
import signal
import stat
import subprocess
import tempfile
import threading
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from urllib.parse import quote_from_bytes, unquote_to_bytes

from agent_review.adapters.text_utils import redact_text
from agent_review.analyst.layout import Layout
from agent_review.analyst.model import (
    SESSION_ID,
    AnalystError,
    AnalystSession,
    GuardResult,
    branch_of,
)
from agent_review.analyst.ports import Prepared
from agent_review.globs import matches_any

# El fichero más grande del repo (`uv.lock`) pasa de 500 KB.
MAX_FILE_BYTES = 1_000_000
MAX_TOTAL_BYTES = 50_000_000
MAX_BUNDLE_BYTES = 50_000_000
MAX_COMMITS = 200
MAX_CHANGES = 2_000
MAX_REASONS = 50
_GIT_TIMEOUT_S = 120.0
_GIT_OUTPUT_BYTES = 64_000_000

# --- Rutas protegidas (D5) -------------------------------------------------

# Lo que decide la medida, fichero a fichero. Un test falla si aparece un módulo
# `eval_*` o un fichero de medida en `tests/eval` que no esté aquí.
MEASURE_FILES: tuple[str, ...] = (
    "src/agent_review/eval_heldout.py",
    "src/agent_review/eval_jobs.py",
    "src/agent_review/eval_queue.py",
    "src/agent_review/eval_recordings.py",
    "src/agent_review/eval_runs.py",
    "src/agent_review/eval_score.py",
    "src/agent_review/goldset.py",
    "src/agent_review/gold_git.py",
    # Los usa el harness para leer el caso y para situar cada etiqueta en el diff.
    "src/agent_review/adapters/context_fixture.py",
    "src/agent_review/adapters/diff_parser.py",
    "tests/eval/banco.py",
    "tests/eval/barrido.py",
    "tests/eval/candidata.py",
    "tests/eval/examen.py",
    "tests/eval/goldset.py",
    "tests/eval/harness.py",
    "scripts/eval.py",
    "scripts/medir_verify.py",
)

# El resto. Los globs también cubren lo que aún no existe: un fichero nuevo junto al
# examen nace protegido.
PROTECTED_GLOBS: tuple[str, ...] = (
    *MEASURE_FILES,
    "src/agent_review/eval_*",
    "src/agent_review/evalworker/**",
    "tests/eval/**",
    "tests/test_eval_*",
    "tests/test_goldset.py",
    "tests/test_gold_git.py",
    # Quien comprueba, juzga y publica.
    "src/agent_review/analyst*",
    "src/agent_review/analyst*/**",
    "src/agent_review/judge*",
    "src/agent_review/judge*/**",
    "src/agent_review/juez*",
    "src/agent_review/juez*/**",
    "scripts/*analist*",
    "scripts/*analyst*",
    "tests/test_analyst*",
    "tests/test_analist*",
    # Instrucciones y permisos de los agentes, incluidas las skills.
    ".agents/**",
    ".claude/**",
    ".cursor/**",
    "claude.md",
    "**/claude.md",
    "agents.md",
    "**/agents.md",
    # CI y cómo se lanzan los tests.
    ".github/**",
    "makefile",
    "conftest.py",
    "**/conftest.py",
    "pyproject.toml",
    "uv.lock",
    "pytest.ini",
    ".pytest.ini",
    "tox.ini",
    "setup.cfg",
    ".gitattributes",
    "**/.gitattributes",
    # El contenedor que encierra al analista y sus secretos.
    "dockerfile",
    ".dockerignore",
    "docker-compose*",
    "secrets/**",
    ".sops.yaml",
)

# Lo que el analista viene a tocar dentro de `tests/eval`.
_CANDIDATE = re.compile(r"tests/eval/candidatas/[^/]+\.yaml")
_WORKFLOWS = ".github/workflows"


def is_protected(path: str) -> bool:
    """Si la ruta decide la medida o a quien la hace. Sin distinguir mayúsculas."""
    folded = path.casefold()
    if _CANDIDATE.fullmatch(folded):
        return False
    # `src` está en el PYTHONPATH: un `src/yaml.py` taparía al paquete de verdad.
    if folded.startswith("src/") and not folded.startswith("src/agent_review/"):
        return True
    return matches_any(folded, list(PROTECTED_GLOBS))


# --- Secretos --------------------------------------------------------------

_CREDENTIAL_SOURCE = (
    r"(?<![A-Za-z0-9])(?:"
    r"sk-ant-[A-Za-z0-9_-]{8,}"
    r"|sk-(?=[A-Za-z_-]*[0-9])[A-Za-z0-9_-]{20,}"
    r"|gh[pousr]_[A-Za-z0-9]{20,}"
    r"|github_pat_[A-Za-z0-9_]{20,}"
    r"|glpat-[A-Za-z0-9_-]{20,}"
    r"|xox[abeprs]-[A-Za-z0-9-]{10,}"
    r"|(?:AKIA|ASIA)[0-9A-Z]{16}"
    r"|AIza[0-9A-Za-z_-]{35}"
    r"|lsv2_(?:pt|sk)_[0-9a-f]{20,}"
    r"|ATATT3[A-Za-z0-9_=-]{20,}"
    r"|AGE-SECRET-KEY-1[0-9A-Z]{20,}"
    r"|eyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"
    r")|-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY"
)
_CREDENTIAL = re.compile(_CREDENTIAL_SOURCE)
_CREDENTIAL_BYTES = re.compile(_CREDENTIAL_SOURCE.encode())

# Igual que `redact_text`: algo más corto casaría con cualquier texto.
_MIN_SECRET = 8
# Comparar sin separadores solo es fiable con una cadena larga.
_MIN_SQUASHED = 16
_NOT_ALNUM = re.compile(rb"[^A-Za-z0-9]+")
_HEX_PREFIX = re.compile(rb"(?i)\\x|0x|%")


def _squash(data: bytes) -> bytes:
    """Solo letras y números: junta lo partido en líneas o en `"abc" + "def"`."""
    return _NOT_ALNUM.sub(b"", data)


def _base64_cores(secret: bytes) -> set[bytes]:
    """El secreto en base64 en sus tres alineaciones, sin los bordes que dependen
    de lo que tenga al lado."""
    cores: set[bytes] = set()
    for offset in range(3):
        encoded = base64.b64encode(b"\0" * offset + secret)
        core = encoded[(offset * 8 + 5) // 6 : (offset + len(secret)) * 8 // 6]
        cores.update({core, core.replace(b"+", b"-").replace(b"/", b"_")})
    return cores


class SecretScanner:
    """Busca secretos por su valor: tal cual, base64, hexadecimal y URL-encoded."""

    def __init__(self, secrets: Sequence[str]) -> None:
        exact: set[bytes] = set()
        squashed: set[bytes] = set()
        hexed: set[bytes] = set()
        for text in secrets:
            secret = text.strip().encode("utf-8", errors="surrogateescape")
            if len(secret) < _MIN_SECRET:
                continue
            forms = {secret, quote_from_bytes(secret, safe="").encode(), *_base64_cores(secret)}
            exact |= forms
            squashed |= {short for f in forms if len(short := _squash(f)) >= _MIN_SQUASHED}
            hexed.add(secret.hex().encode())
        self._exact = tuple(exact)
        self._squashed = tuple(squashed)
        self._hexed = tuple(hexed)

    def found(self, data: bytes) -> bool:
        if not self._exact:
            return False
        texts = [data]
        if b"%" in data:
            texts.append(unquote_to_bytes(data))
        for text in texts:
            if any(needle in text for needle in self._exact):
                return True
            flat = _squash(text)
            if any(needle in flat for needle in self._squashed):
                return True
        plain = _squash(_HEX_PREFIX.sub(b"", data)).lower()
        return any(needle in plain for needle in self._hexed)


def has_credential(data: bytes) -> bool:
    """Si algo tiene la forma de una credencial habitual, aunque no se conozca."""
    return _CREDENTIAL_BYTES.search(data) is not None


def scrub(text: str, secrets: Sequence[str]) -> str:
    """Tapa los secretos conocidos y lo que tenga forma de credencial."""
    return _CREDENTIAL.sub("***", redact_text(text, secrets))


# --- Git endurecido --------------------------------------------------------


@dataclass(frozen=True)
class GitOutput:
    code: int
    out: bytes
    err: str


_GIT_CONFIG = (
    "core.hooksPath=/dev/null",
    "core.fsmonitor=false",
    "core.attributesFile=/dev/null",
    # Lo grande va directo a disco: un blob inflado no se carga en memoria.
    "core.bigFileThreshold=8m",
    "transfer.unpackLimit=1",
    "gc.auto=0",
    "maintenance.auto=false",
    "protocol.allow=never",
)


def run_git(
    git_dir: Path | None,
    *args: str,
    stdin: bytes = b"",
    protocols: Sequence[str] = (),
    config: Sequence[str] = (),
    env: Mapping[str, str] | None = None,
    timeout_s: float = _GIT_TIMEOUT_S,
    limit: int = _GIT_OUTPUT_BYTES,
) -> GitOutput:
    """Git sin hooks, sin configuración ajena y sin nada del entorno del proceso.

    Corta en `limit` bytes de salida: un árbol que se repite a sí mismo ocupa poco en
    el *bundle* y no acaba nunca al recorrerlo.
    """
    argv = ["git"]
    allowed = (f"protocol.{name}.allow=always" for name in protocols)
    for item in (*_GIT_CONFIG, *allowed, *config):
        argv += ["-c", item]
    if git_dir is not None:
        argv.append(f"--git-dir={git_dir}")
    argv += args
    environ = {
        "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
        "HOME": "/nonexistent",
        "LC_ALL": "C",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_SYSTEM": "/dev/null",
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_ATTR_NOSYSTEM": "1",
        "GIT_NO_REPLACE_OBJECTS": "1",
        "GIT_TERMINAL_PROMPT": "0",
        **(env or {}),
    }
    with tempfile.TemporaryFile() as source, tempfile.TemporaryFile() as errors:
        source.write(stdin)
        source.seek(0)
        try:
            process = subprocess.Popen(
                argv,
                cwd="/",
                env=environ,
                stdin=source,
                stdout=subprocess.PIPE,
                stderr=errors,
                # Grupo propio: `git push` deja la red en un proceso hijo.
                start_new_session=True,
            )
        except OSError as exc:
            raise AnalystError("no se pudo ejecutar git") from exc
        expired = threading.Event()

        def _kill() -> None:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(process.pid, signal.SIGKILL)

        def _expire() -> None:
            expired.set()
            _kill()

        timer = threading.Timer(timeout_s, _expire)
        timer.start()
        try:
            assert process.stdout is not None
            out = process.stdout.read(limit + 1)
            if len(out) > limit:
                raise AnalystError(f"git {args[0]} devuelve demasiados datos")
            code = process.wait()
        finally:
            timer.cancel()
            if process.returncode is None:
                _kill()
                process.wait()
            if process.stdout is not None:
                process.stdout.close()
        if expired.is_set():
            raise AnalystError(f"git {args[0]} pasó de {timeout_s:.0f} s")
        errors.seek(0)
        return GitOutput(code, out, errors.read(20_000).decode("utf-8", errors="replace"))


def checked_ref(session_id: str) -> str:
    """La ref de `salida.git` que marca una rama comprobada. Solo existe si pasó."""
    return f"refs/comprobada/{session_id}"


# --- La comprobación -------------------------------------------------------

_FULL_SHA = re.compile(r"[0-9a-f]{40}")
_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]")
_SYMLINK = "120000"
_SUBMODULE = "160000"
_ABSENT = "000000"
_HIDDEN_PATH = "(nombre de fichero oculto)"


@dataclass(frozen=True)
class _Change:
    old_mode: str
    new_mode: str
    old_sha: str
    new_sha: str
    path: bytes


class BranchGuard:
    """`Guard` sobre `salida.git`, un bare de root."""

    def __init__(self, layout: Layout) -> None:
        # Git corre desde `/`: una raíz relativa no le serviría.
        self._layout = Layout(layout.root.absolute())

    def check(
        self, session: AnalystSession, prepared: Prepared, bundle: Path, secrets: Sequence[str]
    ) -> tuple[GuardResult, str]:
        if SESSION_ID.fullmatch(session.id) is None or prepared.branch != branch_of(session.id):
            raise AnalystError("la rama no es la de esta sesión")
        base = prepared.base_sha
        if _FULL_SHA.fullmatch(base) is None:
            raise AnalystError("el commit de partida no es un SHA")
        self._prepare_outbox(base)
        head = self._import(session.id, prepared.branch, bundle)
        result = self._inspect(base, head, SecretScanner(secrets))
        if result.blocked:
            # Sin la ref, `GitHubPublisher` se niega a subirla.
            self._git("update-ref", "-d", checked_ref(session.id))
        return result, head

    def _git(self, *args: str, stdin: bytes = b"", protocols: Sequence[str] = ()) -> bytes:
        result = run_git(self._layout.outbox, *args, stdin=stdin, protocols=protocols)
        if result.code != 0:
            # Sin el detalle: puede citar un nombre o un contenido de Claude.
            raise AnalystError(f"git {args[0]} falló al comprobar la rama")
        return result.out

    def _prepare_outbox(self, base: str) -> None:
        outbox = self._layout.outbox
        if not (outbox / "HEAD").is_file():
            created = run_git(None, "init", "--quiet", "--bare", "--template=", str(outbox))
            if created.code != 0:
                raise AnalystError("no se pudo crear el repositorio de salida")
            outbox.chmod(0o700)
        fetched = run_git(
            outbox,
            "fetch",
            "--quiet",
            "--no-tags",
            "--prune",
            str(self._layout.mirror),
            "+refs/*:refs/espejo/*",
            protocols=("file",),
        )
        if fetched.code != 0:
            raise AnalystError("no se pudo traer la base desde el espejo")
        if run_git(outbox, "cat-file", "-e", f"{base}^{{commit}}").code != 0:
            raise AnalystError("el commit de partida no está en el espejo")

    def _import(self, session_id: str, branch: str, bundle: Path) -> str:
        """Copia el *bundle* a un sitio de root antes de abrirlo, y trae su única ref."""
        outbox = self._layout.outbox
        target = checked_ref(session_id)
        with tempfile.TemporaryDirectory(prefix="bundle-", dir=outbox) as folder:
            copy = Path(folder) / "rama.bundle"
            _copy_regular(bundle, copy)
            if run_git(outbox, "bundle", "verify", "--quiet", str(copy)).code != 0:
                raise AnalystError("la rama entregada no es un bundle válido sobre la base")
            heads = run_git(outbox, "bundle", "list-heads", str(copy)).out.splitlines()
            if len(heads) != 1:
                raise AnalystError(f"el bundle trae {len(heads)} refs y tiene que traer una")
            sha, _, name = heads[0].decode("utf-8", errors="replace").partition(" ")
            if _FULL_SHA.fullmatch(sha) is None or name not in (f"refs/heads/{branch}", "HEAD"):
                raise AnalystError("el bundle no trae la rama de la sesión")
            fetched = run_git(
                outbox,
                "fetch",
                "--quiet",
                "--no-tags",
                str(copy),
                f"+{name}:{target}",
                protocols=("file",),
                config=("fetch.fsckObjects=true",),
            )
        if fetched.code != 0:
            raise AnalystError("git rechazó los objetos del bundle")
        head = self._git("rev-parse", "--verify", f"{target}^{{commit}}").decode().strip()
        if head != sha:
            raise AnalystError("la rama importada no es la del bundle")
        return head

    def _inspect(self, base: str, head: str, scanner: SecretScanner) -> GuardResult:
        if head == base:
            raise AnalystError("la rama no tiene commits nuevos")
        if run_git(self._layout.outbox, "merge-base", "--is-ancestor", base, head).code != 0:
            return GuardResult(blocked=("la rama no desciende del commit de partida",))
        listing = self._git(
            "rev-list",
            "--reverse",
            "--parents",
            f"--max-count={MAX_COMMITS + 1}",
            f"{base}..{head}",
        )
        commits = [line.split() for line in listing.decode().splitlines()]
        if len(commits) > MAX_COMMITS:
            return GuardResult(blocked=(f"la rama pasa de {MAX_COMMITS} commits",))
        # Una rama del analista es una línea recta desde la base. Un merge trae historia
        # que el diff contra el primer padre no enseña.
        crooked = tuple(
            f"{ids[0][:12]}: es un merge o un commit sin padre" for ids in commits if len(ids) != 2
        )
        if crooked:
            return GuardResult(blocked=_capped(crooked))
        scan = _Scan(self._layout.outbox, scanner)
        for commit, parent in commits:
            scan.commit(commit, parent)
            if scan.stopped:
                break
        return scan.result()


class _Scan:
    """Recorre los commits y acumula motivos, rutas protegidas y ficheros."""

    def __init__(self, outbox: Path, scanner: SecretScanner) -> None:
        self._outbox = outbox
        self._scanner = scanner
        self._blocked: dict[str, None] = {}
        self._protected: dict[str, None] = {}
        self._files: dict[str, None] = {}
        self._changes = 0
        self._bytes = 0
        # Pasado un tope de tamaño no se sigue leyendo: la rama ya no sale.
        self.stopped = False

    def result(self) -> GuardResult:
        return GuardResult(
            blocked=_capped(tuple(self._blocked)),
            protected=tuple(sorted(self._protected)),
            files=tuple(sorted(self._files)),
        )

    def _block(self, commit: str, reason: str) -> None:
        self._blocked[f"{commit[:12]}: {reason}"] = None

    def _stop(self, commit: str, reason: str) -> None:
        self._block(commit, reason)
        self.stopped = True

    def _leaks(self, data: bytes) -> bool:
        return self._scanner.found(data) or has_credential(data)

    def commit(self, commit: str, parent: str) -> None:
        # El objeto entero: mensaje, autor, committer y cualquier cabecera añadida.
        header = _git_ok(self._outbox, "cat-file", "commit", commit)
        if self._leaks(header):
            self._block(commit, "el mensaje o el autor llevan un secreto o una credencial")
        changes = _parse_raw(
            _git_ok(
                self._outbox,
                "diff-tree",
                "-r",
                "-z",
                "--raw",
                "--no-abbrev",
                # Sin renombrados: salen como borrado y alta, con las dos rutas.
                "--no-renames",
                "--no-ext-diff",
                "--no-textconv",
                parent,
                commit,
            )
        )
        self._changes += len(changes)
        if self._changes > MAX_CHANGES:
            self._stop(commit, f"la rama cambia más de {MAX_CHANGES} ficheros")
            return
        readable = [(c, shown) for c in changes if (shown := self._path(commit, c)) is not None]
        self._contents(commit, readable)

    def _path(self, commit: str, change: _Change) -> str | None:
        """Mira la ruta y el modo. Devuelve su nombre si además hay que leerlo."""
        path = change.path.decode("utf-8", errors="surrogateescape")
        shown = _shown(path)
        if self._leaks(change.path):
            # El nombre es el secreto: tampoco se enseña.
            shown = _HIDDEN_PATH
            self._block(commit, "un nombre de fichero lleva un secreto o una credencial")
        elif shown != path:
            self._block(commit, f"{shown}: el nombre lleva caracteres que no son texto")
        self._files[shown] = None
        # Un enlace puede hacer pasar un fichero por otro: siempre lo ve una persona.
        if is_protected(path) or _SYMLINK in (change.old_mode, change.new_mode):
            self._protected[shown] = None
        folded = path.casefold()
        if folded == _WORKFLOWS or folded.startswith(_WORKFLOWS + "/"):
            self._block(commit, f"{shown}: un workflow no se puede cambiar desde aquí")
        if _SUBMODULE in (change.old_mode, change.new_mode) or folded == ".gitmodules":
            self._block(commit, f"{shown}: es un submódulo")
            return None
        return None if change.new_mode == _ABSENT else shown

    def _contents(self, commit: str, changes: Sequence[tuple[_Change, str]]) -> None:
        wanted = {c.new_sha for c, _ in changes}
        wanted |= {c.old_sha for c, _ in changes if c.old_mode not in (_ABSENT, _SUBMODULE)}
        sizes = _sizes(self._outbox, sorted(wanted))
        small = [sha for sha in sorted(wanted) if sizes[sha] <= MAX_FILE_BYTES]
        self._bytes += sum(sizes[sha] for sha in small)
        if self._bytes > MAX_TOTAL_BYTES:
            self._stop(commit, "la rama trae demasiado contenido para comprobarlo")
            return
        blobs = _blobs(self._outbox, small)
        for change, shown in changes:
            new = blobs.get(change.new_sha)
            if new is None:
                self._block(commit, f"{shown}: pasa de {MAX_FILE_BYTES} bytes")
                continue
            if change.new_mode == _SYMLINK and _escapes(change.path, new):
                self._block(commit, f"{shown}: es un enlace que sale del repositorio")
            if not _is_text(new):
                self._block(commit, f"{shown}: es binario y no se puede comprobar")
            old = (
                b"" if change.old_mode in (_ABSENT, _SUBMODULE) else blobs.get(change.old_sha, b"")
            )
            # Lo que ya estaba en la versión anterior no lo añade este commit.
            if self._scanner.found(new) and not self._scanner.found(old):
                self._block(commit, f"{shown}: lleva un secreto")
            elif has_credential(_added(old, new)):
                self._block(commit, f"{shown}: lleva algo con forma de credencial")


def _git_ok(outbox: Path, *args: str, stdin: bytes = b"") -> bytes:
    result = run_git(outbox, *args, stdin=stdin)
    if result.code != 0:
        raise AnalystError(f"git {args[0]} falló al comprobar la rama")
    return result.out


def _parse_raw(raw: bytes) -> list[_Change]:
    """`:modo modo sha sha estado\\0ruta\\0`, repetido."""
    fields = raw.split(b"\0")[:-1]
    if len(fields) % 2:
        raise AnalystError("git devolvió un diff ilegible")
    changes: list[_Change] = []
    for meta, path in zip(fields[::2], fields[1::2], strict=True):
        parts = meta.decode("ascii", errors="replace").lstrip(":").split(" ")
        if len(parts) != 5:
            raise AnalystError("git devolvió un diff ilegible")
        changes.append(_Change(parts[0], parts[1], parts[2], parts[3], path))
    return changes


def _sizes(outbox: Path, shas: Sequence[str]) -> dict[str, int]:
    if not shas:
        return {}
    out = _git_ok(
        outbox, "cat-file", "--batch-check", stdin="".join(f"{s}\n" for s in shas).encode()
    )
    sizes: dict[str, int] = {}
    for line in out.decode("ascii", errors="replace").splitlines():
        sha, kind, *rest = line.split(" ")
        if kind != "blob" or len(rest) != 1:
            raise AnalystError("la rama nombra un objeto que no es un fichero")
        sizes[sha] = int(rest[0])
    return sizes


def _blobs(outbox: Path, shas: Sequence[str]) -> dict[str, bytes]:
    if not shas:
        return {}
    out = _git_ok(outbox, "cat-file", "--batch", stdin="".join(f"{s}\n" for s in shas).encode())
    blobs: dict[str, bytes] = {}
    cursor = 0
    for sha in shas:
        end = out.index(b"\n", cursor)
        size = int(out[cursor:end].split(b" ")[2])
        blobs[sha] = out[end + 1 : end + 1 + size]
        cursor = end + 1 + size + 1
    return blobs


def _added(old: bytes, new: bytes) -> bytes:
    """Las líneas de `new` que no estaban en `old`."""
    known = set(old.splitlines())
    return b"\n".join(line for line in new.splitlines() if line not in known)


def _is_text(data: bytes) -> bool:
    if b"\0" in data:
        return False
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return True


def _escapes(path: bytes, target: bytes) -> bool:
    """Si un enlace apunta fuera del repo o dentro de `.git`.

    Un `..` solo vale al principio: después de un nombre, ese nombre puede ser otro
    enlace y la cuenta de carpetas ya no es la del texto.
    """
    link = target.decode("utf-8", errors="surrogateescape")
    if not link or link.startswith("/") or "\0" in link:
        return True
    parts = [part for part in link.split("/") if part not in ("", ".")]
    ups = 0
    while ups < len(parts) and parts[ups] == "..":
        ups += 1
    rest = parts[ups:]
    folder = PurePosixPath(path.decode("utf-8", errors="surrogateescape")).parent
    return ".." in rest or ups > len(folder.parts) or ".git" in (p.casefold() for p in rest)


def _shown(path: str) -> str:
    """La ruta como se puede guardar y enseñar: sin bytes sueltos ni control."""
    text = path.encode("utf-8", errors="surrogateescape").decode("utf-8", errors="backslashreplace")
    return _CONTROL.sub(lambda match: f"\\u{ord(match.group()):04x}", text)


def _capped(reasons: tuple[str, ...]) -> tuple[str, ...]:
    if len(reasons) <= MAX_REASONS:
        return reasons
    return (*reasons[:MAX_REASONS], f"y {len(reasons) - MAX_REASONS} motivos más")


def _copy_regular(source: Path, target: Path) -> None:
    """Copia un fichero corriente de Claude. Un enlace haría leer a root otra cosa."""
    try:
        fd = os.open(source, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError as exc:
        raise AnalystError("no se pudo abrir el bundle de la rama") from exc
    with os.fdopen(fd, "rb") as handle:
        info = os.fstat(handle.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise AnalystError("el bundle de la rama no es un fichero corriente")
        if info.st_size > MAX_BUNDLE_BYTES:
            raise AnalystError(f"el bundle de la rama pasa de {MAX_BUNDLE_BYTES} bytes")
        with target.open("xb") as copy:
            shutil.copyfileobj(handle, copy)
    # Pudo crecer mientras se copiaba.
    if target.stat().st_size > MAX_BUNDLE_BYTES:
        raise AnalystError(f"el bundle de la rama pasa de {MAX_BUNDLE_BYTES} bytes")
