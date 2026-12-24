"""La grabación completa (088 bloque C) y la guardia de las huellas de hoy.

Sin red: los modelos son dobles que contestan según su rol. La guardia fija las
huellas que `grafo` y `correctness` mandan al modelo sobre un caso del gold set:
mientras se regraban los siete casos, un cambio del harness no puede moverlas.
"""

from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path
from typing import Any

import pytest

from agent_review.eval_jobs import CONFIG_CORRECTNESS, CONFIG_GRAFO, EvalRequest, run_eval
from agent_review.eval_recordings import MemoryRecordingStore
from agent_review.eval_runs import MemoryEvalRunStore
from agent_review.ports.llm import LlmReply

ROOT = Path(__file__).resolve().parents[2]
GOLD = ROOT / "tests" / "eval" / "gold"

# Hallazgo P1 anclado a una línea añadida de `s-reembolso`: entra en el umbral
# del verificador, así que la guardia también cubre sus llamadas.
_REEMBOLSO_FINDING = {
    "title": "El corte deja fuera el día del corte",
    "severity": "P1",
    "file": "reembolso.py",
    "line": 16,
    "why_it_matters": "Una compra del día del corte ya no es reembolsable",
    "autofix_class": "advisory",
    "owner": "human",
    "failure_scenario": "compra el mismo día del corte",
    "confidence": 70,
    "evidence": ["reembolso.py:16 dia > corte"],
}


def _orchestrator_reply(text: str) -> str:
    if '"depth"' in text and "lite" in text:
        return json.dumps({"depth": "full", "reason": "cambio de lógica"})
    if '{"intent"' in text:
        return json.dumps({"intent": "Corrige el corte y la ruta del recibo."})
    if '{"reviewers"' in text:
        return json.dumps(
            {
                "reviewers": [
                    {"role": "correctness", "reason": "lógica"},
                    {"role": "security", "reason": "rutas"},
                ]
            }
        )
    return "{}"


class _PorRol:
    """Modelo falso de un rol: contesta lo mismo que contestaría siempre.

    El orquestador elige `full` y un roster corto, las personas encuentran el
    mismo hallazgo y el verificador lo deja sin probar. Así la grabación es
    determinista y sus huellas solo dependen de lo que el harness manda.
    """

    def __init__(self, role: str, calls: list[str] | None = None) -> None:
        self.role = role
        self.calls = calls if calls is not None else []

    def complete(self, **kwargs: Any) -> LlmReply:
        self.calls.append(self.role)
        text = f"{kwargs.get('system', '')}\n{kwargs.get('prompt', '')}"
        if self.role == "orchestrator":
            body = _orchestrator_reply(text)
        elif self.role == "verifier":
            body = json.dumps({"verdict": "unproven", "reason": "no se pudo probar"})
        else:
            body = json.dumps({"findings": [_REEMBOLSO_FINDING]})
        return LlmReply(text=body, prompt_tokens=10, completion_tokens=5)


def _modelos_por_rol(monkeypatch: pytest.MonkeyPatch, calls: list[str] | None = None) -> None:
    from agent_review.models_registry import ModelRegistry

    def port_for(self: ModelRegistry, role: str) -> Any:
        return _PorRol(role, calls) if self.model_for(role) else None

    monkeypatch.setattr(ModelRegistry, "port_for", port_for)


def _grabar(request: EvalRequest) -> tuple[Any, MemoryRecordingStore, MemoryEvalRunStore, str]:
    grabaciones = MemoryRecordingStore()
    runs = MemoryEvalRunStore()
    err = io.StringIO()
    outcome = run_eval(request, out=io.StringIO(), err=err, store=runs, recordings=grabaciones)
    assert outcome.code == 0, err.getvalue()
    [candidata] = grabaciones.list("s-reembolso")
    return candidata, grabaciones, runs, err.getvalue()


def _huella(candidata: Any) -> str:
    pares = sorted(f"{call['role']} {call['fingerprint']}" for call in candidata.content["order"])
    return hashlib.sha256("\n".join(pares).encode("utf-8")).hexdigest()


# --- Guardia: las huellas de `grafo` y `correctness` no se mueven ------------

# Se recalculan solo si se cambia a propósito lo que `grafo` o `correctness`
# mandan al modelo, y entonces hay que regrabar sus casos.
_HUELLAS = {
    "grafo": "e2798e1c711908e2ba84da3db0979e9846e2c894fe5d2cd969d4f9aa54cbc8c3",
    "correctness": "4ea2a2d2930ad234aec3b6594607be77fa56d355fabbf4f63bcf59945a0831e5",
    "correctness-verificador": "dcf10b390d4409b8f436554aa019a0937b61c41d4af6c5d358bcf8bc03e1e030",
}


@pytest.mark.parametrize(
    ("nombre", "campos"),
    [
        ("grafo", {"config": CONFIG_GRAFO}),
        ("correctness", {"config": CONFIG_CORRECTNESS}),
        (
            "correctness-verificador",
            {"config": CONFIG_CORRECTNESS, "tools": True, "verifier": True},
        ),
    ],
)
def test_las_huellas_de_grafo_y_correctness_no_cambian(
    monkeypatch: pytest.MonkeyPatch, nombre: str, campos: dict[str, Any]
) -> None:
    # Las grabaciones de `grafo` se están regrabando con el código de hoy: si
    # algo del harness cambiara un prompt, un system, un tope o un esquema, el
    # replay de esas grabaciones saldría `invalida` por huella.
    _modelos_por_rol(monkeypatch)
    candidata, _grabaciones, _runs, _err = _grabar(
        EvalRequest(
            mode="record",
            cases=("s-reembolso",),
            sink="candidate",
            origin="escritorio",
            **campos,
        )
    )
    assert _huella(candidata) == _HUELLAS[nombre], _huella(candidata)
