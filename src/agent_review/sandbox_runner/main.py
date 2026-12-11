from __future__ import annotations

import hmac
import json
import logging
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Header, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from agent_review.git_remote import GitRefError
from agent_review.ports.context import (
    READER_CAPABILITIES,
    GrepMode,
    ReadMode,
    Ref,
    ToolError,
)
from agent_review.ports.sandbox import VerifyReport, VerifyRequest
from agent_review.profile import context_denylist, load_profile
from agent_review.sandbox_runner.console import ConsoleBuffer
from agent_review.sandbox_runner.read_workspace import (
    PathDenied,
    ReadWorkspaceError,
    ReadWorkspaceManager,
    ReadWorkspaceUnavailable,
)
from agent_review.sandbox_runner.runtime import (
    ContainerError,
    ContainerUnavailable,
    DockerCliRuntime,
)
from agent_review.sandbox_runner.verifier import RunnerBusy, RunnerError, Verifier
from agent_review.sandbox_runner.workspace import GitWorkspace, WorkspaceError
from agent_review.settings import (
    Settings,
    get_settings,
    is_missing,
    require_sandbox_runner_secrets,
)

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    require_sandbox_runner_secrets(get_settings())
    yield


app = FastAPI(title="Sandbox Runner", version="0.1.0", lifespan=lifespan)


def _verify_token(settings: Settings, authorization: str | None) -> None:
    """Bearer compartido worker<->runner. Relajado con el valor de ejemplo en dev."""
    token = settings.sandbox_runner_token.strip()
    if is_missing(token):
        return
    expected = f"Bearer {token}"
    if not authorization or not hmac.compare_digest(expected, authorization):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Token del runner invalido")


def _verify_console_token(settings: Settings, authorization: str | None) -> None:
    """Bearer de la consola: el compartido o el de solo lectura del panel (019 OP24).

    `SANDBOX_CONSOLE_TOKEN` abre **solo** la consola, para que el panel pueda seguir
    una verificacion sin recibir el token que tambien autoriza `POST /verify`. Se
    relaja igual que `_verify_token` (sin token compartido real, en dev).
    """
    token = settings.sandbox_runner_token.strip()
    if is_missing(token):
        return
    accepted = [token]
    console_token = settings.sandbox_console_token.strip()
    if console_token and not is_missing(console_token):
        accepted.append(console_token)
    provided = authorization or ""
    if not any(hmac.compare_digest(f"Bearer {item}", provided) for item in accepted):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Token de la consola invalido")


@app.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/verify")
def verify(
    request: VerifyRequest,
    authorization: str | None = Header(default=None),
) -> VerifyReport:
    """Verifica un parche de forma bloqueante e idempotente por `run_key`.

    El ciclo de vida del workspace vive entero aqui: el worker solo envia el
    parche y los nombres de recipe. Ningun contenedor del PR monta `docker.sock`.
    """
    settings = get_settings()
    _verify_token(settings, authorization)
    try:
        return build_verifier(settings).verify(request)
    except GitRefError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    except RunnerBusy as exc:
        # La reentrega de un `run_key` que aun corre no es un rechazo del parche.
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            str(exc),
            headers={"Retry-After": "30"},
        ) from exc
    except RunnerError as exc:
        # 4xx: la peticion no es atendible (perfil sin digest, targets invalidos,
        # recipe desconocida). El worker la marca `NOT_VERIFIABLE` con el detalle.
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except WorkspaceError as exc:
        # El parche no aplica o el repo no se pudo preparar: no es un fallo del
        # runner sino de esta peticion concreta. `WorkspaceUnavailable` es
        # transitorio y no entra aqui (sube para que el worker reintente).
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except ContainerUnavailable as exc:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            str(exc),
            headers={"Retry-After": "30"},
        ) from exc
    except ContainerError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc


class _FactoryProfileSource:
    """Perfil de fábrica, para una petición que no trae el suyo (040 D7).

    El runner no lee la base de datos: el perfil publicado le llega en cada
    `POST /verify`. Un cliente anterior a 040 no lo manda; entonces se verifica
    con el de fábrica y se avisa.
    """

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def load(self) -> dict[str, Any]:
        logger.warning("La verificación no trae el perfil del repo; uso el de fábrica")
        return load_profile(self._settings)


# ---------------------------------------------------------------------------
# Workspace de lectura (iniciativa 016 / ADR-0018): clon *bare* que sirve fichero,
# `grep` y arbol a un lector de contexto, sin ejecutar codigo del PR.
# ---------------------------------------------------------------------------


class OpenWorkspaceRequest(BaseModel):
    repo: str
    head_sha: str
    base_sha: str = ""
    # `context_denylist` del perfil publicado (040 D7): el runner no lee la base de
    # datos. `None` (un cliente anterior): el default del código.
    denylist: list[str] | None = None
    ttl_s: float | None = None
    max_workspaces: int | None = None


class WorkspaceResponse(BaseModel):
    workspace_id: str
    expires_at: float
    # Lo que el runner sabe atender de los campos nuevos (023 E0g). Un runner viejo
    # no lo manda: el worker lo lee como conjunto vacio y rechaza los campos que no
    # anuncie en vez de suponer que se aplicaron.
    capabilities: list[str] = Field(default_factory=list)


class GrepRequest(BaseModel):
    pattern: str
    glob: str | None = None
    path: str | None = None
    ref: Ref = "head"
    mode: GrepMode = "literal"
    files_only: bool = False
    max_matches: int | None = Field(default=None, ge=1)


class GrepResponse(BaseModel):
    matches: list[str] = Field(default_factory=list)
    # `total` es lo que `git grep` encontro antes del tope; `None` si el runner no
    # pudo contarlo. `truncated` dice si `matches` es solo una parte (023 E4).
    total: int | None = None
    truncated: bool = False


class TreeResponse(BaseModel):
    entries: list[str] = Field(default_factory=list)
    total: int | None = None
    truncated: bool = False


class GitReadResponse(BaseModel):
    """Texto de `blame`, `log` o `commit`. Sin parche y sin autor en el borde."""

    content: str
    total_bytes: int | None = None
    truncated: bool = False


class FileResponse(BaseModel):
    path: str
    ref: Ref
    content: str
    # Tamaño REAL del blob, antes del recorte y del rango: es lo que permite decir
    # «cortado a 12 000 de 45 701 bytes» sin mentir (023 E4, R8).
    total_bytes: int | None = None
    truncated: bool = False
    served_range: tuple[int, int] | None = None


_workspaces: ReadWorkspaceManager | None = None


def build_workspaces(settings: Settings) -> ReadWorkspaceManager:
    """Gestor unico del proceso (memoria del runner; TTL y tope con reaper perezoso).

    El veto de rutas por defecto es el del código; el del perfil publicado llega
    con cada apertura (`OpenWorkspaceRequest.denylist`, 040 D7).
    """
    global _workspaces
    if _workspaces is None:
        _workspaces = ReadWorkspaceManager(
            git_bin="git",
            git_token=settings.sandbox_git_token,
            ttl_s=settings.sandbox_workspace_ttl_s,
            max_workspaces=settings.sandbox_max_workspaces,
            denylist=context_denylist(None),
            timeout_s=settings.twg_timeout_s,
            provider=settings.vcs_provider,
        )
    return _workspaces


@app.post("/workspaces")
def open_workspace(
    request: OpenWorkspaceRequest,
    authorization: str | None = Header(default=None),
) -> WorkspaceResponse:
    """Abre (o reutiliza) un workspace de lectura. Idempotente por `(repo, head_sha)`."""
    settings = get_settings()
    _verify_token(settings, authorization)
    try:
        info = build_workspaces(settings).open(
            repo=request.repo,
            head_sha=request.head_sha,
            base_sha=request.base_sha,
            denylist=tuple(request.denylist) if request.denylist is not None else None,
            ttl_s=request.ttl_s,
            max_workspaces=request.max_workspaces,
        )
    except GitRefError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    except ReadWorkspaceUnavailable as exc:
        # 503: fallo recuperable de clonado; el adaptador reabre o degrada (W8).
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    except ReadWorkspaceError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    return WorkspaceResponse(
        workspace_id=info.workspace_id,
        expires_at=info.expires_at,
        capabilities=list(READER_CAPABILITIES),
    )


@app.get("/workspaces/{workspace_id}/file")
def read_workspace_file(
    workspace_id: str,
    path: str,
    ref: Ref = "head",
    start: int | None = None,
    end: int | None = None,
    mode: ReadMode = "full",
    authorization: str | None = Header(default=None),
) -> FileResponse:
    """`git show <sha>:<path>`. `404` si no existe, `403` si la ruta esta vetada."""
    settings = get_settings()
    _verify_token(settings, authorization)
    workspace = _get_workspace(settings, workspace_id)
    try:
        result = workspace.show_file(path, ref=ref, start=start, end=end, mode=mode)
    except PathDenied as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(exc)) from exc
    except (ToolError, ValueError) as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    if result is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"no existe {path} en {ref}")
    return FileResponse(
        path=path,
        ref=ref,
        content=result.content,
        total_bytes=result.total_bytes,
        truncated=result.truncated,
        served_range=result.served_range,
    )


@app.post("/workspaces/{workspace_id}/grep")
def grep_workspace(
    workspace_id: str,
    request: GrepRequest,
    authorization: str | None = Header(default=None),
) -> GrepResponse:
    """`git grep -F` literal sobre `head_sha`, con glob opcional y tope de coincidencias."""
    settings = get_settings()
    _verify_token(settings, authorization)
    workspace = _get_workspace(settings, workspace_id)
    try:
        result = workspace.grep(
            request.pattern,
            glob=request.glob,
            path=request.path,
            ref=request.ref,
            mode=request.mode,
            files_only=request.files_only,
        )
    except ToolError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    matches = list(result.items)
    if request.max_matches is not None:
        matches = matches[: request.max_matches]
    return GrepResponse(
        matches=matches,
        total=result.total,
        truncated=result.truncated or len(matches) < len(result.items),
    )


@app.get("/workspaces/{workspace_id}/tree")
def tree_workspace(
    workspace_id: str,
    path: str = Query(default=""),
    glob: str | None = Query(default=None),
    depth: int = Query(default=1, ge=1),
    authorization: str | None = Header(default=None),
) -> TreeResponse:
    """`git ls-tree` del directorio a `head_sha`; `depth` y `glob` acotan."""
    settings = get_settings()
    _verify_token(settings, authorization)
    workspace = _get_workspace(settings, workspace_id)
    try:
        result = workspace.tree(path, glob=glob, depth=depth)
    except ToolError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return TreeResponse(
        entries=list(result.items),
        total=result.total,
        truncated=result.truncated,
    )


def _git_response(result: Any) -> GitReadResponse:
    return GitReadResponse(
        content=result.content,
        total_bytes=result.total_bytes,
        truncated=result.truncated,
    )


class DiffResponse(BaseModel):
    content: str


@app.get("/workspaces/{workspace_id}/diff")
def diff_workspace(
    workspace_id: str,
    base: str,
    head: str,
    authorization: str | None = Header(default=None),
) -> DiffResponse:
    """`git diff <base> <head>` en el clon de lectura. Los sha se validan."""
    settings = get_settings()
    _verify_token(settings, authorization)
    workspace = _get_workspace(settings, workspace_id)
    try:
        content = workspace.diff(base, head)
    except (ToolError, ValueError, GitRefError) as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return DiffResponse(content=content)


@app.get("/workspaces/{workspace_id}/blame")
def blame_workspace(
    workspace_id: str,
    path: str,
    start: int,
    end: int,
    authorization: str | None = Header(default=None),
) -> GitReadResponse:
    """`git blame -L` de `head`. `404` si la ruta no existe, `403` si está vetada."""
    settings = get_settings()
    _verify_token(settings, authorization)
    workspace = _get_workspace(settings, workspace_id)
    try:
        result = workspace.blame(path, start=start, end=end)
    except PathDenied as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(exc)) from exc
    except (ToolError, ValueError) as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    if result is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"no existe {path}")
    return _git_response(result)


@app.get("/workspaces/{workspace_id}/log")
def log_workspace(
    workspace_id: str,
    path: str,
    authorization: str | None = Header(default=None),
) -> GitReadResponse:
    """Commits de este cambio que tocan `path`. Sin merge-base, `no hay base`."""
    settings = get_settings()
    _verify_token(settings, authorization)
    workspace = _get_workspace(settings, workspace_id)
    try:
        result = workspace.file_log(path)
    except PathDenied as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(exc)) from exc
    except (ToolError, ValueError) as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return _git_response(result)


@app.get("/workspaces/{workspace_id}/commit")
def commit_workspace(
    workspace_id: str,
    sha: str,
    authorization: str | None = Header(default=None),
) -> GitReadResponse:
    """Mensaje y ficheros de un sha del rango. Uno de fuera es `400`, sin el commit."""
    settings = get_settings()
    _verify_token(settings, authorization)
    workspace = _get_workspace(settings, workspace_id)
    try:
        result = workspace.show_commit(sha)
    except (ToolError, ValueError) as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return _git_response(result)


@app.delete("/workspaces/{workspace_id}")
def delete_workspace(
    workspace_id: str,
    authorization: str | None = Header(default=None),
) -> dict[str, bool]:
    """Borra el clon; el TTL lo borra igualmente."""
    settings = get_settings()
    _verify_token(settings, authorization)
    return {"deleted": build_workspaces(settings).delete(workspace_id)}


def _get_workspace(settings: Settings, workspace_id: str) -> Any:
    try:
        return build_workspaces(settings).get(workspace_id)
    except ReadWorkspaceError as exc:
        # `410` y no `404`: el `404` es de un fichero que no existe en el commit. Si
        # compartieran codigo, el lector gastaria su unica reapertura en una ruta
        # inventada por el modelo y no degradaria al VCS ante una perdida real (W8).
        raise HTTPException(status.HTTP_410_GONE, str(exc)) from exc


_verifier: Verifier | None = None
_console: ConsoleBuffer | None = None


def build_console(settings: Settings | None = None) -> ConsoleBuffer:
    """Buffer de consola unico del proceso (memoria del runner; efimero, 019 W5).

    El tope de lineas por verificacion lo fija `SANDBOX_CONSOLE_BUFFER_LINES`: es el
    unico mando util del panel sobre el runner (cuantas lineas retiene), y el resto
    del buffer (maximo de runs, cadencia de sondeo) son constantes del modulo.
    """
    global _console
    if _console is None:
        resolved = settings if settings is not None else get_settings()
        _console = ConsoleBuffer(max_lines=resolved.sandbox_console_buffer_lines)
    return _console


def build_verifier(settings: Settings) -> Verifier:
    """Verificador unico del proceso (concurrencia 1 en v1)."""
    global _verifier
    if _verifier is None:
        _verifier = Verifier(
            profile_source=_FactoryProfileSource(settings),
            workspace=GitWorkspace(
                git_token=settings.sandbox_git_token, provider=settings.vcs_provider
            ),
            runtime=DockerCliRuntime(
                docker_bin=settings.sandbox_docker_bin,
                registry_host=settings.sandbox_registry_host,
            ),
            # El placeholder de `.env.example` cuenta como vacio (020 D5): sin
            # usuario no se hace `docker login` (imagen publica o ya autenticada).
            registry_user=_configured(settings.sandbox_registry_user),
            registry_token=_configured(settings.sandbox_registry_token),
            console=build_console(settings),
        )
    return _verifier


def _configured(value: str) -> str:
    """El valor, o `""` si sigue en el placeholder de `.env.example`."""
    return "" if is_missing(value) else value


def _sse(event: str, payload: dict[str, object]) -> str:
    return f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


def _console_events(buffer: ConsoleBuffer, run_key: str) -> Iterator[str]:
    """Generador bloqueante que lee el buffer y rinde eventos SSE (019 W5).

    Es sincrono a proposito (R7): `StreamingResponse` lo itera en un hilo del
    *threadpool* de Starlette, asi que un `wait` corto no bloquea el bucle de
    eventos. Emite `hello` al enganchar, `line` por cada linea y `end` cuando la
    verificacion termina.
    """
    yield _sse("hello", {"run_key": run_key})
    last_seq = 0
    while True:
        lines, closed = buffer.wait_for_lines(run_key, last_seq)
        for line in lines:
            last_seq = line.seq
            yield _sse("line", {"seq": line.seq, "stream": line.stream, "text": line.text})
        if closed and not lines:
            yield _sse("end", {"run_key": run_key})
            return


@app.get("/verify/{run_key:path}/console")
def verify_console(
    run_key: str,
    authorization: str | None = Header(default=None),
) -> StreamingResponse:
    """Consola en vivo de una verificacion (SSE, 019 W5/W9).

    Sirve el buffer efimero del runner: si el `run_key` ya termino, emite lo que
    quede y cierra; si no esta en el buffer (nunca existio, se desalojo o el runner
    reinicio), `404`. El informe sigue siendo `POST /verify`, el canal fiable.
    """
    settings = get_settings()
    _verify_console_token(settings, authorization)
    console = build_console(settings)
    # El `404` se resuelve antes de abrir el stream: un `run_key` ausente no debe
    # llegar a un `200` que se cierra sin eventos (contrato congelado con el `web`).
    if not console.subscribe(run_key):
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"no hay consola para {run_key}")

    def _stream() -> Iterator[str]:
        try:
            yield from _console_events(console, run_key)
        finally:
            console.unsubscribe(run_key)

    return StreamingResponse(_stream(), media_type="text/event-stream")


def main() -> None:
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8099)


if __name__ == "__main__":
    main()
