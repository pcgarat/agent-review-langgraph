"""El hijo del `juez`: una pasada del grafo sobre un caso (090 AN14).

Se ejecuta por su ruta, con el código de `main`, y el `agent_review` que importa es el del
árbol que se mide. Corre sin privilegios, sin base, sin git y sin más red que la pasarela.
Recibe un caso **sin etiquetas** y devuelve hallazgos. No puntúa: quien lo llama no se fía
de nada de lo que sale de aquí.

    entrada (stdin):  {"case": "<dir>", "published": {dial: valor}, "candidate": {…} | null}
    salida (stdout):  {"ok": true, "published": [Finding, …]} o {"ok": false, "code": "…"}
"""

from __future__ import annotations

import importlib
import json
import os
import sys
from pathlib import Path
from typing import Any


def review(
    case_dir: Path, published: dict[str, Any], candidate: dict[str, Any] | None
) -> dict[str, Any]:
    # De `tests/eval` de `main`: están en el PYTHONPATH que pone el padre.
    harness = importlib.import_module("harness")
    examen = importlib.import_module("examen")
    candidata = importlib.import_module("candidata")
    from agent_review.eval_jobs import graph_settings
    from agent_review.models_registry import ModelRegistry
    from agent_review.panel_config import apply_document
    from agent_review.settings import Settings

    case = harness.load_case(case_dir)
    settings = apply_document(Settings(), published)
    if candidate is not None:
        settings = candidata.apply_candidata(settings, candidata.Candidata(**candidate))
    # Lo que fija el caso manda en los dos lados. Si la propuesta lo pisara, un tamaño de
    # lote se compararía con el del caso y no con el publicado.
    settings = graph_settings(case, settings)
    roles = dict(ModelRegistry.from_settings(settings, gated=False).roles)
    ports: dict[str, Any] = {}

    def live(role: str) -> Any:
        registry = ModelRegistry.from_settings(settings, gated=False)
        ports[role] = examen.LivePort(registry.port_for(role))
        return ports[role]

    models = harness.CaseModels(roles, live)
    run = harness.run_graph_case(case, settings=settings, models=models)
    # El grafo degrada un fallo del proveedor a «sin hallazgos»: puntuarlo sería falso.
    if run.failed:
        return {"ok": False, "code": "lotes"}
    if any(harness.verifier_failed(item) for item in run.verifications.values()):
        return {"ok": False, "code": "modelo"}
    # El verificador repite la verificación entera tras un fallo: de él vale lo de arriba.
    if any(port.failure for role, port in ports.items() if role != "verifier"):
        return {"ok": False, "code": "modelo"}
    return {"ok": True, "published": [item.model_dump(mode="json") for item in run.published]}


def main() -> None:
    # El grafo puede imprimir. La salida de verdad se guarda aparte y stdout se cierra.
    answer = os.fdopen(os.dup(1), "w", encoding="utf-8")
    silent = os.open(os.devnull, os.O_WRONLY)
    os.dup2(silent, 1)
    job = json.load(sys.stdin)
    try:
        result = review(Path(job["case"]), job["published"], job.get("candidate"))
    except Exception as exc:  # noqa: BLE001 - el motivo no puede salir: citaría el caso
        code = "modelo" if type(exc).__name__.startswith("Llm") else "grafo"
        result = {"ok": False, "code": code}
    with answer:
        json.dump(result, answer, ensure_ascii=False)


if __name__ == "__main__":
    main()
