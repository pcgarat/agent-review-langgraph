from __future__ import annotations

import json
import os
import subprocess
from collections.abc import Sequence

from agent_review.diff_source import PullFile
from agent_review.domain.models import ReviewComment
from agent_review.errors import NotFound, PermanentError, TransientError
from agent_review.ports.context import unsafe_repo_path
from agent_review.ports.vcs import InlineAnchor, PullRequestInfo, ReviewMarker
from agent_review.vcs_token import read_token


class TwgError(TransientError):
    """Fallo del CLI de Bitbucket: se clasifica como recuperable.

    El codigo de salida no distingue un PR inexistente de un 500 transitorio, y el
    coste de reintentar de mas es acotado: el grafo da un maximo de intentos y
    luego se propaga. La excepcion es un 404 declarado (`TwgNotFound`).
    """


class TwgNotFound(NotFound):
    """`twg` declaro `statusCode: 404` en su error JSON: el recurso no existe."""


def _error_status(stdout: str) -> int | None:
    """`error.statusCode` del JSON de error que `twg` escribe en stdout, si lo hay."""
    try:
        data = json.loads(stdout)
    except (json.JSONDecodeError, ValueError):
        return None
    error = data.get("error") if isinstance(data, dict) else None
    status = error.get("statusCode") if isinstance(error, dict) else None
    return status if isinstance(status, int) and not isinstance(status, bool) else None


def check_twg(
    twg_bin: str = "twg", *, required: bool = True, timeout_s: float = 30.0
) -> str | None:
    """Comprueba que el binario de `twg` existe y responde, en el arranque.

    La imagen lo trae (versión fija del `Dockerfile`), pero `twg_bin` es un dial y
    puede apuntar a otro sitio: sin este chequeo, un `twg` ausente solo se descubre
    al procesar la primera review, y esa review falla como si fuera un problema del
    PR. Falla ruidoso (A2) en vez de eso.
    Devuelve el identificador de version, o `None` si `required=False` y no esta.
    """
    try:
        completed = subprocess.run(
            [twg_bin, "--version"], capture_output=True, text=True, check=False, timeout=timeout_s
        )
    except subprocess.TimeoutExpired:
        # Un `twg` colgado en el arranque no debe dejar el worker esperando sin fin.
        if required:
            raise TwgError(f"'{twg_bin} --version' excedio {timeout_s}s") from None
        return None
    except FileNotFoundError:
        if required:
            raise TwgError(
                f"No se encontro el binario '{twg_bin}'. La imagen lo instala al construir: "
                "reconstruyela (`docker compose build`) o revisa el dial `twg_bin`."
            ) from None
        return None
    if completed.returncode != 0:
        message = completed.stderr.strip() or completed.stdout.strip()
        if required:
            raise TwgError(f"'{twg_bin} --version' fallo ({completed.returncode}): {message}")
        return None
    return (completed.stdout or completed.stderr).strip() or "twg"


class TwgVcsAdapter:
    """Adaptador de Bitbucket via el CLI twg (>= 1.3).

    En 1.3 el flag `-o json` emite un envoltorio YAML con el payload en un fichero
    aparte. Para obtener JSON puro se usa `--output json --output-summary none`.
    """

    def __init__(
        self,
        *,
        workspace: str,
        repo: str,
        twg_bin: str = "twg",
        timeout_s: float = 60.0,
        web_url: str = "https://bitbucket.org",
        token_file: str = "",
    ) -> None:
        self._workspace = workspace
        self._repo = repo
        self._twg = twg_bin
        self._timeout_s = timeout_s
        self._token_file = token_file
        # Base web para los permalinks de la tarjeta (Bitbucket Cloud por defecto;
        # se cambia para Bitbucket Server/Data Center).
        self._web_url = web_url.rstrip("/")

    def _child_env(self) -> dict[str, str]:
        """El hijo ve el fichero si existe. Si no, el entorno del proceso."""
        env = os.environ.copy()
        override = read_token(self._token_file)
        if override is not None:
            env["TWG_BBC_TOKEN"] = override
        return env

    def _run(self, args: Sequence[str], *, json_output: bool = True) -> str:
        cmd = [self._twg, "bb", *args, "-w", self._workspace, "-r", self._repo]
        if json_output:
            cmd += ["--output", "json", "--output-summary", "none"]
        try:
            completed = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                check=False,
                timeout=self._timeout_s,
                env=self._child_env(),
            )
        except subprocess.TimeoutExpired as exc:
            # Sin este techo, un `twg` colgado bloquea el nodo para siempre y
            # ningun reintento puede dispararse: el timeout de nodo de LangGraph
            # no aplica a nodos sincronos, asi que el corte tiene que estar aqui.
            # Se convierte en `TwgError` (recuperable) para que el grafo reintente.
            raise TwgError(f"twg excedio {self._timeout_s}s: {' '.join(cmd)}") from exc
        if completed.returncode != 0:
            detail = (completed.stderr.strip() or completed.stdout.strip())[:500]
            if _error_status(completed.stdout) == 404:
                raise TwgNotFound(f"twg: no existe ({' '.join(args)}): {detail}")
            raise TwgError(f"twg fallo ({completed.returncode}): {detail}")
        return completed.stdout

    def _run_json(self, args: Sequence[str]) -> object:
        raw = self._run(args).strip()
        if not raw:
            return {}
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return {"raw": raw}

    def get_pull_request(self, repo: str, pr_id: int) -> PullRequestInfo:
        del repo
        data = self._run_json(["prs", "get", str(pr_id)])
        item = data if isinstance(data, dict) else {}
        author = item.get("author") or {}
        source = item.get("source") or {}
        destination = item.get("destination") or {}
        links = item.get("links") or {}
        return PullRequestInfo(
            repo=f"{self._workspace}/{self._repo}",
            pr_id=pr_id,
            title=str(item.get("title", "")),
            description=str(item.get("description", "") or ""),
            source_branch=str((source.get("branch") or {}).get("name", "")),
            destination_branch=str((destination.get("branch") or {}).get("name", "")),
            author=str(author.get("display_name", "") if isinstance(author, dict) else ""),
            head_sha=str((source.get("commit") or {}).get("hash", "")),
            base_sha=str((destination.get("commit") or {}).get("hash", "")),
            state=str(item.get("state", "OPEN")),
            url=str(((links.get("html") or {}) if isinstance(links, dict) else {}).get("href", "")),
        )

    def get_diff(self, repo: str, pr_id: int) -> str:
        del repo
        return self._run(["prs", "diff", str(pr_id)], json_output=False)

    def list_pull_files(self, repo: str, pr_id: int) -> list[PullFile]:
        """Rutas del PR (`prs diffstat`). Sin parche: Bitbucket no lo trae aquí."""
        del repo
        data = self._run_json(["prs", "diffstat", str(pr_id)])
        rows = data.get("values") if isinstance(data, dict) else data
        if not isinstance(rows, list):
            return []
        files: list[PullFile] = []
        for item in rows:
            if not isinstance(item, dict):
                continue
            new_raw = item.get("new")
            old_raw = item.get("old")
            new = new_raw if isinstance(new_raw, dict) else {}
            old = old_raw if isinstance(old_raw, dict) else {}
            path = str(new.get("path") or item.get("path") or "")
            if not path:
                continue
            files.append(
                PullFile(
                    path=path,
                    previous_path=str(old.get("path") or ""),
                    status=str(item.get("status") or ""),
                    patch=None,
                )
            )
        return files

    def merge_base(self, repo: str, *, head_sha: str, base_sha: str) -> str | None:
        """`twg` no expone el merge-base de Bitbucket: el lado `base` no se sirve."""
        del repo, head_sha, base_sha
        return None

    def get_file(self, repo: str, path: str, *, ref: str) -> str:
        del repo
        if unsafe_repo_path(path):
            raise PermanentError(f"ruta no permitida: {path}")
        return self._run(["repo", "file", path, "--ref", ref], json_output=False)

    def file_url(self, repo: str, path: str, *, ref: str, line: int) -> str | None:
        """Permalink de Bitbucket: `{web}/{workspace}/{repo}/src/{ref}/{path}#lines-{n}`."""
        if not path or not ref or not self._web_url:
            return None
        return (
            f"{self._web_url}/{self._workspace}/{self._repo}"
            f"/src/{ref}/{path.lstrip('/')}#lines-{line}"
        )

    def resolve_inline_anchor(
        self, repo: str, pr_id: int, *, path: str, text: str
    ) -> InlineAnchor | None:
        del repo
        if not path or not text.strip():
            return None
        data = self._run_json(
            ["prs", "diff-line", str(pr_id), "--path", path, "--text", text.strip()]
        )
        matches = data.get("matches", []) if isinstance(data, dict) else []
        if not isinstance(matches, list) or not matches:
            return None
        first = matches[0]
        if not isinstance(first, dict):
            return None
        to_line = first.get("toLine") or first.get("line")
        if to_line is None:
            return None
        from_line_raw = first.get("fromLine")
        return InlineAnchor(
            path=str(first.get("path", path)),
            line=int(to_line),
            from_line=int(from_line_raw) if from_line_raw is not None else None,
        )

    def post_inline_comment(
        self,
        repo: str,
        pr_id: int,
        *,
        path: str,
        line: int,
        body: str,
        commit_id: str,
        from_line: int | None = None,
    ) -> None:
        # Bitbucket ancla al diff del PR: no pide el commit (076 D2).
        del repo, commit_id
        args = [
            "prs",
            "comment",
            "create",
            "--pull-request",
            str(pr_id),
            "--text",
            body,
            "--path",
            path,
            "--line",
            str(line),
        ]
        if from_line is not None:
            args += ["--from-line", str(from_line)]
        self._run(args, json_output=False)

    def post_comment(self, repo: str, pr_id: int, body: str) -> None:
        del repo
        self._run(["prs", "comment", "create", "--pull-request", str(pr_id), "--text", body])

    def review_comments(self, repo: str, pr_id: int) -> list[ReviewComment] | None:
        """Bitbucket por twg no lee los comentarios de review: no se sabe."""
        del repo, pr_id
        return None

    def list_review_markers(self, repo: str, pr_id: int) -> list[ReviewMarker]:
        """Comentarios que el agente ya publico (general + inline) en el PR.

        `content.raw` trae el texto markdown; ahi va el token de dedupe. Se
        devuelven todos para que el publish filtre por su token.
        """
        del repo
        data = self._run_json(["prs", "comment", "query", str(pr_id), "-n", "200"])
        if not isinstance(data, list):
            return []
        markers: list[ReviewMarker] = []
        for item in data:
            if not isinstance(item, dict):
                continue
            content = item.get("content")
            body = ""
            if isinstance(content, dict):
                body = str(content.get("raw", "") or "")
            elif isinstance(content, str):
                body = content
            markers.append(ReviewMarker(id=str(item.get("id", "")), body=body))
        return markers

    def post_task(self, repo: str, pr_id: int, body: str) -> None:
        del repo
        self._run(["prs", "task", "create", "--pull-request", str(pr_id), "--text", body])
