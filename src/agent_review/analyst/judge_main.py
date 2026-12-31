"""El proceso `juez` (090 AN14): recoge encargos y contesta con agregados.

Es root y lee la base. El grafo de la rama corre dentro de este contenedor, con otro
usuario, sin base y con la pasarela como única red.
"""

from __future__ import annotations

import logging
import os
import socket
import time
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from agent_review.analyst.autonomy import measured_values
from agent_review.analyst.claude import sweep_user
from agent_review.analyst.config import AnalystConfig, load_config
from agent_review.analyst.gateway_client import HttpGatewayAdmin
from agent_review.analyst.judge import Baseline, HeldCases, Judge, eval_tools
from agent_review.analyst.judge_run import JUDGE_USER, SubprocessChild
from agent_review.analyst.judge_store import PostgresJudgementStore
from agent_review.analyst.layout import Layout
from agent_review.analyst.main import config_reader, network_fence, start_heartbeat
from agent_review.analyst.model import AnalystError
from agent_review.analyst.ports import GatewayGrant
from agent_review.analyst.verdict import not_judged
from agent_review.config_store import ConfigReadError, ConfigStore
from agent_review.eval_heldout import HeldoutStore, PostgresHeldoutStore
from agent_review.settings import Settings, get_settings

logger = logging.getLogger(__name__)

HEARTBEAT_PATH = "/tmp/reviews-juez-heartbeat"
RESTARTED = "el juez se reinició a mitad: la rama no se juzga dos veces"


class PinnedGateway(HttpGatewayAdmin):
    """Da la pasarela por su dirección. El hijo no tiene DNS: un nombre puede llevar datos."""

    resolve: Callable[[str], str] = staticmethod(socket.gethostbyname)

    def open(self, session_id: str, *, max_calls: int, ttl_s: float) -> GatewayGrant:
        grant = super().open(session_id, max_calls=max_calls, ttl_s=ttl_s)
        parts = urlsplit(grant.base_url)
        try:
            address = self.resolve(parts.hostname or "")
        except OSError as exc:
            raise AnalystError("no se encuentra la pasarela en la red del stack") from exc
        port = f":{parts.port}" if parts.port else ""
        return replace(
            grant, base_url=urlunsplit((parts.scheme, address + port, parts.path, "", ""))
        )


def child_fence(ready_file: str) -> str:
    if network_fence(ready_file):
        return "la red del hijo del juez no está cerrada: revisa el servicio juez-egress"
    return ""


def held_from(store: HeldoutStore) -> HeldCases:
    """Los apartados, escritos en la carpeta privada que da el `juez`. Solo salen rutas."""

    def read(target: Path) -> list[Path]:
        try:
            return [item.path for item in store.materialize(target)]
        except Exception as exc:
            # El texto puede citar un caso o la dirección de la base: solo sale la clase.
            logger.error("No se pudieron leer los casos apartados: %s", type(exc).__name__)
            raise AnalystError("no se pudieron leer los casos apartados") from None

    return read


def published_baseline(settings: Settings, config: Callable[[], ConfigStore]) -> Baseline:
    try:
        now = config().read()
    except ConfigReadError:
        raise AnalystError("no se pudo leer la configuración publicada") from None
    return Baseline(now.revision, measured_values(settings, now.overrides))


def build_judge(
    config: AnalystConfig, database_url: str, baseline: Callable[[], Baseline]
) -> Judge:
    held_cases = held_from(PostgresHeldoutStore(database_url))
    return Judge(
        store=PostgresJudgementStore(database_url),
        gateway=PinnedGateway(config.gateway_url, config.gateway_token_file),
        outbox=Layout(config.root.absolute()).outbox,
        tools=eval_tools(held_cases),
        baseline=baseline,
        child=SubprocessChild,
        sweep=lambda: sweep_user(JUDGE_USER),
        fenced=lambda: child_fence(config.egress_ready_file),
    )


def start_when_ready(
    judge: Judge, *, retry_s: float = 2.0, sleep: Callable[[float], None] = time.sleep
) -> None:
    """Contesta lo que quedó a medias, cuando Postgres responda y esté migrado."""
    while True:
        try:
            closed = judge.store.close_started(not_judged(RESTARTED))
        except AnalystError as exc:
            logger.warning("El juez espera a la base: %s", exc)
            sleep(retry_s)
            continue
        logger.info("Juez arrancado; %d encargo(s) a medias contestados", len(closed))
        return


def run_forever(
    judge: Judge, *, poll_s: float = 5.0, sleep: Callable[[float], None] = time.sleep
) -> None:
    while True:
        try:
            if judge.poll_once():
                continue
        except Exception as exc:  # noqa: BLE001 - la base puede faltar un momento
            # Solo un motivo escrito a propósito: otro texto podría citar un caso.
            detail = str(exc) if isinstance(exc, AnalystError) else type(exc).__name__
            logger.error("Fallo en una vuelta del juez; se sigue: %s", detail)
        sleep(poll_s)


def main() -> None:
    settings = get_settings()
    os.environ.pop("DATABASE_URL", None)
    logging.basicConfig(level=settings.log_level)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    published = config_reader(settings)
    judge = build_judge(
        load_config(), settings.database_url, lambda: published_baseline(settings, published)
    )
    start_when_ready(judge)
    start_heartbeat(HEARTBEAT_PATH)
    run_forever(judge)


if __name__ == "__main__":
    main()
