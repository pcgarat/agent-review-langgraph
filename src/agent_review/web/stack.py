"""Estado de los contenedores, sin el socket de Docker en `web`.

`GET /api/stack` pregunta a `stack-status` (ADR-0051). Si no hay URL o no
contesta, la respuesta sigue siendo 200 con `available: false`.
`POST /api/stack/{servicio}/restart` reinicia uno de la lista blanca
(ADR-0052). El lector no puede. El cuerpo de Docker no se reenvía.
`GET /api/stack/up/log` reenvía el log del último arranque, ya redactado
por `stack-status` (ADR-0058). `GET /api/stack/{servicio}/logs` reenvía el
log de un contenedor de la lista, también redactado (ADR-0060). Solo el
operador. El cliente de ese log espera 15 s.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import ValidationError

from agent_review.settings import get_settings
from agent_review.stack_file import StackFileError, apply_updates, describe
from agent_review.stack_status.report import (
    LOGGABLE_SERVICES,
    RESTARTABLE_SERVICES,
    ContainerLogReport,
    StackReport,
)
from agent_review.web.auth import (
    Session,
    require_command_session,
    require_operador,
    require_session,
)

router = APIRouter()

logger = logging.getLogger(__name__)

Reader = Callable[[], StackReport]
Restarter = Callable[[str], None]
Launcher = Callable[[], None]
LogReader = Callable[[int], dict[str, object]]
PendingFetcher = Callable[[], dict[str, object]]
ContainerLogFetcher = Callable[[str, int], ContainerLogReport]

_LOG_TIMEOUT_S = 15.0


class RestartFailed(Exception):
    def __init__(self, status_code: int) -> None:
        self.status_code = status_code
        super().__init__(status_code)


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


def ask_restart(url: str, service: str, *, client: httpx.Client | None = None) -> None:
    """Pide el reinicio. 404 si el nombre no se puede; 502 si el proceso no contesta."""
    if service not in RESTARTABLE_SERVICES:
        raise RestartFailed(404)
    target = url.strip().rstrip("/")
    if target == "":
        raise RestartFailed(502)
    own = client is None
    http = client or httpx.Client(timeout=45.0)
    try:
        response = http.post(f"{target}/stack/{service}/restart")
    except httpx.HTTPError:
        logger.warning("no se pudo pedir el reinicio de %s", service)
        raise RestartFailed(502) from None
    finally:
        if own:
            http.close()
    if response.status_code == 404:
        raise RestartFailed(404)
    if response.status_code >= 400:
        logger.warning("stack-status rechazó el reinicio de %s: %s", service, response.status_code)
        raise RestartFailed(502)


def ask_container_log(
    url: str, service: str, *, tail: int, client: httpx.Client | None = None
) -> ContainerLogReport:
    """Pide el log ya redactado. 404 si el nombre no se puede; 502 si no contesta."""
    if service not in LOGGABLE_SERVICES:
        raise RestartFailed(404)
    target = url.strip().rstrip("/")
    if target == "":
        raise RestartFailed(502)
    own = client is None
    http = client or httpx.Client(timeout=_LOG_TIMEOUT_S)
    try:
        response = http.get(f"{target}/stack/{service}/logs", params={"tail": tail})
    except httpx.HTTPError:
        logger.warning("no se pudo pedir el log de %s", service)
        raise RestartFailed(502) from None
    finally:
        if own:
            http.close()
    if response.status_code == 404:
        raise RestartFailed(404)
    if response.status_code >= 400:
        logger.warning("stack-status rechazó el log de %s: %s", service, response.status_code)
        raise RestartFailed(502)
    try:
        return ContainerLogReport.model_validate(response.json())
    except ValidationError:
        logger.warning("stack-status devolvió un log de %s que no es el contrato", service)
        raise RestartFailed(502) from None


def ask_up(url: str, *, client: httpx.Client | None = None) -> None:
    """Pide el perfil `stack`. 502 si el proceso no contesta o compose falla."""
    target = url.strip().rstrip("/")
    if target == "":
        raise RestartFailed(502)
    own = client is None
    http = client or httpx.Client(timeout=330.0)
    try:
        response = http.post(f"{target}/stack/up")
    except httpx.HTTPError:
        logger.warning("no se pudo pedir el arranque del perfil stack")
        raise RestartFailed(502) from None
    finally:
        if own:
            http.close()
    if response.status_code == 409:
        raise RestartFailed(409)
    if response.status_code >= 400:
        logger.warning("stack-status rechazó el arranque: %s", response.status_code)
        raise RestartFailed(502)


def fetch_up_log(url: str, after: int, *, client: httpx.Client | None = None) -> dict[str, object]:
    """El log del último arranque. 502 si `stack-status` no contesta."""
    target = url.strip().rstrip("/")
    if target == "":
        raise RestartFailed(502)
    own = client is None
    http = client or httpx.Client(timeout=5.0)
    try:
        response = http.get(f"{target}/stack/up/log", params={"after": after})
        response.raise_for_status()
        body = response.json()
    except (httpx.HTTPError, ValueError):
        logger.warning("no se pudo leer el log del arranque")
        raise RestartFailed(502) from None
    finally:
        if own:
            http.close()
    if not isinstance(body, dict):
        raise RestartFailed(502)
    return body


def fetch_pending(url: str, *, client: httpx.Client | None = None) -> dict[str, object]:
    """`GET /stack/pending`. Sin URL o sin respuesta, `available: false`."""
    target = url.strip().rstrip("/")
    if target == "":
        return {"available": False, "services": []}
    own = client is None
    http = client or httpx.Client(timeout=20.0)
    try:
        response = http.get(f"{target}/stack/pending")
        response.raise_for_status()
        body = response.json()
    except (httpx.HTTPError, ValueError):
        logger.warning("no se pudo leer qué falta por reiniciar")
        return {"available": False, "services": []}
    finally:
        if own:
            http.close()
    if not isinstance(body, dict):
        return {"available": False, "services": []}
    return body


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


@router.post("/api/stack/{service}/restart")
def restart_stack(
    service: str,
    request: Request,
    session: Annotated[Session, Depends(require_command_session)],
) -> dict[str, str]:
    del session
    restarter: Restarter | None = getattr(request.app.state, "stack_restarter", None)
    try:
        if restarter is not None:
            if service not in RESTARTABLE_SERVICES:
                raise RestartFailed(404)
            restarter(service)
        else:
            ask_restart(get_settings().stack_status_url, service)
    except RestartFailed as exc:
        detail = (
            "ese servicio no se reinicia desde aquí"
            if exc.status_code == 404
            else "no se pudo reiniciar"
        )
        raise HTTPException(status_code=exc.status_code, detail=detail) from exc
    return {"service": service}


@router.get("/api/stack/{service}/logs")
def container_logs(
    service: str,
    request: Request,
    session: Annotated[Session, Depends(require_operador)],
    tail: Annotated[int, Query(ge=1, le=5000)] = 2000,
) -> dict[str, object]:
    """Log del contenedor de ese servicio. Lo redacta `stack-status` (ADR-0060)."""
    del session
    if service not in LOGGABLE_SERVICES:
        raise HTTPException(status_code=404, detail="ese servicio no tiene log desde aquí")
    reader: ContainerLogFetcher | None = getattr(request.app.state, "stack_container_log", None)
    try:
        report = (
            reader(service, tail)
            if reader is not None
            else ask_container_log(get_settings().stack_status_url, service, tail=tail)
        )
    except RestartFailed as exc:
        detail = (
            "ese servicio no tiene log desde aquí"
            if exc.status_code == 404
            else "no se pudo leer el log"
        )
        raise HTTPException(status_code=exc.status_code, detail=detail) from exc
    return report.model_dump(mode="json")


@router.get("/api/stack/pending")
def stack_pending(
    request: Request,
    session: Annotated[Session, Depends(require_session)],
) -> dict[str, object]:
    """Servicios que hay que reiniciar o recrear, y por qué dato (ADR-0059).

    Sin `stack-status`, `available: false` y la lista vacía. Sin historial de
    diales (Postgres caído o sin almacén), solo cuenta el entorno.
    """
    del session
    from agent_review.panel_config import startup_readers
    from agent_review.web.config_api import config_store
    from agent_review.web.pending import oldest_start, pending_restarts

    reader: PendingFetcher | None = getattr(request.app.state, "stack_pending", None)
    report = reader() if reader is not None else fetch_pending(get_settings().stack_status_url)
    services = report.get("services")
    if report.get("available") is not True or not isinstance(services, list):
        return {"available": False, "services": []}
    readers = startup_readers()
    items = [item for item in services if isinstance(item, dict)]
    try:
        # `ConfigReadError` es un `RuntimeError`, como el de no tener almacén en producción.
        history = config_store(request, get_settings()).history(since=oldest_start(items))
    except RuntimeError:
        logger.warning("sin historial de diales: el aviso solo mira el entorno", exc_info=True)
        history = ()
    return {"available": True, "services": pending_restarts(items, readers, history)}


def _stack_file() -> Path:
    raw = get_settings().stack_env_file.strip()
    if raw == "":
        raise HTTPException(status_code=503, detail="no hay fichero de entorno del stack")
    return Path(raw)


@router.get("/api/stack/env")
def stack_env(session: Annotated[Session, Depends(require_session)]) -> dict[str, object]:
    """Si cada clave está puesta, y el valor de las que no son secretas (053 D6).

    Un lector solo recibe el valor de las claves con valores fijos
    (`VCS_PROVIDER`), que necesita el selector; el resto, solo si está puesta.
    De un secreto, un operador ve además los cuatro últimos caracteres.
    """
    return describe(_stack_file(), reveal=session.can_command())


@router.post("/api/stack/env")
async def save_stack_env(
    request: Request,
    session: Annotated[Session, Depends(require_command_session)],
) -> dict[str, object]:
    """Sustituye las claves que vengan. La respuesta es la del `GET`."""
    del session
    try:
        body = await request.json()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="El cuerpo no es JSON") from exc
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="El cuerpo no es JSON")
    values = body.get("values", body)
    if not isinstance(values, dict):
        raise HTTPException(status_code=400, detail="El cuerpo no es JSON")
    path = _stack_file()
    try:
        apply_updates(path, values)
    except StackFileError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except OSError as exc:
        logger.exception("no se pudo escribir el entorno del stack")
        raise HTTPException(status_code=503, detail="no se pudo guardar") from exc
    return describe(path)


@router.post("/api/stack/up")
def start_stack(
    request: Request,
    session: Annotated[Session, Depends(require_command_session)],
) -> dict[str, bool]:
    """Arranca el perfil `stack`. No monta el socket."""
    del session
    launcher: Launcher | None = getattr(request.app.state, "stack_launcher", None)
    try:
        if launcher is not None:
            launcher()
        else:
            ask_up(get_settings().stack_status_url)
    except RestartFailed as exc:
        detail = (
            "ya hay un arranque en curso"
            if exc.status_code == 409
            else "no se pudo arrancar el resto"
        )
        raise HTTPException(status_code=exc.status_code, detail=detail) from exc
    return {"started": True}


@router.get("/api/stack/up/log")
def stack_up_log(
    request: Request,
    session: Annotated[Session, Depends(require_operador)],
    after: Annotated[int, Query(ge=0)] = 0,
) -> dict[str, object]:
    """Log del último arranque desde `after`. Lo escribe y lo redacta `stack-status`."""
    del session
    reader: LogReader | None = getattr(request.app.state, "stack_up_log", None)
    try:
        if reader is not None:
            return reader(after)
        return fetch_up_log(get_settings().stack_status_url, after)
    except RestartFailed as exc:
        raise HTTPException(
            status_code=exc.status_code, detail="no se pudo leer el log de stack-status"
        ) from exc
