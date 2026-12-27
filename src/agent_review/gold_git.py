"""Commit de una grabación oficial y push de la rama (089, ADR-0082).

Lo ejecuta `stack-status`, el único proceso que ve el repo. Solo acepta
`tests/eval/gold/<caso>/recorded*.json`. El push no usa `--force`.
"""

from __future__ import annotations

import os
import re
import stat
import subprocess
from pathlib import Path

_CASE = r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}"
_RECORDING = r"recorded[A-Za-z0-9._-]*\.json"
RECORDING_PATH = re.compile(rf"^tests/eval/gold/{_CASE}/{_RECORDING}$")
_COMMIT_TIMEOUT_S = 60
_PUSH_TIMEOUT_S = 60
_GIT_TIMEOUT_S = 15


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
    except GoldGitError as exc:
        return {"ready": False, "reason": str(exc), "branch": ""}
    return {"ready": True, "reason": "", "branch": branch}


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
    remote, upstream = _upstream(base)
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
        if upstream:
            counts = _git(base, "rev-list", "--left-right", "--count", f"{upstream}...HEAD")
            left, right = counts.stdout.strip().split()
            behind, ahead = int(left), int(right)
            if behind:
                can_push = False
                reason = "la rama va por detrás del remoto: hay que ponerla al día antes de subir"
            log = _git(base, "log", "--format=%h%x09%s", f"{upstream}..HEAD")
            diff = _git(base, "diff", "--name-only", f"{upstream}...HEAD")
        else:
            # Rama nueva: solo sale lo que no está ya en ninguna rama de origin.
            # Sin refs de origin (remoto vacío) sale la historia entera.
            nuevos = ("HEAD", "--not", "--remotes=origin")
            log = _git(base, "log", "--format=%h%x09%s", *nuevos)
            diff = _git(base, "log", "--format=", "--name-only", "--diff-merges=combined", *nuevos)
            ahead = len([line for line in log.stdout.splitlines() if line.strip()])
        for line in log.stdout.splitlines():
            sha, _, subject = line.partition("\t")
            if sha:
                commits.append({"sha": sha, "subject": subject})
        files = sorted({line for line in diff.stdout.splitlines() if line.strip()})
        if can_push and ahead == 0 and upstream:
            can_push = False
            reason = "no hay commits por delante del remoto"
    return {
        "branch": branch,
        "remote": remote,
        "upstream": upstream,
        "commits": commits,
        "files": files,
        "ahead": ahead,
        "behind": behind,
        "dirty": dirty,
        "set_upstream": upstream == "" and remote != "",
        "agent": agent,
        "can_push": can_push,
        "reason": reason,
    }


def push_branch(root: Path | None = None) -> dict[str, object]:
    """Sube la rama actual. Sin force. Si no hay upstream, lo crea en origin."""
    preview = push_preview(root)
    if not preview["can_push"]:
        raise GoldGitError(str(preview["reason"]) or "no se puede subir")
    base = root or repo_root()
    if preview["set_upstream"]:
        _git(base, "push", "-u", "origin", "HEAD", timeout=_PUSH_TIMEOUT_S)
    else:
        _git(base, "push", timeout=_PUSH_TIMEOUT_S)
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
    if (git_dir / "MERGE_HEAD").exists():
        raise GoldGitError("hay un merge a medias: termínalo antes de hacer oficial")
    if (git_dir / "rebase-merge").exists() or (git_dir / "rebase-apply").exists():
        raise GoldGitError("hay un rebase a medias: termínalo antes de hacer oficial")
    _branch(root)


def _branch(root: Path) -> str:
    name = _git(root, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    if name == "" or name == "HEAD":
        raise GoldGitError("HEAD está separado: el commit necesita una rama")
    return name


def _upstream(root: Path) -> tuple[str, str]:
    remote = _git(root, "remote", "get-url", "origin", check=False).stdout.strip()
    upstream = _git(
        root, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{upstream}", check=False
    ).stdout.strip()
    if upstream in {"", "@{upstream}"}:
        upstream = ""
    return remote, upstream


def _agent_ready() -> bool:
    sock = os.environ.get("SSH_AUTH_SOCK", "").strip()
    if sock == "":
        return False
    try:
        mode = Path(sock).stat().st_mode
    except OSError:
        return False
    return stat.S_ISSOCK(mode)


def _git(
    root: Path,
    *args: str,
    timeout: int = _GIT_TIMEOUT_S,
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"
    try:
        done = subprocess.run(
            ["git", "-c", "safe.directory=*", "-C", str(root), *args],
            check=False,
            capture_output=True,
            text=True,
            timeout=timeout,
            env=env,
        )
    except FileNotFoundError as exc:
        raise GoldGitError("no está git en este proceso", status_code=503) from exc
    except subprocess.TimeoutExpired as exc:
        raise GoldGitError("git tardó demasiado", status_code=503) from exc
    if check and done.returncode != 0:
        detail = (done.stderr or done.stdout).strip() or f"git {' '.join(args)} falló"
        raise GoldGitError(detail)
    return done
