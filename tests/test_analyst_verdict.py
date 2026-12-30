"""Cómo decide el `juez` con los recuentos (090 D5–D7)."""

from __future__ import annotations

import importlib
from typing import Any

import pytest

from agent_review.analyst.model import Usage
from agent_review.analyst.verdict import (
    BETTER,
    INVALID,
    SMALL_SAMPLE,
    UNCLEAR,
    WORSE,
    GroupScore,
    Verdict,
    conclude,
    score_group,
)
from agent_review.eval_jobs import load_modules


@pytest.fixture(scope="module")
def ruido() -> Any:
    """La regla de verdad: el `juez` usa la del examen, no una copia."""
    load_modules()
    return importlib.import_module("examen").verdict_with_noise


def _c(tp: int, fn: int, fp: int = 0, trampas: int = 0) -> dict[str, int]:
    return {"tp": tp, "fn": fn, "fp": fp, "fp_labeled": trampas}


def test_suma_los_casos_de_cada_pasada(ruido: Any) -> None:
    fabrica = [[_c(1, 3), _c(2, 2)]] * 3
    candidata = [[_c(3, 1), _c(3, 1)]] * 3
    score = score_group(fabrica, candidata, noise_rule=ruido)
    assert (score.verdict, score.cases, score.labels) == (BETTER, 2, 8)
    assert (score.factory["recall"], score.candidate["recall"]) == (0.375, 0.75)


def test_un_cambio_dentro_del_ruido_no_es_mejora(ruido: Any) -> None:
    fabrica = [[_c(2, 6)], [_c(4, 4)], [_c(3, 5)]]
    candidata = [[_c(4, 4)], [_c(3, 5)], [_c(3, 5)]]
    assert score_group(fabrica, candidata, noise_rule=ruido).verdict == UNCLEAR


def test_ganar_recall_a_cambio_de_trampas_no_es_mejora(ruido: Any) -> None:
    fabrica = [[_c(4, 4)]] * 3
    candidata = [[_c(6, 2, fp=1, trampas=1)]] * 3
    assert score_group(fabrica, candidata, noise_rule=ruido).verdict == UNCLEAR


def test_solo_mas_trampas_empeora(ruido: Any) -> None:
    fabrica = [[_c(4, 4)]] * 3
    candidata = [[_c(4, 4, fp=1, trampas=1)]] * 3
    assert score_group(fabrica, candidata, noise_rule=ruido).verdict == WORSE


def test_con_pocas_etiquetas_no_hay_veredicto(ruido: Any) -> None:
    score = score_group([[_c(0, 4)]] * 3, [[_c(4, 0)]] * 3, noise_rule=ruido)
    assert score.verdict == SMALL_SAMPLE


@pytest.mark.parametrize(
    ("vistos", "apartados", "sale"),
    [
        (BETTER, BETTER, BETTER),
        (BETTER, UNCLEAR, UNCLEAR),
        (BETTER, WORSE, WORSE),
        (BETTER, SMALL_SAMPLE, SMALL_SAMPLE),
        (BETTER, INVALID, INVALID),
    ],
)
def test_manda_el_peor_de_los_dos_grupos(vistos: str, apartados: str, sale: str) -> None:
    assert conclude(GroupScore(vistos), GroupScore(apartados)) == sale


def test_el_veredicto_va_y_vuelve_por_json() -> None:
    import json

    verdict = Verdict(
        BETTER,
        seen=GroupScore(BETTER, 7, 40, factory={"recall": 0.5}, noise={"recall": 0.1}),
        usage=Usage(calls=9),
        proposal={"name": "x", "diales": {"verifier_max_findings": 9}},
    )
    assert Verdict.from_dict(json.loads(json.dumps(verdict.to_dict()))) == verdict
