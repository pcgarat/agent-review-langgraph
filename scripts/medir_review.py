#!/usr/bin/env python3
"""Repite una review ``llm`` guardada, entera y sin publicar (098 D15, D16).

Lee del checkpoint de Postgres el PR, el commit y el diff de un hilo y corre el grafo
desde el principio con la configuración publicada. El diff y el título del PR son los
guardados, así que mide el commit de entonces aunque la rama haya avanzado. Las personas
no ven comentarios de review: los de después dirían qué se corrigió.

No escribe en el PR, en el hilo ni en los resultados por grupo: todo queda en memoria.
Sí llama al modelo y gasta como una review completa, con un ``pipeline_id`` propio.

Se lanza como ``medir_verify.py``, cambiando el script::

    … python scripts/medir_review.py --hilo '<thread_id>'

Imprime una línea JSON con el gasto, la profundidad y su motivo, los publicables y, por
hallazgo, el veredicto con su motivo y sus citas (099 D6).
"""

from __future__ import annotations

import argparse
import importlib
import json
import logging
import sys
import time
from collections.abc import Mapping, Sequence
from typing import Any

from langgraph.checkpoint.memory import InMemorySaver
from medir_verify import _estado, _publicables, veredictos

from agent_review.checkpointer import build_serde
from agent_review.domain.models import ReviewContext, ReviewRequest
from agent_review.domain.tally import finding_tally
from agent_review.engines import published_settings
from agent_review.group_review_store import MemoryGroupReviewStore
from agent_review.settings import Settings

# El paquete exporta la función `main` con el mismo nombre que el módulo.
worker = importlib.import_module("agent_review.worker.main")


class _SoloLectura:
    """El VCS real para leer ficheros; lo demás sale del estado guardado."""

    def __init__(self, vcs: Any, request: ReviewRequest, diff: str, context: ReviewContext) -> None:
        self._vcs = vcs
        self._request = request
        self._diff = diff
        self._context = context

    def __getattr__(self, name: str) -> Any:
        if name.startswith("post_"):
            return lambda *args, **kwargs: None
        return getattr(self._vcs, name)

    def get_pull_request(self, repo: str, pr_id: int) -> Any:
        info = self._vcs.get_pull_request(repo, pr_id)
        return info.model_copy(
            update={
                "head_sha": self._request.head_sha,
                "base_sha": self._request.base_sha,
                "title": self._context.pr_title or info.title,
                "description": self._context.pr_description,
            }
        )

    def get_diff(self, repo: str, pr_id: int) -> str:
        return self._diff

    def review_comments(self, repo: str, pr_id: int) -> None:
        return None

    def list_review_markers(self, repo: str, pr_id: int) -> list[Any]:
        return []

    def resolve_inline_anchor(self, *args: Any, **kwargs: Any) -> None:
        return None


class _Mudo:
    """Progreso y chat que no salen de aquí: la medida no aparece en el escritorio."""

    def __getattr__(self, name: str) -> Any:
        return lambda *args, **kwargs: None


def medir(settings: Settings, guardado: Mapping[str, Any]) -> dict[str, Any]:
    original = ReviewRequest.model_validate(guardado["request"])
    request = original.model_copy(update={"pipeline_id": f"medida-{int(time.time())}"})
    context = ReviewContext.model_validate(guardado.get("review_context") or {})
    vcs = _SoloLectura(worker.build_vcs(settings), request, guardado["diff"], context)
    # Un par persona × grupo ya guardado saldría sin llamar al modelo.
    worker._group_store = lambda _settings: MemoryGroupReviewStore()
    grafo = worker.build_runtime(
        # `report`: nada se arregla ni espera a una persona.
        settings.model_copy(update={"max_autonomy": "report", "review_engine": "llm"}),
        vcs=vcs,  # type: ignore[arg-type]
        chat=_Mudo(),  # type: ignore[arg-type]
        progress=_Mudo(),
        cancellation=None,
        checkpointer=InMemorySaver(serde=build_serde()),
    )
    inicio = time.monotonic()
    config = {"configurable": {"thread_id": request.review_key}}
    final = grafo.invoke({"request": request, "findings": []}, config=config)
    return {
        "review_key": request.review_key,
        "pared_s": round(time.monotonic() - inicio, 1),
        "node_tokens": final.get("node_tokens"),
        "tokens_spent": final.get("tokens_spent"),
        "sin_presupuesto": sorted(final.get("budget_exhausted") or ()),
        "profundidad": final.get("review_depth"),
        "motivo_profundidad": final.get("review_depth_reason"),
        "personas": sorted(final.get("skill_roster") or final.get("admitted_personas") or ()),
        "hallazgos": len(final.get("findings") or []),
        "sin_ancla": len(final.get("unanchored") or {}),
        "descartados": [item.model_dump() for item in final.get("discarded") or []],
        "destino": finding_tally({**final, "published": True}).model_dump(),
        "publicables": _publicables(final),
        "por_hallazgo": veredictos(final),
        "todos": [
            f"{item.severity.value} {item.verification.value} {item.file}:{item.line} {item.title}"
            for item in final.get("merged") or []
        ],
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--hilo", required=True, help="thread_id de la review guardada")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, stream=sys.stderr)
    settings = published_settings(Settings())
    print(json.dumps(medir(settings, _estado(settings, args.hilo)), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
