"""Dónde vive cada cosa en el volumen del analista (090).

    <raíz>/espejo.git         copia bare de GitHub; de root
    <raíz>/salida.git         bare de root desde la que se sube la rama
    <raíz>/claude/            de Claude: su HOME, su configuración y sus cachés
    <raíz>/clon/              el clon de trabajo; de Claude
    <raíz>/entrada/<sesión>/  mediciones exportadas; de root, legibles por Claude
    <raíz>/entrega/<sesión>/  lo que Claude deja: `resultado.json`, `informe.md`

**Nadie con privilegios ejecuta git dentro de `clon/`**: sus hooks y su `.git/config`
son de Claude y correrían con el token a mano. Se usa `run_as_claude`, y la rama sale
en un *bundle*. Tampoco se sigue un enlace de `entrega/`: `read_delivery` lo rechaza.
"""

from __future__ import annotations

import os
import pwd
import stat
import subprocess
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from agent_review.analyst.model import AnalystError

# El usuario sin privilegios de la imagen `analista`.
CLAUDE_USER = "claude"
RESULT_FILE = "resultado.json"
REPORT_FILE = "informe.md"
DELIVERY_MAX_BYTES = 200_000


@dataclass(frozen=True)
class Layout:
    root: Path

    @property
    def mirror(self) -> Path:
        return self.root / "espejo.git"

    @property
    def outbox(self) -> Path:
        return self.root / "salida.git"

    @property
    def claude_home(self) -> Path:
        return self.root / "claude"

    @property
    def clone(self) -> Path:
        return self.root / "clon"

    def inputs(self, session_id: str) -> Path:
        return self.root / "entrada" / session_id

    def delivery(self, session_id: str) -> Path:
        return self.root / "entrega" / session_id


def demote(user: str = CLAUDE_USER) -> Callable[[], None] | None:
    """Baja a `user` antes de `execve`. `None` si este proceso no es root (tests)."""
    if os.geteuid() != 0:
        return None
    try:
        entry = pwd.getpwnam(user)
    except KeyError as exc:
        raise AnalystError(f"el usuario {user!r} no existe: Claude correría como root") from exc

    def _drop() -> None:
        os.setgroups([entry.pw_gid])
        os.setgid(entry.pw_gid)
        os.setuid(entry.pw_uid)

    return _drop


def give_to_claude(path: Path, user: str = CLAUDE_USER) -> None:
    """Cede un directorio (sin recorrerlo). No hace nada si el proceso no es root."""
    if os.geteuid() != 0:
        return
    entry = pwd.getpwnam(user)
    os.chown(path, entry.pw_uid, entry.pw_gid, follow_symlinks=False)


def claude_base_env(layout: Layout) -> dict[str, str]:
    """Entorno mínimo de lo que corre como Claude. Lista cerrada: nada se hereda."""
    home = layout.claude_home
    return {
        "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
        "HOME": str(home),
        "TMPDIR": str(home / "tmp"),
        "LANG": "C.UTF-8",
    }


def run_as_claude(
    argv: Sequence[str],
    *,
    layout: Layout,
    cwd: Path,
    timeout_s: float,
    env: Mapping[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    """Una orden corta como Claude, sin nada del entorno de este proceso."""
    return subprocess.run(
        list(argv),
        cwd=cwd,
        env={**claude_base_env(layout), **(env or {})},
        capture_output=True,
        text=True,
        errors="replace",
        timeout=timeout_s,
        check=False,
        preexec_fn=demote(),
    )


def read_delivery(directory: Path, name: str) -> str | None:
    """Un fichero de la entrega. `None` si falta; lanza si no es un fichero corriente.

    El directorio es de Claude y este proceso es root: seguir un enlace publicaría en
    el PR cualquier fichero del contenedor.
    """
    try:
        folder = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise AnalystError("la carpeta de entrega no es un directorio") from exc
    try:
        try:
            fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=folder)
        except FileNotFoundError:
            return None
        except OSError as exc:
            raise AnalystError(f"{name} no es un fichero corriente") from exc
        with os.fdopen(fd, "rb") as handle:
            info = os.fstat(handle.fileno())
            # Un enlace duro a un fichero ajeno también es «corriente».
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise AnalystError(f"{name} no es un fichero corriente")
            data = handle.read(DELIVERY_MAX_BYTES + 1)
    finally:
        os.close(folder)
    if len(data) > DELIVERY_MAX_BYTES:
        raise AnalystError(f"{name} pasa de {DELIVERY_MAX_BYTES} bytes")
    return data.decode("utf-8", errors="replace")
