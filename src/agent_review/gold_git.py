"""Commit de una grabación oficial y push de la rama (089, ADR-0082).

Lo ejecuta `stack-status`, el único proceso que ve el repo. Solo acepta
`tests/eval/gold/<caso>/recorded*.json`. El push no usa `--force`.

`stack-status` corre como root sin capacidad de escribir en ficheros ajenos: git
se ejecuta con el UID y el GID del dueño del repositorio (:func:`_owner`). Así
`.git` no acaba con objetos de root y el agente SSH acepta la conexión.
"""

from __future__ import annotations

import contextlib
import os
import re
import signal
import stat
import subprocess
import tempfile
from pathlib import Path

_CASE = r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}"
_RECORDING = r"recorded[A-Za-z0-9._-]*\.json"
RECORDING_PATH = re.compile(rf"^tests/eval/gold/{_CASE}/{_RECORDING}$")
_COMMIT_TIMEOUT_S = 60
_PUSH_TIMEOUT_S = 60
_GIT_TIMEOUT_S = 15
# Lo que se espera tras SIGTERM: git borra ahí su `index.lock`.
_STOP_GRACE_S = 5
# Un `git@` de SSH no es un secreto; el usuario de una URL HTTP puede ser un token.
_URL_CREDENTIALS = re.compile(r"(?i)\b(https?|ftps?)://[^/\s]+@")


class GoldGitError(Exception):
    """No se puede commitear o subir. El mensaje es para la persona."""

    def __init__(self, message: str, *, status_code: int = 409) -> None:
        super().__init__(message)
        self.status_code = status_code


def repo_root() -> Path:
    raw = os.environ.get("STACK_COMPOSE_DIR", "").strip()
    if raw == "":
        raise GoldGitError("falta el directorio del repositorio", status_code=503)
    root = Path(raw)
    if not root.is_dir():
        raise GoldGitError("no está el repositorio", status_code=503)
    return root


def recording_relpath(case_name: str, recording_name: str) -> str:
    path = f"tests/eval/gold/{case_name}/{recording_name}"
    if RECORDING_PATH.fullmatch(path) is None:
        raise GoldGitError("esa ruta no es una grabación del gold set", status_code=400)
    return path


def commit_ready(root: Path | None = None) -> dict[str, object]:
    """Si ahora se puede hacer el commit de una grabación."""
    try:
        base = root or repo_root()
        _require_repo(base)
        _require_identity(base)
        _require_clean_state(base)
        branch = _branch(base)
        _require_signing(base)
    except GoldGitError as exc:
        return {"ready": False, "reason": str(exc), "branch": ""}
    return {"ready": True, "reason": "", "branch": branch}


def repo_code_digest(root: Path | None = None) -> str:
    """La huella del código y de los prompts de la rama (093 D4).

    `web` calcula la suya con lo que lleva su imagen; si no coinciden, va
    atrasado y una medida hecha allí no es la de la rama. Solo lee ficheros: no
    llama a git, así que vale también con un merge a medias. Si falta algo o no
    se puede leer, vacío: «no se sabe» y no se compara.
    """
    from agent_review.eval_runs import measure_digest

    base = root or repo_root()
    source = base / "src" / "agent_review"
    references = base / "image" / "claude" / "skills" / "ce-code-review" / "references"
    if not source.is_dir() or not references.is_dir():
        return ""
    try:
        return measure_digest(source, references)
    except OSError:
        return ""


def commit_recording(
    relative: str,
    message: str,
    body: str,
    *,
    root: Path | None = None,
) -> dict[str, str]:
    """Añade solo esa grabación y la commitea. No hace push."""
    if RECORDING_PATH.fullmatch(relative) is None:
        raise GoldGitError("esa ruta no es una grabación del gold set", status_code=400)
    if not message.strip():
        raise GoldGitError("falta el mensaje del commit", status_code=400)
    base = root or repo_root()
    ready = commit_ready(base)
    if not ready["ready"]:
        raise GoldGitError(str(ready["reason"]))
    target = base / relative
    if not target.is_file():
        raise GoldGitError(f"no está el fichero {relative}")
    _git(base, "add", "--", relative)
    staged = _git(base, "diff", "--cached", "--name-only", "--", relative).stdout.strip()
    if staged == "":
        sha = _git(base, "rev-parse", "HEAD").stdout.strip()
        return {"sha": sha, "branch": _branch(base), "path": relative, "created": "false"}
    args = ["commit", "-m", message]
    if body.strip():
        args.extend(["-m", body.strip()])
    args.extend(["--", relative])
    _git(base, *args, timeout=_COMMIT_TIMEOUT_S)
    sha = _git(base, "rev-parse", "HEAD").stdout.strip()
    return {"sha": sha, "branch": _branch(base), "path": relative, "created": "true"}


def push_preview(root: Path | None = None) -> dict[str, object]:
    """Qué subiría un push de la rama actual."""
    base = root or repo_root()
    _require_repo(base)
    branch = _branch(base)
    head = _git(base, "rev-parse", "HEAD").stdout.strip()
    remote = _remote(base)
    # El destino es siempre la rama del mismo nombre en origin, que es lo que sube
    # `push_branch`. El upstream puede ser otra: `checkout -b x origin/main`.
    target = f"refs/remotes/origin/{branch}"
    known = _git(base, "rev-parse", "--verify", "--quiet", target, check=False).returncode == 0
    agent = _agent_ready()
    dirty = _git(base, "status", "--porcelain").stdout.strip() != ""
    commits: list[dict[str, str]] = []
    files: list[str] = []
    behind = 0
    ahead = 0
    reason = ""
    can_push = True
    if not agent:
        can_push = False
        reason = "no está el agente SSH: el push no puede autenticarse"
    elif remote == "":
        can_push = False
        reason = "el repositorio no tiene remoto origin"
    else:
        if known:
            counts = _git(base, "rev-list", "--left-right", "--count", f"{target}...{head}")
            left, right = counts.stdout.strip().split()
            behind, ahead = int(left), int(right)
            if behind:
                can_push = False
                reason = "la rama va por detrás del remoto: hay que ponerla al día antes de subir"
            log = _git(base, "log", "--format=%h%x09%s", f"{target}..{head}")
            diff = _git(base, "diff", "--name-only", f"{target}...{head}")
        else:
            # Rama nueva: solo sale lo que no está ya en ninguna rama de origin.
            # Sin refs de origin (remoto vacío) sale la historia entera.
            nuevos = (head, "--not", "--remotes=origin")
            log = _git(base, "log", "--format=%h%x09%s", *nuevos)
            diff = _git(base, "log", "--format=", "--name-only", "--diff-merges=combined", *nuevos)
            ahead = len([line for line in log.stdout.splitlines() if line.strip()])
        for line in log.stdout.splitlines():
            sha, _, subject = line.partition("\t")
            if sha:
                commits.append({"sha": sha, "subject": subject})
        files = sorted({line for line in diff.stdout.splitlines() if line.strip()})
        if can_push and ahead == 0 and known:
            can_push = False
            reason = "no hay commits por delante del remoto"
    return {
        "branch": branch,
        "head": head,
        "remote": remote,
        "upstream": f"origin/{branch}" if known else "",
        "commits": commits,
        "files": files,
        "ahead": ahead,
        "behind": behind,
        "dirty": dirty,
        "set_upstream": not known and remote != "",
        "agent": agent,
        "can_push": can_push,
        "reason": reason,
    }


def push_branch(branch: str, head: str, *, root: Path | None = None) -> dict[str, object]:
    """Sube a origin la rama y el commit que se confirmaron. Sin force.

    `branch` y `head` son los de la vista previa. Si el repositorio ya no está
    ahí, no sube nada: saldría algo que nadie ha visto.
    """
    preview = push_preview(root)
    if (preview["branch"], preview["head"]) != (branch, head):
        raise GoldGitError(
            "la rama ha cambiado desde el resumen: ahora es "
            f"{preview['branch']} en {str(preview['head'])[:7]}. Vuelve a abrirlo"
        )
    if not preview["can_push"]:
        raise GoldGitError(str(preview["reason"]) or "no se puede subir")
    base = root or repo_root()
    # Refspec explícito: sin él, el destino depende de `push.default`.
    refspec = f"{head}:refs/heads/{branch}"
    _git(base, "push", "--no-follow-tags", "origin", refspec, timeout=_PUSH_TIMEOUT_S)
    if not _has_upstream(base):
        # `push -u` no vale con un SHA. La rama ya está subida: si falla, da igual.
        _git(base, "branch", f"--set-upstream-to=origin/{branch}", branch, check=False)
    return {
        "branch": preview["branch"],
        "remote": preview["remote"],
        "pushed": preview["ahead"],
    }


def _require_repo(root: Path) -> None:
    try:
        inside = _git(root, "rev-parse", "--is-inside-work-tree").stdout.strip()
    except GoldGitError as exc:
        raise GoldGitError("este directorio no es un repositorio git") from exc
    if inside != "true":
        raise GoldGitError("este directorio no es un repositorio git")


def _require_identity(root: Path) -> None:
    name = _git(root, "config", "--get", "user.name", check=False).stdout.strip()
    email = _git(root, "config", "--get", "user.email", check=False).stdout.strip()
    if name == "" or email == "":
        raise GoldGitError("git no tiene user.name y user.email: no se puede commitear")


def _require_clean_state(root: Path) -> None:
    git_dir = Path(_git(root, "rev-parse", "--git-dir").stdout.strip())
    if not git_dir.is_absolute():
        git_dir = root / git_dir
    if (git_dir / "index.lock").exists():
        raise GoldGitError(
            "hay otro git en marcha, o uno que se cortó y dejó .git/index.lock: "
            "si no hay ninguno, borra ese fichero"
        )
    if (git_dir / "MERGE_HEAD").exists():
        raise GoldGitError("hay un merge a medias: termínalo antes de hacer oficial")
    if (git_dir / "rebase-merge").exists() or (git_dir / "rebase-apply").exists():
        raise GoldGitError("hay un rebase a medias: termínalo antes de hacer oficial")
    if (git_dir / "CHERRY_PICK_HEAD").exists():
        raise GoldGitError("hay un cherry-pick a medias: termínalo antes de hacer oficial")
    if (git_dir / "REVERT_HEAD").exists():
        raise GoldGitError("hay un revert a medias: termínalo antes de hacer oficial")
    if _git(root, "ls-files", "--unmerged").stdout.strip() != "":
        raise GoldGitError("hay conflictos sin resolver: resuélvelos antes de hacer oficial")


def _require_signing(root: Path) -> None:
    """Con `commit.gpgsign`, prueba a firmar: aquí puede faltar gpg o la clave.

    La prueba deja un commit suelto que `git gc` recoge.
    """
    asked = _git(root, "config", "--type=bool", "--get", "commit.gpgsign", check=False)
    if asked.stdout.strip() != "true":
        return
    try:
        _git(root, "commit-tree", "-S", "-m", "prueba de firma", "HEAD^{tree}")
    except GoldGitError as exc:
        raise GoldGitError(f"commit.gpgsign está activo y aquí no se puede firmar: {exc}") from exc


def _branch(root: Path) -> str:
    name = _git(root, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    if name == "" or name == "HEAD":
        raise GoldGitError("HEAD está separado: el commit necesita una rama")
    return name


def _remote(root: Path) -> str:
    """La URL a la que se sube, sin credenciales: el escritorio la enseña."""
    url = _git(root, "remote", "get-url", "--push", "origin", check=False).stdout.strip()
    return _redact(url)


def _redact(text: str) -> str:
    return _URL_CREDENTIALS.sub(r"\1://", text)


def _has_upstream(root: Path) -> bool:
    found = _git(root, "rev-parse", "--verify", "--quiet", "@{upstream}", check=False)
    return found.returncode == 0


def _agent_ready() -> bool:
    sock = os.environ.get("SSH_AUTH_SOCK", "").strip()
    if sock == "":
        return False
    try:
        mode = Path(sock).stat().st_mode
    except OSError:
        return False
    return stat.S_ISSOCK(mode)


def _owner(root: Path) -> tuple[int, int] | None:
    """El UID y el GID con los que corre git, o None si ya son los del proceso."""
    if os.geteuid() != 0:
        return None
    found = root.stat()
    return None if found.st_uid == 0 else (found.st_uid, found.st_gid)


def _owner_env(uid: int, gid: int) -> dict[str, str]:
    """Un usuario para ese UID: ssh se niega a arrancar si no está en `passwd`.

    La imagen no puede saber el UID del host y su raíz es de solo lectura, así que
    lo da `libnss-wrapper` desde un fichero de `/tmp`.
    """
    home = tempfile.gettempdir()
    passwd = Path(home) / "gold-git-passwd"
    group = Path(home) / "gold-git-group"
    for path, line in (
        (passwd, f"git:x:{uid}:{gid}::{home}:/bin/sh\n"),
        (group, f"git:x:{gid}:\n"),
    ):
        if not path.is_file() or path.read_text(encoding="utf-8") != line:
            path.write_text(line, encoding="utf-8")
            path.chmod(0o644)
    return {
        "HOME": home,
        "LD_PRELOAD": "libnss_wrapper.so",
        "NSS_WRAPPER_PASSWD": str(passwd),
        "NSS_WRAPPER_GROUP": str(group),
    }


def _git(
    root: Path,
    *args: str,
    timeout: float = _GIT_TIMEOUT_S,
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"
    owner = _owner(root)
    if owner is not None:
        env.update(_owner_env(*owner))
    argv = ["git", "-c", "safe.directory=*", "-C", str(root), *args]
    try:
        # Grupo propio: al parar git se paran también sus hooks y su ssh.
        process = subprocess.Popen(
            argv,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=env,
            start_new_session=True,
            user=owner[0] if owner else None,
            group=owner[1] if owner else None,
            extra_groups=[] if owner else None,
        )
    except FileNotFoundError as exc:
        raise GoldGitError("no está git en este proceso", status_code=503) from exc
    except PermissionError as exc:
        raise GoldGitError(
            "este proceso no puede ejecutar git como el dueño del repositorio", status_code=503
        ) from exc
    try:
        stdout, stderr = process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        _stop(process)
        raise GoldGitError(
            f"git {args[0]} tardó más de {timeout:g} s y se paró", status_code=504
        ) from exc
    if check and process.returncode != 0:
        detail = (stderr or stdout).strip() or f"git {' '.join(args)} falló"
        raise GoldGitError(_redact(detail))
    return subprocess.CompletedProcess(argv, process.returncode, stdout, stderr)


def _stop(process: subprocess.Popen[str]) -> None:
    """SIGTERM al grupo y, si no basta, SIGKILL: con SIGKILL git deja sus locks."""
    for sent in (signal.SIGTERM, signal.SIGKILL):
        with contextlib.suppress(ProcessLookupError):
            os.killpg(process.pid, sent)
        with contextlib.suppress(subprocess.TimeoutExpired):
            process.communicate(timeout=_STOP_GRACE_S)
            return
