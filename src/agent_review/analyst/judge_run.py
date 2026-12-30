"""Lanza al hijo del `juez` y prepara lo único que puede ver (090 AN14).

Tres reglas:

- **El caso va sin etiquetas.** Se copia por lista cerrada: el diff, los árboles y la
  cabecera de `labels.yaml`. Ni etiquetas, ni grabaciones, ni `source`.
- **El código sale de git, no de un clon.** `git archive` desde `salida.git`, que es de
  root. Lo que se extrae es de root y el hijo solo lo lee.
- **No se guarda nada de lo que dice.** Su stderr va a la basura y de su salida solo se
  aceptan hallazgos que casan con el esquema.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import signal
import subprocess
import sys
import tarfile
import tempfile
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from agent_review.analyst.guard import run_git
from agent_review.analyst.layout import demote
from agent_review.analyst.model import AnalystError, SessionCancelled
from agent_review.analyst.ports import GatewayGrant
from agent_review.domain.models import Finding

# El usuario sin privilegios de la imagen `juez`.
JUDGE_USER = "juez"
CHILD_FILE = Path("src/agent_review/analyst/judge_child.py")
# Lo que el grafo lee en ejecución, además del paquete.
GRAPH_PATHS = ("src", "contracts", "image/claude/skills/ce-code-review/references")
HARNESS_PATHS = (*GRAPH_PATHS, "tests/eval")
_OUTPUT_BYTES = 4_000_000
_MAX_FINDINGS = 500
# Cabecera del caso que necesita `harness.load_case`. Lista cerrada: lo demás no se copia.
_CASE_FIELDS = (
    "case",
    "repo",
    "pr_id",
    "base_sha",
    "head_sha",
    "captured_at",
    "size",
    "scope",
    "pr",
)
CODES = {
    "lotes": "el grafo dejó lotes sin revisar",
    "modelo": "el modelo no respondió",
    "grafo": "el grafo no terminó",
    "tiempo": "el grafo pasó de su tiempo",
    "salida": "el grafo devolvió algo ilegible",
}


class ChildFailed(Exception):
    """Una pasada que no es una medida. El motivo sale de `CODES`, nunca del hijo."""

    def __init__(self, code: str) -> None:
        self.code = code if code in CODES else "grafo"
        super().__init__(CODES[self.code])


def export_tree(outbox: Path, sha: str, paths: tuple[str, ...], target: Path) -> Path:
    """Los ficheros de un commit, sin git dentro y sin un solo enlace."""
    listed = run_git(outbox, "ls-tree", "-d", "--name-only", sha, *paths)
    if listed.code != 0:
        raise AnalystError("no se pudo leer el commit que hay que juzgar")
    present = listed.out.decode("utf-8", errors="replace").split("\n")
    wanted = [path for path in paths if path in present]
    archived = run_git(outbox, "archive", "--format=tar", sha, "--", *wanted)
    if archived.code != 0:
        raise AnalystError("no se pudo extraer el commit que hay que juzgar")
    target.mkdir()
    with tarfile.open(fileobj=io.BytesIO(archived.out)) as tar:
        for member in tar.getmembers():
            if not (member.isfile() or member.isdir()):
                raise AnalystError("el commit trae un enlace en el código que se mide")
        tar.extractall(target, filter="data")
    # Las respuestas de los casos vistos no hacen falta para correr el grafo.
    shutil.rmtree(target / "tests" / "eval" / "gold", ignore_errors=True)
    _readable(target)
    return target


def strip_case(source: Path, target: Path) -> Path:
    """Copia un caso sin nada que diga qué hay que encontrar."""
    labels = yaml.safe_load((source / "labels.yaml").read_text(encoding="utf-8"))
    if not isinstance(labels, dict):
        raise AnalystError("un caso trae un labels.yaml ilegible")
    target.mkdir()
    header = {name: labels[name] for name in _CASE_FIELDS if name in labels}
    text = yaml.safe_dump(header, allow_unicode=True, sort_keys=False)
    (target / "labels.yaml").write_text(text, encoding="utf-8")
    shutil.copyfile(source / "diff.patch", target / "diff.patch")
    fixtures = source / "fixtures"
    if fixtures.is_dir():
        shutil.copytree(fixtures, target / "fixtures")
    _readable(target)
    return target


def _readable(root: Path) -> None:
    """El hijo es otro usuario: lee todo y no escribe nada."""
    for folder, _dirs, files in os.walk(root):
        os.chmod(folder, 0o755)
        for name in files:
            os.chmod(os.path.join(folder, name), 0o644)


def child_env(*, tree: Path, harness: Path, scratch: Path, grant: GatewayGrant) -> dict[str, str]:
    """El entorno del hijo, entero. Ni la base, ni un token, ni la clave del proveedor."""
    return {
        "PATH": "/usr/local/bin:/usr/bin:/bin",
        "HOME": str(scratch),
        "TMPDIR": str(scratch),
        "LANG": "C.UTF-8",
        "PYTHONPATH": f"{tree / 'src'}{os.pathsep}{harness / 'tests' / 'eval'}",
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONNOUSERSITE": "1",
        "LLM_GATEWAY_URL": grant.base_url,
        "LLM_API_KEY": grant.key,
    }


class SubprocessChild:
    """Una pasada en un proceso aparte. `argv_prefix` es inyectable para los tests."""

    def __init__(
        self,
        work: Path,
        *,
        timeout_s: float = 2700.0,
        poll_s: float = 0.5,
        python: str = sys.executable,
    ) -> None:
        self._work = work
        self._timeout = timeout_s
        self._poll = poll_s
        self._python = python

    def run(
        self,
        *,
        tree: Path,
        harness: Path,
        case: Path,
        candidate: Mapping[str, Any] | None,
        grant: GatewayGrant,
        stop: Callable[[], bool],
    ) -> list[Finding]:
        scratch = Path(tempfile.mkdtemp(prefix="pasada-", dir=self._work))
        drop = demote(JUDGE_USER)
        if drop is not None:
            _give(scratch)
        job = json.dumps({"case": str(case), "candidate": candidate})
        try:
            raw = self._supervise(
                [self._python, "-P", str(harness / CHILD_FILE)],
                child_env(tree=tree, harness=harness, scratch=scratch, grant=grant),
                scratch,
                job,
                stop,
            )
        finally:
            _remove(scratch)
        return parse_answer(raw)

    def _supervise(
        self,
        argv: list[str],
        env: dict[str, str],
        cwd: Path,
        job: str,
        stop: Callable[[], bool],
    ) -> bytes:
        # A fichero y no a una tubería: un hijo que escribe de más no bloquea a nadie.
        with tempfile.TemporaryFile() as source, tempfile.TemporaryFile() as sink:
            source.write(job.encode("utf-8"))
            source.seek(0)
            process = subprocess.Popen(
                argv,
                # Desde `/`: la carpeta es del hijo y este root no se salta sus permisos.
                cwd="/",
                env={**env, "PWD": str(cwd)},
                stdin=source,
                stdout=sink,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
                preexec_fn=demote(JUDGE_USER),
            )
            deadline = time.monotonic() + self._timeout
            try:
                while process.poll() is None:
                    if stop():
                        raise SessionCancelled()
                    if time.monotonic() >= deadline:
                        raise ChildFailed("tiempo")
                    if os.fstat(sink.fileno()).st_size > _OUTPUT_BYTES:
                        raise ChildFailed("salida")
                    time.sleep(self._poll)
            finally:
                # También al acabar bien: pudo dejar algo corriendo en su grupo.
                with contextlib.suppress(ProcessLookupError, PermissionError):
                    os.killpg(process.pid, signal.SIGKILL)
                process.wait()
            sink.seek(0)
            return sink.read(_OUTPUT_BYTES + 1)


def parse_answer(raw: bytes) -> list[Finding]:
    """Los hallazgos del hijo. Lo que no casa con el esquema no se interpreta."""
    if len(raw) > _OUTPUT_BYTES:
        raise ChildFailed("salida")
    try:
        data = json.loads(raw)
    except (ValueError, RecursionError):
        raise ChildFailed("grafo" if not raw.strip() else "salida") from None
    if not isinstance(data, dict):
        raise ChildFailed("salida")
    if data.get("ok") is not True:
        raise ChildFailed(str(data.get("code") or "grafo"))
    items = data.get("published")
    if not isinstance(items, list) or len(items) > _MAX_FINDINGS:
        raise ChildFailed("salida")
    try:
        return [Finding.model_validate(item) for item in items]
    except ValidationError:
        raise ChildFailed("salida") from None


def _give(path: Path) -> None:
    import pwd

    entry = pwd.getpwnam(JUDGE_USER)
    os.chown(path, entry.pw_uid, entry.pw_gid, follow_symlinks=False)


def _remove(path: Path) -> None:
    """La carpeta es del hijo: la vacía él. Root, sin privilegios para saltarse sus
    permisos, solo quita el directorio."""
    if os.geteuid() != 0:
        shutil.rmtree(path, ignore_errors=True)
        return
    subprocess.run(
        ["rm", "-rf", "--", str(path)],
        cwd="/",
        env={"PATH": "/usr/bin:/bin"},
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
        preexec_fn=demote(JUDGE_USER),
    )
    with contextlib.suppress(OSError):
        path.rmdir()
