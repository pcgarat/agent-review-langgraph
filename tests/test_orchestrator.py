"""Filtro del orquestador y extractos de la skill (065)."""

from __future__ import annotations

from test_graph import FakeVcs, StaticReviewer

from agent_review.adapters.llm_verifier import _with_protected_policy
from agent_review.domain.models import (
    AutofixClass,
    Finding,
    Owner,
    ProtectedSubject,
    ReviewerResult,
    Severity,
    Verdict,
    Verification,
    VerificationResult,
)
from agent_review.graph.build import _downgrade_protected, _verification_candidates, build_graph
from agent_review.orchestrator import (
    match_learnings,
    parse_depth,
    parse_intent,
    parse_reviewers,
    roster,
    step_guide,
)
from agent_review.policy.engine import PolicyEngine
from agent_review.ports.llm import LlmReply
from agent_review.prompt_assembly import PEER_REPLACEMENT

_ADMITTED = {
    "correctness": "entra siempre",
    "security": "entra siempre",
    "arch": "entra siempre",
    "testing": "hay ficheros de código",
}


def test_lite_deja_correctness_y_security_si_la_puerta_lo_admitio() -> None:
    roles = roster("lite", _ADMITTED, with_model=["adversarial"])
    assert list(roles) == ["correctness", "security"]
    assert roles["security"] == "entra siempre"


def test_lite_sin_security_en_la_puerta_solo_deja_correctness() -> None:
    roles = roster("lite", {"correctness": "entra siempre", "arch": "entra siempre"})
    assert list(roles) == ["correctness"]


def test_focused_suma_adversarial_solo_si_tiene_modelo() -> None:
    without = roster("focused", _ADMITTED, with_model=["correctness", "security"])
    assert list(without) == ["correctness", "security"]
    with_model = roster("focused", _ADMITTED, with_model=["correctness", "security", "adversarial"])
    assert list(with_model) == ["correctness", "security", "adversarial"]
    assert "arch" not in with_model


def test_un_depth_ilegible_es_full_y_arch_entra_por_la_puerta() -> None:
    proposed = [("testing", "el diff lo pide"), ("arch", "el modelo lo nombró"), ("no-existe", "x")]
    roles = roster(
        "enorme",
        _ADMITTED,
        proposed=proposed,
        with_model=["correctness", "security", "testing", "arch"],
    )
    assert list(roles) == ["correctness", "arch", "testing"]
    assert roles["correctness"] == "entra siempre"
    assert roles["arch"] == "entra siempre"
    assert roles["testing"] == "el diff lo pide"


def test_full_recupera_correctness_y_tira_quien_no_tiene_modelo() -> None:
    roles = roster(
        "full",
        _ADMITTED,
        proposed=[("performance", "consultas"), ("correctness", "siempre")],
        with_model=["correctness", "security", "arch"],
    )
    assert "performance" not in roles
    assert roles["correctness"] == "siempre"
    assert "arch" in roles


def test_learnings_y_previous_comments_salen_si_no_hay_datos() -> None:
    proposed = [
        ("learnings", "hay corpus"),
        ("previous_comments", "hay hilo"),
        ("correctness", "siempre"),
    ]
    models = ["correctness", "learnings", "previous_comments", "arch"]
    empty = roster("full", _ADMITTED, proposed=proposed, with_model=models, comments=None)
    assert "learnings" not in empty
    assert "previous_comments" not in empty
    also_empty = roster("full", _ADMITTED, proposed=proposed, with_model=models, comments=[])
    assert "previous_comments" not in also_empty
    kept = roster(
        "full",
        _ADMITTED,
        proposed=proposed,
        with_model=models,
        comments=["mira el null"],
        learnings=["docs/solutions/foo.md"],
    )
    assert kept["learnings"] == "hay corpus"
    assert kept["previous_comments"] == "hay hilo"


def test_select_ilegible_cae_en_la_puerta() -> None:
    roles = roster("full", _ADMITTED, proposed=None, with_model=list(_ADMITTED))
    assert list(roles) == ["correctness", "security", "arch", "testing"]


def test_las_coincidencias_usan_el_nombre_del_fichero_y_tienen_tope() -> None:
    changed = ["src/app/Service.php", "README.md"]
    entries = [
        "docs/solutions/otra-cosa.md",
        "docs/solutions/Service.php-frozen.md",
        "docs/solutions/README.md-arranque.md",
    ]
    assert match_learnings(changed, entries) == entries[1:]
    assert match_learnings(changed, entries * 30, limit=2) == [entries[1], entries[2]]
    assert match_learnings(["src/nada.py"], entries) == []
    assert match_learnings(["src/a.py"], ["docs/solutions/data.py-notas.md"]) == []
    assert match_learnings(["README.md"], ["docs/solutions/NOTREADME.md"]) == []


def test_el_json_de_cada_paso_se_lee_y_el_resto_no() -> None:
    assert parse_depth('{"depth":"lite","reason":"falla en el sitio"}') == (
        "lite",
        "falla en el sitio",
    )
    assert parse_depth('```json\n{"depth":"sideways"}\n```') is None
    assert parse_intent('{"intent":"cierra la cuenta"}') == "cierra la cuenta"
    assert parse_intent("no es json") is None
    assert parse_reviewers('{"reviewers":[{"role":"testing","reason":"hay tests"}]}') == [
        ("testing", "hay tests")
    ]
    assert parse_reviewers('{"reviewers":[]}') == []
    assert parse_reviewers('{"reviewers":"testing"}') is None


def test_un_refuted_protegido_sin_cita_queda_unproven() -> None:
    finding = Finding(
        id="f1",
        title="se pierde la cuenta",
        severity=Severity.P3,
        file="src/a.py",
        line=3,
        why_it_matters="no cuadra",
        autofix_class=AutofixClass.ADVISORY,
        owner=Owner.DOWNSTREAM_RESOLVER,
        protected_subject=ProtectedSubject.DATA_LOSS,
        confidence=75,
        evidence=["src/a.py:3 x"],
    )
    refuted = VerificationResult(
        finding_id="f1", verdict=Verdict.REFUTED, reason="no pasa", evidence=["parece viejo"]
    )
    assert _downgrade_protected(finding, refuted).verdict is Verdict.UNPROVEN
    cited = refuted.model_copy(update={"evidence": ["src/a.py:3 el guardia ya cubre el caso"]})
    assert _downgrade_protected(finding, cited).verdict is Verdict.REFUTED
    bare = refuted.model_copy(update={"evidence": ["src/a.py:3"]})
    assert _downgrade_protected(finding, bare).verdict is Verdict.UNPROVEN
    loose = refuted.model_copy(update={"evidence": ["el comentario dice nota:1"]})
    assert _downgrade_protected(finding, loose).verdict is Verdict.UNPROVEN
    other = finding.model_copy(update={"protected_subject": None})
    assert _downgrade_protected(other, bare).verdict is Verdict.REFUTED


def test_requires_verification_entra_aunque_la_severidad_quede_fuera() -> None:
    low = Finding(
        id="bajo",
        title="nombre raro",
        severity=Severity.P3,
        file="src/a.py",
        line=1,
        why_it_matters="confunde",
        autofix_class=AutofixClass.ADVISORY,
        owner=Owner.DOWNSTREAM_RESOLVER,
        confidence=50,
        evidence=["src/a.py:1 x"],
    )
    chosen, omitted = _verification_candidates(
        [low],
        grounded=set(),
        existing={},
        threshold=frozenset({Severity.P0, Severity.P1}),
        max_findings=0,
        required={"bajo": True},
    )
    assert chosen == set()
    assert omitted == ["nombre raro"]
    chosen, omitted = _verification_candidates(
        [low],
        grounded=set(),
        existing={},
        threshold=frozenset({Severity.P0}),
        max_findings=5,
        required={"bajo": True},
    )
    assert chosen == {"bajo"}
    assert omitted == []


def test_el_sistema_del_verificador_gana_la_politica() -> None:
    system = _with_protected_policy("Eres el verificador.")
    assert system.startswith("Eres el verificador.")
    assert "<protected-subject-policy>" in system
    assert _with_protected_policy(system) == system


class _Orchestrator:
    def __init__(self, answers: list[str]) -> None:
        self._answers = answers
        self.systems: list[str] = []
        self.prompts: list[str] = []

    def complete(self, *, system: str, prompt: str, max_tokens: int, **kwargs: object) -> LlmReply:
        del max_tokens, kwargs
        self.systems.append(system)
        self.prompts.append(prompt)
        text = self._answers.pop(0)
        return LlmReply(text=text, prompt_tokens=2, completion_tokens=1)


_DIFF = (
    "diff --git a/src/a.py b/src/a.py\n--- a/src/a.py\n+++ b/src/a.py\n@@ -0,0 +1,1 @@\n+x = 1\n"
)


def test_lite_no_llama_a_intent_ni_a_select_y_deja_fuera_a_testing() -> None:
    port = _Orchestrator(['{"depth":"lite","reason":"falla donde se ve"}'])
    called: list[str] = []

    class _Named(StaticReviewer):
        def review(self, **kwargs: object) -> ReviewerResult:
            called.append(self.name)
            return super().review(**kwargs)  # type: ignore[arg-type]

    graph = build_graph(
        vcs=FakeVcs(diff=_DIFF),
        reviewers=[
            _Named("correctness", []),
            _Named("security", []),
            _Named("testing", []),
        ],
        policy=PolicyEngine.from_file("tests/fixtures/autonomy.yaml"),
        orchestrator=port,  # type: ignore[arg-type]
    ).compile()
    graph.invoke({"request": {"repo": "r", "pr_id": 1, "head_sha": "abc"}, "findings": []})
    assert len(port.systems) == 1
    assert "corre la persona local" not in port.systems[0]
    assert called == ["correctness", "security"]


def test_un_depth_ilegible_recupera_correctness_y_arch_por_la_puerta() -> None:
    port = _Orchestrator(
        [
            "no es json",
            '{"intent":"deja la cuenta en cero"}',
            '{"reviewers":[{"role":"no-existe","reason":"x"}]}',
        ]
    )
    called: list[str] = []

    class _Named(StaticReviewer):
        def review(self, **kwargs: object) -> ReviewerResult:
            called.append(self.name)
            context = kwargs.get("context")
            assert getattr(context, "intent", "") == "deja la cuenta en cero"
            return super().review(**kwargs)  # type: ignore[arg-type]

    graph = build_graph(
        vcs=FakeVcs(diff=_DIFF),
        reviewers=[_Named("correctness", []), _Named("security", []), _Named("arch", [])],
        policy=PolicyEngine.from_file("tests/fixtures/autonomy.yaml"),
        orchestrator=port,  # type: ignore[arg-type]
    ).compile()
    result = graph.invoke({"request": {"repo": "r", "pr_id": 1, "head_sha": "abc"}, "findings": []})
    assert called == ["correctness", "arch"]
    # 080, enmienda del 2026-12-22: en un paso, la guía abre el sistema.
    assert port.systems[-1].startswith("Reviewer name: select")
    assert "corre la persona local" in port.systems[-1]
    assert "corre la persona local" not in port.prompts[-1]
    assert "Stage 3d" not in port.systems[-1]
    assert result["review_depth"] == "full"
    assert result["orchestrator_unread"] == ["depth"]
    assert result["review_intent"] == "deja la cuenta en cero"


def test_los_comentarios_y_la_solucion_llegan_a_su_persona() -> None:
    port = _Orchestrator(
        [
            '{"depth":"full","reason":"toca varias cosas"}',
            '{"intent":"quita el null"}',
            '{"reviewers":['
            '{"role":"previous_comments","reason":"hay hilo"},'
            '{"role":"learnings","reason":"hay solucion"}]}',
        ]
    )
    seen: dict[str, object] = {}

    class _Vcs(FakeVcs):
        def review_comments(self, repo: str, pr_id: int) -> list[str]:
            del repo, pr_id
            return ["mira el null", "<!-- reviews:abc:ok -->\nlo nuestro"]

    class _Solutions:
        def __call__(self, repo: str, head: str, base: str, diff: str) -> list[str]:
            del repo, head, base, diff
            return ["docs/solutions/a.py-null.md", "docs/solutions/data.py-notas.md"]

        def read(self, repo: str, head: str, base: str, diff: str, path: str) -> str | None:
            del repo, head, base, diff
            if path.endswith("a.py-null.md"):
                return "no dejes el null"
            return None

    class _Spy(StaticReviewer):
        def review(self, **kwargs: object) -> ReviewerResult:
            seen[self.name] = kwargs.get("context")
            return ReviewerResult()

    graph = build_graph(
        vcs=_Vcs(diff=_DIFF),
        reviewers=[
            _Spy("correctness", []),
            _Spy("previous_comments", []),
            _Spy("learnings", []),
            _Spy("arch", []),
        ],
        policy=PolicyEngine.from_file("tests/fixtures/autonomy.yaml"),
        orchestrator=port,  # type: ignore[arg-type]
        list_solutions=_Solutions(),
    ).compile()
    graph.invoke({"request": {"repo": "r", "pr_id": 1, "head_sha": "abc"}, "findings": []})
    comments = seen["previous_comments"]
    learnings = seen["learnings"]
    assert getattr(comments, "review_comments", ()) == ("mira el null",)
    assert getattr(learnings, "solutions", {}) == {
        "docs/solutions/a.py-null.md": "no dejes el null"
    }


def test_la_coordenada_servida_no_refuta_un_tema_protegido() -> None:
    def _finding(finding_id: str, title: str) -> Finding:
        return Finding(
            id=finding_id,
            title=title,
            severity=Severity.P1,
            file="src/a.py",
            line=1,
            why_it_matters="se pierde",
            autofix_class=AutofixClass.ADVISORY,
            owner=Owner.DOWNSTREAM_RESOLVER,
            protected_subject=ProtectedSubject.DATA_LOSS,
            confidence=75,
            evidence=["src/a.py:1 x"],
            failure_scenario="entrada -> src/a.py:1 -> se pierde",
        )

    class _Verifier:
        def verify(self, finding: Finding, **kwargs: object) -> VerificationResult:
            del kwargs
            evidence = (
                ["src/a.py:1"]
                if finding.id == "bare"
                else ["src/a.py:1 el guardia ya cubre el caso"]
            )
            return VerificationResult(
                finding_id=finding.id,
                verdict=Verdict.REFUTED,
                reason="no",
                evidence=evidence,
                files_read=["src/a.py"],
            )

    graph = build_graph(
        vcs=FakeVcs(diff=_DIFF),
        reviewers=[
            StaticReviewer(
                "correctness",
                [_finding("bare", "solo la linea"), _finding("quoted", "con cita")],
            )
        ],
        policy=PolicyEngine.from_file("tests/fixtures/autonomy.yaml"),
        verifier=_Verifier(),  # type: ignore[arg-type]
    ).compile()
    result = graph.invoke({"request": {"repo": "r", "pr_id": 1, "head_sha": "abc"}, "findings": []})
    by_id = {item.id: item for item in result["merged"]}
    assert by_id["bare"].verification is Verification.UNVERIFIED
    assert by_id["quoted"].verification is Verification.REFUTED


def test_select_no_pide_peer_ni_la_etapa_3d() -> None:
    guide = step_guide("select")
    assert "### Stage 3d" not in guide
    assert "### Stage 3c" not in guide
    assert "cross-model" not in guide
    assert PEER_REPLACEMENT in guide
    assert "### Stage 3: Select reviewers" in guide
    assert "| `correctness`" in guide


# --- 070 D5: el título y el cuerpo del PR llegan a la intención y a las personas ---


class _PrVcs(FakeVcs):
    """VCS con título y cuerpo, que cuenta cuántas veces se pide el PR."""

    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)  # type: ignore[arg-type]
        self.pr_calls = 0

    def get_pull_request(self, repo: str, pr_id: int):  # noqa: ANN201
        self.pr_calls += 1
        return (
            super()
            .get_pull_request(repo, pr_id)
            .model_copy(
                update={"title": "La tienda cierra pedidos", "description": "El envío es gratis."}
            )
        )


def test_el_intent_no_anade_llamadas_al_pr_y_el_cuerpo_llega_a_las_personas() -> None:
    prompts: list[str] = []

    class _Orch(_Orchestrator):
        def complete(self, *, system: str, prompt: str, max_tokens: int, **kwargs: object):  # noqa: ANN201
            prompts.append(prompt)
            return super().complete(system=system, prompt=prompt, max_tokens=max_tokens, **kwargs)

    seen: dict[str, str] = {}

    class _Named(StaticReviewer):
        def review(self, **kwargs: object) -> ReviewerResult:
            context = kwargs.get("context")
            seen["title"] = getattr(context, "pr_title", "")
            seen["description"] = getattr(context, "pr_description", "")
            return super().review(**kwargs)  # type: ignore[arg-type]

    def run(port: object | None) -> tuple[int, dict[str, object]]:
        vcs = _PrVcs(diff=_DIFF)
        graph = build_graph(
            vcs=vcs,
            reviewers=[_Named("correctness", [])],
            policy=PolicyEngine.from_file("tests/fixtures/autonomy.yaml"),
            orchestrator=port,  # type: ignore[arg-type]
        ).compile()
        result = graph.invoke(
            {"request": {"repo": "r", "pr_id": 1, "head_sha": "abc"}, "findings": []}
        )
        return vcs.pr_calls, result

    # Sin orquestador y con él, el PR se pide las mismas veces: `scope` es el
    # único nodo que lo lee y la intención sale del estado, no del VCS.
    calls_without, _ = run(None)
    calls_with, result = run(_Orch(['{"depth":"full","reason":"x"}', '{"intent":"cerrar"}']))
    assert calls_with == calls_without
    assert seen == {"title": "La tienda cierra pedidos", "description": "El envío es gratis."}
    # La llamada de `intent` lleva el título y el cuerpo declarados.
    intent_prompt = prompts[1]
    assert "title: La tienda cierra pedidos" in intent_prompt
    assert "El envío es gratis." in intent_prompt
    assert result["review_intent"] == "cerrar"


def test_un_pr_sin_cuerpo_llega_a_intent_con_la_frase_fija() -> None:
    prompts: list[str] = []

    class _Orch(_Orchestrator):
        def complete(self, *, system: str, prompt: str, max_tokens: int, **kwargs: object):  # noqa: ANN201
            prompts.append(prompt)
            return super().complete(system=system, prompt=prompt, max_tokens=max_tokens, **kwargs)

    # `FakeVcs` no trae descripción; `_launch_facts` la deja vacía.
    graph = build_graph(
        vcs=FakeVcs(diff=_DIFF),
        reviewers=[StaticReviewer("correctness", [])],
        policy=PolicyEngine.from_file("tests/fixtures/autonomy.yaml"),
        orchestrator=_Orch(['{"depth":"full","reason":"x"}', '{"intent":"cerrar"}']),  # type: ignore[arg-type]
    ).compile()
    graph.invoke({"request": {"repo": "r", "pr_id": 1, "head_sha": "abc"}, "findings": []})
    assert "Este PR no trae cuerpo." in prompts[1]
