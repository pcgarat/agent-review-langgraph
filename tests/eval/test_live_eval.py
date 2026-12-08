"""Corrida real del gold set.

Fuera de CI (marca `live`). No compara con un baseline: no hay medida congelada.
Cada caso tiene que terminar y decir su cobertura. El número no se afirma: n=1
y el modelo no es determinista.
"""

from __future__ import annotations

import os
from pathlib import Path

import goldset
import harness
import pytest

from agent_review.models_registry import ModelRegistry
from agent_review.policy.engine import PolicyEngine
from agent_review.settings import get_settings

pytestmark = pytest.mark.live

ROOT = Path(__file__).parents[2]
ROLE = "correctness"


def _policy(case: harness.Case) -> PolicyEngine:
    del case
    return PolicyEngine.from_file(ROOT / "tests" / "fixtures" / "autonomy.yaml")


@pytest.mark.skipif(
    not os.environ.get("LLM_API_KEY"),
    reason="define LLM_API_KEY para la corrida real",
)
@pytest.mark.parametrize("case_dir", goldset.discover(), ids=lambda path: path.name)
def test_la_corrida_real_emite_el_informe(case_dir: Path) -> None:
    case = harness.load_case(case_dir)
    port = ModelRegistry.from_settings(get_settings()).port_for(ROLE)
    assert port is not None, f"el rol {ROLE!r} no tiene modelo declarado"

    report = harness.evaluate(case, llm=port, policy=_policy(case), mode="live")

    assert report.case == case.name
    assert report.metrics["coverage"] is not None
