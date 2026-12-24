"""Guías de `depth`, `intent` y `select` como documentos de fábrica (088 AF24–AF27).

Lo que llega al modelo con la fábrica tiene que ser, byte a byte, lo que llegaba
cuando `_ask` leía la skill con `step_guide`: las grabaciones `recorded_grafo.json`
casan por la huella de `system` y `prompt`. Si uno de estos tests falla, cambia
la huella de las llamadas del orquestador y hay que regrabar los casos.
"""

from __future__ import annotations

import hashlib
from typing import Any

import pytest
from test_graph import FakeVcs, StaticReviewer

from agent_review.graph.build import build_graph
from agent_review.node_prompts import (
    ORCHESTRATOR_ROLES,
    NodePromptError,
    complete_node_prompts,
    factory_document,
    orchestrator_guide_texts,
    role_body,
    validate_node_prompts,
)
from agent_review.orchestrator import step_guide
from agent_review.policy.engine import PolicyEngine
from agent_review.ports.llm import LlmReply
from agent_review.prompt_assembly import PEER_REPLACEMENT

# sha256 de lo que `step_guide` producía el 2026-12-24 con la copia de la skill
# de entonces. Es el contenido de `src/agent_review/personas/<paso>.md`.
_GUIDE_SHA256 = {
    "depth": "ebbcecd6ee2406780ac31cfdbea6e7bd88971b8952217c52d313a1961b3d066c",
    "intent": "ac4a09c1aca38bdd1ad973636f7d58c2e83c897b31165501674acd4fe96038b6",
    "select": "983c63dcbb93f2d270195d3c32b18a576279f638ff7c323e579fd5163aaacdc3",
}

# sha256 de `system` y `prompt` de cada paso en `_run`, capturados con el código
# anterior a AF27 (`guide=step_guide(step)` dentro de `_ask`).
_CALL_SHA256 = {
    "depth": (
        "e4e3afb495423f016774966a8589e724f49c49d85b6d721fe5e88f9059f998b4",
        "24893cd620695fb0255ad651145c2490c4fc0913cc98cfbd31f250c3942ff2e5",
    ),
    "intent": (
        "f276f5287bb36d48481f8961ab9e28c0dd45c4d0df0f500ce72f75ae6dd9e9af",
        "af78a291e05419a9df4996b9e9006df5817e9b82053dafde64ac21440ad041e2",
    ),
    "select": (
        "93ecc0c8c0dfbcb24efbcec3e03270f6b612199192df470387c03701cceb74f7",
        "02ad15dd301ad28311df5356f53f31b945bb3b202f7df93c654583b44037d69a",
    ),
}

_DIFF = (
    "diff --git a/src/tienda.py b/src/tienda.py\n--- a/src/tienda.py\n+++ b/src/tienda.py\n"
    "@@ -1,2 +1,3 @@\n def total(p):\n-    return p.base\n+    return p.base + p.envio\n+\n"
)


class _Orchestrator:
    """Responde `full`, una intención y dos revisores, y guarda cada llamada."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str, int]] = []
        self._answers = [
            '{"depth":"full","reason":"toca dinero"}',
            '{"intent":"suma el envío"}',
            '{"reviewers":[{"role":"correctness","reason":"lógica"},'
            '{"role":"security","reason":"dinero"}]}',
        ]

    def complete(self, *, system: str, prompt: str, max_tokens: int, **kwargs: object) -> LlmReply:
        del kwargs
        self.calls.append((system, prompt, max_tokens))
        return LlmReply(text=self._answers.pop(0), prompt_tokens=2, completion_tokens=1)


def _graph(port: _Orchestrator, guides: dict[str, str] | None = None) -> Any:
    return build_graph(
        vcs=FakeVcs(diff=_DIFF),
        reviewers=[StaticReviewer("correctness", []), StaticReviewer("security", [])],
        policy=PolicyEngine.from_file("tests/fixtures/autonomy.yaml"),
        orchestrator=port,  # type: ignore[arg-type]
        orchestrator_guides=guides,
    ).compile()


def _run(guides: dict[str, str] | None = None) -> dict[str, tuple[str, str, int]]:
    port = _Orchestrator()
    _graph(port, guides).invoke(
        {"request": {"repo": "acme/tienda", "pr_id": 7, "head_sha": "abc"}, "findings": []}
    )
    return dict(zip(("depth", "intent", "select"), port.calls, strict=True))


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def test_la_fabrica_de_cada_paso_es_lo_que_armaba_step_guide() -> None:
    document = factory_document()
    for step in ORCHESTRATOR_ROLES:
        guide = document[step]["guide"]
        assert set(document[step]) == {"guide"}
        assert _sha(guide) == _GUIDE_SHA256[step]
        assert guide == step_guide(step)


def test_el_prompt_de_cada_paso_no_cambia_con_la_fabrica_inyectada() -> None:
    injected = orchestrator_guide_texts(factory_document())
    for guides in (None, injected):
        calls = _run(guides)
        for step, (system, prompt, max_tokens) in calls.items():
            assert (_sha(system), _sha(prompt)) == _CALL_SHA256[step], step
            assert max_tokens == 1024


def test_una_guia_inyectada_llega_solo_a_su_paso() -> None:
    calls = _run({"select": "GUIA-DE-SELECT-CANDIDATA"})
    system, prompt, _ = calls["select"]
    assert "GUIA-DE-SELECT-CANDIDATA" in system + prompt
    assert "### Stage 3: Select reviewers" not in system + prompt
    for step in ("depth", "intent"):
        assert (_sha(calls[step][0]), _sha(calls[step][1])) == _CALL_SHA256[step]


def test_una_guia_vacia_usa_la_de_fabrica() -> None:
    calls = _run({"depth": "   "})
    assert (_sha(calls["depth"][0]), _sha(calls["depth"][1])) == _CALL_SHA256["depth"]


def test_ask_no_lee_el_disco(monkeypatch: pytest.MonkeyPatch) -> None:
    """La guía se resuelve al construir el grafo; correr la review no abre ficheros."""
    port = _Orchestrator()
    graph = _graph(port)

    def _no(*args: object, **kwargs: object) -> None:
        raise AssertionError("el grafo leyó una guía del disco")

    monkeypatch.setattr("agent_review.orchestrator.references_root", _no)
    monkeypatch.setattr("agent_review.persona_files._read", _no)
    graph.invoke(
        {"request": {"repo": "acme/tienda", "pr_id": 7, "head_sha": "abc"}, "findings": []}
    )
    assert len(port.calls) == 3


def test_la_fabrica_de_select_no_pide_peer() -> None:
    guide = factory_document()["select"]["guide"]
    assert "### Stage 3d" not in guide
    assert "### Stage 3c" not in guide
    assert "cross-model" not in guide
    assert PEER_REPLACEMENT in guide


def test_los_pasos_del_orquestador_se_validan_como_una_guia() -> None:
    for body, needle in (
        ({"guide": "  "}, "guide está vacío"),
        ({"guide": "x" * 32_001}, "32000"),
        ({"guide": "Elige.", "system": "otro"}, "clave desconocida system"),
    ):
        document = factory_document()
        document["select"] = body
        with pytest.raises(NodePromptError, match=needle):
            validate_node_prompts(document)
    document = factory_document()
    del document["intent"]
    with pytest.raises(NodePromptError, match="falta el rol intent"):
        validate_node_prompts(document)


def test_un_documento_sin_los_pasos_se_completa_con_la_fabrica() -> None:
    seed = factory_document()
    published = {role: body for role, body in seed.items() if role not in ORCHESTRATOR_ROLES}
    published["select"] = {"guide": "Elige solo correctness."}
    published["depth"] = {"guide": ""}
    completed = complete_node_prompts(published)
    assert completed["select"] == {"guide": "Elige solo correctness."}
    assert completed["depth"] == seed["depth"]
    assert completed["intent"] == seed["intent"]
    validate_node_prompts(completed)
    assert role_body(published, "intent") == seed["intent"]
    assert role_body(published, "depth") == seed["depth"]
    assert role_body(published, "select") == {"guide": "Elige solo correctness."}
