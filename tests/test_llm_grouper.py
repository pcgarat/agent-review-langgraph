"""Agrupador de hallazgos repetidos (096 D8–D12)."""

from __future__ import annotations

import json
import threading
from typing import Any

import pytest

from agent_review.adapters.budget_memory import InMemoryBudget
from agent_review.adapters.llm_grouper import GROUPER_SYSTEM, LlmGrouper, parse_groups
from agent_review.domain.models import AutofixClass, Finding, Owner, Severity
from agent_review.errors import TransientError
from agent_review.graph.build import _MAX_JOINED, _joined_sites
from agent_review.output_budgets import GROUPER_MAX_TOKENS
from agent_review.ports.llm import FingerprintMismatch, LlmReply
from agent_review.ranking import join_groups


class _Llm:
    """Sirve las respuestas en orden. Una excepción se lanza."""

    def __init__(self, *replies: str | Exception) -> None:
        self.replies = list(replies)
        self.calls: list[dict[str, Any]] = []

    def complete(self, **kwargs: Any) -> LlmReply:
        self.calls.append(kwargs)
        reply = self.replies[len(self.calls) - 1]
        if isinstance(reply, Exception):
            raise reply
        return LlmReply(text=reply, prompt_tokens=10, completion_tokens=5, cached_tokens=4)


def _finding(name: str, file: str = "src/a.py", line: int = 1) -> Finding:
    return Finding(
        id=name,
        title=f"titulo {name}",
        severity=Severity.P1,
        file=file,
        line=line,
        why_it_matters="falla",
        autofix_class=AutofixClass.ADVISORY,
        owner=Owner.DOWNSTREAM_RESOLVER,
        confidence=75,
        evidence=[f"{file}:{line} x"],
        failure_scenario="entrada -> malo",
    )


def _groups(*groups: list[int]) -> str:
    return json.dumps({"groups": groups})


_CUATRO = [_finding(name, line=n * 100) for n, name in enumerate("abcd", start=1)]


def test_une_lo_que_junta_cualquiera_de_las_dos_pasadas() -> None:
    llm = _Llm(_groups([0, 1]), _groups([1, 2]))
    grouping = LlmGrouper(llm).group(_CUATRO)
    assert grouping.groups == ((0, 1, 2),)
    assert (grouping.tokens, grouping.cached) == (30, 8)
    # Las dos preguntan lo mismo: los hallazgos, sin código.
    assert llm.calls[0] == llm.calls[1]
    assert llm.calls[0]["system"] == GROUPER_SYSTEM
    assert llm.calls[0]["max_tokens"] == GROUPER_MAX_TOKENS
    first = json.loads(llm.calls[0]["prompt"])[0]
    assert first == {
        "id": 0,
        "file": "src/a.py",
        "line": 100,
        "severity": "P1",
        "title": "titulo a",
        "why": "falla",
        "scenario": "entrada -> malo",
    }


def test_con_menos_de_dos_hallazgos_no_llama() -> None:
    llm = _Llm()
    assert LlmGrouper(llm).group(_CUATRO[:1]).groups == ()
    assert llm.calls == []


@pytest.mark.parametrize("fallo", [TransientError("503"), ValueError("roto"), "no es json"])
def test_una_pasada_que_falla_no_propone_y_la_otra_vale(fallo: str | Exception) -> None:
    assert LlmGrouper(_Llm(fallo, _groups([0, 3]))).group(_CUATRO).groups == ((0, 3),)
    assert LlmGrouper(_Llm(fallo, fallo)).group(_CUATRO).groups == ()


def test_una_grabacion_que_no_casa_no_se_traga() -> None:
    with pytest.raises(FingerprintMismatch):
        LlmGrouper(_Llm(FingerprintMismatch("otra"))).group(_CUATRO)


def test_sin_presupuesto_no_llama_y_un_fallo_devuelve_la_reserva() -> None:
    llm = _Llm(_groups([0, 1]))
    assert LlmGrouper(llm, budget=InMemoryBudget(10)).group(_CUATRO, review_key="k").groups == ()
    assert llm.calls == []

    budget = InMemoryBudget(100_000)
    LlmGrouper(_Llm(ValueError("x"), _groups()), budget=budget).group(_CUATRO, review_key="k")
    assert budget.remaining("k") == 100_000 - 15


def test_con_ancho_las_dos_pasadas_van_a_la_vez() -> None:
    juntas = threading.Barrier(2, timeout=5)

    class Llm:
        def complete(self, **kwargs: Any) -> LlmReply:
            juntas.wait()
            return LlmReply(text=_groups([0, 1]))

    assert LlmGrouper(Llm(), width=3).group(_CUATRO).groups == ((0, 1),)


def test_la_respuesta_se_lee_con_cuidado() -> None:
    assert parse_groups('Claro:\n{"groups": [["0", 2]]}\n', 3) == [[0, 2]]
    # Fuera de rango, repetido en otro grupo, booleano o grupo de uno: se ignora.
    assert parse_groups('{"groups": [[0, 1, 9], [1, 2], [true, 2], "x"]}', 3) == [[0, 1]]
    assert parse_groups('{"groups": []}', 3) == []
    for text in ("", "{", '{"findings": []}', "[]"):
        assert parse_groups(text, 3) is None


def test_unir_grupos_es_transitivo() -> None:
    assert join_groups([[3, 4], [0, 1], [1, 3], [7, 8]]) == ((0, 1, 3, 4), (7, 8))
    assert join_groups([]) == ()


def _names(sites: list[list[Finding]]) -> list[list[str | None]]:
    return [[finding.id for finding in site] for site in sites]


def test_la_cercania_y_el_agrupador_se_suman() -> None:
    a, vecino = _finding("a", line=10), _finding("vecino", line=12)
    otro = _finding("otro", file="tests/a.py", line=90)
    suelto = _finding("suelto", file="src/z.py")
    findings = [a, otro, suelto, vecino]
    assert _names(_joined_sites(findings, ())) == [["a", "vecino"], ["otro"], ["suelto"]]
    assert _names(_joined_sites(findings, [[1, 3]])) == [["a", "otro", "vecino"], ["suelto"]]


def test_un_grupo_demasiado_grande_se_queda_con_la_cercania() -> None:
    findings = [_finding(f"f{n}", line=n * 100 + 1) for n in range(_MAX_JOINED + 3)]
    justo = _joined_sites(findings, [range(_MAX_JOINED)])
    assert [len(site) for site in justo] == [_MAX_JOINED, 1, 1, 1]
    # Uno más, y esos vuelven a ir solos. El otro grupo no se toca.
    ultimos = [_MAX_JOINED + 1, _MAX_JOINED + 2]
    pasado = _joined_sites(findings, [range(_MAX_JOINED + 1), ultimos])
    assert [len(site) for site in pasado] == [1] * (_MAX_JOINED + 1) + [2]
