from __future__ import annotations

import subprocess
import tempfile
from typing import Protocol, runtime_checkable
from urllib.parse import quote

from agent_review.errors import PermanentError, TransientError
from agent_review.git_remote import clone_url, require_repo, require_sha


class WorkspaceError(PermanentError):
    """No se pudo preparar el workspace (clon o parche invalido)."""


class WorkspaceUnavailable(TransientError):
    """Fallo recuperable al clonar (red, remoto caido)."""


@runtime_checkable
class WorkspacePort(Protocol):
    """Prepara un workspace efimero con el parche aplicado.

    Aisla el `git` del runner para poder testear la orquestacion sin clonar de
    verdad: un fake devuelve un directorio temporal.
    """

    def prepare(self, *, repo: str, head_sha: str, patch: str) -> str: ...

    def cleanup(self, workspace: str) -> None: ...


class GitWorkspace:
    """Clona `repo@head_sha` y aplica el parche con `git apply`.

    El clon usa un token de **solo lectura** del VCS (`SANDBOX_GIT_TOKEN`),
    distinto del que publica el worker; sin el, un PR malicioso no podria pedir un
    push. `provider` (`VCS_PROVIDER`) elige el host: GitHub o Bitbucket. Se clona
    por `https` con el token en el remoto efimero, nunca en argv persistente ni en
    el `.git/config` del workspace (se usa el entorno).
    """

    def __init__(
        self,
        *,
        git_bin: str = "git",
        git_token: str = "",
        timeout_s: float = 600.0,
        provider: str = "twg",
    ) -> None:
        self._git = git_bin
        self._token = git_token.strip()
        self._timeout = timeout_s
        self._provider = provider

    def _auth_url(self, repo: str) -> str:
        return clone_url(repo, self._token, provider=self._provider)

    def _git_run(
        self, cwd: str, args: list[str], *, timeout_s: float | None = None
    ) -> subprocess.CompletedProcess[str]:
        try:
            return subprocess.run(
                [self._git, *args],
                cwd=cwd,
                capture_output=True,
                text=True,
                check=False,
                timeout=timeout_s or self._timeout,
            )
        except subprocess.TimeoutExpired:
            raise WorkspaceUnavailable("git excedio el timeout") from None
        except FileNotFoundError as exc:
            raise WorkspaceError(f"No se encontro el binario {self._git!r}") from exc

    def prepare(self, *, repo: str, head_sha: str, patch: str) -> str:
        repo = require_repo(repo)
        head_sha = require_sha(head_sha)
        workspace = tempfile.mkdtemp(prefix="sandbox-")
        init = self._git_run(workspace, ["init", "-q"])
        if init.returncode != 0:
            raise WorkspaceError(f"git init fallo: {self._redact(init.stderr)}")
        # La URL con token va en el argumento de este fetch, no en un remoto:
        # `remote add` la dejaría en `.git/config`, montado dentro del contenedor
        # que ejecuta el código del PR.
        fetch = self._git_run(
            workspace, ["fetch", "-q", "--depth", "1", self._auth_url(repo), head_sha]
        )
        if fetch.returncode != 0:
            raise WorkspaceUnavailable(f"git fetch fallo: {self._redact(fetch.stderr)}")
        checkout = self._git_run(workspace, ["checkout", "-q", "FETCH_HEAD"])
        if checkout.returncode != 0:
            raise WorkspaceError(f"git checkout fallo: {self._redact(checkout.stderr)}")
        self._apply(workspace, patch)
        return workspace

    def _apply(self, workspace: str, patch: str) -> None:
        """`--check` primero: un parche que no aplica se detecta sin tocar el arbol."""
        patch_file = f"{workspace}/.reviews-fix.patch"
        with open(patch_file, "w", encoding="utf-8") as handle:
            handle.write(patch)
        check = self._git_run(workspace, ["apply", "--check", patch_file])
        if check.returncode != 0:
            raise WorkspaceError(f"el parche no aplica: {self._redact(check.stderr)}")
        applied = self._git_run(workspace, ["apply", patch_file])
        if applied.returncode != 0:
            raise WorkspaceError(f"git apply fallo: {self._redact(applied.stderr)}")

    def _redact(self, text: str) -> str:
        cleaned = text.strip()
        if self._token:
            # La URL lleva el token codificado (`clone_url`); se tapan las dos formas.
            for form in (quote(self._token, safe=""), self._token):
                cleaned = cleaned.replace(form, "***")
        return cleaned

    def cleanup(self, workspace: str) -> None:
        import shutil

        shutil.rmtree(workspace, ignore_errors=True)
