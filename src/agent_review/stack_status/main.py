"""Servicio interno que lista los contenedores de este Compose.

No publica puertos. `web` es quien lo pregunta, y el navegador no llega aquí.
"""

from __future__ import annotations

import logging
from collections.abc import Callable

import uvicorn
from fastapi import FastAPI

from agent_review.settings import get_settings
from agent_review.stack_status.docker import read_project
from agent_review.stack_status.report import ContainerView, DockerUnreadable, StackReport

logger = logging.getLogger(__name__)

Reader = Callable[[], list[ContainerView]]


def create_app(reader: Reader | None = None) -> FastAPI:
    app = FastAPI()

    def current() -> list[ContainerView]:
        if reader is not None:
            return reader()
        return read_project(get_settings().stack_status_socket)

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

    return app


app = create_app()


def main() -> None:
    uvicorn.run(app, host="0.0.0.0", port=get_settings().stack_status_port)


if __name__ == "__main__":
    main()
