"""`GET /api/stack`: el estado de los contenedores, sin el socket de Docker.

`web` pregunta a `stack-status` (ADR-0051). Si no hay URL o no contesta, la
respuesta sigue siendo 200 con `available: false`: la sección pinta los textos
y dice que no pudo leer el estado.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, Request
from pydantic import ValidationError

from agent_review.settings import get_settings
from agent_review.stack_status.report import StackReport
from agent_review.web.auth import Session, require_session

router = APIRouter()

logger = logging.getLogger(__name__)

Reader = Callable[[], StackReport]


def fetch_stack(url: str, *, client: httpx.Client | None = None) -> StackReport:
    target = url.strip().rstrip("/")
    if target == "":
        return StackReport(available=False)
    own = client is None
    http = client or httpx.Client(timeout=2.0)
    try:
        response = http.get(f"{target}/stack")
        response.raise_for_status()
        return StackReport.model_validate(response.json())
    except (httpx.HTTPError, ValidationError, ValueError):
        logger.warning("no se pudo leer el estado de los contenedores")
        return StackReport(available=False)
    finally:
        if own:
            http.close()


def get_stack(request: Request) -> StackReport:
    reader: Reader | None = getattr(request.app.state, "stack_reader", None)
    if reader is not None:
        return reader()
    return fetch_stack(get_settings().stack_status_url)


@router.get("/api/stack")
def stack_document(
    session: Annotated[Session, Depends(require_session)],
    report: Annotated[StackReport, Depends(get_stack)],
) -> dict[str, object]:
    del session
    return report.model_dump(mode="json")
