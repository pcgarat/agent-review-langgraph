"""Servicio interno que lista los contenedores de este Compose.

No publica puertos. `web` es quien lo pregunta, y el navegador no llega aquí.
"""

from __future__ import annotations

import logging
from collections.abc import Callable

import uvicorn
from fastapi import FastAPI, HTTPException

from agent_review.settings import get_settings
from agent_review.stack_launch import StackLaunchError, launch_profile
from agent_review.stack_status.docker import read_project, restart_service
from agent_review.stack_status.report import (
    RESTARTABLE_SERVICES,
    ContainerMissing,
    ContainerView,
    DockerUnreadable,
    RestartRefused,
    StackReport,
)

logger = logging.getLogger(__name__)

Reader = Callable[[], list[ContainerView]]
Restarter = Callable[[str], None]
Launcher = Callable[[], None]


def create_app(
    reader: Reader | None = None,
    restarter: Restarter | None = None,
    launcher: Launcher | None = None,
) -> FastAPI:
    app = FastAPI()

    def current() -> list[ContainerView]:
        if reader is not None:
            return reader()
        return read_project(get_settings().stack_status_socket)

    def restart(service: str) -> None:
        if restarter is not None:
            restarter(service)
            return
        restart_service(get_settings().stack_status_socket, service)

    def launch() -> None:
        if launcher is not None:
            launcher()
            return
        launch_profile()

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

    @app.post("/stack/up")
    def stack_up() -> dict[str, bool]:
        try:
            launch()
        except StackLaunchError as exc:
            raise HTTPException(status_code=502, detail="no se pudo arrancar el resto") from exc
        return {"started": True}

    return app


app = create_app()


def main() -> None:
    uvicorn.run(app, host="0.0.0.0", port=get_settings().stack_status_port)


if __name__ == "__main__":
    main()
