#!/usr/bin/env python3
"""Mide el nodo ``verify`` con los candidatos de una review guardada (080 GM17).

Lee del checkpoint de Postgres el último estado de un hilo, vacía
``verifications`` y vuelve a correr ``verify`` una vez por cada ancho de
``--anchos`` (``verifier_max_concurrent``). Imprime, por corrida, una línea JSON:
pared, candidatos, tokens, caché, lecturas y veredictos.

Con ``--desde-hallazgos`` repite también ``merge`` y ``policy``: vuelve a anclar lo que
escribieron las personas, llama al agrupador si tiene modelo y añade qué pasó con cada
hallazgo y los que se publicarían (098 D14).

No escribe en el hilo ni publica nada. Sí llama al modelo y gasta del contador
del verificador: cada corrida usa un ``pipeline_id`` propio (``medida-<ancho>-<t>``),
así que su ``review_key`` y su saldo no son los de la review original.

Corre dentro de la red de la pila, con el código del árbol de trabajo encima del
de la imagen::

    docker compose run --rm --no-deps \\
      -v "$PWD/src:/app/src:ro" -v "$PWD/scripts:/app/scripts:ro" \\
      -e PYTHONPATH=/app/src worker \\
      python scripts/medir_verify.py --hilo '<thread_id>' --anchos 1,3
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from collections import Counter
from collections.abc import Mapping, Sequence
from typing import Any

from agent_review.checkpointer import build_reader_checkpointer
from agent_review.domain.models import PublicationMode
from agent_review.domain.tally import finding_tally
from agent_review.engines import published_settings
from agent_review.graph.build import build_graph
from agent_review.group_plan import reanchor
from agent_review.policy.engine import load_policy
from agent_review.settings import Settings
from agent_review.worker.main import (
    _verify_budget,
    build_grouper,
    build_registry,
    build_vcs,
    build_verifier,
)


def _args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--hilo", required=True, help="thread_id de la review guardada")
    parser.add_argument(
        "--anchos",
        default="1,3",
        help="anchos de verifier_max_concurrent, separados por comas (por defecto 1,3)",
    )
    parser.add_argument(
        "--desde-hallazgos",
        action="store_true",
        help="re-ancla los hallazgos y repite merge, agrupador, verify y policy",
    )
    return parser.parse_args(argv)


def _anchos(texto: str) -> list[int]:
    anchos = [int(parte) for parte in texto.split(",") if parte.strip()]
    if not anchos or any(ancho < 1 for ancho in anchos):
        raise SystemExit("--anchos: enteros mayores o iguales que 1")
    return anchos


def _estado(settings: Settings, hilo: str) -> dict[str, Any]:
    saver = build_reader_checkpointer(settings.database_url)
    if saver is None:
        raise SystemExit("sin DATABASE_URL: no hay checkpoints que leer")
    tupla = saver.get_tuple({"configurable": {"thread_id": hilo}})
    if tupla is None:
        raise SystemExit(f"no hay checkpoint del hilo {hilo!r}")
    estado = dict(tupla.checkpoint.get("channel_values") or {})
    if "request" not in estado:
        raise SystemExit(f"el hilo {hilo!r} no tiene `request`: no es una review")
    return estado


def _con_clave_propia(estado: Mapping[str, Any], ancho: int) -> dict[str, Any]:
    """El estado sin veredictos y con una `review_key` que no gasta el saldo original."""
    copia = dict(estado)
    copia["verifications"] = {}
    request = copia["request"]
    datos = request.model_dump() if hasattr(request, "model_dump") else dict(request)
    # La clave sale de repo, PR, commit y `pipeline_id`: con otro `pipeline_id`
    # el contador `budget:verify:<review_key>` es uno nuevo.
    datos["pipeline_id"] = f"medida-{ancho}-{int(time.time())}"
    copia["request"] = datos
    return copia


def _veredicto(resultado: Any) -> str:
    verdict = getattr(resultado, "verdict", None)
    if verdict is None and isinstance(resultado, Mapping):
        verdict = resultado.get("verdict")
    return str(getattr(verdict, "value", verdict))


def _publicables(estado: Mapping[str, Any]) -> list[str]:
    """Una línea por hallazgo que la política deja publicar, con su severidad efectiva."""
    fuera = {
        decision.finding_id: decision
        for decision in estado["decisions"]
        if decision.publication is not PublicationMode.DROP
    }
    return [
        f"{(fuera[item.id].severity or item.severity).value} {item.file}:{item.line} {item.title}"
        for item in estado["merged"]
        if item.id in fuera
    ]


def _destinos(estado: Mapping[str, Any]) -> list[str]:
    """Una línea por hallazgo de `merged`: regla, sitio, título y motivo del verificador."""
    reglas = {decision.finding_id: decision.matched_rule for decision in estado["decisions"]}
    veredictos = estado.get("verifications") or {}
    return [
        f"{item.severity.value} {reglas.get(item.id, '')} {item.file}:{item.line} {item.title}"
        f" | {getattr(veredictos.get(item.id), 'reason', '')}"
        for item in estado["merged"]
    ]


def veredictos(estado: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Por hallazgo de `merged`: qué dijo el verificador, con qué pruebas y qué hizo la política."""
    decisiones = {decision.finding_id: decision for decision in estado.get("decisions") or []}
    juzgados = estado.get("verifications") or {}
    filas: list[dict[str, Any]] = []
    for item in estado.get("merged") or []:
        fila: dict[str, Any] = {
            "id": item.id,
            "sitio": f"{item.file}:{item.line}",
            "titulo": item.title,
            "severidad": item.severity.value,
        }
        if (resultado := juzgados.get(item.id)) is not None:
            fila |= resultado.model_dump(
                mode="json",
                include={"verdict", "impact", "trigger", "reason", "failure_scenario", "evidence"},
            )
        if (decision := decisiones.get(item.id)) is not None:
            fila |= {
                "publicado": decision.publication is not PublicationMode.DROP,
                "regla": decision.matched_rule,
            }
        filas.append(fila)
    return filas


def medir(
    settings: Settings, estado: Mapping[str, Any], ancho: int, *, desde_hallazgos: bool = False
) -> dict[str, Any]:
    registry = build_registry(settings)
    vcs = build_vcs(settings)
    budget = _verify_budget(settings, None)
    verifier = build_verifier(settings, registry=registry, vcs=vcs, budget=budget)
    if verifier is None:
        raise SystemExit("el rol `verifier` no tiene modelo: no hay nada que medir")
    grafo = build_graph(
        vcs=vcs,
        reviewers=[],
        policy=load_policy(settings.autonomy_policy, max_autonomy=settings.max_autonomy),
        verifier=verifier,
        grouper=(
            build_grouper(settings, registry=registry, budget=budget) if desde_hallazgos else None
        ),
        verifier_max_findings=settings.verifier_max_findings,
        verifier_max_concurrent=ancho,
        verifier_require_verified_for=settings.verifier_require_verified_for_list,
    )
    nodo = grafo.nodes["verify"].runnable
    entrada = _con_clave_propia(estado, ancho)
    if desde_hallazgos:
        hallazgos, sin_ancla = reanchor(list(entrada["findings"]), entrada.get("diff") or "")
        entrada |= {"findings": hallazgos, "unanchored": sin_ancla, "merge_dropped": []}
        entrada |= grafo.nodes["merge"].runnable.invoke(entrada)
    inicio = time.monotonic()
    salida = nodo.invoke(entrada)
    pared = time.monotonic() - inicio
    veredictos = salida.get("verifications") or {}
    lecturas = (salida.get("tool_usage") or {}).get("verify")
    medida = {
        "ancho": ancho,
        "pared_s": round(pared, 1),
        "candidatos": len(veredictos),
        "tokens": (salida.get("node_tokens") or {}).get("verify", 0),
        "cache": (salida.get("cached_tokens") or {}).get("verify", 0),
        "turnos": getattr(lecturas, "turns", 0),
        "lecturas": getattr(lecturas, "tool_calls", 0),
        "veredictos": dict(Counter(_veredicto(v) for v in veredictos.values())),
        "fuera_del_tope": len(salida.get("verification_omitted") or []),
    }
    if desde_hallazgos:
        final = {**entrada, **salida, "published": True, "human_decisions": None}
        final |= grafo.nodes["policy"].runnable.invoke(final)
        medida |= {
            "sin_ancla": len(sin_ancla),
            "tras_merge": len(entrada["merged"]),
            "destino": finding_tally({**final, "quota_left_out": 0}).model_dump(),
            "publicables": _publicables(final),
            "motivos": _destinos(final),
            "por_hallazgo": veredictos(final),
            "fundidos": [str(item.get("title")) for item in final.get("merge_dropped") or []],
        }
    return medida


def main(argv: Sequence[str] | None = None) -> int:
    args = _args(argv)
    anchos = _anchos(args.anchos)
    # Los avisos del agrupador y del verificador, por la salida de error.
    logging.basicConfig(level=logging.INFO, stream=sys.stderr)
    settings = published_settings(Settings())
    estado = _estado(settings, args.hilo)
    for ancho in anchos:
        print(
            json.dumps(
                medir(settings, estado, ancho, desde_hallazgos=args.desde_hallazgos),
                ensure_ascii=False,
            ),
            flush=True,
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
