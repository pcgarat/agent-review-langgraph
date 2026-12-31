"""El proceso `analista` (090): lee la cola y lleva cada sesión hasta su PR.

Es root y tiene los secretos. Claude corre dentro de este contenedor, con otro usuario.
"""

from __future__ import annotations

import logging
import os
import threading
import time
from collections.abc import Callable
from functools import cache
from pathlib import Path
from urllib.parse import unquote, urlsplit

from agent_review.analyst.apply import AutoApplier
from agent_review.analyst.claude import SubprocessClaudeWorker, sweep_user
from agent_review.analyst.config import AnalystConfig, load_config
from agent_review.analyst.gateway_client import HttpGatewayAdmin
from agent_review.analyst.guard import BranchGuard
from agent_review.analyst.judge_desk import StoreJudgeDesk
from agent_review.analyst.judge_store import PostgresJudgementStore
from agent_review.analyst.layout import Layout
from agent_review.analyst.model import AnalystError
from agent_review.analyst.publish import GitHubPublisher, pr_body
from agent_review.analyst.queue import RedisAnalystQueue
from agent_review.analyst.schedule import Scheduler
from agent_review.analyst.service import Service
from agent_review.analyst.store import PostgresAnalystStore
from agent_review.analyst.workspace import GitWorkspace
from agent_review.claude_session import load_token
from agent_review.config_store import ConfigStore, PostgresConfigStore
from agent_review.eval_jobs import compare_runs
from agent_review.eval_runs import PostgresEvalRunStore
from agent_review.goldset import case_names
from agent_review.panel_config import apply_document
from agent_review.settings import Settings, get_settings

logger = logging.getLogger(__name__)

HEARTBEAT_PATH = "/tmp/reviews-analista-heartbeat"
# Fuera del entorno al leerlos: nada que cuelgue de aquí debe heredarlos.
_SECRET_ENV = ("ANALYST_GITHUB_TOKEN", "DATABASE_URL", "REDIS_URL")
# Si se reinicia el sidecar, la marca falta un momento.
FENCE_WAIT_S = 60.0


def network_fence(
    ready_file: str,
    *,
    wait_s: float = FENCE_WAIT_S,
    sleep: Callable[[float], None] = time.sleep,
    netns: Callable[[], str] = lambda: os.readlink("/proc/self/ns/net"),
) -> str:
    """Vacío si la red de Claude está cerrada; si no, el motivo.

    La marca tiene que nombrar **este** netns: la de un arranque anterior no vale. Sin
    fichero configurado también falla: un despliegue mal montado no abre la red.
    """
    if not ready_file:
        return "la red de Claude no está cerrada: falta ANALYST_EGRESS_READY_FILE"
    current = netns()
    waited = 0.0
    while True:
        try:
            if Path(ready_file).read_text(encoding="utf-8").strip() == current:
                return ""
        except OSError:
            pass
        if waited >= wait_s:
            return "la red de Claude no está cerrada: revisa el servicio analista-egress"
        sleep(1.0)
        waited += 1.0


def config_reader(settings: Settings) -> Callable[[], ConfigStore]:
    """La configuración publicada, abierta la primera vez que hace falta. Las migraciones
    son de `web` y del worker: aquí solo se lee y se publica."""

    @cache
    def _open() -> ConfigStore:
        return PostgresConfigStore(settings.database_url)

    return _open


def build_scheduler(settings: Settings, published: Callable[[], ConfigStore]) -> Scheduler:
    return Scheduler(
        store=PostgresAnalystStore(settings.database_url),
        queue=RedisAnalystQueue(url=settings.redis_url),
        runs=PostgresEvalRunStore(settings.database_url),
        settings=lambda: apply_document(settings, published().read().overrides),
        compare=compare_runs,
        seen_cases=case_names,
    )


def build_service(
    config: AnalystConfig, settings: Settings, published: Callable[[], ConfigStore]
) -> Service:
    layout = Layout(config.root.absolute())
    store = PostgresAnalystStore(settings.database_url)

    def _secrets() -> list[str]:
        """Todo lo que este proceso sabe y no puede salir en un commit ni en el PR."""
        found = [settings.analyst_github_token, settings.database_url, settings.redis_url]
        try:
            found.append(config.gateway_token_file.read_text(encoding="utf-8"))
        except OSError:
            # Sin él no se abre la sesión en la pasarela, y ahí se dice por qué.
            logger.warning("No se puede leer el token de la pasarela")
        # La contraseña también por separado: nadie copia la URL entera.
        for url in (settings.database_url, settings.redis_url):
            found.append(unquote(urlsplit(url).password or ""))
        found.append(load_token(config.session_path) or "")
        return [value.strip() for value in found if value.strip()]

    workspace = GitWorkspace(
        layout,
        repo=config.repo,
        runs=PostgresEvalRunStore(settings.database_url),
        sessions=store,
        base_branch=config.base_branch,
    )
    publisher = GitHubPublisher(
        layout=layout,
        repo=config.repo,
        token=settings.analyst_github_token,
        base_branch=config.base_branch,
    )
    return Service(
        store=store,
        queue=RedisAnalystQueue(url=settings.redis_url),
        gateway=HttpGatewayAdmin(config.gateway_url, config.gateway_token_file),
        workspace=workspace,
        claude=SubprocessClaudeWorker(
            layout=layout, session_path=config.session_path, argv_prefix=(config.claude_bin,)
        ),
        guard=BranchGuard(layout),
        judge=StoreJudgeDesk(PostgresJudgementStore(settings.database_url)),
        publisher=publisher,
        applier=AutoApplier(
            config=published, settings=settings, moved=workspace.moved, publisher=publisher
        ),
        body=pr_body,
        secrets=_secrets,
        fenced=lambda: network_fence(config.egress_ready_file),
        sweep=sweep_user,
    )


def start_when_ready(
    service: Service, *, retry_s: float = 2.0, sleep: Callable[[float], None] = time.sleep
) -> None:
    """Cierra lo que quedó a medias, cuando Redis y Postgres contesten.

    Sin latido mientras espera: el healthcheck lo marca enfermo.
    """
    while True:
        try:
            closed = service.close_abandoned()
        except Exception as exc:  # noqa: BLE001 - al arrancar pueden faltar los dos
            logger.warning("El analista espera a Redis y Postgres (%s)", type(exc).__name__)
            sleep(retry_s)
            continue
        logger.info("Analista arrancado; %d sesión(es) a medias cerradas", len(closed))
        return


def start_heartbeat(path: str = HEARTBEAT_PATH, interval_s: float = 10.0) -> None:
    def _loop() -> None:
        while True:
            try:
                Path(path).write_text(str(time.time()), encoding="utf-8")
            except OSError:
                logger.debug("No se pudo escribir el latido del analista en %s", path)
            time.sleep(interval_s)

    threading.Thread(target=_loop, name="analista-heartbeat", daemon=True).start()


def run_forever(
    service: Service, scheduler: Scheduler, *, sleep: Callable[[float], None] = time.sleep
) -> None:
    while True:
        try:
            scheduler.tick()
        except Exception as exc:  # noqa: BLE001 - lo lanzado a mano sale igual
            logger.warning("No se pudo mirar si toca una sesión: %s", type(exc).__name__)
        try:
            service.poll_once()
        except Exception as exc:  # noqa: BLE001 - Postgres o Redis pueden faltar un momento
            detail = str(exc) if isinstance(exc, AnalystError) else type(exc).__name__
            logger.error("Fallo en una vuelta del analista; se sigue: %s", detail)
            sleep(2.0)


def main() -> None:
    settings = get_settings()
    for name in _SECRET_ENV:
        os.environ.pop(name, None)
    logging.basicConfig(level=settings.log_level)
    # httpx escribe en INFO cada URL que pide.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    published = config_reader(settings)
    service = build_service(load_config(), settings, published)
    start_when_ready(service)
    start_heartbeat()
    run_forever(service, build_scheduler(settings, published))


if __name__ == "__main__":
    main()
