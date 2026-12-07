"""Lanzar una review desde el panel pegando la URL del pull request.

El panel no resuelve el commit: no tiene credencial de VCS (ADR-0020). Encola un
`ReviewRequest` con `launch=True` y un `pipeline_id` por motor (`panel` con `llm`,
`panel-claude` con `claude`, 036 D9), así el mismo commit se puede revisar con los
dos. El motor publicado viaja también en `engine`. El worker lee
el head en el VCS antes de invocar el grafo, y ese commit es la identidad de la
ejecucion. Un segundo clic sobre el mismo commit reutiliza el hilo y no publica
otra vez. El pipeline del CI, si corre, sigue siendo otra ejecucion (ADR-0005).
"""

from __future__ import annotations

import logging
from collections.abc import Callable

from agent_review.domain.models import ReviewRequest
from agent_review.pr_url import PullRequestUrlError, parse_pull_request_url
from agent_review.queue import ReviewQueue

logger = logging.getLogger(__name__)

# Una ejecucion por commit y motor, distinta de cualquier pipeline del CI.
PANEL_PIPELINE_ID = "panel"
PANEL_PIPELINE_IDS = {"llm": PANEL_PIPELINE_ID, "claude": "panel-claude"}


class LaunchError(Exception):
    """La URL no se puede lanzar; el endpoint responde `400`."""


class LaunchService:
    """Encola el lanzamiento. El SHA lo pone el worker."""

    def __init__(self, queue: ReviewQueue, *, expected_repo: str | Callable[[], str]) -> None:
        """`expected_repo` puede ser una función: se pregunta en cada lanzamiento,
        porque el proveedor y la identidad cambian sin reiniciar el panel (053 D13)."""
        self._queue = queue
        self._expected_repo = expected_repo

    def launch(self, url: str, *, actor: str, engine: str = "llm") -> ReviewRequest:
        if engine not in PANEL_PIPELINE_IDS:
            raise LaunchError(f"Motor {engine!r} desconocido")
        try:
            parsed = parse_pull_request_url(url)
        except PullRequestUrlError as exc:
            raise LaunchError(str(exc)) from exc
        repo = parsed.repo
        source = self._expected_repo
        expected = (source() if callable(source) else source).strip()
        if expected:
            if repo.casefold() != expected.casefold():
                raise LaunchError(
                    f"Repo {repo!r} no admitido: este despliegue solo revisa {expected}"
                )
            repo = expected
        request = ReviewRequest(
            repo=repo,
            pr_id=parsed.pr_id,
            head_sha="",
            pipeline_id=PANEL_PIPELINE_IDS[engine],
            launch=True,
            engine=engine,
        )
        self._queue.enqueue(request)
        logger.info(
            "Review lanzada por %s: %s#%s con el motor %s", actor, repo, parsed.pr_id, engine
        )
        return request
