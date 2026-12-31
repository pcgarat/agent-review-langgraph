"""El clon de trabajo del analista (090 AN6): `main` recién traído y la rama de la sesión.

Este proceso es root y tiene secretos en memoria. El clon es de Claude, con sus hooks y
su `.git/config`, y lo que haya escrito ahí se ejecutaría con quien corriera git dentro.
De ahí el reparto:

- En el **espejo**, que es de root, corre git como root. Claude no lo lee.
- En el **clon** solo corre git como Claude (`run_as_claude`).
- Entre los dos viaja un *bundle*, un fichero corriente. Así Claude no necesita permiso
  de lectura en el espejo ni un `safe.directory`, y el clon no comparte objetos con él.

Los directorios que cuelgan de la raíz los crea root dentro de carpetas de root: Claude
manda dentro de los suyos, pero no puede cambiarlos por un enlace.

El contenedor corre sin `DAC_OVERRIDE`: este root no lee ni borra lo ajeno si sus permisos
no le dejan. Por eso el árbol de Claude se recorre siempre como Claude, y la entrega nace
legible.
"""

from __future__ import annotations

import os
import re
import secrets
import shutil
import stat
import subprocess
from pathlib import Path

from agent_review.analyst.exports import SESSIONS_KEEP, build_inputs
from agent_review.analyst.judge_run import HARNESS_PATHS
from agent_review.analyst.layout import CLAUDE_USER, Layout, demote, give_to, run_as_claude
from agent_review.analyst.model import SESSION_ID, AnalystError, AnalystSession, branch_of
from agent_review.analyst.ports import AnalystStore, Prepared
from agent_review.eval_runs import EvalRunStore

# Los casos vistos: los únicos de los que se exportan cifras.
GOLD_DIR = "tests/eval/gold/"
BUNDLE_FILE = "rama.bundle"
# El repo entero cabe en diez megas. Una rama mayor lleva algo que no debe.
BUNDLE_MAX_BYTES = 50_000_000
# `.invalid` no existe por norma (RFC 2606): los commits no llevan el correo de nadie.
AUTHOR_NAME = "Analista"
AUTHOR_EMAIL = "analista@agent-review.invalid"

_SHA = re.compile(r"[0-9a-f]{40}")
# El usuario de una URL HTTP puede ser un token.
_URL_CREDENTIALS = re.compile(r"(?i)\b(https?)://[^/\s]+@")
_FETCH_TIMEOUT_S = 600.0
_GIT_TIMEOUT_S = 180.0
# Borrar el entorno de una sesión anterior son decenas de miles de ficheros.
_REMOVE_TIMEOUT_S = 300.0


class GitWorkspace:
    """`Workspace` con git de verdad. `url` vacía: el repo público en GitHub, sin token."""

    def __init__(
        self,
        layout: Layout,
        *,
        repo: str,
        runs: EvalRunStore,
        sessions: AnalystStore,
        base_branch: str = "main",
        url: str = "",
    ) -> None:
        # Absoluta: las órdenes corren con otro directorio de trabajo.
        self._layout = Layout(layout.root.absolute())
        self._url = url or f"https://github.com/{repo}.git"
        self._runs = runs
        self._sessions = sessions
        self._base = base_branch

    def prepare(self, session: AnalystSession) -> Prepared:
        if SESSION_ID.fullmatch(session.id) is None:
            raise AnalystError("identificador de sesión no válido")
        # Falla aquí, y con su motivo, si la imagen no trae el usuario de Claude.
        demote()
        layout = self._layout
        layout.root.mkdir(parents=True, exist_ok=True)
        _own_dir(layout.root)
        base_sha = self._refresh_mirror()
        inputs = self._fresh_inputs(session, base_sha)
        self._prepare_home()
        delivery = self._fresh_delivery(session.id)
        branch = branch_of(session.id)
        self._fresh_clone(inputs, branch, base_sha)
        return Prepared(
            clone=layout.clone,
            inputs=inputs,
            delivery=delivery,
            branch=branch,
            base_sha=base_sha,
        )

    def bundle(self, prepared: Prepared) -> Path | None:
        ref = f"refs/heads/{prepared.branch}"
        # Lo que contesta este git lo decide Claude: solo sirve para saber si hay algo que
        # recoger. Quien juzga el *bundle* es el `guard`, en un repo de root.
        head = self._claude_git(
            "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}", check=False
        )
        if head.returncode != 0:
            raise AnalystError(f"la rama {prepared.branch} no está en el clon")
        count = self._claude_git("rev-list", "--count", f"{prepared.base_sha}..{ref}")
        if count.stdout.strip() == "0":
            return None
        # Un nombre que Claude no conoce: no puede dejar puesto algo en su lugar.
        name = f".rama-{secrets.token_hex(8)}.bundle"
        self._claude_git(
            "bundle",
            "create",
            "--quiet",
            str(prepared.delivery / name),
            f"{prepared.base_sha}..{ref}",
        )
        target = prepared.inputs / BUNDLE_FILE
        path = str(prepared.delivery / name)
        # Claude pudo cerrar la carpeta, y este root no se salta los permisos.
        self._claude(["chmod", "a+rX", "--", str(prepared.delivery), path])
        try:
            _collect(prepared.delivery, name, target)
        finally:
            self._claude(["rm", "-f", "--", path], check=False)
        return target

    def moved(self, base_sha: str) -> bool:
        if _SHA.fullmatch(base_sha) is None:
            raise AnalystError("la sesión no dice de qué commit partió")
        now = self._refresh_mirror()
        # Un cambio en los documentos no invalida la medida.
        return bool(self._root_git("diff", "--name-only", base_sha, now, "--", *HARNESS_PATHS))

    # --- Espejo: de root, corre como root ---------------------------------------------

    def _refresh_mirror(self) -> str:
        mirror = self._layout.mirror
        mirror.mkdir(mode=0o700, exist_ok=True)
        _own_dir(mirror, mode=0o700)
        self._root_git("init", "--quiet", "--bare", "--template=")
        self._root_git(
            "fetch",
            "--quiet",
            "--no-tags",
            self._url,
            f"+refs/heads/{self._base}:refs/heads/{self._base}",
            timeout_s=_FETCH_TIMEOUT_S,
        )
        sha = self._root_git("rev-parse", "--verify", f"refs/heads/{self._base}^{{commit}}")
        if _SHA.fullmatch(sha) is None:
            raise AnalystError(f"no se pudo leer {self._base} en el espejo")
        return sha

    def _seen_cases(self, base_sha: str) -> frozenset[str]:
        listed = self._root_git("ls-tree", "-d", "-z", "--name-only", base_sha, GOLD_DIR)
        return frozenset(Path(item).name for item in listed.split("\0") if item)

    def _root_git(self, *args: str, timeout_s: float = _GIT_TIMEOUT_S) -> str:
        """Git en el espejo, que solo escribe root. Entorno cerrado: ni un secreto."""
        try:
            done = subprocess.run(
                # El mantenimiento, en primer plano: nada queda corriendo entre sesiones.
                ["git", "-c", "gc.autoDetach=false", "-c", "maintenance.autoDetach=false", *args],
                cwd=self._layout.mirror,
                env={
                    "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
                    "HOME": str(self._layout.mirror),
                    "LANG": "C.UTF-8",
                    "GIT_CONFIG_NOSYSTEM": "1",
                    "GIT_CONFIG_GLOBAL": os.devnull,
                    "GIT_TERMINAL_PROMPT": "0",
                },
                capture_output=True,
                text=True,
                errors="replace",
                timeout=timeout_s,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise AnalystError(_failure(f"git {args[0]} en el espejo", exc)) from exc
        if done.returncode != 0:
            raise AnalystError(_failure(f"git {args[0]} en el espejo", done.stderr))
        return done.stdout.strip()

    # --- Carpetas de la sesión --------------------------------------------------------

    def _fresh_inputs(self, session: AnalystSession, base_sha: str) -> Path:
        """Las mediciones: de root, que Claude lee y no cambia."""
        files = build_inputs(
            session,
            base_sha=base_sha,
            seen_cases=self._seen_cases(base_sha),
            runs=self._runs,
            sessions=self._sessions.list_sessions(limit=SESSIONS_KEEP * 2),
        )
        inputs = self._fresh_child(self._layout.inputs(session.id))
        for name, content in files.items():
            path = inputs / name
            path.write_text(content, encoding="utf-8")
            path.chmod(0o444)
        return inputs

    def _fresh_delivery(self, session_id: str) -> Path:
        # Legible por todos: root recoge de aquí lo que Claude deja.
        delivery = self._fresh_child(self._layout.delivery(session_id))
        give_to(delivery, CLAUDE_USER)
        return delivery

    def _fresh_child(self, path: Path) -> Path:
        """`path` vacío, en una carpeta de root sin nada de otras sesiones.

        Hay una sesión a la vez (D12) y lo que importa de las pasadas está en Postgres.
        """
        path.parent.mkdir(exist_ok=True)
        _own_dir(path.parent)
        for old in list(path.parent.iterdir()):
            self._remove(old)
        path.mkdir()
        _own_dir(path)
        return path

    def _prepare_home(self) -> None:
        """El HOME de Claude sigue entre sesiones, con sus cachés (también las de `uv` y
        `npm`: reinstalar es rápido sin heredar un entorno). Su git no."""
        home = self._layout.claude_home
        home.mkdir(mode=0o700, exist_ok=True)
        if not stat.S_ISDIR(home.lstat().st_mode):
            raise AnalystError(f"{home.name} no es un directorio")
        give_to(home, CLAUDE_USER)
        # Todo como Claude: `.config` puede ser un enlace suyo, y root lo seguiría. El
        # modo también: root no es el dueño y aquí no tiene con qué saltárselo.
        self._claude(["chmod", "700", "--", str(home)])
        stale = [str(home / name) for name in (".gitconfig", ".config/git", "tmp")]
        remove = ["rm", "-rf", "--", *stale]
        if self._claude(remove, timeout_s=_REMOVE_TIMEOUT_S, check=False).returncode != 0:
            # Un directorio sin permisos no se deja vaciar: los tests del repo los dejan.
            closed = [str(home / ".config"), str(home / "tmp")]
            self._claude(
                ["chmod", "-R", "u+rwX", "--", *closed], timeout_s=_REMOVE_TIMEOUT_S, check=False
            )
            self._claude(remove, timeout_s=_REMOVE_TIMEOUT_S)
        self._claude(["mkdir", "-m", "700", "--", str(home / "tmp")])

    def _remove(self, path: Path) -> None:
        """Borra lo que dejó otra sesión. `path` cuelga de una carpeta de root.

        El árbol de Claude lo vacía Claude: root no entra en él, así que un enlace puesto
        a mitad del borrado no lo lleva a ninguna parte. Root solo quita el directorio, ya
        vacío, con `rmdir`.
        """
        try:
            info = path.lstat()
        except FileNotFoundError:
            return
        try:
            if not stat.S_ISDIR(info.st_mode):
                path.unlink()
            elif info.st_uid == os.geteuid():
                shutil.rmtree(path)
            else:
                self._empty_as_claude(path)
                path.rmdir()
        except OSError as exc:
            raise AnalystError(f"no se pudo borrar {path.name} de la sesión anterior") from exc

    def _empty_as_claude(self, path: Path) -> None:
        # `rm` sale siempre con error: no puede quitar `path`, que cuelga de root.
        remove = ["rm", "-rf", "--", str(path)]
        self._claude(remove, timeout_s=_REMOVE_TIMEOUT_S, check=False)
        left = self._claude(["ls", "-A", "--", str(path)], check=False)
        if left.returncode == 0 and not left.stdout:
            return
        # Un directorio sin permisos (los hay en cachés y en tests) no se deja vaciar.
        self._claude(
            ["chmod", "-R", "u+rwX", "--", str(path)], timeout_s=_REMOVE_TIMEOUT_S, check=False
        )
        self._claude(remove, timeout_s=_REMOVE_TIMEOUT_S, check=False)

    # --- Clon: de Claude, corre como Claude -------------------------------------------

    def _fresh_clone(self, inputs: Path, branch: str, base_sha: str) -> None:
        clone = self._layout.clone
        self._remove(clone)
        clone.mkdir()
        # Todos pueden entrar: quien lanza a Claude cambia de directorio antes que de usuario.
        _own_dir(clone)
        give_to(clone, CLAUDE_USER)
        source = inputs / "main.bundle"
        try:
            self._root_git("bundle", "create", "--quiet", str(source), f"refs/heads/{self._base}")
            source.chmod(0o444)
            # Sin plantilla: ni un hook que no venga del repo.
            self._claude_git("init", "--quiet", "--template=", f"--initial-branch={branch}")
            self._claude_git(
                "fetch",
                "--quiet",
                "--no-tags",
                str(source),
                f"refs/heads/{self._base}:refs/heads/{self._base}",
            )
        finally:
            source.unlink(missing_ok=True)
        # No hay remoto: `git push` no tiene adónde ir. La rama la sube el servicio.
        self._claude_git("config", "user.name", AUTHOR_NAME)
        self._claude_git("config", "user.email", AUTHOR_EMAIL)
        self._claude_git("reset", "--quiet", "--hard", base_sha)

    def _claude_git(self, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
        # Con `-C` entra Claude en el clon, no este proceso.
        argv = ["git", "-C", str(self._layout.clone), *args]
        return self._claude(argv, what=f"git {args[0]}", check=check)

    def _claude(
        self,
        argv: list[str],
        *,
        what: str = "",
        timeout_s: float = _GIT_TIMEOUT_S,
        check: bool = True,
    ) -> subprocess.CompletedProcess[str]:
        what = f"{what or argv[0]} como Claude"
        try:
            done = run_as_claude(
                argv,
                layout=self._layout,
                cwd=self._layout.root,
                timeout_s=timeout_s,
                env={"GIT_CONFIG_GLOBAL": os.devnull, "GIT_TERMINAL_PROMPT": "0"},
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise AnalystError(_failure(what, exc)) from exc
        if check and done.returncode != 0:
            raise AnalystError(_failure(what, done.stderr))
        return done


def _own_dir(path: Path, *, mode: int = 0o755) -> None:
    """Comprueba que es un directorio de este proceso y le fija el modo.

    Si la carpeta fuera de Claude, podría cambiar lo que cuelga de ella por un enlace.
    """
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid():
        raise AnalystError(f"{path.name} no es un directorio de este proceso")
    path.chmod(mode)


def _collect(directory: Path, name: str, target: Path) -> None:
    """Copia el *bundle* que dejó Claude a un fichero que solo lee root.

    Se copia, en vez de usarlo donde está, para que no cambie entre la comprobación y la
    subida. Mismas reglas que `read_delivery`: ni enlaces ni ficheros especiales.
    """
    try:
        folder = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except OSError as exc:
        raise AnalystError("la carpeta de entrega no es un directorio") from exc
    try:
        try:
            fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=folder)
        except OSError as exc:
            raise AnalystError("la rama no se pudo recoger del clon") from exc
        info = os.fstat(fd)
        # Un enlace duro a un fichero ajeno también es «corriente».
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            os.close(fd)
            raise AnalystError("la rama no se entregó en un fichero corriente")
        with os.fdopen(fd, "rb") as source:
            target.unlink(missing_ok=True)
            out = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(out, "wb") as sink:
                left = BUNDLE_MAX_BYTES + 1
                while left > 0 and (chunk := source.read(min(left, 1 << 20))):
                    sink.write(chunk)
                    left -= len(chunk)
        if left <= 0:
            target.unlink()
            raise AnalystError(f"la rama pasa de {BUNDLE_MAX_BYTES} bytes")
    finally:
        os.close(folder)


def _failure(what: str, detail: object) -> str:
    if isinstance(detail, subprocess.TimeoutExpired):
        return f"{what}: no terminó en {detail.timeout:.0f} s"
    text = _URL_CREDENTIALS.sub(r"\1://", str(detail)).strip()
    return f"{what} falló: {text[-300:]}" if text else f"{what} falló"
