"""Servicio interno que lista los contenedores de este Compose.

No publica puertos. `web` es quien lo pregunta, y el navegador no llega aquí.
"""

from __future__ import annotations

import logging
from collections.abc import Callable

import uvicorn
from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, ConfigDict

from agent_review.gold_git import (
    GoldGitError,
    commit_ready,
    commit_recording,
    push_branch,
    push_preview,
    repo_code_digest,
)
from agent_review.settings import get_settings
from agent_review.stack_launch import (
    LAUNCH_LOG,
    LaunchLog,
    StackLaunchError,
    launch_profile,
    read_compose_config,
)
from agent_review.stack_status.docker import read_project, restart_service
from agent_review.stack_status.logs import read_logs
from agent_review.stack_status.pending import PendingReport, ServicePending, read_pending
from agent_review.stack_status.report import (
    LOGGABLE_SERVICES,
    RESTARTABLE_SERVICES,
    ContainerLogReport,
    ContainerMissing,
    ContainerView,
    DockerUnreadable,
    RestartRefused,
    StackReport,
)

logger = logging.getLogger(__name__)

Reader = Callable[[], list[ContainerView]]
Restarter = Callable[[str], None]
Launcher = Callable[[LaunchLog], None]
PendingReader = Callable[[], list[ServicePending]]
LogReader = Callable[[str, int], ContainerLogReport]
CommitReady = Callable[[], dict[str, object]]
CommitFn = Callable[[str, str, str], dict[str, str]]
PushPreview = Callable[[], dict[str, object]]
PushFn = Callable[[str, str], dict[str, object]]


class GoldCommitBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: str
    message: str
    body: str = ""


class GoldPushBody(BaseModel):
    """La rama y el commit de la vista previa que se confirmó."""

    model_config = ConfigDict(extra="forbid")

    branch: str
    head: str


def create_app(
    reader: Reader | None = None,
    restarter: Restarter | None = None,
    launcher: Launcher | None = None,
    launch_log: LaunchLog | None = None,
    pending_reader: PendingReader | None = None,
    log_reader: LogReader | None = None,
    gold_ready: CommitReady | None = None,
    gold_digest: Callable[[], str] | None = None,
    gold_commit: CommitFn | None = None,
    gold_preview: PushPreview | None = None,
    gold_push: PushFn | None = None,
) -> FastAPI:
    app = FastAPI()
    log = launch_log if launch_log is not None else LAUNCH_LOG

    def current() -> list[ContainerView]:
        if reader is not None:
            return reader()
        return read_project(get_settings().stack_status_socket)

    def restart(service: str) -> None:
        if restarter is not None:
            restarter(service)
            return
        restart_service(get_settings().stack_status_socket, service)

    def pending() -> list[ServicePending]:
        if pending_reader is not None:
            return pending_reader()
        return read_pending(get_settings().stack_status_socket, read_compose_config())

    def launch() -> None:
        if launcher is not None:
            launcher(log)
            return
        launch_profile(log=log)

    def logs(service: str, tail: int) -> ContainerLogReport:
        if log_reader is not None:
            return log_reader(service, tail)
        return read_logs(get_settings().stack_status_socket, service, tail=tail)

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/stack")
    def stack() -> StackReport:
        try:
            return StackReport(available=True, services=current())
        except DockerUnreadable:
            logger.warning("no se pudo leer Docker", exc_info=True)
            return StackReport(available=False, services=[])

    @app.get("/stack/pending")
    def stack_pending() -> PendingReport:
        """Arranque y variables desfasadas de cada servicio (ADR-0059). Sin valores."""
        try:
            return PendingReport(available=True, services=pending())
        except (DockerUnreadable, StackLaunchError):
            logger.warning("no se pudo calcular qué falta por reiniciar", exc_info=True)
            return PendingReport(available=False)

    @app.post("/stack/{service}/restart")
    def restart_one(service: str) -> dict[str, str]:
        if service not in RESTARTABLE_SERVICES:
            raise HTTPException(status_code=404, detail="ese servicio no se reinicia desde aquí")
        try:
            restart(service)
        except (ContainerMissing, RestartRefused) as exc:
            raise HTTPException(
                status_code=404, detail="ese servicio no está en este proyecto"
            ) from exc
        except DockerUnreadable as exc:
            logger.warning("no se pudo reiniciar %s", service, exc_info=True)
            raise HTTPException(status_code=502, detail="no se pudo reiniciar") from exc
        return {"service": service}

    @app.get("/stack/{service}/logs")
    def stack_logs(
        service: str, tail: int = Query(default=2000, ge=1, le=5000)
    ) -> ContainerLogReport:
        """Últimas líneas del contenedor de ese servicio, ya redactadas (ADR-0060)."""
        if service not in LOGGABLE_SERVICES:
            raise HTTPException(status_code=404, detail="ese servicio no tiene log desde aquí")
        try:
            return logs(service, tail)
        except ContainerMissing as exc:
            raise HTTPException(
                status_code=404, detail="ese servicio no está en este proyecto"
            ) from exc
        except DockerUnreadable as exc:
            logger.warning("no se pudo leer el log de %s", service, exc_info=True)
            raise HTTPException(status_code=502, detail="no se pudo leer el log") from exc

    @app.post("/stack/up")
    def stack_up() -> dict[str, bool]:
        if not log.begin():
            log.error("Ya hay un arranque en curso: se ignora la segunda petición")
            raise HTTPException(status_code=409, detail="ya hay un arranque en curso")
        try:
            launch()
        except StackLaunchError as exc:
            raise HTTPException(status_code=502, detail="no se pudo arrancar el resto") from exc
        except Exception as exc:
            logger.exception("fallo inesperado al arrancar el perfil stack")
            log.error(f"Fallo inesperado: {type(exc).__name__}: {exc}")
            raise HTTPException(status_code=502, detail="no se pudo arrancar el resto") from exc
        finally:
            log.end()
        return {"started": True}

    @app.get("/stack/up/log")
    def stack_up_log(after: int = Query(default=0, ge=0)) -> dict[str, object]:
        """Log del último arranque desde `after` (ADR-0058). Redactado al escribirlo."""
        return log.snapshot(after)

    @app.get("/gold/commit-ready")
    def gold_commit_ready() -> dict[str, object]:
        if gold_ready is not None:
            return gold_ready()
        return commit_ready()

    @app.get("/gold/code-digest")
    def gold_code_digest() -> dict[str, str]:
        """La huella del código de la rama, sin las comprobaciones del commit (093 D4)."""
        try:
            return {"code_digest": (gold_digest or repo_code_digest)()}
        except GoldGitError as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    @app.post("/gold/commit")
    def gold_commit_one(body: GoldCommitBody) -> dict[str, str]:
        try:
            if gold_commit is not None:
                return gold_commit(body.path, body.message, body.body)
            return commit_recording(body.path, body.message, body.body)
        except GoldGitError as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    @app.get("/gold/push")
    def gold_push_preview() -> dict[str, object]:
        try:
            if gold_preview is not None:
                return gold_preview()
            return push_preview()
        except GoldGitError as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    @app.post("/gold/push")
    def gold_push_now(body: GoldPushBody) -> dict[str, object]:
        try:
            if gold_push is not None:
                return gold_push(body.branch, body.head)
            return push_branch(body.branch, body.head)
        except GoldGitError as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    return app


app = create_app()


def main() -> None:
    uvicorn.run(app, host="0.0.0.0", port=get_settings().stack_status_port)


if __name__ == "__main__":
    main()
