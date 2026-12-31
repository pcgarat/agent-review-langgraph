"""Filtro del orquestador y extractos de la skill (065)."""

from __future__ import annotations

from typing import Any

from test_graph import FakeVcs, StaticReviewer

from agent_review.adapters.llm_verifier import _with_protected_policy
from agent_review.domain.models import (
    AutofixClass,
    Finding,
    Owner,
    ProtectedSubject,
    ReviewComment,
    ReviewerResult,
    ReviewRequest,
    Severity,
    Verdict,
    Verification,
    VerificationResult,
)
from agent_review.errors import NotFound, PermanentError, TransientError
from agent_review.gate import STANDARDS_FILES
from agent_review.graph.build import (
    _DATA_GATED_NOTE,
    _admit,
    _downgrade_protected,
    _eligible,
    _select_note,
    _sites,
    _standards_probe,
    build_graph,
)
from agent_review.orchestrator import (
    DATA_GATED,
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
    roles = roster("lite", _ADMITTED, with_model=["adversarial"]).dispatched
    assert list(roles) == ["correctness", "security"]
    assert roles["security"] == "entra siempre"


def test_lite_sin_security_en_la_puerta_solo_deja_correctness() -> None:
    roles = roster("lite", {"correctness": "entra siempre", "arch": "entra siempre"}).dispatched
    assert list(roles) == ["correctness"]


def test_focused_suma_adversarial_si_tiene_modelo_y_entro_por_la_puerta() -> None:
    # 077 D7: en `focused` la puerta manda también sobre `adversarial`.
    models = ["correctness", "security", "adversarial"]
    admitted = {**_ADMITTED, "adversarial": "churn de 80 líneas en código"}
    without = roster("focused", admitted, with_model=["correctness", "security"]).dispatched
    assert list(without) == ["correctness", "security"]
    with_model = roster("focused", admitted, with_model=models).dispatched
    assert list(with_model) == ["correctness", "security", "adversarial"]
    assert with_model["adversarial"] == "churn de 80 líneas en código"
    assert "arch" not in with_model
    declined = roster("focused", _ADMITTED, with_model=models).dispatched
    assert list(declined) == ["correctness", "security"]


def test_un_depth_ilegible_es_full_y_arch_entra_por_la_puerta() -> None:
    proposed = [("testing", "el diff lo pide"), ("arch", "el modelo lo nombró"), ("no-existe", "x")]
    roles = roster(
        "enorme",
        _ADMITTED,
        proposed=proposed,
        with_model=["correctness", "security", "testing", "arch"],
    ).dispatched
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
    ).dispatched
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
    empty = roster(
        "full", _ADMITTED, proposed=proposed, with_model=models, comments=None
    ).dispatched
    assert "learnings" not in empty
    assert "previous_comments" not in empty
    also_empty = roster(
        "full", _ADMITTED, proposed=proposed, with_model=models, comments=[]
    ).dispatched
    assert "previous_comments" not in also_empty
    kept = roster(
        "full",
        _ADMITTED,
        proposed=proposed,
        with_model=models,
        comments=["mira el null"],
        learnings=["docs/solutions/foo.md"],
    ).dispatched
    assert kept["learnings"] == "hay corpus"
    assert kept["previous_comments"] == "hay hilo"


def test_la_puerta_manda_sobre_select_en_full() -> None:
    # 077 D1, el caso del PR 107: `select` propone `project_standards`, que la
    # puerta declinó por no haber ficheros de criterios. No sale.
    models = ["correctness", "security", "arch", "testing", "project_standards"]
    result = roster(
        "full",
        _ADMITTED,
        proposed=[("project_standards", "convenciones"), ("testing", "hay tests")],
        with_model=models,
        declined_reasons={"project_standards": "sin ficheros de criterios en `head`"},
    )
    assert list(result.dispatched) == ["correctness", "arch", "testing"]
    assert result.rejected == {
        "project_standards": (
            "propuesta por select, declinada por la puerta: sin ficheros de criterios en `head`"
        )
    }


def test_correctness_entra_sin_la_puerta_y_un_rechazo_sin_motivo() -> None:
    result = roster(
        "full",
        {"arch": "entra siempre"},
        proposed=[("correctness", "siempre"), ("swift_ios", "hay swift")],
        with_model=["correctness", "swift_ios", "arch"],
    )
    assert result.dispatched["correctness"] == "siempre"
    assert result.rejected["swift_ios"].endswith("declinada por la puerta: sin motivo")


def test_los_roles_de_dato_no_pasan_por_la_puerta() -> None:
    # 077 D6: la puerta no ve los comentarios ni `docs/solutions/`; `roster` sí.
    proposed = [("learnings", "hay corpus"), ("previous_comments", "hay hilo")]
    models = ["correctness", "learnings", "previous_comments"]
    kept = roster(
        "full",
        {"correctness": "entra siempre"},
        proposed=proposed,
        with_model=models,
        comments=["mira el null"],
        learnings=["docs/solutions/foo.md"],
    )
    assert set(kept.dispatched) == {"correctness", "learnings", "previous_comments"}
    assert kept.rejected == {}
    without_data = roster(
        "full", {"correctness": "entra siempre"}, proposed=proposed, with_model=models
    )
    assert list(without_data.dispatched) == ["correctness"]
    assert without_data.rejected == {}


def test_una_propuesta_sin_modelo_no_cuenta_como_rechazo() -> None:
    result = roster(
        "full",
        _ADMITTED,
        proposed=[("swift_ios", "hay swift")],
        with_model=["correctness"],
    )
    assert result.rejected == {}


def test_select_ilegible_cae_en_la_puerta() -> None:
    roles = roster("full", _ADMITTED, proposed=None, with_model=list(_ADMITTED)).dispatched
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


def test_una_huella_del_orquestador_que_no_casa_no_deja_el_paso_sin_leer() -> None:
    # Un *replay* caducado no es un `depth` ilegible: si se tragara, la medida
    # seguiría como `full` (ADR-0017).
    import pytest

    from agent_review.orchestrator import complete_step
    from agent_review.ports.llm import FingerprintMismatch
    from agent_review.prompt_assembly import PromptCall

    class Stale:
        def complete(self, **kwargs: object) -> LlmReply:
            del kwargs
            raise FingerprintMismatch("el prompt del rol 'orchestrator' no casa")

    with pytest.raises(FingerprintMismatch, match="no casa"):
        complete_step(Stale(), "depth", PromptCall(guide=step_guide("depth")))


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


def _candidato(name: str, file: str, line: int, severity: Severity = Severity.P1) -> Finding:
    return Finding(
        id=name,
        title=name,
        severity=severity,
        file=file,
        line=line,
        why_it_matters="falla",
        autofix_class=AutofixClass.ADVISORY,
        owner=Owner.DOWNSTREAM_RESOLVER,
        confidence=75,
        evidence=[f"{file}:{line} x"],
        failure_scenario=f"entrada mala -> {file}:{line} -> resultado malo",
    )


def _verification_candidates(
    findings: list[Finding],
    *,
    max_findings: int,
    required: dict[str, bool] | None = None,
    **extra: Any,
) -> tuple[set[str], list[str]]:
    """Lo que hace `verify` sin agrupador: ids que se verifican y títulos omitidos."""
    eligible = _eligible(findings, required=required, **extra)
    admitted, omitted = _admit(
        eligible, _sites(eligible), max_findings=max_findings, required=required
    )
    return {str(finding.id) for site in admitted for finding in site}, omitted


def test_el_tope_del_verificador_cuenta_sitios_y_no_hallazgos() -> None:
    # 096 D2: cuatro personas en el mismo sitio gastan uno, no cuatro.
    repetidos = [_candidato(f"iva-{n}", "src/precio.py", 8 + n) for n in range(4)]
    cobro = _candidato("cobro", "src/cobro.py", 8, Severity.P2)
    stock = _candidato("stock", "src/stock.py", 24, Severity.P2)
    findings = [stock, *repetidos, cobro]

    def candidatos(tope: int, **extra: object) -> tuple[set[str], list[str]]:
        return _verification_candidates(
            findings,
            grounded=set(),
            existing={},
            threshold=frozenset({Severity.P0, Severity.P1, Severity.P2}),
            max_findings=tope,
            **extra,  # type: ignore[arg-type]
        )

    iva = {finding.id for finding in repetidos}
    assert candidatos(0)[0] == set()
    assert candidatos(1)[0] == iva
    assert candidatos(2)[0] == iva | {"cobro"}
    # Lo que queda fuera se nombra solo si la persona pidió verificarlo.
    assert candidatos(2, required={"stock": True}) == (iva | {"cobro"}, ["stock"])
    assert candidatos(3)[0] == iva | {"cobro", "stock"}


def test_un_sitio_entra_por_su_candidato_mas_grave() -> None:
    # El P2 de la línea 10 entra con el P0 de la 8 y adelanta al P1 de otro fichero.
    grave = _candidato("grave", "src/z.py", 8, Severity.P0)
    vecino = _candidato("vecino", "src/z.py", 10, Severity.P2)
    otro = _candidato("otro", "src/a.py", 1, Severity.P1)
    lejos = _candidato("lejos", "src/z.py", 40, Severity.P2)
    chosen, _omitted = _verification_candidates(
        [lejos, otro, vecino, grave],
        grounded=set(),
        existing={},
        threshold=frozenset({Severity.P0, Severity.P1, Severity.P2}),
        max_findings=1,
    )
    assert chosen == {"grave", "vecino"}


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


def _big_block(path: str, lines: int) -> str:
    body = "".join(f"+x{index} = {index}\n" for index in range(lines))
    return (
        f"diff --git a/{path} b/{path}\n--- a/{path}\n+++ b/{path}\n@@ -0,0 +1,{lines} @@\n{body}"
    )


def _run_depth(diff: str, answers: list[str]) -> tuple[_Orchestrator, dict[str, object], list[str]]:
    port = _Orchestrator(answers)
    called: list[str] = []

    class _Named(StaticReviewer):
        def review(self, **kwargs: object) -> ReviewerResult:
            called.append(self.name)
            return super().review(**kwargs)  # type: ignore[arg-type]

    roles = ("correctness", "security", "arch", "adversarial")
    graph = build_graph(
        vcs=FakeVcs(diff=diff),
        reviewers=[_Named(role, []) for role in roles],
        policy=PolicyEngine.from_file("tests/fixtures/autonomy.yaml"),
        orchestrator=port,  # type: ignore[arg-type]
    ).compile()
    result = graph.invoke({"request": {"repo": "r", "pr_id": 1, "head_sha": "abc"}, "findings": []})
    return port, result, called


def test_un_cambio_grande_es_full_sin_preguntar_la_profundidad() -> None:
    port, result, called = _run_depth(
        _big_block("src/a.py", 743),
        [
            '{"intent":"cuadra la caja"}',
            '{"reviewers":[{"role":"arch","reason":"x"},{"role":"security","reason":"x"}]}',
        ],
    )
    assert result["review_depth"] == "full"
    assert result["review_depth_reason"] == "suelo: 743 líneas de código"
    assert result["orchestrator_unread"] == []
    assert "depth" not in result["node_tokens"]  # type: ignore[operator]
    # `intent` y `select`: la primera llamada ya no es `depth`.
    assert len(port.systems) == 2
    assert port.systems[-1].startswith("Reviewer name: select")
    assert "arch" in called


def test_por_debajo_del_suelo_decide_el_modelo_sin_ver_las_lineas() -> None:
    port, result, called = _run_depth(
        _big_block("src/a.py", 199), ['{"depth":"lite","reason":"falla donde se ve"}']
    )
    assert (result["review_depth"], result["review_depth_reason"]) == ("lite", "falla donde se ve")
    assert "adversarial" not in called
    # 099, pregunta 1: pasarle el recuento cambiaría el prompt de todos los casos.
    assert "199" not in port.systems[0]


def test_un_cambio_de_ci_no_baja_de_focused() -> None:
    diff = _big_block("src/a.py", 60) + _big_block(".github/workflows/ci.yml", 2)
    _port, result, called = _run_depth(diff, ['{"depth":"lite","reason":"dos líneas"}'])
    assert result["review_depth"] == "focused"
    assert result["review_depth_reason"] == (
        "`.github/workflows/ci.yml` es de CI y no puede ser lite; el modelo: dos líneas"
    )
    assert called == ["correctness", "security", "adversarial"]


def test_sin_orquestador_el_suelo_no_escribe_profundidad() -> None:
    graph = build_graph(
        vcs=FakeVcs(diff=_big_block("src/a.py", 743)),
        reviewers=[StaticReviewer("correctness", [])],
        policy=PolicyEngine.from_file("tests/fixtures/autonomy.yaml"),
    ).compile()
    result = graph.invoke({"request": {"repo": "r", "pr_id": 1, "head_sha": "abc"}, "findings": []})
    assert not result.get("review_depth")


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


class _Peers(StaticReviewer):
    """Persona que apunta quién corrió y con qué `llm_peers`."""

    seen: dict[str, int]

    def review(self, **kwargs: object) -> ReviewerResult:
        self.seen[self.name] = getattr(kwargs.get("context"), "llm_peers", -1)
        return super().review(**kwargs)  # type: ignore[arg-type]


class _NoStandardsVcs(FakeVcs):
    """Un repo sin `CLAUDE.md`, `AGENTS.md` ni `CODING_STANDARDS*` en `head`."""

    def get_file(self, repo: str, path: str, *, ref: str) -> str:
        if path.rsplit("/", 1)[-1] in STANDARDS_FILES:
            raise NotFound(path)
        return super().get_file(repo, path, ref=ref)


def _peers_graph(
    answers: list[str], roles: list[str], *, budget_total: int | None = None
) -> tuple[object, dict[str, int], _Orchestrator]:
    seen: dict[str, int] = {}
    port = _Orchestrator(answers)
    reviewers = []
    for role in roles:
        reviewer = _Peers(role, [])
        reviewer.seen = seen
        reviewers.append(reviewer)
    graph = build_graph(
        vcs=_NoStandardsVcs(diff=_DIFF),
        reviewers=reviewers,
        policy=PolicyEngine.from_file("tests/fixtures/autonomy.yaml"),
        orchestrator=port,  # type: ignore[arg-type]
        budget_total=budget_total,
    ).compile()
    return graph, seen, port


def test_select_no_despacha_lo_que_la_puerta_declino() -> None:
    # 077, el caso del PR 107: `project_standards` declinada por la puerta y
    # propuesta por `select` no sale; `llm_peers` cuenta las que corren.
    graph, seen, port = _peers_graph(
        [
            '{"depth":"full","reason":"toca varias cosas"}',
            '{"intent":"suma uno"}',
            '{"reviewers":[{"role":"project_standards","reason":"convenciones"},'
            '{"role":"testing","reason":"hay código"}]}',
        ],
        ["correctness", "security", "arch", "testing", "project_standards"],
        budget_total=1000,
    )
    result = graph.invoke(  # type: ignore[attr-defined]
        {"request": {"repo": "r", "pr_id": 1, "head_sha": "abc"}, "findings": []}
    )
    assert "project_standards" in result["declined_personas"]
    assert set(seen) == {"correctness", "arch", "testing"}
    assert result["roster_rejected"]["project_standards"].startswith(
        "propuesta por select, declinada por la puerta: "
    )
    assert result["roster_rejected"]["project_standards"].endswith(
        "sin ficheros de criterios en `head`"
    )
    assert set(seen.values()) == {3}
    # 077 D2: `select` ve la declinada con su motivo y el presupuesto.
    prompt = port.prompts[-1]
    assert "Declinadas por la puerta" in prompt
    assert "- project_standards: sin ficheros de criterios en `head`" in prompt
    admitted = len(result["admitted_personas"])
    assert f"1000 tokens en total, {admitted} personas admitidas" in prompt
    assert f"tope de {2 * 1000 // admitted} por persona" in prompt


def test_llm_peers_cuenta_las_que_corren_en_lite_y_focused() -> None:
    graph, seen, _ = _peers_graph(
        ['{"depth":"lite","reason":"pequeño"}'], ["correctness", "security", "testing"]
    )
    graph.invoke({"request": {"repo": "r", "pr_id": 1, "head_sha": "abc"}, "findings": []})  # type: ignore[attr-defined]
    assert seen == {"correctness": 2, "security": 2}
    # 077 D7: con una línea de churn, la puerta declina `adversarial` y `focused`
    # ya no la suma.
    graph, seen, _ = _peers_graph(
        ['{"depth":"focused","reason":"medio"}'],
        ["correctness", "security", "adversarial", "testing"],
    )
    graph.invoke({"request": {"repo": "r", "pr_id": 1, "head_sha": "abc"}, "findings": []})  # type: ignore[attr-defined]
    assert seen == {"correctness": 2, "security": 2}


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
    assert getattr(comments, "review_comments", ()) == (ReviewComment(body="mira el null"),)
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


def test_el_cuaderno_de_select_sin_declinadas_ni_tope() -> None:
    note = _select_note({"correctness": "entra siempre"}, [], None)
    assert "Declinadas" not in note
    assert "Presupuesto:\n- sin tope" in note
    # Un hilo de antes no tiene `declined_reasons`.
    old = _select_note({}, [], [], declined=["swift_ios"], budget_total=500)
    assert "- swift_ios: sin motivo" in old
    assert "500 tokens en total, 0 personas admitidas, tope de 500 por persona" in old


def test_el_cuaderno_no_da_por_declinadas_las_que_dependen_de_su_dato() -> None:
    # 077 D6: `roster` despacha `previous_comments` y `learnings` si hay dato,
    # aunque la puerta las declinara; `select` no puede leer que no salen.
    assert set(_DATA_GATED_NOTE) == DATA_GATED
    note = _select_note(
        {"correctness": "entra siempre"},
        ["docs/solutions/x.md"],
        ["un comentario"],
        declined=["swift_ios", "previous_comments", "learnings"],
        declined_reasons={"swift_ios": "ningún fichero casa con sus patrones"},
    )
    binding, _, rest = note.partition("Dependen de su dato")
    assert "- swift_ios: ningún fichero casa con sus patrones" in binding
    assert "previous_comments" not in binding
    assert "learnings" not in binding
    assert "- previous_comments: si hay comentarios de review ajenos" in rest
    assert "- learnings: si hay coincidencias en docs/solutions/" in rest
    only_gated = _select_note({}, [], None, declined=["previous_comments"])
    assert "Declinadas" not in only_gated


class _ProbeVcs(FakeVcs):
    def __init__(self, error: Exception) -> None:
        super().__init__(diff=_DIFF)
        self.error = error

    def get_file(self, repo: str, path: str, *, ref: str) -> str:
        raise self.error


def test_la_sonda_de_criterios_solo_da_por_ausente_un_404() -> None:
    request = ReviewRequest(repo="r", pr_id=1, head_sha="abc")
    assert _standards_probe(_ProbeVcs(NotFound("x")), request)("CLAUDE.md") is False
    # Un 403 o un fallo del adaptador no es «no está»: la persona entra.
    assert _standards_probe(_ProbeVcs(PermanentError("403")), request)("CLAUDE.md") is None
    assert _standards_probe(_ProbeVcs(ValueError("x")), request)("CLAUDE.md") is None
    assert _standards_probe(_ProbeVcs(TransientError("x")), request)("CLAUDE.md") is None


class _Inputs(StaticReviewer):
    """Persona que apunta el diff y el contexto con los que la llamaron."""

    seen: dict[str, tuple[str, dict[str, object]]]

    def review(self, **kwargs: object) -> ReviewerResult:
        context = kwargs.get("context")
        dumped = context.model_dump() if context is not None else {}  # type: ignore[attr-defined]
        self.seen[self.name] = (str(kwargs.get("diff")), dumped)
        return super().review(**kwargs)  # type: ignore[arg-type]


def _inputs_of(select: str) -> dict[str, tuple[str, dict[str, object]]]:
    seen: dict[str, tuple[str, dict[str, object]]] = {}
    reviewers = []
    for role in ("correctness", "arch", "testing"):
        reviewer = _Inputs(role, [])
        reviewer.seen = seen
        reviewers.append(reviewer)
    port = _Orchestrator(['{"depth":"full","reason":"x"}', '{"intent":"cuadra la caja"}', select])
    build_graph(
        vcs=_NoStandardsVcs(diff=_DIFF),
        reviewers=reviewers,
        policy=PolicyEngine.from_file("tests/fixtures/autonomy.yaml"),
        orchestrator=port,  # type: ignore[arg-type]
    ).compile().invoke({"request": {"repo": "r", "pr_id": 1, "head_sha": "abc"}, "findings": []})
    return seen


def test_el_motivo_de_select_no_llega_a_las_personas() -> None:
    """088 AF15: una variante de roster reutiliza las llamadas grabadas de las personas.

    El motivo de `select` no entra en lo que recibe una persona, y el roster solo
    cambia `llm_peers`, que reparte el tope de herramientas y no está en el prompt.
    """
    one = _inputs_of('{"reviewers":[{"role":"testing","reason":"hay tests"}]}')
    other = _inputs_of('{"reviewers":[{"role":"testing","reason":"otro motivo cualquiera"}]}')
    assert one == other
    fewer = _inputs_of('{"reviewers":[]}')
    assert sorted(one) == ["arch", "correctness", "testing"]
    assert sorted(fewer) == ["arch", "correctness"]
    for role, (diff, context) in fewer.items():
        assert diff == one[role][0]
        assert context["llm_peers"] != one[role][1]["llm_peers"]
        assert {**context, "llm_peers": 0} == {**one[role][1], "llm_peers": 0}
