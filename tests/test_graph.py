from __future__ import annotations

import contextlib
from pathlib import Path

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from agent_review.adapters.diff_parser import parse_unified_diff
from agent_review.domain.models import (
    AutofixClass,
    Finding,
    Owner,
    ProtectedSubject,
    ReviewerResult,
    ReviewRequest,
    Severity,
    SkipReason,
    ToolingSourceStatus,
    ToolUsage,
    Verification,
)
from agent_review.graph.build import build_graph, outcome_from_state
from agent_review.idempotency import InMemoryIdempotencyStore
from agent_review.policy.engine import PolicyEngine
from agent_review.ports.reviewer import ReviewerPort
from agent_review.ports.vcs import InlineAnchor, PullRequestInfo, ReviewMarker

# Diff mínimo con la línea 3 añadida: lo que el merge necesita para calcular el
# alcance de contexto (070).
_FOO_DIFF = (
    "diff --git a/tests/FooTest.php b/tests/FooTest.php\n"
    "--- a/tests/FooTest.php\n"
    "+++ b/tests/FooTest.php\n"
    "@@ -3,1 +3,1 @@\n"
    "+falta assert\n"
)


class FakeVcs:
    def __init__(
        self,
        *,
        anchors: dict[str, InlineAnchor] | None = None,
        diff: str | None = None,
    ) -> None:
        self.comments: list[tuple[str, int, str]] = []
        self.inlines: list[tuple[str, int, str, int, str]] = []
        # Commit de cada inline, en el mismo orden que `inlines` (076).
        self.commit_ids: list[str] = []
        self._anchors = anchors or {}
        self._diff = diff
        # El PR recuerda lo publicado, como haria Bitbucket: el publish lo lee
        # para no duplicar el resultado de una review ya hecha.
        self.markers: list[ReviewMarker] = []

    def get_pull_request(self, repo: str, pr_id: int) -> PullRequestInfo:
        return PullRequestInfo(
            repo=repo,
            pr_id=pr_id,
            title="Test PR",
            source_branch="feature/x",
            destination_branch="main",
            author="dev",
            head_sha="abc",
            url=f"https://bitbucket.org/{repo}/pull-requests/{pr_id}",
        )

    def list_review_markers(self, repo: str, pr_id: int) -> list[ReviewMarker]:
        del repo, pr_id
        return list(self.markers)

    def get_diff(self, repo: str, pr_id: int) -> str:
        del repo, pr_id
        if self._diff is not None:
            return self._diff
        # 008 CX5: publish exige que `finding.line` este en las anadidas del diff.
        # Se sintetiza un hunk por ancla para que los hallazgos de test sigan
        # pudiendo anclarse inline.
        if self._anchors:
            parts: list[str] = []
            for path, anchor in self._anchors.items():
                parts.append(
                    f"diff --git a/{path} b/{path}\n"
                    f"--- a/{path}\n"
                    f"+++ b/{path}\n"
                    f"@@ -0,0 +{anchor.line},1 @@\n"
                    f"+falta assert\n"
                )
            return "".join(parts)
        return "diff --git a/src/foo.py b/src/foo.py\n+amor\n"

    def get_file(self, repo: str, path: str, *, ref: str) -> str:
        del repo, ref
        return f"# {path}\n"

    def resolve_inline_anchor(
        self, repo: str, pr_id: int, *, path: str, text: str
    ) -> InlineAnchor | None:
        del repo, pr_id, text
        return self._anchors.get(path)

    def post_inline_comment(
        self,
        repo: str,
        pr_id: int,
        *,
        path: str,
        line: int,
        body: str,
        commit_id: str,
        from_line: int | None = None,
    ) -> None:
        del from_line
        self.inlines.append((repo, pr_id, path, line, body))
        self.commit_ids.append(commit_id)
        # Bitbucket conserva el comentario: el siguiente publish lo vera.
        self.markers.append(ReviewMarker(id=f"i{len(self.markers)}", body=body))

    def post_comment(self, repo: str, pr_id: int, body: str) -> None:
        self.comments.append((repo, pr_id, body))
        self.markers.append(ReviewMarker(id=f"c{len(self.markers)}", body=body))

    def post_task(self, repo: str, pr_id: int, body: str) -> None:  # pragma: no cover
        del repo, pr_id, body


class StaticReviewer:
    def __init__(
        self,
        name: str,
        findings: list[Finding],
        *,
        status: ToolingSourceStatus | None = None,
        budget_exhausted: bool = False,
        tokens_used: int = 0,
        output_capped: int = 0,
        tool_usage: ToolUsage | None = None,
    ) -> None:
        self.name = name
        self._findings = findings
        self._status = status
        self._budget_exhausted = budget_exhausted
        self._tokens_used = tokens_used
        self._output_capped = output_capped
        self._tool_usage = tool_usage

    def review(
        self,
        *,
        repo: str,
        pr_id: int,
        diff: str,
        head_sha: str = "",
        review_key: str = "",
        context=None,
    ) -> ReviewerResult:
        del repo, pr_id, diff, head_sha, review_key, context
        return ReviewerResult(
            findings=list(self._findings),
            tooling_status=self._status,
            budget_exhausted=self._budget_exhausted,
            tokens_used=self._tokens_used,
            output_capped=self._output_capped,
            tool_usage=self._tool_usage,
        )


def make_finding(
    title: str = "Falta test",
    *,
    file: str = "tests/FooTest.php",
    severity: Severity = Severity.P3,
) -> Finding:
    return Finding(
        id="f1",
        title=title,
        severity=severity,
        file=file,
        line=3,
        why_it_matters="No cubre el caso borde",
        autofix_class=AutofixClass.GATED_AUTO,
        owner=Owner.DOWNSTREAM_RESOLVER,
        failure_scenario="escenario de prueba",
        confidence=75,
        evidence=[f"{file}:3 falta assert"],
    )


def test_grafo_de_duplica_hallazgos_de_dos_personas() -> None:
    vcs = FakeVcs(anchors={"tests/FooTest.php": InlineAnchor(path="tests/FooTest.php", line=3)})
    reviewers: list[ReviewerPort] = [
        StaticReviewer("correctness", [make_finding()]),
        StaticReviewer("tests", [make_finding()]),
    ]
    policy = PolicyEngine.from_file("tests/fixtures/autonomy.yaml")
    graph = build_graph(vcs=vcs, reviewers=reviewers, policy=policy).compile()

    result = graph.invoke(
        {
            "request": {"repo": "cqm/emotivoo-v2", "pr_id": 7, "head_sha": "abc"},
            "findings": [],
        }
    )

    outcome = outcome_from_state(result)
    assert len(outcome.findings) == 1, "el merge debe deduplicar"
    assert len(outcome.decisions) == 1
    assert len(vcs.inlines) == 1
    assert vcs.comments, "debe publicar el resumen en el PR"


def test_el_merge_calcula_el_alcance_e_ignora_al_modelo() -> None:
    # 070 D3: la línea está en las añadidas del diff de la review, así que el
    # hallazgo es `in_diff` aunque el modelo haya dicho `outside_diff`.
    from agent_review.domain.models import ContextScope

    finding = make_finding().model_copy(update={"context_scope": ContextScope.OUTSIDE_DIFF})
    vcs = FakeVcs(anchors={"tests/FooTest.php": InlineAnchor(path="tests/FooTest.php", line=3)})
    policy = PolicyEngine.from_file("tests/fixtures/autonomy.yaml")
    graph = build_graph(
        vcs=vcs, reviewers=[StaticReviewer("correctness", [finding])], policy=policy
    ).compile()
    result = graph.invoke({"request": {"repo": "r", "pr_id": 1, "head_sha": "abc"}, "findings": []})
    [merged] = result["merged"]
    assert merged.context_scope is ContextScope.IN_DIFF


def test_el_merge_marca_outside_diff_aunque_el_modelo_diga_in_diff() -> None:
    # 070 D3: la línea no es añadida del diff de la review.
    from agent_review.domain.models import ContextScope

    finding = make_finding().model_copy(update={"context_scope": ContextScope.IN_DIFF})
    diff = (
        "diff --git a/tests/FooTest.php b/tests/FooTest.php\n"
        "--- a/tests/FooTest.php\n"
        "+++ b/tests/FooTest.php\n"
        "@@ -3,2 +3,3 @@\n"
        " contexto viejo\n"
        "+falta assert\n"
    )
    vcs = FakeVcs(
        diff=diff,
        anchors={"tests/FooTest.php": InlineAnchor(path="tests/FooTest.php", line=3)},
    )
    policy = PolicyEngine.from_file("tests/fixtures/autonomy.yaml")
    graph = build_graph(
        vcs=vcs, reviewers=[StaticReviewer("correctness", [finding])], policy=policy
    ).compile()
    result = graph.invoke({"request": {"repo": "r", "pr_id": 1, "head_sha": "abc"}, "findings": []})
    [merged] = result["merged"]
    assert merged.context_scope is ContextScope.OUTSIDE_DIFF
    assert "fuera del diff" in vcs.comments[0][2]


def test_el_merge_conserva_el_alcance_de_tooling() -> None:
    # 070 D3 / plan: un grupo grounded no se recalcula; tooling ya lo calculó con
    # su reancla y recalcular con la línea recolocada le cambiaría el resultado.
    from agent_review.adapters.tooling_reviewer import ToolingReviewer
    from agent_review.domain.models import ContextScope

    phpstan = (Path(__file__).parent / "fixtures" / "phpstan" / "analysis.json").read_text(
        encoding="utf-8"
    )
    diff = (Path(__file__).parent / "fixtures" / "diff_emotivoo.diff").read_text(encoding="utf-8")
    tooling = ToolingReviewer(phpstan_json=phpstan)
    vcs = FakeVcs(diff=diff)
    graph = build_graph(
        vcs=vcs,
        reviewers=[tooling],
        policy=PolicyEngine.from_file("tests/fixtures/autonomy.yaml"),
    ).compile()
    result = graph.invoke({"request": {"repo": "r", "pr_id": 1, "head_sha": "abc"}, "findings": []})
    assert result["grounded_findings"], "el hallazgo de tooling debe quedar grounded"
    merged = {item.file: item for item in result["merged"]}
    # Tooling reancló a una añadida (la que señaló no lo era): su valor no se
    # recalcula, y ese es el resultado que conserva. El otro sí cayó en añadida.
    transfer = merged["src/BackOffice/Application/Wallet/Transfer.php"]
    assert transfer.context_scope is ContextScope.OUTSIDE_DIFF
    test_file = merged["tests/BackOffice/Wallet/TransferTest.php"]
    assert test_file.context_scope is ContextScope.IN_DIFF


def test_scope_lee_cada_fichero_una_vez_con_dos_personas() -> None:
    # 008 CX6 / D4: el contexto se ensambla en scope; el fan-out no relee.
    class CountingVcs(FakeVcs):
        def __init__(self) -> None:
            super().__init__(
                anchors={"src/a.py": InlineAnchor(path="src/a.py", line=1)},
                diff=(
                    "diff --git a/src/a.py b/src/a.py\n"
                    "--- a/src/a.py\n+++ b/src/a.py\n"
                    "@@ -0,0 +1,1 @@\n+x\n"
                ),
            )
            self.file_reads: list[tuple[str, str]] = []

        def get_file(self, repo: str, path: str, *, ref: str) -> str:
            del repo
            self.file_reads.append((path, ref))
            return f"# {path}@{ref}\n"

    vcs = CountingVcs()
    reviewers: list[ReviewerPort] = [
        StaticReviewer("correctness", []),
        StaticReviewer("tests", []),
    ]
    policy = PolicyEngine.from_file("tests/fixtures/autonomy.yaml")
    graph = build_graph(
        vcs=vcs,
        reviewers=reviewers,
        policy=policy,
        context_doc_paths=["CONTEXT.md", "docs/operacion.md#2"],
    ).compile()
    state = graph.invoke(
        {
            "request": {
                "repo": "cqm/emotivoo-v2",
                "pr_id": 7,
                "head_sha": "deadbeef",
                "base_sha": "basebase",
            },
            "findings": [],
        }
    )
    assert vcs.file_reads == [
        ("src/a.py", "deadbeef"),
        ("CONTEXT.md", "deadbeef"),
        ("docs/operacion.md", "deadbeef"),
    ]
    ctx = state["review_context"]
    assert ctx.contents["src/a.py"] == "# src/a.py@deadbeef\n"
    assert ctx.docs["CONTEXT.md"] == "# CONTEXT.md@deadbeef\n"
    assert "docs/operacion.md#2" in ctx.docs
    assert ctx.head_sha == "deadbeef"
    assert ctx.base_sha == "basebase"


def test_merge_estampa_grounded_si_participa_tooling() -> None:
    # 009 VF3: si el ToolingReviewer esta en el grupo, el representante queda
    # grounded aunque la evidencia mas rica sea la copia del LLM.
    from agent_review.domain.models import ContextScope, Verification

    llm_finding = make_finding().model_copy(
        update={
            "id": "llm",
            "evidence": ["tests/FooTest.php:3 falta assert", "tests/FooTest.php:3 otra"],
        }
    )
    tooling_finding = make_finding().model_copy(
        update={
            "id": "tool",
            "verification": Verification.VERIFIED_STATIC,
            "verification_evidence": ["tests/FooTest.php:3 falta assert"],
            "failure_scenario": None,
            "context_scope": ContextScope.IN_DIFF,
            "evidence": ["tests/FooTest.php:3 falta assert"],
        }
    )

    class GroundedReviewer(StaticReviewer):
        grounded = True

    vcs = FakeVcs(anchors={"tests/FooTest.php": InlineAnchor(path="tests/FooTest.php", line=3)})
    reviewers: list[ReviewerPort] = [
        StaticReviewer("correctness", [llm_finding]),
        GroundedReviewer("standards", [tooling_finding]),
    ]
    policy = PolicyEngine.from_file("tests/fixtures/autonomy.yaml")
    graph = build_graph(vcs=vcs, reviewers=reviewers, policy=policy).compile()
    result = graph.invoke(
        {
            "request": {"repo": "cqm/emotivoo-v2", "pr_id": 7, "head_sha": "abc"},
            "findings": [],
        }
    )
    assert len(result["merged"]) == 1
    # Representante = LLM (mas evidencia), pero el id queda grounded.
    assert result["merged"][0].id == "llm"
    assert result["grounded_findings"] == ["llm"]


def test_merge_no_estampa_grounded_si_solo_llm() -> None:
    vcs = FakeVcs(anchors={"tests/FooTest.php": InlineAnchor(path="tests/FooTest.php", line=3)})
    reviewers: list[ReviewerPort] = [StaticReviewer("correctness", [make_finding()])]
    policy = PolicyEngine.from_file("tests/fixtures/autonomy.yaml")
    graph = build_graph(vcs=vcs, reviewers=reviewers, policy=policy).compile()
    result = graph.invoke(
        {
            "request": {"repo": "cqm/emotivoo-v2", "pr_id": 7, "head_sha": "abc"},
            "findings": [],
        }
    )
    assert result["grounded_findings"] == []


def test_orden_merge_verify_policy() -> None:
    # 009 VF4: verify vive entre merge y policy.
    policy = PolicyEngine.from_file("tests/fixtures/autonomy.yaml")
    builder = build_graph(vcs=FakeVcs(), reviewers=[StaticReviewer("r", [])], policy=policy)
    edges = set(builder.edges)
    assert ("merge", "verify") in edges
    assert ("verify", "policy") in edges
    assert ("merge", "policy") not in edges
    assert "verify" in builder.nodes


def test_sin_verificador_no_hay_llamadas_y_todo_queda_sin_veredicto() -> None:
    # 009 VF4: paso directo — el grafo se comporta como hoy.
    class CountingVerifier:
        name = "verifier"
        calls = 0

        def verify(
            self,
            finding,
            *,
            repo: str,
            head_sha: str,
            base_sha: str = "",
            diff: str = "",
            review_key: str = "",
        ):
            del finding, repo, head_sha, diff, review_key
            type(self).calls += 1
            raise AssertionError("sin puerto no debe llamarse")

    CountingVerifier.calls = 0
    vcs = FakeVcs(anchors={"tests/FooTest.php": InlineAnchor(path="tests/FooTest.php", line=3)})
    policy = PolicyEngine.from_file("tests/fixtures/autonomy.yaml")
    graph = build_graph(
        vcs=vcs,
        reviewers=[StaticReviewer("correctness", [make_finding()])],
        policy=policy,
        verifier=None,
    ).compile()
    result = graph.invoke(
        {
            "request": {"repo": "cqm/emotivoo-v2", "pr_id": 7, "head_sha": "abc"},
            "findings": [],
        }
    )
    assert CountingVerifier.calls == 0
    assert result.get("verifications") == {}
    assert len(result["merged"]) == 1


def test_hallazgo_refutado_sigue_en_merged() -> None:
    # 009 V6 / VF4: refutar no borra; el hallazgo se conserva en el estado.
    from agent_review.domain.models import Verification
    from agent_review.ports.verifier import Verdict, VerificationResult

    class RefutingVerifier:
        name = "verifier"

        def verify(
            self,
            finding,
            *,
            repo: str,
            head_sha: str,
            base_sha: str = "",
            diff: str = "",
            review_key: str = "",
        ):
            del repo, head_sha, base_sha, diff, review_key
            return VerificationResult(
                finding_id=finding.id,
                verdict=Verdict.REFUTED,
                evidence=["tests/FooTest.php:3 falta assert"],
                files_read=["tests/FooTest.php"],
                reason="el codigo no hace lo afirmado",
            )

    vcs = FakeVcs(anchors={"tests/FooTest.php": InlineAnchor(path="tests/FooTest.php", line=3)})
    policy = PolicyEngine.from_file("tests/fixtures/autonomy.yaml")
    finding = make_finding(severity=Severity.P1)
    graph = build_graph(
        vcs=vcs,
        reviewers=[StaticReviewer("correctness", [finding])],
        policy=policy,
        verifier=RefutingVerifier(),
    ).compile()
    result = graph.invoke(
        {
            "request": {"repo": "cqm/emotivoo-v2", "pr_id": 7, "head_sha": "abc"},
            "findings": [],
        }
    )
    assert len(result["merged"]) == 1
    assert result["merged"][0].id == "f1"
    assert result["verifications"]["f1"].verdict is Verdict.REFUTED
    assert result["merged"][0].verification is Verification.REFUTED
    assert result["merged"][0].severity is finding.severity
    # 011: on_refuted=drop → sigue en merged, no se publica.
    decisions = result["decisions"]
    assert len(decisions) == 1
    assert decisions[0].publication.value == "drop"
    assert vcs.inlines == []
    assert vcs.comments == []


def test_fingerprint_mismatch_del_verificador_no_queda_unverified() -> None:
    # Un *replay* cuya grabación ya no casa no es un fallo del modelo: tragarlo
    # dejaría el hallazgo unverified y la medida seguiría como si nada (ADR-0017).
    import pytest

    from agent_review.ports.llm import FingerprintMismatch

    class StaleVerifier:
        name = "verifier"

        def verify(
            self,
            finding,
            *,
            repo: str,
            head_sha: str,
            base_sha: str = "",
            diff: str = "",
            review_key: str = "",
        ):
            del finding, repo, head_sha, base_sha, diff, review_key
            raise FingerprintMismatch("el prompt del rol 'verifier' no casa la grabacion")

    vcs = FakeVcs(anchors={"tests/FooTest.php": InlineAnchor(path="tests/FooTest.php", line=3)})
    policy = PolicyEngine.from_file("tests/fixtures/autonomy.yaml")
    graph = build_graph(
        vcs=vcs,
        reviewers=[StaticReviewer("correctness", [make_finding(severity=Severity.P1)])],
        policy=policy,
        verifier=StaleVerifier(),
    ).compile()
    with pytest.raises(FingerprintMismatch, match="no casa"):
        graph.invoke(
            {
                "request": {"repo": "cqm/emotivoo-v2", "pr_id": 7, "head_sha": "abc"},
                "findings": [],
            }
        )


def test_confirmed_sin_escenario_queda_unverified() -> None:
    # 009 VF6: CONFIRMED sin failure_scenario de tres partes → UNPROVEN.
    from agent_review.domain.models import Verification
    from agent_review.ports.verifier import Verdict, VerificationResult

    class ConfirmingVerifier:
        name = "verifier"

        def verify(
            self,
            finding,
            *,
            repo: str,
            head_sha: str,
            base_sha: str = "",
            diff: str = "",
            review_key: str = "",
        ):
            del repo, head_sha, base_sha, diff, review_key
            return VerificationResult(
                finding_id=finding.id,
                verdict=Verdict.CONFIRMED,
                evidence=["tests/FooTest.php:3 falta assert"],
                files_read=["tests/FooTest.php"],
                failure_scenario=None,
                reason="sin escenario",
            )

    vcs = FakeVcs(anchors={"tests/FooTest.php": InlineAnchor(path="tests/FooTest.php", line=3)})
    policy = PolicyEngine.from_file("tests/fixtures/autonomy.yaml")
    finding = make_finding(severity=Severity.P1)
    graph = build_graph(
        vcs=vcs,
        reviewers=[StaticReviewer("correctness", [finding])],
        policy=policy,
        verifier=ConfirmingVerifier(),
    ).compile()
    result = graph.invoke(
        {
            "request": {"repo": "cqm/emotivoo-v2", "pr_id": 7, "head_sha": "abc"},
            "findings": [],
        }
    )
    assert result["verifications"]["f1"].verdict is Verdict.UNPROVEN
    assert result["merged"][0].verification is Verification.UNVERIFIED
    assert result["merged"][0].severity is finding.severity


def test_cita_no_servida_nunca_es_verified_grounded() -> None:
    # 009 VF6 / V4: citar un fichero no leido fuerza UNPROVEN.
    from agent_review.domain.models import Verification
    from agent_review.ports.verifier import Verdict, VerificationResult

    class LyingVerifier:
        name = "verifier"

        def verify(
            self,
            finding,
            *,
            repo: str,
            head_sha: str,
            base_sha: str = "",
            diff: str = "",
            review_key: str = "",
        ):
            del repo, head_sha, base_sha, diff, review_key
            return VerificationResult(
                finding_id=finding.id,
                verdict=Verdict.CONFIRMED,
                evidence=["otro/no_leido.py:1 inventado"],
                files_read=["tests/FooTest.php"],
                failure_scenario=("estado X -> tests/FooTest.php:3 -> resultado incorrecto"),
                reason="cita inventada",
            )

    vcs = FakeVcs(anchors={"tests/FooTest.php": InlineAnchor(path="tests/FooTest.php", line=3)})
    policy = PolicyEngine.from_file("tests/fixtures/autonomy.yaml")
    finding = make_finding(severity=Severity.P1)
    graph = build_graph(
        vcs=vcs,
        reviewers=[StaticReviewer("correctness", [finding])],
        policy=policy,
        verifier=LyingVerifier(),
    ).compile()
    result = graph.invoke(
        {
            "request": {"repo": "cqm/emotivoo-v2", "pr_id": 7, "head_sha": "abc"},
            "findings": [],
        }
    )
    assert result["verifications"]["f1"].verdict is Verdict.UNPROVEN
    assert result["merged"][0].verification is not Verification.VERIFIED_GROUNDED
    assert result["merged"][0].verification is Verification.UNVERIFIED
    assert result["merged"][0].severity is finding.severity


def test_confirmed_estampa_escenario_del_verificador() -> None:
    # 009 V12 / VF6 / VF12: el Finding adopta el escenario del verificador y el
    # inline publicado lo lleva (no el del proponente).
    from agent_review.domain.models import Verification
    from agent_review.ports.verifier import Verdict, VerificationResult

    scenario = "estado con intentos -> tests/FooTest.php:3 -> no avanza"

    class ConfirmingVerifier:
        name = "verifier"

        def verify(
            self,
            finding,
            *,
            repo: str,
            head_sha: str,
            base_sha: str = "",
            diff: str = "",
            review_key: str = "",
        ):
            del repo, head_sha, base_sha, diff, review_key
            return VerificationResult(
                finding_id=finding.id,
                verdict=Verdict.CONFIRMED,
                evidence=["tests/FooTest.php:3 falta assert"],
                files_read=["tests/FooTest.php"],
                failure_scenario=scenario,
                reason="direccion corregida",
            )

    vcs = FakeVcs(anchors={"tests/FooTest.php": InlineAnchor(path="tests/FooTest.php", line=3)})
    policy = PolicyEngine.from_file("tests/fixtures/autonomy.yaml")
    finding = make_finding(severity=Severity.P1)
    original_scenario = finding.failure_scenario
    graph = build_graph(
        vcs=vcs,
        reviewers=[StaticReviewer("correctness", [finding])],
        policy=policy,
        verifier=ConfirmingVerifier(),
    ).compile()
    result = graph.invoke(
        {
            "request": {"repo": "cqm/emotivoo-v2", "pr_id": 7, "head_sha": "abc"},
            "findings": [],
        }
    )
    stamped = result["merged"][0]
    assert stamped.verification is Verification.VERIFIED_GROUNDED
    assert stamped.failure_scenario == scenario
    assert stamped.failure_scenario != original_scenario
    assert stamped.verification_evidence == ["tests/FooTest.php:3 falta assert"]
    assert stamped.severity is finding.severity
    assert vcs.inlines, "se publica al menos un inline"
    published = vcs.inlines[0][4]
    assert scenario in published
    assert original_scenario not in published


def test_filtro_umbral_grounded_y_tope_no_llaman_al_verificador() -> None:
    # 009 VF7: fuera del umbral, grounded o más allá del tope → cero llamadas.
    from agent_review.ports.verifier import Verdict, VerificationResult

    class CountingVerifier:
        name = "verifier"
        calls: list[str] = []

        def verify(
            self,
            finding,
            *,
            repo: str,
            head_sha: str,
            base_sha: str = "",
            diff: str = "",
            review_key: str = "",
        ):
            del repo, head_sha, base_sha, diff, review_key
            type(self).calls.append(finding.id)
            return VerificationResult(
                finding_id=finding.id,
                verdict=Verdict.REFUTED,
                evidence=["tests/FooTest.php:3 ok"],
                files_read=["tests/FooTest.php"],
                reason="contado",
            )

    class GroundedReviewer(StaticReviewer):
        grounded = True

    CountingVerifier.calls = []
    # Severidades distintas para que el orden del tope no dependa del fan-out, y
    # líneas lejanas porque el tope cuenta sitios (096 D2).
    p0 = make_finding(title="critico", severity=Severity.P0).model_copy(update={"id": "p0"})
    p1 = make_finding(title="alto", severity=Severity.P1).model_copy(
        update={"id": "p1", "line": 20}
    )
    p1_extra = make_finding(title="alto-extra", severity=Severity.P1).model_copy(
        update={"id": "p1x", "line": 40}
    )
    p2 = make_finding(title="medio", severity=Severity.P2).model_copy(update={"id": "p2"})
    grounded = make_finding(title="estatico", severity=Severity.P0).model_copy(
        update={"id": "grounded"}
    )
    vcs = FakeVcs(anchors={"tests/FooTest.php": InlineAnchor(path="tests/FooTest.php", line=3)})
    policy = PolicyEngine.from_file("tests/fixtures/autonomy.yaml")
    graph = build_graph(
        vcs=vcs,
        reviewers=[
            StaticReviewer("correctness", [p0, p1, p1_extra, p2]),
            GroundedReviewer("phpstan", [grounded]),
        ],
        policy=policy,
        verifier=CountingVerifier(),
        verifier_max_findings=2,
        verifier_require_verified_for=["P0", "P1"],
    ).compile()
    result = graph.invoke(
        {
            "request": {"repo": "cqm/emotivoo-v2", "pr_id": 7, "head_sha": "abc"},
            "findings": [],
        }
    )
    # P0 primero; un solo P1 cabe en el tope; P2 fuera del umbral; grounded no se llama.
    assert CountingVerifier.calls[0] == "p0"
    assert len(CountingVerifier.calls) == 2
    assert CountingVerifier.calls[1] in {"p1", "p1x"}
    assert "p2" not in result.get("verifications", {})
    assert "grounded" not in result.get("verifications", {})
    assert len(result.get("verifications", {})) == 2


def test_reintento_de_verify_no_reverifica_lo_existente() -> None:
    # 009 VF9 / V9: el nodo lee verifications como existing; un reintento no paga.
    from langgraph.checkpoint.memory import InMemorySaver

    from agent_review.ports.verifier import Verdict, VerificationResult

    class CountingVerifier:
        name = "verifier"
        calls = 0

        def verify(
            self,
            finding,
            *,
            repo: str,
            head_sha: str,
            base_sha: str = "",
            diff: str = "",
            review_key: str = "",
        ):
            del repo, head_sha, base_sha, diff, review_key
            type(self).calls += 1
            return VerificationResult(
                finding_id=finding.id,
                verdict=Verdict.REFUTED,
                evidence=["tests/FooTest.php:3 ok"],
                files_read=["tests/FooTest.php"],
                reason="contado",
            )

    CountingVerifier.calls = 0
    saver = InMemorySaver()
    vcs = FakeVcs(anchors={"tests/FooTest.php": InlineAnchor(path="tests/FooTest.php", line=3)})
    policy = PolicyEngine.from_file("tests/fixtures/autonomy.yaml")
    graph = build_graph(
        vcs=vcs,
        reviewers=[StaticReviewer("correctness", [make_finding(severity=Severity.P1)])],
        policy=policy,
        verifier=CountingVerifier(),
    ).compile(checkpointer=saver)
    config = {"configurable": {"thread_id": "vf9-idem"}}
    first = graph.invoke(
        {
            "request": {"repo": "cqm/emotivoo-v2", "pr_id": 7, "head_sha": "abc"},
            "findings": [],
        },
        config,
    )
    assert CountingVerifier.calls == 1
    assert first["verifications"]["f1"].verdict is Verdict.REFUTED

    # Como si el nodo se reintentara tras un fallo transitorio posterior: se
    # vuelve a entrar en `verify` con el estado ya escrito.
    graph.update_state(config, values={}, as_node="merge")
    graph.invoke(None, config)
    assert CountingVerifier.calls == 1, "el existing evita la segunda llamada"


def test_umbral_sale_del_severity_gate_de_la_politica() -> None:
    # 009 V10/Q10: si la política declara require_verified_for, manda sobre Settings.
    from agent_review.ports.verifier import Verdict, VerificationResult

    class CountingVerifier:
        name = "verifier"
        calls: list[str] = []

        def verify(
            self,
            finding,
            *,
            repo: str,
            head_sha: str,
            base_sha: str = "",
            diff: str = "",
            review_key: str = "",
        ):
            del repo, head_sha, base_sha, diff, review_key
            type(self).calls.append(finding.id)
            return VerificationResult(
                finding_id=finding.id,
                verdict=Verdict.UNPROVEN,
                reason="contado",
            )

    CountingVerifier.calls = []
    p2 = make_finding(title="medio", severity=Severity.P2).model_copy(update={"id": "p2"})
    policy = PolicyEngine(
        {
            "version": 1,
            "default_action": "report",
            "rules": [],
            "guards": {},
            "severity_gate": {"require_verified_for": ["P2"]},
        }
    )
    vcs = FakeVcs(anchors={"tests/FooTest.php": InlineAnchor(path="tests/FooTest.php", line=3)})
    graph = build_graph(
        vcs=vcs,
        reviewers=[StaticReviewer("correctness", [p2])],
        policy=policy,
        verifier=CountingVerifier(),
        verifier_require_verified_for=["P0"],  # el gate gana
    ).compile()
    graph.invoke(
        {
            "request": {"repo": "cqm/emotivoo-v2", "pr_id": 7, "head_sha": "abc"},
            "findings": [],
        }
    )
    assert CountingVerifier.calls == ["p2"]


def test_el_hecho_del_corte_viaja_al_outcome() -> None:
    # P7/B4: una persona que se corta por presupuesto declara el hecho y su gasto;
    # el `ReviewOutcome` los expone (el render como `SkipReason.BUDGET` es de 012).
    vcs = FakeVcs(anchors={"tests/FooTest.php": InlineAnchor(path="tests/FooTest.php", line=3)})
    reviewers: list[ReviewerPort] = [
        StaticReviewer("correctness", [make_finding()], budget_exhausted=True, tokens_used=1234),
        StaticReviewer("security", [], tokens_used=10),
    ]
    policy = PolicyEngine.from_file("tests/fixtures/autonomy.yaml")
    graph = build_graph(vcs=vcs, reviewers=reviewers, policy=policy, budget_total=10_000).compile()
    result = graph.invoke(
        {
            "request": {"repo": "cqm/emotivoo-v2", "pr_id": 7, "head_sha": "abc"},
            "findings": [],
        }
    )
    outcome = outcome_from_state(result)
    assert outcome.budget_exhausted == ["correctness"]
    assert outcome.tokens_spent == {"correctness": 1234, "security": 10}
    assert outcome.tokens_total == 1244
    assert outcome.tokens_remaining == 8756, "el saldo se deriva del tope y el gasto"


def test_el_recorte_se_escribe_solo_si_hubo_y_la_traza_lo_cuelga_del_revisor() -> None:
    from agent_review.checkpointer import build_serde
    from agent_review.trace import read_trace

    vcs = FakeVcs(anchors={})
    reviewers: list[ReviewerPort] = [
        StaticReviewer("correctness", [], output_capped=2),
        StaticReviewer("security", [], output_capped=0),
    ]
    policy = PolicyEngine.from_file("tests/fixtures/autonomy.yaml")
    saver = InMemorySaver(serde=build_serde())
    graph = build_graph(vcs=vcs, reviewers=reviewers, policy=policy).compile(checkpointer=saver)
    result = graph.invoke(
        {
            "request": {"repo": "cqm/emotivoo-v2", "pr_id": 7, "head_sha": "abc"},
            "findings": [],
        },
        {"configurable": {"thread_id": "recorte"}},
    )
    assert result["output_capped"] == {"correctness": 2}
    trace = read_trace(saver, "recorte")
    assert trace is not None
    reviewer = [node for node in trace.nodes if node.name == "reviewer"][-1]
    assert reviewer.summary == {"capped": 2}

    limpio = build_graph(
        vcs=FakeVcs(anchors={}),
        reviewers=[StaticReviewer("correctness", [], output_capped=0)],
        policy=policy,
    ).compile()
    sin_recorte = limpio.invoke(
        {
            "request": {"repo": "cqm/emotivoo-v2", "pr_id": 8, "head_sha": "abc"},
            "findings": [],
        }
    )
    assert not sin_recorte.get("output_capped")


def test_sin_tope_no_se_puede_derivar_el_saldo() -> None:
    # Sin `budget_total` (tests y replay sin presupuesto) el gasto viaja igual y el
    # saldo queda `None`: no se consulta al puerto para pintarlo (017 B4).
    vcs = FakeVcs(anchors={})
    reviewers: list[ReviewerPort] = [StaticReviewer("correctness", [], tokens_used=42)]
    policy = PolicyEngine.from_file("tests/fixtures/autonomy.yaml")
    graph = build_graph(vcs=vcs, reviewers=reviewers, policy=policy).compile()
    result = graph.invoke(
        {
            "request": {"repo": "cqm/emotivoo-v2", "pr_id": 7, "head_sha": "abc"},
            "findings": [],
        }
    )
    outcome = outcome_from_state(result)
    assert outcome.tokens_spent == {"correctness": 42}
    assert outcome.tokens_remaining is None


def test_sin_corte_no_hay_hecho_de_presupuesto() -> None:
    vcs = FakeVcs(anchors={})
    reviewers: list[ReviewerPort] = [StaticReviewer("correctness", [make_finding()])]
    policy = PolicyEngine.from_file("tests/fixtures/autonomy.yaml")
    graph = build_graph(vcs=vcs, reviewers=reviewers, policy=policy).compile()
    result = graph.invoke(
        {
            "request": {"repo": "cqm/emotivoo-v2", "pr_id": 7, "head_sha": "abc"},
            "findings": [],
        }
    )
    outcome = outcome_from_state(result)
    assert outcome.budget_exhausted == []
    assert outcome.tokens_spent == {}
    assert outcome.tokens_total == 0


def test_tool_usage_viaja_al_outcome() -> None:
    # 014 RH2: el uso del bucle por persona llega al ReviewOutcome; sin el, vacio.
    usage = ToolUsage(turns=2, tool_calls=3, bytes_served=1200, files_read=["a.py", "b.py"])
    vcs = FakeVcs(anchors={})
    reviewers: list[ReviewerPort] = [
        StaticReviewer("correctness", [make_finding()], tool_usage=usage),
        StaticReviewer("security", []),
    ]
    policy = PolicyEngine.from_file("tests/fixtures/autonomy.yaml")
    graph = build_graph(vcs=vcs, reviewers=reviewers, policy=policy).compile()
    result = graph.invoke(
        {
            "request": {"repo": "cqm/emotivoo-v2", "pr_id": 7, "head_sha": "abc"},
            "findings": [],
        }
    )
    outcome = outcome_from_state(result)
    assert outcome.tool_usage == {"correctness": usage}
    assert "security" not in outcome.tool_usage


def test_quote_for_anchor_quita_el_separador_del_modelo() -> None:
    # El modelo cita `file:line -- código`. Sin quitar `--`, resolve_added_line
    # no encuentra la línea y el hallazgo cae al resumen.
    from agent_review.adapters.diff_parser import parse_unified_diff, resolve_added_line
    from agent_review.graph.build import _quote_for_anchor

    finding = make_finding().model_copy(
        update={"evidence": ["tests/FooTest.php:3 -- falta assert"]}
    )
    quote = _quote_for_anchor(finding)
    assert quote == "falta assert"
    added = parse_unified_diff(_FOO_DIFF)["tests/FooTest.php"].added
    assert resolve_added_line(added, quote) == 3


def test_publish_sin_ancla_cae_al_resumen() -> None:
    vcs = FakeVcs(anchors={})
    reviewers: list[ReviewerPort] = [StaticReviewer("correctness", [make_finding()])]
    policy = PolicyEngine.from_file("tests/fixtures/autonomy.yaml")
    graph = build_graph(vcs=vcs, reviewers=reviewers, policy=policy).compile()

    graph.invoke(
        {
            "request": {"repo": "cqm/emotivoo-v2", "pr_id": 7, "head_sha": "abc"},
            "findings": [],
        }
    )
    assert vcs.inlines == []
    assert vcs.comments
    assert "1 hallazgo en 1 bloque\n" in vcs.comments[0][2]
    assert "· report · resumen" in vcs.comments[0][2]


def test_publish_linea_fuera_de_anadidas_va_al_resumen_sin_resolver_ancla() -> None:
    # 008 CX5: L0 SUMMARY (contexto) no pide ancla al VCS aunque hubiera una.
    finding = make_finding(file="src/foo.py").model_copy(
        update={"line": 12, "evidence": ["src/foo.py:12 keep();"]}
    )

    class CountingVcs(FakeVcs):
        def __init__(self) -> None:
            super().__init__(
                anchors={"src/foo.py": InlineAnchor(path="src/foo.py", line=12)},
                diff=(
                    "diff --git a/src/foo.py b/src/foo.py\n"
                    "--- a/src/foo.py\n+++ b/src/foo.py\n"
                    "@@ -10,3 +10,4 @@\n"
                    " keep();\n"
                    "+new_call();\n"
                    " other();\n"
                ),
            )
            self.resolve_calls = 0

        def resolve_inline_anchor(
            self, repo: str, pr_id: int, *, path: str, text: str
        ) -> InlineAnchor | None:
            self.resolve_calls += 1
            return super().resolve_inline_anchor(repo, pr_id, path=path, text=text)

    vcs = CountingVcs()
    reviewers: list[ReviewerPort] = [StaticReviewer("correctness", [finding])]
    policy = PolicyEngine.from_file("tests/fixtures/autonomy.yaml")
    graph = build_graph(vcs=vcs, reviewers=reviewers, policy=policy).compile()
    graph.invoke(
        {
            "request": {"repo": "cqm/emotivoo-v2", "pr_id": 7, "head_sha": "abc"},
            "findings": [],
        }
    )
    assert vcs.resolve_calls == 0
    assert vcs.inlines == []
    assert vcs.comments
    assert "1 hallazgo en 1 bloque\n" in vcs.comments[0][2]
    assert "· report · resumen" in vcs.comments[0][2]


def test_publish_respeta_max_inline_comments() -> None:
    findings = [
        make_finding(title=f"H{i}", file=f"src/f{i}.py", severity=Severity.P3) for i in range(3)
    ]
    # ids unicos
    for i, finding in enumerate(findings):
        findings[i] = finding.model_copy(update={"id": f"f{i}"})

    anchors = {f"src/f{i}.py": InlineAnchor(path=f"src/f{i}.py", line=3) for i in range(3)}
    vcs = FakeVcs(anchors=anchors)
    reviewers: list[ReviewerPort] = [StaticReviewer("correctness", findings)]
    policy = PolicyEngine(
        {
            "version": 1,
            "default_action": "report",
            "rules": [],
            "guards": {"max_inline_comments": 2},
        }
    )
    graph = build_graph(vcs=vcs, reviewers=reviewers, policy=policy).compile()
    graph.invoke(
        {
            "request": {"repo": "cqm/emotivoo-v2", "pr_id": 7, "head_sha": "abc"},
            "findings": [],
        }
    )
    assert len(vcs.inlines) == 2
    resumen = vcs.comments[0][2]
    assert "3 hallazgos en 3 bloques · 2 en línea" in resumen
    assert "(`src/f2.py:3`) · report · resumen" in resumen


def test_fase1_report_only_no_deja_pending() -> None:
    vcs = FakeVcs(anchors={"tests/FooTest.php": InlineAnchor(path="tests/FooTest.php", line=3)})
    reviewers: list[ReviewerPort] = [StaticReviewer("correctness", [make_finding()])]
    policy = PolicyEngine.from_file("tests/fixtures/autonomy.yaml")
    graph = build_graph(vcs=vcs, reviewers=reviewers, policy=policy).compile()

    result = graph.invoke(
        {
            "request": {"repo": "cqm/emotivoo-v2", "pr_id": 7, "head_sha": "abc"},
            "findings": [],
        }
    )
    outcome = outcome_from_state(result)
    assert outcome.pending_approvals == []
    assert outcome.decisions[0].action.value == "report"
    assert "pending_approvals" not in result


def test_pending_approvals_deriva_de_decisions() -> None:
    vcs = FakeVcs(anchors={"tests/FooTest.php": InlineAnchor(path="tests/FooTest.php", line=3)})
    reviewers: list[ReviewerPort] = [StaticReviewer("correctness", [make_finding()])]
    policy = PolicyEngine(
        {
            "version": 1,
            "default_action": "report",
            "rules": [
                {
                    "when": {"autofix_class": "gated_auto", "severity": "P3"},
                    "action": "fix_with_approval",
                    "reason": "pide OK",
                }
            ],
        },
        max_autonomy="fix_with_approval",
    )
    graph = build_graph(vcs=vcs, reviewers=reviewers, policy=policy).compile()

    result = graph.invoke(
        {
            "request": {"repo": "cqm/emotivoo-v2", "pr_id": 7, "head_sha": "abc"},
            "findings": [],
        }
    )
    outcome = outcome_from_state(result)
    assert outcome.pending_approvals == ["f1"]
    assert "pending_approvals" not in result


def test_decision_tiene_regla_y_version() -> None:
    vcs = FakeVcs(anchors={"tests/FooTest.php": InlineAnchor(path="tests/FooTest.php", line=3)})
    reviewers: list[ReviewerPort] = [StaticReviewer("correctness", [make_finding()])]
    policy = PolicyEngine.from_file("tests/fixtures/autonomy.yaml")
    graph = build_graph(vcs=vcs, reviewers=reviewers, policy=policy).compile()

    result = graph.invoke(
        {
            "request": {"repo": "cqm/emotivoo-v2", "pr_id": 7, "head_sha": "abc"},
            "findings": [],
        }
    )
    decision = outcome_from_state(result).decisions[0]
    assert decision.matched_rule
    assert decision.policy_version == policy.version


def test_grafo_sin_hallazgos_no_publica() -> None:
    vcs = FakeVcs()
    reviewers: list[ReviewerPort] = [StaticReviewer("correctness", [])]
    policy = PolicyEngine.from_file("tests/fixtures/autonomy.yaml")
    graph = build_graph(vcs=vcs, reviewers=reviewers, policy=policy).compile()

    graph.invoke(
        {
            "request": {"repo": "cqm/emotivoo-v2", "pr_id": 7, "head_sha": "abc"},
            "findings": [],
        }
    )
    assert vcs.comments == []
    assert vcs.inlines == []


def test_scope_filtra_ruido_antes_de_las_personas() -> None:
    # B5: un lockfile en el diff no debe llegar a las personas ni al publish.
    class DiffVcs(FakeVcs):
        def get_diff(self, repo: str, pr_id: int) -> str:
            del repo, pr_id
            return (
                "diff --git a/composer.lock b/composer.lock\n"
                "--- a/composer.lock\n+++ b/composer.lock\n@@ -1 +1 @@\n-old\n+new\n"
                "diff --git a/src/foo.py b/src/foo.py\n"
                "--- a/src/foo.py\n+++ b/src/foo.py\n@@ -1 +1 @@\n-a\n+b\n"
            )

    captured: dict[str, str] = {}

    class CaptureReviewer:
        name = "correctness"

        def review(
            self,
            *,
            repo: str,
            pr_id: int,
            diff: str,
            head_sha: str = "",
            review_key: str = "",
            context=None,
        ):
            del repo, pr_id, head_sha, review_key, context
            captured["diff"] = diff
            return ReviewerResult()

    policy = PolicyEngine.from_file("tests/fixtures/autonomy.yaml")
    graph = build_graph(vcs=DiffVcs(), reviewers=[CaptureReviewer()], policy=policy).compile()
    graph.invoke(
        {
            "request": {"repo": "cqm/emotivoo-v2", "pr_id": 7, "head_sha": "abc"},
            "findings": [],
        }
    )
    assert "composer.lock" not in captured["diff"]
    assert "src/foo.py" in captured["diff"]


def test_scope_no_recorta_y_deja_la_cobertura_en_el_estado() -> None:
    # 012 C8: sin `max_files_per_pr`; todo lo que no es ruido llega a las personas,
    # ordenado por prioridad (config > code), y la cobertura viaja en el estado.
    class DiffVcs(FakeVcs):
        def get_diff(self, repo: str, pr_id: int) -> str:
            del repo, pr_id
            return (
                "diff --git a/src/a.py b/src/a.py\n"
                "--- a/src/a.py\n+++ b/src/a.py\n@@ -1 +1 @@\n-a\n+b\n"
                "diff --git a/composer.lock b/composer.lock\n"
                "--- a/composer.lock\n+++ b/composer.lock\n@@ -1 +1 @@\n-a\n+b\n"
                "diff --git a/docker-compose.yml b/docker-compose.yml\n"
                "--- a/docker-compose.yml\n+++ b/docker-compose.yml\n@@ -1 +1 @@\n-a\n+b\n"
            )

    captured: dict[str, str] = {}

    class CaptureReviewer:
        name = "correctness"

        def review(
            self,
            *,
            repo: str,
            pr_id: int,
            diff: str,
            head_sha: str = "",
            review_key: str = "",
            context=None,
        ):
            del repo, pr_id, head_sha, review_key, context
            captured["diff"] = diff
            return ReviewerResult()

    policy = PolicyEngine({"version": 1, "default_action": "report", "rules": []})
    graph = build_graph(vcs=DiffVcs(), reviewers=[CaptureReviewer()], policy=policy).compile()
    state = graph.invoke(
        {
            "request": {"repo": "cqm/emotivoo-v2", "pr_id": 7, "head_sha": "abc"},
            "findings": [],
        }
    )
    assert captured["diff"].index("docker-compose.yml") < captured["diff"].index("src/a.py")
    assert "composer.lock" not in captured["diff"]
    coverage = state["coverage"]
    assert coverage.files_total == 3
    assert coverage.skipped == {"composer.lock": SkipReason.IGNORED}
    assert not coverage.partial


def test_grafo_avisa_cuando_la_fuente_estatica_no_esta() -> None:
    # 0 hallazgos con fuente declarada ausente NO es "sin hallazgos": el PR
    # recibe un aviso de review incompleta y el outcome no esta completo.
    vcs = FakeVcs()
    reviewers: list[ReviewerPort] = [
        StaticReviewer("standards", [], status=ToolingSourceStatus.MISSING)
    ]
    policy = PolicyEngine.from_file("tests/fixtures/autonomy.yaml")
    graph = build_graph(vcs=vcs, reviewers=reviewers, policy=policy).compile()

    result = graph.invoke(
        {
            "request": {"repo": "cqm/emotivoo-v2", "pr_id": 7, "head_sha": "abc"},
            "findings": [],
        }
    )
    assert vcs.inlines == []
    assert len(vcs.comments) == 1
    assert "Review incompleta" in vcs.comments[0][2]
    assert "NO cubre" in vcs.comments[0][2]

    outcome = outcome_from_state(result)
    assert outcome.complete is False
    assert outcome.unavailable_sources == {"standards": ToolingSourceStatus.MISSING}


def test_grafo_con_hallazgos_anota_fuente_ausente_en_el_resumen() -> None:
    vcs = FakeVcs(anchors={"tests/FooTest.php": InlineAnchor(path="tests/FooTest.php", line=3)})
    reviewers: list[ReviewerPort] = [
        StaticReviewer("correctness", [make_finding()]),
        StaticReviewer("standards", [], status=ToolingSourceStatus.UNREADABLE),
    ]
    policy = PolicyEngine.from_file("tests/fixtures/autonomy.yaml")
    graph = build_graph(vcs=vcs, reviewers=reviewers, policy=policy).compile()

    result = graph.invoke(
        {
            "request": {"repo": "cqm/emotivoo-v2", "pr_id": 7, "head_sha": "abc"},
            "findings": [],
        }
    )
    assert vcs.inlines
    assert "Review incompleta" in vcs.comments[0][2]
    assert outcome_from_state(result).complete is False


def test_grafo_completo_cuando_la_fuente_esta_presente() -> None:
    vcs = FakeVcs()
    reviewers: list[ReviewerPort] = [
        StaticReviewer("standards", [], status=ToolingSourceStatus.PRESENT)
    ]
    policy = PolicyEngine.from_file("tests/fixtures/autonomy.yaml")
    graph = build_graph(vcs=vcs, reviewers=reviewers, policy=policy).compile()

    result = graph.invoke(
        {
            "request": {"repo": "cqm/emotivoo-v2", "pr_id": 7, "head_sha": "abc"},
            "findings": [],
        }
    )
    # Fuente presente y sin hallazgos: review completa y en silencio.
    assert vcs.comments == []
    assert outcome_from_state(result).complete is True


def test_idempotencia_con_store_en_memoria() -> None:
    store = InMemoryIdempotencyStore()
    assert store.claim("k") is True
    assert store.claim("k") is False


def _run(vcs: FakeVcs, *, pipeline_id: str = "") -> dict:
    reviewers: list[ReviewerPort] = [StaticReviewer("correctness", [make_finding()])]
    policy = PolicyEngine.from_file("tests/fixtures/autonomy.yaml")
    graph = build_graph(vcs=vcs, reviewers=reviewers, policy=policy).compile()
    return graph.invoke(
        {
            "request": {
                "repo": "cqm/emotivoo-v2",
                "pr_id": 7,
                "head_sha": "abc",
                "pipeline_id": pipeline_id,
            },
            "findings": [],
        }
    )


def test_publish_no_repite_la_misma_ejecucion() -> None:
    # El reintento de la MISMA ejecucion (mismo `pipeline_id`) no re-publica: la
    # marca de publicacion embebida lo delata.
    vcs = FakeVcs(anchors={"tests/FooTest.php": InlineAnchor(path="tests/FooTest.php", line=3)})
    _run(vcs, pipeline_id="7")
    inlines_primera = len(vcs.inlines)
    comments_primera = len(vcs.comments)
    assert inlines_primera == 1

    _run(vcs, pipeline_id="7")
    assert len(vcs.inlines) == inlines_primera, "no debe repetir el inline"
    assert len(vcs.comments) == comments_primera, "no debe repetir el resumen"


def test_pipeline_nuevo_sobre_el_mismo_commit_publica_su_review() -> None:
    # Un `pipeline_id` nuevo sobre el mismo `sha` es una review nueva: se desea
    # que publique (corrige el "gana la primera marca por commit"). El commit
    # anterior no bloquea a la nueva ejecucion.
    vcs = FakeVcs(anchors={"tests/FooTest.php": InlineAnchor(path="tests/FooTest.php", line=3)})
    _run(vcs, pipeline_id="7")
    assert len(vcs.inlines) == 1 and len(vcs.comments) == 1

    _run(vcs, pipeline_id="8")
    assert len(vcs.inlines) == 2, "el pipeline nuevo publica su propio inline"
    assert len(vcs.comments) == 2, "y su propio resumen"


def test_marca_de_publicacion_lleva_el_token_de_la_ejecucion() -> None:
    vcs = FakeVcs(anchors={"tests/FooTest.php": InlineAnchor(path="tests/FooTest.php", line=3)})
    result = _run(vcs, pipeline_id="7")
    token = ReviewRequest.model_validate(result["request"]).dedupe_token
    assert token.startswith("reviews:")
    # El resumen identifica la review y su completitud.
    for _repo, _pr, body in vcs.comments:
        assert f"<!-- {token}:ok -->" in body
    # Cada inline lleva su marca, corta y por hallazgo (no solo el cuerpo).
    for _repo, _pr, _path, _line, body in vcs.inlines:
        assert f"<!-- {token}:i:" in body


def test_inlines_con_mismo_titulo_en_ficheros_distintos_no_se_confunden() -> None:
    title = "Falta test"
    findings = [
        make_finding(title=title, file="src/a.py").model_copy(update={"id": "a"}),
        make_finding(title=title, file="src/b.py").model_copy(update={"id": "b"}),
    ]
    anchors = {
        "src/a.py": InlineAnchor(path="src/a.py", line=3),
        "src/b.py": InlineAnchor(path="src/b.py", line=3),
    }
    vcs = FakeVcs(anchors=anchors)
    reviewers: list[ReviewerPort] = [StaticReviewer("correctness", findings)]
    policy = PolicyEngine.from_file("tests/fixtures/autonomy.yaml")
    graph = build_graph(vcs=vcs, reviewers=reviewers, policy=policy).compile()
    graph.invoke(
        {
            "request": ReviewRequest(repo="r", pr_id=1, head_sha="abc"),
            "findings": [],
        }
    )
    # Mismo titulo y mismo why => mismos cuerpos; sin la marca por id, el segundo
    # inline se perderia. Deben publicarse los dos.
    assert len(vcs.inlines) == 2
    tokens = {body.rsplit("<!-- ", 1)[1] for _r, _p, _path, _line, body in vcs.inlines}
    assert len(tokens) == 2, "cada inline lleva una marca distinta"


def test_review_degradada_no_bloquea_una_completa_posterior() -> None:
    # Primera pasada sin artefacto (degradada): se publica con aviso y marca :partial.
    vcs = FakeVcs()
    degraded_reviewers: list[ReviewerPort] = [
        StaticReviewer("standards", [], status=ToolingSourceStatus.MISSING)
    ]
    policy = PolicyEngine.from_file("tests/fixtures/autonomy.yaml")
    graph = build_graph(vcs=vcs, reviewers=degraded_reviewers, policy=policy).compile()
    request = {
        "repo": "cqm/emotivoo-v2",
        "pr_id": 7,
        "head_sha": "abc",
        "pipeline_id": "7",
    }
    graph.invoke({"request": request, "findings": []})
    assert len(vcs.comments) == 1
    assert ":partial -->" in vcs.comments[0][2]

    # Segunda pasada con datos completos (pipeline nuevo): la marca :partial no
    # debe bloquear; ahora la review sustituye a la degradada.
    clean_reviewers: list[ReviewerPort] = [
        StaticReviewer("correctness", [make_finding()], status=ToolingSourceStatus.PRESENT)
    ]
    graph2 = build_graph(vcs=vcs, reviewers=clean_reviewers, policy=policy).compile()
    graph2.invoke({"request": {**request, "pipeline_id": "8"}, "findings": []})
    assert len(vcs.comments) == 2, "la completa no debe quedar bloqueada por la degradada"
    assert ":ok -->" in vcs.comments[-1][2]


def test_reintento_de_la_misma_ejecucion_degradada_no_repite_el_aviso() -> None:
    # Misma ejecucion, dos veces degradada: el segundo intento no vuelve a
    # escribir el resumen con aviso (marca :partial identica).
    vcs = FakeVcs()
    reviewers: list[ReviewerPort] = [
        StaticReviewer("standards", [], status=ToolingSourceStatus.MISSING)
    ]
    policy = PolicyEngine.from_file("tests/fixtures/autonomy.yaml")
    graph = build_graph(vcs=vcs, reviewers=reviewers, policy=policy).compile()
    request = {
        "repo": "cqm/emotivoo-v2",
        "pr_id": 7,
        "head_sha": "abc",
        "pipeline_id": "7",
    }
    graph.invoke({"request": request, "findings": []})
    graph.invoke({"request": request, "findings": []})
    assert len(vcs.comments) == 1, "el reintento degradado no duplica el aviso"


def test_una_ejecucion_degradada_no_bloquea_su_completa_con_mismo_pipeline() -> None:
    # Carrera real: el pipeline publica el aviso (:partial) y, al llegar el
    # artefacto, la MISMA ejecucion produce la review completa. Como :ok no esta
    # en el PR, la completa si se publica y sustituye al aviso.
    vcs = FakeVcs(anchors={"tests/FooTest.php": InlineAnchor(path="tests/FooTest.php", line=3)})
    policy = PolicyEngine.from_file("tests/fixtures/autonomy.yaml")
    request = {
        "repo": "cqm/emotivoo-v2",
        "pr_id": 7,
        "head_sha": "abc",
        "pipeline_id": "7",
    }
    degraded = build_graph(
        vcs=vcs,
        reviewers=[StaticReviewer("standards", [], status=ToolingSourceStatus.MISSING)],
        policy=policy,
    ).compile()
    degraded.invoke({"request": request, "findings": []})
    assert ":partial -->" in vcs.comments[0][2]

    complete = build_graph(
        vcs=vcs,
        reviewers=[StaticReviewer("correctness", [make_finding()])],
        policy=policy,
    ).compile()
    complete.invoke({"request": request, "findings": []})
    assert len(vcs.comments) == 2, "la completa sustituye al aviso degradado"
    assert ":ok -->" in vcs.comments[-1][2]

    # Y un tercer reintento de la ejecucion ya completa no re-publica.
    complete.invoke({"request": request, "findings": []})
    assert len(vcs.comments) == 2, "la ejecucion completa ya publicada no se repite"


def test_dedupe_token_se_ancla_a_la_ejecucion_no_al_commit() -> None:
    base = dict(repo="r", pr_id=1, head_sha="abc")
    a = ReviewRequest(**base, pipeline_id="7")
    b = ReviewRequest(**base, pipeline_id="8")
    c = ReviewRequest(repo="r", pr_id=1, head_sha="def", pipeline_id="7")
    # Mismo pipeline sobre el mismo sha => misma marca (reintento no re-publica).
    assert a.dedupe_token == ReviewRequest(**base, pipeline_id="7").dedupe_token
    # Pipeline nuevo sobre el mismo sha => marca nueva (review nueva, si publica).
    assert a.dedupe_token != b.dedupe_token
    # Commit distinto => marca distinta (el sha sigue dentro de la clave).
    assert a.dedupe_token != c.dedupe_token
    # El token coincide con el hilo: una ejecucion, una marca.
    assert a.dedupe_token != a.thread_id
    assert a.thread_id != b.thread_id, "un pipeline nuevo es un hilo nuevo"


class _FailingSummaryVcs(FakeVcs):
    """Falla al publicar el resumen la primera vez, como Teams/twg caidos."""

    def __init__(self) -> None:
        anchors = {"tests/FooTest.php": InlineAnchor(path="tests/FooTest.php", line=3)}
        super().__init__(anchors=anchors)
        self.fail_next_summary = True

    def post_comment(self, repo: str, pr_id: int, body: str) -> None:
        if self.fail_next_summary:
            self.fail_next_summary = False
            raise RuntimeError("resumen caido")
        super().post_comment(repo, pr_id, body)


def test_reintento_tras_fallo_del_resumen_no_duplica_el_inline() -> None:
    # Si el inline salio pero el resumen fallo, el reintento (gracia del
    # checkpointer) no debe repetir el inline ya publicado, y si escribir el
    # resumen que faltaba.
    vcs = _FailingSummaryVcs()
    reviewers: list[ReviewerPort] = [StaticReviewer("correctness", [make_finding()])]
    policy = PolicyEngine.from_file("tests/fixtures/autonomy.yaml")
    graph = build_graph(vcs=vcs, reviewers=reviewers, policy=policy).compile()

    request = {"repo": "cqm/emotivoo-v2", "pr_id": 7, "head_sha": "abc", "pipeline_id": "7"}
    with contextlib.suppress(RuntimeError):
        # El fallo del resumen propaga; el worker lo reencola.
        graph.invoke({"request": request, "findings": []})

    assert len(vcs.inlines) == 1
    assert vcs.comments == []

    graph.invoke({"request": request, "findings": []})
    assert len(vcs.inlines) == 1, "no debe duplicar el inline ya publicado"
    assert len(vcs.comments) == 1, "debe completar el resumen que faltaba"


def test_reintento_tras_fallo_transitorio_del_inline_lo_cuelga() -> None:
    # Un corte al colgar un inline no puede degradarlo a resumen: la marca del
    # resumen haria que el reintento ya no lo anclara. Se relanza; el inline ya
    # escrito se salta por su marca y el que fallo se cuelga cuando el VCS responde.
    import pytest
    from langgraph.types import RetryPolicy

    from agent_review.errors import TransientError

    class _FlakyInlineVcs(FakeVcs):
        def __init__(self) -> None:
            super().__init__(
                anchors={
                    "tests/FooTest.php": InlineAnchor(path="tests/FooTest.php", line=3),
                    "tests/BarTest.php": InlineAnchor(path="tests/BarTest.php", line=3),
                }
            )
            self.fail_bar = True

        def post_inline_comment(
            self,
            repo: str,
            pr_id: int,
            *,
            path: str,
            line: int,
            body: str,
            commit_id: str,
            from_line: int | None = None,
        ) -> None:
            if self.fail_bar and path == "tests/FooTest.php":
                self.fail_bar = False
                raise TransientError("inline caido")
            super().post_inline_comment(
                repo,
                pr_id,
                path=path,
                line=line,
                body=body,
                commit_id=commit_id,
                from_line=from_line,
            )

    # 071 D8: a igual severidad, el fichero desempata el orden del cupo.
    primero = make_finding(title="Ya anclado", file="tests/BarTest.php").model_copy(
        update={"id": "f-bar"}
    )
    pendiente = make_finding(title="Pendiente", file="tests/FooTest.php").model_copy(
        update={"id": "f-foo"}
    )
    vcs = _FlakyInlineVcs()
    graph = build_graph(
        vcs=vcs,
        reviewers=[StaticReviewer("correctness", [primero, pendiente])],
        policy=PolicyEngine.from_file("tests/fixtures/autonomy.yaml"),
        retry_policy=RetryPolicy(max_attempts=1),
    ).compile()
    request = {"repo": "cqm/emotivoo-v2", "pr_id": 7, "head_sha": "abc", "pipeline_id": "7"}

    with pytest.raises(TransientError):
        graph.invoke({"request": request, "findings": []})

    assert [item[2] for item in vcs.inlines] == ["tests/BarTest.php"]
    assert vcs.comments == [], "un transitorio no publica el resumen"

    graph.invoke({"request": request, "findings": []})
    assert [item[2] for item in vcs.inlines] == ["tests/BarTest.php", "tests/FooTest.php"]
    assert len(vcs.comments) == 1
    resumen = vcs.comments[0][2]
    assert "`tests/FooTest.php:3`) · report · inline" in resumen
    assert "2 hallazgos en 2 bloques · 2 en línea" in resumen


def _inline_body(vcs: FakeVcs) -> str:
    return vcs.inlines[0][4]


def test_render_muestra_etiqueta_preexistente_sin_cambiar_severidad() -> None:
    # 008 CX10 / D7: etiqueta visible; severity y accion intactas. Desde 070 el
    # alcance lo calcula el merge, asi que el modelo no puede pintar «fuera del
    # diff» sobre una linea anadida.
    finding = make_finding(severity=Severity.P2).model_copy(update={"pre_existing": True})
    vcs = FakeVcs(anchors={"tests/FooTest.php": InlineAnchor(path="tests/FooTest.php", line=3)})
    graph = build_graph(
        vcs=vcs,
        reviewers=[StaticReviewer("correctness", [finding])],
        policy=PolicyEngine.from_file("tests/fixtures/autonomy.yaml"),
    ).compile()
    graph.invoke({"request": {"repo": "r", "pr_id": 1, "head_sha": "abc"}, "findings": []})
    body = _inline_body(vcs)
    assert "_preexistente_" in body
    assert "_fuera del diff_" not in body
    assert "**[P2]" in body
    assert "_Accion: report_" in body
    assert "preexistente" in vcs.comments[0][2]


def test_inline_no_repite_el_titulo_en_el_cuerpo() -> None:
    # La persona estatica propaga el mensaje crudo de la herramienta como titulo
    # y como `why_it_matters`: no debe imprimirse dos veces.
    texto = "Cannot call method withdraw() on Balance|null."
    finding = make_finding(title=texto).model_copy(update={"why_it_matters": texto})
    vcs = FakeVcs(anchors={"tests/FooTest.php": InlineAnchor(path="tests/FooTest.php", line=3)})
    graph = build_graph(
        vcs=vcs,
        reviewers=[StaticReviewer("correctness", [finding])],
        policy=PolicyEngine.from_file("tests/fixtures/autonomy.yaml"),
    ).compile()
    graph.invoke({"request": {"repo": "r", "pr_id": 1, "head_sha": "abc"}, "findings": []})
    body = _inline_body(vcs)
    assert body.count(texto) == 1, "el cuerpo no debe repetir el titulo"
    assert "**Sugerencia:**" not in body


def test_inline_omite_la_politica_cuando_la_razon_es_generica() -> None:
    vcs = FakeVcs(anchors={"tests/FooTest.php": InlineAnchor(path="tests/FooTest.php", line=3)})
    graph = build_graph(
        vcs=vcs,
        reviewers=[StaticReviewer("correctness", [make_finding()])],
        policy=PolicyEngine.from_file("tests/fixtures/autonomy.yaml"),
    ).compile()
    graph.invoke({"request": {"repo": "r", "pr_id": 1, "head_sha": "abc"}, "findings": []})
    body = _inline_body(vcs)
    assert "_Politica:" not in body
    assert "_Accion: report_" in body


def test_inline_conserva_la_politica_cuando_aporta() -> None:
    # Un guard como `never_auto_paths` si da una razon que el revisor debe ver.
    path = ".github/workflows/ci.yml"
    finding = make_finding(file=path)
    vcs = FakeVcs(anchors={path: InlineAnchor(path=path, line=3)})
    graph = build_graph(
        vcs=vcs,
        reviewers=[StaticReviewer("correctness", [finding])],
        policy=PolicyEngine.from_file("tests/fixtures/autonomy.yaml"),
    ).compile()
    graph.invoke({"request": {"repo": "r", "pr_id": 1, "head_sha": "abc"}, "findings": []})
    body = _inline_body(vcs)
    assert "Ruta protegida" in body


def test_la_marca_del_inline_es_corta_y_por_hallazgo() -> None:
    vcs = FakeVcs(anchors={"tests/FooTest.php": InlineAnchor(path="tests/FooTest.php", line=3)})
    graph = build_graph(
        vcs=vcs,
        reviewers=[StaticReviewer("correctness", [make_finding()])],
        policy=PolicyEngine.from_file("tests/fixtures/autonomy.yaml"),
    ).compile()
    graph.invoke({"request": {"repo": "r", "pr_id": 1, "head_sha": "abc"}, "findings": []})
    body = _inline_body(vcs)
    marca = body.rsplit("<!-- ", 1)[1].removesuffix(" -->")
    # `reviews:<12 hex>:i:<8 base32>`: el id largo del hallazgo no llega al PR.
    assert marca.startswith("reviews:")
    assert ":i:" in marca
    assert len(marca) <= 40, f"marca demasiado larga: {marca}"
    assert "standards-" not in marca


def test_resumen_no_repite_el_detalle_de_los_inline() -> None:
    anclado = make_finding(title="Anclado", file="tests/FooTest.php")
    solo_resumen = make_finding(title="Sin ancla", file="tests/OtherTest.php")
    vcs = FakeVcs(anchors={"tests/FooTest.php": InlineAnchor(path="tests/FooTest.php", line=3)})
    graph = build_graph(
        vcs=vcs,
        reviewers=[StaticReviewer("correctness", [anclado, solo_resumen])],
        policy=PolicyEngine.from_file("tests/fixtures/autonomy.yaml"),
    ).compile()
    graph.invoke({"request": {"repo": "r", "pr_id": 1, "head_sha": "abc"}, "findings": []})
    resumen = vcs.comments[0][2]
    lineas = resumen.splitlines()
    idx_anclado = next(i for i, ln in enumerate(lineas) if "`tests/FooTest.php:3`" in ln)
    idx_resumen = next(i for i, ln in enumerate(lineas) if "`tests/OtherTest.php:3`" in ln)
    # El anclado no arrastra su detalle; el que solo va al resumen si.
    assert "No cubre el caso borde" not in lineas[idx_anclado + 1]
    assert "No cubre el caso borde" in lineas[idx_resumen + 1]


# ---------------------------------------------------------------------------
# HITL (Fase 2): pausa, reanudacion y decision humana.
# ---------------------------------------------------------------------------


def _hitl_graph(vcs: FakeVcs, findings: list[Finding]):
    return build_graph(
        vcs=vcs,
        reviewers=[StaticReviewer("correctness", findings)],
        policy=PolicyEngine(
            {
                "version": 1,
                # `escalate` y `fix_with_approval` dejan pendiente; `fix_auto`
                # se degrada a aprobacion, asi que el pendiente siempre llega.
                "default_action": "escalate",
                "rules": [],
            },
            max_autonomy="fix_with_approval",
        ),
    ).compile(checkpointer=InMemorySaver())


def test_hitl_pausa_antes_de_publicar() -> None:

    vcs = FakeVcs(anchors={})
    graph = _hitl_graph(vcs, [make_finding()])
    config = {"configurable": {"thread_id": "r:1:abc"}}
    result = graph.invoke(
        {"request": {"repo": "r", "pr_id": 1, "head_sha": "abc"}, "findings": []}, config=config
    )
    # Pausada: hay interrupt pendiente y NO se publico nada.
    snapshot = graph.get_state(config)
    assert snapshot.next == ("hitl",)
    assert snapshot.interrupts, "debe haber un interrupt pendiente"
    assert vcs.comments == [] and vcs.inlines == []
    assert "__interrupt__" in result


def test_hitl_sin_pendientes_no_pausa() -> None:
    from langgraph.checkpoint.memory import InMemorySaver

    vcs = FakeVcs(anchors={"tests/FooTest.php": InlineAnchor(path="tests/FooTest.php", line=3)})
    graph = build_graph(
        vcs=vcs,
        reviewers=[StaticReviewer("correctness", [make_finding()])],
        policy=PolicyEngine({"version": 1, "default_action": "report", "rules": []}),
    ).compile(checkpointer=InMemorySaver())
    config = {"configurable": {"thread_id": "r:1:abc"}}
    graph.invoke(
        {"request": {"repo": "r", "pr_id": 1, "head_sha": "abc"}, "findings": []}, config=config
    )
    snapshot = graph.get_state(config)
    assert snapshot.next == ()
    assert not snapshot.interrupts
    assert vcs.comments, "sin pendientes publica como en Fase 1"


def test_hitl_reanuda_y_publica_con_la_decision() -> None:
    from langgraph.types import Command

    from agent_review.domain.models import DecisionOutcome, FindingDecision, HitlDecision

    vcs = FakeVcs(anchors={"tests/FooTest.php": InlineAnchor(path="tests/FooTest.php", line=3)})
    graph = _hitl_graph(vcs, [make_finding()])
    config = {"configurable": {"thread_id": "r:1:abc"}}
    graph.invoke(
        {"request": {"repo": "r", "pr_id": 1, "head_sha": "abc"}, "findings": []}, config=config
    )
    assert graph.get_state(config).interrupts

    decision = HitlDecision(
        review_key="r:1:abc",
        actor="alice",
        items=[FindingDecision(finding_id="f1", outcome=DecisionOutcome.APPROVED)],
    )
    graph.invoke(Command(resume=decision), config=config)

    snapshot = graph.get_state(config)
    assert snapshot.next == ()
    assert vcs.comments, "tras decidir se publica"
    assert len(vcs.inlines) == 1
    assert "Decision: aprobado · alice" in vcs.inlines[0][4]


def test_hitl_rechazo_va_al_resumen_sin_inline() -> None:
    from langgraph.types import Command

    from agent_review.domain.models import DecisionOutcome, FindingDecision, HitlDecision

    vcs = FakeVcs(anchors={"tests/FooTest.php": InlineAnchor(path="tests/FooTest.php", line=3)})
    graph = _hitl_graph(vcs, [make_finding()])
    config = {"configurable": {"thread_id": "r:1:abc"}}
    graph.invoke(
        {"request": {"repo": "r", "pr_id": 1, "head_sha": "abc"}, "findings": []}, config=config
    )
    decision = HitlDecision(
        review_key="r:1:abc",
        actor="alice",
        items=[FindingDecision(finding_id="f1", outcome=DecisionOutcome.REJECTED)],
    )
    graph.invoke(Command(resume=decision), config=config)

    assert vcs.inlines == [], "un hallazgo descartado no se anota inline"
    assert vcs.comments
    assert "Descartado por una persona" in vcs.comments[0][2]
    assert "Decision: descartado · alice" in vcs.comments[0][2]


def test_persona_con_cobertura_que_cae_entera_declara_todo_failed() -> None:
    # 012: si la persona que revisa por lotes agota los reintentos, no leyo nada;
    # eso se declara, o "sin hallazgos" se leeria como "revisado y limpio".
    from agent_review.errors import TransientError

    class DiffVcs(FakeVcs):
        def get_diff(self, repo: str, pr_id: int) -> str:
            del repo, pr_id
            return (
                "diff --git a/src/a.py b/src/a.py\n"
                "--- a/src/a.py\n+++ b/src/a.py\n@@ -1 +1 @@\n-a\n+b\n"
            )

    class FallingReviewer:
        name = "correctness"
        declares_coverage = True

        def review(self, **kwargs) -> ReviewerResult:
            raise TransientError("modelo caido")

    from langgraph.types import RetryPolicy

    policy = PolicyEngine({"version": 1, "default_action": "report", "rules": []})
    graph = build_graph(
        vcs=DiffVcs(),
        reviewers=[FallingReviewer()],
        policy=policy,
        retry_policy=RetryPolicy(max_attempts=1),
    ).compile()
    state = graph.invoke({"request": {"repo": "r", "pr_id": 7, "head_sha": "abc"}, "findings": []})
    assert state["coverage"].skipped == {"src/a.py": SkipReason.FAILED}
    assert state["coverage"].partial


class _CoverageVcs(FakeVcs):
    def get_diff(self, repo: str, pr_id: int) -> str:
        del repo, pr_id
        return "".join(
            f"diff --git a/{p} b/{p}\n--- a/{p}\n+++ b/{p}\n@@ -1 +1 @@\n-a\n+b\n"
            for p in ("docker-compose.yml", "src/a.py", "docs/guia.md", "composer.lock")
        )


class _CoverageReviewer:
    name = "correctness"
    declares_coverage = True

    def __init__(self, skipped: dict[str, SkipReason]) -> None:
        self._skipped = skipped

    def review(self, **kwargs) -> ReviewerResult:
        from agent_review.domain.models import ReviewCoverage

        all_files = ["docker-compose.yml", "src/a.py", "docs/guia.md"]
        reviewed = [p for p in all_files if p not in self._skipped]
        return ReviewerResult(coverage=ReviewCoverage(reviewed=reviewed, skipped=self._skipped))


def _coverage_run(skipped: dict[str, SkipReason]):
    vcs = _CoverageVcs()
    policy = PolicyEngine({"version": 1, "default_action": "report", "rules": []})
    graph = build_graph(vcs=vcs, reviewers=[_CoverageReviewer(skipped)], policy=policy).compile()
    state = graph.invoke({"request": {"repo": "r", "pr_id": 7, "head_sha": "abc"}, "findings": []})
    return vcs, outcome_from_state(state)


def test_merge_conserva_el_veredicto_mas_fuerte() -> None:
    # 011 §5.3: unverified + verified_grounded → el gate ve el verificado.
    from agent_review.domain.models import Verification
    from agent_review.graph.build import _merge_findings

    weak = make_finding(title="mismo").model_copy(
        update={"id": "a", "verification": Verification.UNVERIFIED, "evidence": ["a:1 x"]}
    )
    strong = make_finding(title="mismo").model_copy(
        update={
            "id": "b",
            "verification": Verification.VERIFIED_GROUNDED,
            "verification_evidence": ["tests/FooTest.php:3 prueba"],
            "evidence": ["b:1 y", "b:2 z"],
        }
    )
    merged, _ = _merge_findings(
        [weak, strong],
        {"a": "correctness", "b": "security"},
        files=parse_unified_diff(_FOO_DIFF),
    )
    assert len(merged) == 1
    assert merged[0].verification is Verification.VERIFIED_GROUNDED
    assert merged[0].verification_evidence == ["tests/FooTest.php:3 prueba"]


def test_merge_conserva_protected_subject_y_la_severidad_mas_grave() -> None:
    from agent_review.domain.models import ProtectedSubject
    from agent_review.graph.build import _merge_findings

    largo = make_finding(title="mismo", severity=Severity.P2).model_copy(
        update={"id": "largo", "evidence": ["a:1 uno", "a:2 dos"]}
    )
    protegido = make_finding(title="mismo", severity=Severity.P0).model_copy(
        update={
            "id": "protegido",
            "evidence": ["b:1 uno"],
            "protected_subject": ProtectedSubject.AUTHORIZATION_AUTHENTICATION,
        }
    )
    merged, _ = _merge_findings(
        [largo, protegido],
        {"largo": "correctness", "protegido": "security"},
        files=parse_unified_diff(_FOO_DIFF),
    )
    assert len(merged) == 1
    assert merged[0].severity is Severity.P0
    assert merged[0].protected_subject is ProtectedSubject.AUTHORIZATION_AUTHENTICATION
    assert merged[0].evidence == ["a:1 uno", "a:2 dos"]


def test_p1_unverified_se_publica_como_p3_degradado() -> None:
    # 011: sin L2, un P1 unverified degrada; el inline muestra P3 y el motivo.
    vcs = FakeVcs(anchors={"tests/FooTest.php": InlineAnchor(path="tests/FooTest.php", line=3)})
    policy = PolicyEngine.from_file("tests/fixtures/autonomy.yaml")
    graph = build_graph(
        vcs=vcs,
        reviewers=[StaticReviewer("correctness", [make_finding(severity=Severity.P1)])],
        policy=policy,
    ).compile()
    result = graph.invoke(
        {
            "request": {"repo": "cqm/emotivoo-v2", "pr_id": 7, "head_sha": "abc"},
            "findings": [],
        }
    )
    decision = result["decisions"][0]
    assert decision.severity is Severity.P3
    assert decision.matched_rule == "gate:degrade"
    assert result["merged"][0].severity is Severity.P1  # el Finding no se muta
    assert vcs.inlines
    body = vcs.inlines[0][4]
    assert "**[P3]" in body
    assert "Verificacion:" in body
    assert "degradado" in body


def test_configuracion_sin_revisar_publica_review_parcial_aunque_no_haya_hallazgos() -> None:
    # 012 C7 (criterio 3): "sin hallazgos" con configuracion sin leer no es limpio.
    vcs, outcome = _coverage_run({"docker-compose.yml": SkipReason.BUDGET})

    assert not outcome.complete
    assert outcome.coverage is not None and outcome.coverage.partial
    [(_, _, body)] = vcs.comments
    assert "**Review parcial:**" in body
    assert "`docker-compose.yml` (presupuesto agotado)" in body
    assert "1 de configuración" in body
    # 4 ficheros en el diff, uno ignorado (composer.lock): 3 relevantes.
    assert "sin revisar 1 de 3 ficheros relevantes" in body
    assert "composer.lock" not in body
    assert ":partial" in body


def test_solo_docs_sin_revisar_no_hace_parcial_la_review() -> None:
    vcs, outcome = _coverage_run({"docs/guia.md": SkipReason.TOO_LARGE})

    assert outcome.complete
    # Sin hallazgos y completa: no se publica nada (como siempre).
    assert vcs.comments == []


def test_la_lista_plegable_de_docs_acompana_a_una_review_parcial() -> None:
    vcs, _ = _coverage_run({"src/a.py": SkipReason.FAILED, "docs/guia.md": SkipReason.TOO_LARGE})
    [(_, _, body)] = vcs.comments
    assert "1 de código: `src/a.py` (fallo del modelo)" in body
    assert "<details><summary>Sin revisar (no cambia el resultado)</summary>" in body
    assert "de documentación: `docs/guia.md` (demasiado grande para un lote)" in body


# --- 048 D2 y D6: puerta de entrada y lecturas por hallazgo ------------------------


class _RecordingReviewer(StaticReviewer):
    def __init__(self, name: str, findings: list[Finding], readings=None) -> None:
        super().__init__(name, findings)
        self.contexts: list[object] = []
        self._readings = readings or {}

    def review(self, **kwargs) -> ReviewerResult:  # type: ignore[override]
        self.contexts.append(kwargs.get("context"))
        result = super().review(**kwargs)
        return result.model_copy(update={"finding_readings": dict(self._readings)})


def test_la_puerta_solo_manda_a_las_personas_con_superficie() -> None:
    vcs = FakeVcs(anchors={"src/foo.py": InlineAnchor(path="src/foo.py", line=3)})
    correctness = _RecordingReviewer("correctness", [make_finding(file="src/foo.py")])
    testing = _RecordingReviewer("testing", [])
    swift = _RecordingReviewer("swift_ios", [])
    static = _RecordingReviewer("phpstan", [])
    policy = PolicyEngine.from_file("tests/fixtures/autonomy.yaml")
    graph = build_graph(
        vcs=vcs, reviewers=[correctness, testing, swift, static], policy=policy
    ).compile()

    result = graph.invoke(
        {"request": {"repo": "cqm/emotivoo-v2", "pr_id": 7, "head_sha": "abc"}, "findings": []}
    )

    assert result["admitted_personas"] == {
        "correctness": "entra siempre",
        "testing": "hay ficheros de código",
    }
    assert result["declined_personas"] == ["swift_ios"]
    assert swift.contexts == []
    assert len(static.contexts) == 1, "la persona estática no pasa por la puerta"
    assert getattr(correctness.contexts[0], "llm_peers", None) == 2
    summary = vcs.comments[-1][2]
    # 071 D3: el comentario solo nombra a quien entró; los motivos y las
    # personas sin superficie se quedan en el Log del panel.
    assert "Entraron: correctness, testing." in summary
    assert "### Personas" not in summary
    assert "swift_ios" not in summary
    assert "phpstan" not in summary


def test_si_nadie_entra_la_review_sigue_hasta_publicar() -> None:
    vcs = FakeVcs(diff="diff --git a/package-lock.json b/package-lock.json\n+{}\n")
    testing = _RecordingReviewer("testing", [])
    policy = PolicyEngine.from_file("tests/fixtures/autonomy.yaml")
    graph = build_graph(vcs=vcs, reviewers=[testing], policy=policy).compile()
    result = graph.invoke(
        {"request": {"repo": "cqm/emotivoo-v2", "pr_id": 7, "head_sha": "abc"}, "findings": []}
    )
    assert result["admitted_personas"] == {}
    assert testing.contexts == []
    assert result["merged"] == []
    assert result["decisions"] == [], "el grafo llega a la política sin ninguna rama"


def test_el_merge_une_las_lecturas_y_el_verificador_las_recibe() -> None:
    from agent_review.domain.models import FindingReadings, Verdict, VerificationResult

    vcs = FakeVcs(anchors={"tests/FooTest.php": InlineAnchor(path="tests/FooTest.php", line=3)})
    first = make_finding().model_copy(update={"id": "a", "severity": Severity.P1})
    second = make_finding().model_copy(update={"id": "b", "severity": Severity.P1})
    reviewers: list[ReviewerPort] = [
        _RecordingReviewer(
            "correctness", [first], {"a": FindingReadings(unread_cited=["src/x.py:4"])}
        ),
        _RecordingReviewer("security", [second], {"b": FindingReadings(served=["src/y.py:1-9"])}),
    ]
    seen: list[object] = []

    class _Verifier:
        name = "verifier"

        def verify(self, finding: Finding, **kwargs) -> VerificationResult:
            seen.append(kwargs.get("readings"))
            return VerificationResult(
                finding_id=finding.id, verdict=Verdict.UNPROVEN, reason="sin cupo"
            )

    policy = PolicyEngine.from_file("tests/fixtures/autonomy.yaml")
    graph = build_graph(vcs=vcs, reviewers=reviewers, policy=policy, verifier=_Verifier()).compile()
    result = graph.invoke(
        {"request": {"repo": "cqm/emotivoo-v2", "pr_id": 7, "head_sha": "abc"}, "findings": []}
    )
    assert len(result["merged"]) == 1
    merged_id = result["merged"][0].id
    joined = result["finding_readings"][merged_id]
    assert joined.unread_cited == ["src/x.py:4"]
    assert joined.served == ["src/y.py:1-9"]
    assert seen == [joined]


def test_ancla_50_que_no_es_p0_va_al_resumen_y_el_p0_sigue_en_linea() -> None:
    # En otro fichero: en el mismo sitio sería un bloque con el P0 (071 D7).
    soft = make_finding(
        title="Borde flojo", severity=Severity.P2, file="tests/BarTest.php"
    ).model_copy(update={"confidence": 50, "id": "soft"})
    hard = make_finding(title="Caida", severity=Severity.P0).model_copy(
        update={
            "confidence": 50,
            "id": "hard",
            "verification": Verification.VERIFIED_GROUNDED,
            "verification_evidence": ["tests/FooTest.php:3 falta assert"],
        }
    )
    vcs = FakeVcs(anchors={"tests/FooTest.php": InlineAnchor(path="tests/FooTest.php", line=3)})
    graph = build_graph(
        vcs=vcs,
        reviewers=[StaticReviewer("correctness", [soft, hard])],
        policy=PolicyEngine.from_file("tests/fixtures/autonomy.yaml"),
    ).compile()
    result = graph.invoke(
        {
            "request": {"repo": "cqm/emotivoo-v2", "pr_id": 7, "head_sha": "abc"},
            "findings": [],
            "persona_notes": {
                "correctness": {
                    "residual_risks": ["queda el reintento"],
                    "testing_gaps": ["sin caso del cero"],
                }
            },
        }
    )

    assert len(vcs.inlines) == 1
    assert "Caida" in vcs.inlines[0][4]
    comment = vcs.comments[0][2]
    assert "Borde flojo" in comment
    assert "resumen" in comment.split("Borde flojo", 1)[1].split("\n", 1)[0]
    assert "2 hallazgos en 2 bloques · 1 en línea" in comment
    # 071 D2: las notas no van al comentario; siguen en el estado.
    assert "Notas de las personas" not in comment
    assert "queda el reintento" not in comment
    assert result["persona_notes"]["correctness"]["residual_risks"] == ["queda el reintento"]


def test_las_notas_de_una_persona_tienen_tope_de_lineas() -> None:
    from agent_review.graph.build import _render_persona_notes

    notes = _render_persona_notes(
        {"correctness": {"residual_risks": [f"riesgo {n}" for n in range(9)], "testing_gaps": []}}
    )
    text = "\n".join(notes)
    assert "riesgo 7" in text
    assert "riesgo 8" not in text
    assert "y 1 más" in text


def test_un_fichero_de_otro_lote_es_in_diff_si_su_linea_esta_en_el_pr() -> None:
    """070 C1, criterio de hecho: la etiqueta no depende del reparto en lotes.

    El grafo parte el diff en dos lotes (`batch_max_chars` bajo). La persona del
    lote A cita una línea añadida del fichero del lote B: el merge calcula con el
    diff **de la review**, así que la línea existe y el hallazgo es `in_diff`.
    """
    from agent_review.domain.models import ContextScope

    diff_a = (
        "diff --git a/src/a.py b/src/a.py\n"
        "--- a/src/a.py\n+++ b/src/a.py\n"
        "@@ -0,0 +1,1 @@\n"
        "+uno();\n"
    )
    diff_b = (
        "diff --git a/src/b.py b/src/b.py\n"
        "--- a/src/b.py\n+++ b/src/b.py\n"
        "@@ -0,0 +1,1 @@\n"
        "+dos();\n"
    )
    finding = make_finding(file="src/b.py").model_copy(
        update={"id": "cruce-de-lote", "line": 1, "evidence": ["src/b.py:1 dos();"]}
    )
    vcs = FakeVcs(diff=diff_a + diff_b)
    graph = build_graph(
        vcs=vcs,
        reviewers=[StaticReviewer("correctness", [finding])],
        policy=PolicyEngine.from_file("tests/fixtures/autonomy.yaml"),
        batch_max_chars=len(diff_a) + 1,
    ).compile()
    result = graph.invoke({"request": {"repo": "r", "pr_id": 1, "head_sha": "abc"}, "findings": []})
    [merged] = result["merged"]
    assert merged.context_scope is ContextScope.IN_DIFF


def _hold_policy() -> PolicyEngine:
    return PolicyEngine(
        {
            "version": 1,
            "default_action": "report",
            "severity_gate": {
                "require_verified_for": ["P0", "P1"],
                "verified": ["verified_static", "verified_grounded", "verified_executed"],
                "on_unverified": "hold",
                "degrade_to": "step",
                "on_refuted": "drop",
            },
            "rules": [
                {"when": {"severity": "P1"}, "action": "fix_with_approval"},
            ],
        }
    )


class _UnprovenVerifier:
    """Verificador de prueba: un `unproven` con el motivo que se le pida."""

    name = "verifier"

    def __init__(self, reason: str) -> None:
        self.reason = reason
        self.calls = 0

    def verify(
        self,
        finding,
        *,
        repo: str,
        head_sha: str,
        base_sha: str = "",
        diff: str = "",
        review_key: str = "",
        readings=None,
    ):
        del repo, head_sha, base_sha, diff, review_key, readings
        from agent_review.ports.verifier import Verdict, VerificationResult

        self.calls += 1
        return VerificationResult(
            finding_id=finding.id, verdict=Verdict.UNPROVEN, reason=self.reason
        )


def _run_hold(reason: str) -> tuple[dict, object]:
    verifier = _UnprovenVerifier(reason)
    vcs = FakeVcs(anchors={"tests/FooTest.php": InlineAnchor(path="tests/FooTest.php", line=3)})
    graph = build_graph(
        vcs=vcs,
        reviewers=[StaticReviewer("correctness", [make_finding(severity=Severity.P1)])],
        policy=_hold_policy(),
        verifier=verifier,
        verifier_require_verified_for=["P0", "P1"],
    ).compile()
    result = graph.invoke(
        {
            "request": {"repo": "cqm/emotivoo-v2", "pr_id": 7, "head_sha": "abc"},
            "findings": [],
        }
    )
    return result, vcs


@pytest.mark.parametrize(
    ("evidence", "publication"),
    [
        (["tests/FooTest.php:3 falta assert"], "full"),
        # Sin una cita servida falta la prueba, no el formato: se retiene.
        (["src/no_leido.php:1 algo"], "drop"),
    ],
)
def test_hold_solo_publica_el_confirmado_al_que_le_falta_el_escenario(
    evidence: list[str], publication: str
) -> None:
    # 096 D7: la señal la pone `_adjudicate`, no el texto del modelo.
    from agent_review.ports.verifier import Verdict, VerificationResult

    class Confirma(_UnprovenVerifier):
        def verify(self, finding, **kwargs):  # type: ignore[no-untyped-def,override]
            del kwargs
            return VerificationResult(
                finding_id=finding.id,
                verdict=Verdict.CONFIRMED,
                evidence=evidence,
                files_read=["tests/FooTest.php"],
                failure_scenario="falla",
                reason=self.reason,
            )

    vcs = FakeVcs(anchors={"tests/FooTest.php": InlineAnchor(path="tests/FooTest.php", line=3)})
    graph = build_graph(
        vcs=vcs,
        reviewers=[StaticReviewer("correctness", [make_finding(severity=Severity.P1)])],
        policy=_hold_policy(),
        verifier=Confirma("lo he leído"),
        verifier_require_verified_for=["P0", "P1"],
    ).compile()
    result = graph.invoke({"request": {"repo": "r", "pr_id": 7, "head_sha": "abc"}, "findings": []})
    [decision] = result["decisions"]
    [verification] = result["verifications"].values()
    assert verification.verdict is Verdict.UNPROVEN
    assert decision.publication.value == publication
    assert verification.confirmed_without_scenario is (publication == "full")
    if publication == "full":
        assert decision.severity.value == "P2"
        assert decision.action.value == "report"


class _CortesVerifier:
    """`verify_site` que se corta `cortes` veces en el segundo sitio y luego responde."""

    name = "verifier"

    def __init__(self, cortes: int) -> None:
        self.cortes = cortes
        self.pedidos: list[str] = []

    def verify_site(self, findings, **kwargs):  # type: ignore[no-untyped-def]
        del kwargs
        from agent_review.errors import TransientError
        from agent_review.ports.verifier import Verdict, VerificationResult

        self.pedidos.append(findings[0].id)
        if findings[0].id == "dos" and self.cortes:
            self.cortes -= 1
            raise TransientError("429")
        return [
            VerificationResult(
                finding_id=finding.id,
                verdict=Verdict.CONFIRMED,
                failure_scenario=f"entrada -> {finding.file}:{finding.line} -> mal",
                evidence=[f"{finding.file}:{finding.line} x"],
                files_read=[finding.file],
            )
            for finding in findings
        ]


@pytest.mark.parametrize(
    ("cortes", "pedidos"),
    [
        (0, ["uno", "dos"]),
        (2, ["uno", "dos", "dos", "dos"]),
        # Agotados los del sitio, sube y se repite el nodo, como antes.
        (3, ["uno", "dos", "dos", "dos", "uno", "dos"]),
    ],
)
def test_un_corte_repite_su_sitio_y_no_los_que_ya_tenian_veredicto(
    cortes: int, pedidos: list[str]
) -> None:
    from langgraph.types import RetryPolicy

    from agent_review.errors import is_transient

    verifier = _CortesVerifier(cortes)
    findings = [
        make_finding(severity=Severity.P1).model_copy(
            update={"id": name, "title": name, "file": f"src/{name}.py"}
        )
        for name in ("uno", "dos")
    ]
    graph = build_graph(
        vcs=FakeVcs(),
        reviewers=[StaticReviewer("correctness", findings)],
        policy=_hold_policy(),
        verifier=verifier,
        verifier_require_verified_for=["P0", "P1"],
        retry_policy=RetryPolicy(
            max_attempts=3, initial_interval=0.001, jitter=False, retry_on=is_transient
        ),
    ).compile()
    result = graph.invoke({"request": {"repo": "r", "pr_id": 7, "head_sha": "abc"}, "findings": []})
    assert sorted(verifier.pedidos[:2]) == ["dos", "uno"]
    assert sorted(verifier.pedidos) == sorted(pedidos)
    assert {v.verdict.value for v in result["verifications"].values()} == {"confirmed"}


def test_los_sitios_graves_se_juzgan_antes_que_los_leves() -> None:
    # 099: con los `P3` dentro, el presupuesto se podía acabar antes de llegar a un `P1`.
    verifier = _CortesVerifier(0)
    leve, grave = (
        make_finding(severity=severity).model_copy(
            update={"id": name, "title": name, "file": f"src/{name}.py"}
        )
        for name, severity in (("leve", Severity.P1), ("grave", Severity.P0))
    )
    result = _corre_sitio(verifier, {"correctness": [leve, grave]}, verifier_max_concurrent=1)
    assert verifier.pedidos == ["grave", "leve"]
    assert list(result["verifications"]) == ["leve", "grave"], "se guardan en su orden"


@pytest.mark.parametrize(
    ("severity", "subject", "publication", "verdict"),
    [
        (Severity.P1, None, "drop", "confirmed"),
        # 097 D4: lo grave se publica diga lo que diga el modelo. No se le exige un
        # escenario que el contrato solo pide a `failure`: bajaría un escalón sin escalar.
        (Severity.P0, None, "full", "confirmed"),
        (Severity.P1, ProtectedSubject.CRYPTOGRAPHY, "full", "confirmed"),
    ],
)
def test_un_aviso_de_mantenimiento_se_queda_en_la_ficha_salvo_lo_grave(
    severity: Severity, subject: ProtectedSubject | None, publication: str, verdict: str
) -> None:
    from agent_review.domain.models import Impact
    from agent_review.ports.verifier import Verdict, VerificationResult

    class Mantenimiento(_UnprovenVerifier):
        def verify(self, finding, **kwargs):  # type: ignore[no-untyped-def,override]
            del kwargs
            return VerificationResult(
                finding_id=finding.id,
                verdict=Verdict.CONFIRMED,
                evidence=["tests/FooTest.php:3 falta assert"],
                files_read=["tests/FooTest.php"],
                impact=Impact.UPKEEP,
            )

    finding = make_finding(severity=severity).model_copy(update={"protected_subject": subject})
    vcs = FakeVcs(anchors={"tests/FooTest.php": InlineAnchor(path="tests/FooTest.php", line=3)})
    graph = build_graph(
        vcs=vcs,
        reviewers=[StaticReviewer("correctness", [finding])],
        policy=_hold_policy(),
        verifier=Mantenimiento(""),
        verifier_require_verified_for=["P0", "P1"],
    ).compile()
    result = graph.invoke({"request": {"repo": "r", "pr_id": 7, "head_sha": "abc"}, "findings": []})
    [decision] = result["decisions"]
    [verification] = result["verifications"].values()
    assert result["merged"], "sigue en la ficha"
    assert decision.publication.value == publication
    assert verification.verdict.value == verdict
    assert (decision.matched_rule == "gate:impact") is (publication == "drop")
    if publication == "full":
        assert decision.severity is severity
        assert decision.matched_rule != "gate:degrade"
    if publication == "drop":
        assert not vcs.inlines
        assert all("Falta test" not in body for _, _, body in vcs.comments)


def test_hold_esconde_el_unproven_que_leyo() -> None:
    # 073 D4: no aparece en el comentario, sigue en `merged` y no entra en fix_dispatch.
    result, vcs = _run_hold("cita no servida o ausente")
    assert result["merged"], "el hallazgo sigue en merged"
    decision = result["decisions"][0]
    assert decision.publication.value == "drop"
    assert decision.matched_rule == "gate:hold"
    assert decision.action.value == "report"
    assert not vcs.inlines
    # Nada publicable: no hay comentario, y desde luego no nombra el hallazgo.
    assert all("Falta test" not in body for _, _, body in vcs.comments)
    assert result.get("fixes", {}) == {}


def test_hold_publica_degradado_el_que_no_pudo_leer() -> None:
    # 073 D5: esconder un P1 porque el verificador no pudo trabajar sería peor.
    from agent_review.domain.models import UNREAD_NO_BUDGET

    result, vcs = _run_hold(UNREAD_NO_BUDGET)
    decision = result["decisions"][0]
    assert decision.publication.value == "full"
    assert decision.severity is Severity.P2
    assert decision.matched_rule == "gate:degrade"
    assert "Falta test" in vcs.comments[-1][2]


def test_sin_verificador_hold_no_esconde_nada() -> None:
    # Enmienda del 2026-12-12: sin verificador no hay quien pudiera leer nada.
    vcs = FakeVcs(anchors={"tests/FooTest.php": InlineAnchor(path="tests/FooTest.php", line=3)})
    graph = build_graph(
        vcs=vcs,
        reviewers=[StaticReviewer("correctness", [make_finding(severity=Severity.P1)])],
        policy=_hold_policy(),
        verifier=None,
        verifier_require_verified_for=["P0", "P1"],
    ).compile()
    result = graph.invoke(
        {
            "request": {"repo": "cqm/emotivoo-v2", "pr_id": 7, "head_sha": "abc"},
            "findings": [],
        }
    )
    decision = result["decisions"][0]
    assert decision.publication.value == "full"
    assert decision.severity is Severity.P2


def test_el_resumen_avisa_de_los_hallazgos_sin_verificar_por_presupuesto() -> None:
    # 073 D7: si el verificador no pudo leer, el comentario lo dice.
    from agent_review.domain.models import UNREAD_NO_BUDGET

    result, vcs = _run_hold(UNREAD_NO_BUDGET)
    summary = vcs.comments[-1][2]
    assert "sin verificar por presupuesto" in summary
    assert "1 hallazgo" in summary


def test_hold_publica_degradado_el_fallo_con_detalle_vacio() -> None:
    # 073 D5: un fallo del modelo cuyo error es vacío sigue siendo «no pudo leer».
    from agent_review.domain.models import UNREAD_FAILED

    result, vcs = _run_hold(f"{UNREAD_FAILED}:")
    decision = result["decisions"][0]
    assert decision.publication.value == "full"
    assert decision.severity is Severity.P2
    assert "un fallo del verificador" in vcs.comments[-1][2]


def test_hold_esconde_el_unproven_sin_entrada_porque_el_tope_lo_dejo_fuera() -> None:
    # 073 D6: el hallazgo del umbral que el tope no pasó al verificador no se
    # publica con `hold`, y el resumen lo cuenta como «fuera del tope».
    verifier = _UnprovenVerifier("cita no servida o ausente")
    vcs = FakeVcs(anchors={"tests/FooTest.php": InlineAnchor(path="tests/FooTest.php", line=3)})
    graph = build_graph(
        vcs=vcs,
        reviewers=[StaticReviewer("correctness", [make_finding(severity=Severity.P1)])],
        policy=_hold_policy(),
        verifier=verifier,
        verifier_max_findings=0,
        verifier_require_verified_for=["P0", "P1"],
    ).compile()
    result = graph.invoke(
        {
            "request": {"repo": "cqm/emotivoo-v2", "pr_id": 7, "head_sha": "abc"},
            "findings": [],
        }
    )
    decision = result["decisions"][0]
    assert decision.publication.value == "drop"
    assert decision.matched_rule == "gate:hold"
    assert "fuera del tope del verificador" in decision.reason
    assert "después de leer" not in decision.reason
    assert verifier.calls == 0
    assert all("Falta test" not in body for _, _, body in vcs.comments)


def test_el_resumen_cuenta_aparte_lo_que_dejo_fuera_el_tope() -> None:
    # Sin la línea, nadie sabe que hay que subir `verifier_max_findings`.
    leve = make_finding(title="Detalle", severity=Severity.P3).model_copy(
        update={"id": "leve", "line": 90}
    )
    vcs = FakeVcs()
    build_graph(
        vcs=vcs,
        reviewers=[StaticReviewer("correctness", [make_finding(severity=Severity.P1), leve])],
        policy=_hold_policy(),
        verifier=_UnprovenVerifier("cita no servida o ausente"),
        verifier_max_findings=0,
        verifier_require_verified_for=["P0", "P1"],
    ).compile().invoke({"request": {"repo": "r", "pr_id": 7, "head_sha": "abc"}, "findings": []})
    summary = vcs.comments[-1][2]
    assert "Falta test" not in summary
    assert "1 hallazgo sin verificar: fuera del tope del verificador" in summary
    assert "retenido" not in summary, "retenido es lo que se leyó y no se sostuvo"


def test_block_personas_lleva_su_persona_aunque_el_bloque_tenga_un_miembro() -> None:
    # 073 D6: los singletons conservan a su persona; el desempate no depende de
    # que exista otro bloque en la review.
    from agent_review.graph.build import _block_personas

    one = make_finding(title="uno", severity=Severity.P2, file="src/a.py").model_copy(
        update={"id": "uno"}
    )
    two = make_finding(title="dos", severity=Severity.P2, file="src/b.py").model_copy(
        update={"id": "dos"}
    )
    personas = _block_personas([one, two], {"uno": "correctness", "dos": "security"})
    assert personas == {"uno": ["correctness"], "dos": ["security"]}


def test_publish_ancla_el_inline_al_commit_revisado() -> None:
    # 076 D1: GitHub exige `commit_id`; es el commit contra el que se resolvió el ancla.
    vcs = FakeVcs(anchors={"tests/FooTest.php": InlineAnchor(path="tests/FooTest.php", line=3)})
    reviewers: list[ReviewerPort] = [StaticReviewer("correctness", [make_finding()])]
    policy = PolicyEngine.from_file("tests/fixtures/autonomy.yaml")
    graph = build_graph(vcs=vcs, reviewers=reviewers, policy=policy).compile()

    graph.invoke(
        {"request": {"repo": "cqm/emotivoo-v2", "pr_id": 7, "head_sha": "abc"}, "findings": []}
    )

    assert vcs.commit_ids == ["abc"]


def test_un_inline_rechazado_por_el_vcs_se_cuenta_y_va_al_resumen() -> None:
    # 076 D3 y D4: un 422 no es transitorio. El hallazgo sigue al resumen, pero el
    # recorrido dice cuántos rechazó el VCS en vez de un «Comentario en el PR» mudo.
    from agent_review.adapters.github_vcs import GithubError
    from agent_review.trace import read_trace

    class _RejectingVcs(FakeVcs):
        def post_inline_comment(self, *args: object, **kwargs: object) -> None:
            del args, kwargs
            raise GithubError("GitHub rechazo comentario inline (422): commit_id")

    vcs = _RejectingVcs(
        anchors={"tests/FooTest.php": InlineAnchor(path="tests/FooTest.php", line=3)}
    )
    reviewers: list[ReviewerPort] = [StaticReviewer("correctness", [make_finding()])]
    policy = PolicyEngine.from_file("tests/fixtures/autonomy.yaml")
    saver = InMemorySaver()
    graph = build_graph(vcs=vcs, reviewers=reviewers, policy=policy).compile(checkpointer=saver)
    config = {"configurable": {"thread_id": "rechazo"}}

    result = graph.invoke(
        {"request": {"repo": "cqm/emotivoo-v2", "pr_id": 7, "head_sha": "abc"}, "findings": []},
        config=config,
    )

    assert result["inline_failed"] == 1
    assert result["inlined_count"] == 0
    assert vcs.inlines == []
    assert "Falta test" in vcs.comments[-1][2]
    trace = read_trace(saver, "rechazo")
    assert trace is not None
    publish = next(node for node in trace.nodes if node.name == "publish")
    assert publish.output == "Comentario en el PR · 1 rechazados por el VCS"
    assert publish.summary == {"published": 1, "inline": 0, "failed": 1}


# --- 071: el comentario publica un cupo ------------------------------------------


def _cupo_state(
    findings: list[Finding],
    *,
    drop: dict[str, str] | None = None,
    human: object | None = None,
    extra: dict[str, object] | None = None,
) -> dict[str, object]:
    """Estado de `publish` con una decisión por hallazgo y un diff que los ancla.

    `drop` da, por id, la regla de un hallazgo que la política no publica.
    """
    from agent_review.domain.models import Decision, FindingAction, PublicationMode

    drop = drop or {}
    decisions = [
        Decision(
            finding_id=f.id,
            action=FindingAction.REPORT,
            reason="",
            matched_rule=drop.get(f.id, "rule:0"),
            policy_version="1",
            severity=f.severity,
            publication=PublicationMode.DROP if f.id in drop else PublicationMode.FULL,
        )
        for f in findings
    ]
    lines: dict[str, set[int]] = {}
    for f in findings:
        lines.setdefault(f.file, set()).add(f.line)
    diff = "".join(
        f"diff --git a/{path} b/{path}\n--- a/{path}\n+++ b/{path}\n"
        f"@@ -0,0 +1,{max(found)} @@\n" + "+x\n" * max(found)
        for path, found in lines.items()
    )
    state: dict[str, object] = {
        "request": {"repo": "cqm/emotivoo-v2", "pr_id": 7, "head_sha": "abc"},
        "merged": findings,
        "decisions": decisions,
        "diff": diff,
        "finding_sources": {f.id: "correctness" for f in findings},
    }
    if human is not None:
        state["human_decisions"] = human
    state.update(extra or {})
    return state


def _cupo_finding(finding_id: str, *, file: str, line: int = 3, severity: Severity) -> Finding:
    return make_finding(title=f"Hallazgo {finding_id}", file=file, severity=severity).model_copy(
        update={"id": finding_id, "line": line, "evidence": [f"{file}:{line} x"]}
    )


def _publish(
    state: dict[str, object], *, max_inline: int = 20, publish_quota: int | None = None
) -> FakeVcs:
    from agent_review.graph.build import _publish_review

    vcs = FakeVcs(anchors={})
    vcs.resolve_inline_anchor = (  # type: ignore[method-assign]
        lambda repo, pr_id, *, path, text: InlineAnchor(path=path, line=3)
    )
    extra = {} if publish_quota is None else {"publish_quota": publish_quota}
    _publish_review(state, vcs=vcs, max_inline=max_inline, delivery=None, **extra)  # type: ignore[arg-type]
    return vcs


def test_otro_cupo_publica_otros_bloques_y_los_p0_siguen() -> None:
    """088 AF16: el barrido prueba otro cupo; los P0 entran siempre."""
    findings = [
        _cupo_finding(f"p2-{i}", file=f"src/f{i}.py", severity=Severity.P2) for i in range(10)
    ]
    findings.append(_cupo_finding("p0", file="src/z.py", severity=Severity.P0))
    vcs = _publish(_cupo_state(findings), publish_quota=3)
    assert len(vcs.inlines) == 4
    assert "src/z.py" in [item[2] for item in vcs.inlines]
    [(_, _, summary)] = vcs.comments
    assert "7 no entran" in summary


def test_build_graph_usa_el_cupo_de_siempre() -> None:
    import inspect

    from agent_review.graph.build import build_graph
    from agent_review.ranking import PUBLISH_QUOTA

    default = inspect.signature(build_graph).parameters["publish_quota"].default
    assert default == PUBLISH_QUOTA


def test_mas_de_ocho_bloques_publican_ocho_y_los_p0() -> None:
    findings = [
        _cupo_finding(f"p2-{i}", file=f"src/f{i}.py", severity=Severity.P2) for i in range(10)
    ]
    findings.append(_cupo_finding("p0", file="src/z.py", severity=Severity.P0))
    vcs = _publish(_cupo_state(findings))
    assert len(vcs.inlines) == 9
    assert "src/z.py" in [item[2] for item in vcs.inlines]
    [(_, _, summary)] = vcs.comments
    assert "9 hallazgos en 9 bloques · 9 en línea · 2 no entran" in summary
    # Lo que no entra no se pinta: ni viñeta ni inline.
    assert summary.count("- **[") == 9


def test_drop_dropped_y_hold_no_ocupan_sitio() -> None:
    from agent_review.domain.models import DecisionOutcome, FindingDecision, HitlDecision

    findings = [
        _cupo_finding(f"p2-{i}", file=f"src/f{i}.py", severity=Severity.P2) for i in range(8)
    ]
    aside = _cupo_finding("aside", file="src/s.py", line=9, severity=Severity.P1)
    held = _cupo_finding("held", file="src/h.py", severity=Severity.P1)
    dropped_rule = _cupo_finding("rule", file="src/r.py", severity=Severity.P1)
    dropped_human = _cupo_finding("human", file="src/u.py", severity=Severity.P1)
    human = HitlDecision(
        review_key="k",
        actor="ana",
        items=[FindingDecision(finding_id="human", outcome=DecisionOutcome.DROPPED)],
    )
    vcs = _publish(
        _cupo_state(
            [*findings, held, aside, dropped_rule, dropped_human],
            drop={"held": "gate:hold", "aside": "gate:impact", "rule": "rule:3"},
            human=human,
        )
    )
    paths = [item[2] for item in vcs.inlines]
    assert len(paths) == 8
    assert not {"src/h.py", "src/r.py", "src/u.py"} & set(paths)
    [(_, _, summary)] = vcs.comments
    assert "8 hallazgos en 8 bloques · 8 en línea · 1 retenido · 1 solo en la ficha" in summary
    assert "sin verificar" not in summary
    assert "no entra" not in summary


def test_un_miembro_que_no_es_cabeza_no_recibe_inline() -> None:
    head = _cupo_finding("head", file="src/a.py", line=134, severity=Severity.P1)
    members = [
        _cupo_finding(f"m{i}", file="src/a.py", line=135 + i, severity=Severity.P2)
        for i in range(4)
    ]
    vcs = _publish(_cupo_state([*members, head]))
    assert len(vcs.inlines) == 1
    body = vcs.inlines[0][4]
    assert "Hallazgo head" in body
    assert "y 4 más en las líneas 135, 136, 137, 138" in body
    [(_, _, summary)] = vcs.comments
    assert "5 hallazgos en 1 bloque · 1 en línea" in summary
    assert "Hallazgo m0" not in summary


def test_el_comentario_no_lleva_el_cuaderno() -> None:
    findings = [_cupo_finding("uno", file="src/a.py", severity=Severity.P2)]
    vcs = _publish(
        _cupo_state(
            findings,
            extra={
                "review_depth": "profunda",
                "review_depth_reason": "toca la cola",
                "review_intent": "Mover la cola",
                "skill_roster": {"correctness": "siempre"},
                "orchestrator_unread": ["roster"],
                "persona_notes": {"correctness": {"residual_risks": ["queda el reintento"]}},
                "admitted_personas": {"correctness": "entra siempre", "security": "hay auth"},
                "declined_personas": ["swift_ios"],
            },
        )
    )
    [(_, _, summary)] = vcs.comments
    for gone in (
        "Notas de las personas",
        "### Profundidad",
        "### Intención",
        "### Revisores",
        "### Personas",
        "queda el reintento",
        "swift_ios",
    ):
        assert gone not in summary
    # Con orquestador manda el roster, no la puerta.
    assert "Entraron: correctness." in summary
    assert "No se leyó: roster." in summary
    assert "1 hallazgo en 1 bloque · 1 en línea" in summary


def test_un_refutado_no_le_quita_el_inline_al_vecino_que_se_sostiene() -> None:
    from agent_review.domain.models import PublicationMode

    refuted = _cupo_finding("refuted", file="src/a.py", line=10, severity=Severity.P1)
    sound = _cupo_finding("sound", file="src/a.py", line=12, severity=Severity.P2)
    state = _cupo_state([refuted, sound])
    decisions = state["decisions"]
    assert isinstance(decisions, list)
    decisions[0] = decisions[0].model_copy(update={"publication": PublicationMode.SUMMARY})
    vcs = _publish(state)
    [inline] = vcs.inlines
    assert "Hallazgo sound" in inline[4]
    assert "y 1 más en la línea 10" in inline[4]


def test_el_fix_verificado_de_un_miembro_va_en_el_inline_de_la_cabeza() -> None:
    from agent_review.domain.models import (
        CommandResult,
        FixResult,
        FixStatus,
        ProposedPatch,
    )

    head = _cupo_finding("head", file="src/a.py", line=20, severity=Severity.P1)
    member = _cupo_finding("member", file="src/a.py", line=22, severity=Severity.P2)
    patch = ProposedPatch(
        finding_id="member",
        file="src/a.py",
        diff="diff --git a/src/a.py b/src/a.py\n@@ -22 +22 @@\n-a\n+b\n",
        start_line=22,
        end_line=22,
        replacement="b",
    )
    fix = FixResult(
        finding_id="member",
        status=FixStatus.VERIFIED,
        attempts=1,
        patch=patch,
        checks=[CommandResult(recipe="test", argv=["make"], exit_code=0, duration_s=1.0)],
    )
    vcs = _publish(_cupo_state([head, member], extra={"fixes": {"member": fix}}))
    [inline] = vcs.inlines
    body = inline[4]
    assert "**Fix de la línea 22** (Hallazgo member)" in body
    assert "```diff\n" in body
    assert "```suggestion" not in body
    [(_, _, summary)] = vcs.comments
    assert "Línea 22: Fix: sugerencia verificada" in summary


def test_con_orquestador_entraron_nombra_el_roster() -> None:
    findings = [_cupo_finding("uno", file="src/a.py", severity=Severity.P2)]
    vcs = _publish(
        _cupo_state(
            findings,
            extra={
                "admitted_personas": {
                    "correctness": "entra siempre",
                    "security": "entra siempre",
                    "testing": "hay código",
                },
                "skill_roster": {"correctness": "siempre", "security": "siempre"},
            },
        )
    )
    [(_, _, summary)] = vcs.comments
    assert "Entraron: correctness, security." in summary
    assert "testing" not in summary


# --- 096: `verify` por sitio y fusión de los hallazgos de un defecto ---------


class _SiteVerifier:
    """Junta en un defecto los ids de cada grupo; el resto va solo."""

    name = "verifier"

    def __init__(self, *defects: tuple[str, ...], verdicts: dict[str, str] | None = None) -> None:
        self.defects = defects
        self.verdicts = verdicts or {}
        self.sites: list[list[str]] = []
        self.last_tokens = 7

    def verify_site(self, findings, **kwargs):
        from agent_review.ports.verifier import Verdict, VerificationResult

        del kwargs
        ids = [finding.id for finding in findings]
        self.sites.append(ids)
        out = []
        for finding in findings:
            members = next((list(d) for d in self.defects if finding.id in d), [])
            out.append(
                VerificationResult(
                    finding_id=finding.id,
                    verdict=Verdict(self.verdicts.get(finding.id, "confirmed")),
                    failure_scenario="entrada -> tests/FooTest.php:3 -> resultado malo",
                    evidence=["tests/FooTest.php:3 falta assert"],
                    files_read=["tests/FooTest.php"],
                    reason="leido",
                    defect_ids=members,
                )
            )
        return out


def _sitio(name: str, line: int = 3, severity: Severity = Severity.P1, **fields) -> Finding:
    return make_finding(title=f"titulo de {name}", severity=severity).model_copy(
        update={"id": name, "line": line, **fields}
    )


def _corre_sitio(verifier, por_persona: dict[str, list[Finding]], grounded=(), **argumentos):
    class Grounded(StaticReviewer):
        grounded = True

    return (
        build_graph(
            vcs=FakeVcs(),
            reviewers=[
                (Grounded if name in grounded else StaticReviewer)(name, findings)
                for name, findings in por_persona.items()
            ],
            policy=PolicyEngine.from_file("tests/fixtures/autonomy.yaml"),
            verifier=verifier,
            verifier_require_verified_for=["P0", "P1", "P2"],
            **argumentos,
        )
        .compile()
        .invoke(
            {
                "request": {"repo": "r", "pr_id": 1, "head_sha": "abc", "diff_hash": "d"},
                "findings": [],
            }
        )
    )


def test_los_hallazgos_de_un_defecto_quedan_en_uno_con_una_llamada() -> None:
    from agent_review.graph.build import publication_plan

    rico = _sitio("b", 4, evidence=["tests/FooTest.php:4 x", "tests/FooTest.php:3 y"])
    verifier = _SiteVerifier(("a", "b", "c"))
    result = _corre_sitio(
        verifier,
        {
            "correctness": [_sitio("a")],
            "security": [rico],
            "testing": [_sitio("c", severity=Severity.P0)],
            "reliability": [_sitio("lejos", 40)],
        },
    )
    assert sorted(map(sorted, verifier.sites)) == [["a", "b", "c"], ["lejos"]]
    assert result["node_tokens"]["verify"] == 14, "una llamada por sitio"
    merged = {finding.id: finding for finding in result["merged"]}
    # ADR-0014: queda el de más evidencia, con la severidad más grave.
    assert set(merged) == {"b", "lejos"}
    assert merged["b"].severity is Severity.P0
    assert merged["b"].verification is Verification.VERIFIED_GROUNDED
    # El veredicto de los tres se conserva y los que se van quedan anotados.
    assert set(result["verifications"]) == {"a", "b", "c", "lejos"}
    assert {item["finding_id"] for item in result["merge_dropped"]} == {"a", "c"}
    assert {item["persona"] for item in result["merge_dropped"]} == {"correctness", "testing"}
    assert {decision.finding_id for decision in result["decisions"]} == {"b", "lejos"}
    # El orden del cupo sigue contando a las tres personas que lo vieron.
    block = next(b for b in publication_plan(result).inside if b.head.id == "b")
    assert block.personas == {"correctness", "security", "testing"}


class _Agrupador:
    """Junta los hallazgos de cada grupo de ids."""

    def __init__(self, *groups: tuple[str, ...]) -> None:
        self.groups = groups
        self.seen: list[list[str]] = []

    def group(self, findings, *, review_key: str = ""):
        from agent_review.ports.grouper import Grouping

        ids = [finding.id for finding in findings]
        self.seen.append(ids)
        return Grouping(
            groups=tuple(tuple(ids.index(name) for name in group) for group in self.groups),
            tokens=5,
        )


def test_un_repetido_en_otro_fichero_sale_una_vez() -> None:
    # 096 D8: la cercanía no lo ve; el agrupador lo propone y el verificador lo funde.
    por_persona = {
        "correctness": [_sitio("causa")],
        "security": [_sitio("sintoma", 80, file="src/otro.php")],
        "testing": [_sitio("suelto", 40)],
    }
    agrupador = _Agrupador(("causa", "sintoma"))
    verifier = _SiteVerifier(("causa", "sintoma"))
    result = _corre_sitio(verifier, por_persona, grouper=agrupador, verifier_max_findings=2)
    assert len(agrupador.seen) == 1, "se calcula una vez por review"
    # El tope cuenta el grupo: con 2 entran los tres hallazgos.
    assert sorted(map(sorted, verifier.sites)) == [["causa", "sintoma"], ["suelto"]]
    assert len(result["merged"]) == 2
    assert result["node_tokens"]["verify"] == 7 * 2 + 5
    # 096 D9: si el verificador dice que son dos defectos, siguen siendo dos.
    result = _corre_sitio(_SiteVerifier(), por_persona, grouper=agrupador)
    assert {finding.id for finding in result["merged"]} == {"causa", "sintoma", "suelto"}


def test_sin_verificador_por_sitio_o_sin_tope_no_se_llama_al_agrupador() -> None:
    class UnoAUno:
        name = "verifier"

        def verify(self, finding, **kwargs):
            return _SiteVerifier().verify_site([finding])[0]

    por_persona = {"correctness": [_sitio("a")], "security": [_sitio("b", 90)]}
    agrupador = _Agrupador(("a", "b"))
    _corre_sitio(UnoAUno(), por_persona, grouper=agrupador)
    _corre_sitio(_SiteVerifier(), por_persona, grouper=agrupador, verifier_max_findings=0)
    assert agrupador.seen == []


def test_dos_defectos_del_mismo_sitio_no_se_tapan() -> None:
    # 096 D4: `transferencia.py` de l-inventario tiene dos fallos reales a pocas líneas.
    verifier = _SiteVerifier(("a", "b"), verdicts={"otro": "refuted"})
    result = _corre_sitio(
        verifier,
        {"correctness": [_sitio("a"), _sitio("otro", 5)], "security": [_sitio("b", 4)]},
    )
    assert len(verifier.sites) == 1
    merged = {finding.id: finding.verification for finding in result["merged"]}
    assert merged == {
        "a": Verification.VERIFIED_GROUNDED,
        "otro": Verification.REFUTED,
    }


def test_un_grounded_no_se_verifica_ni_se_funde() -> None:
    verifier = _SiteVerifier(("a", "tooling"))
    result = _corre_sitio(
        verifier,
        {"correctness": [_sitio("a")], "phpstan": [_sitio("tooling", 4)]},
        grounded=("phpstan",),
    )
    assert verifier.sites == [["a"]]
    assert {finding.id for finding in result["merged"]} == {"a", "tooling"}


def test_un_tema_protegido_exige_la_cita_para_todo_su_defecto() -> None:
    from agent_review.graph.build import _settle
    from agent_review.ports.verifier import Verdict, VerificationResult

    site = [_sitio("a"), _sitio("b", protected_subject=ProtectedSubject.INJECTION)]
    raws = [
        VerificationResult(
            finding_id=name,
            verdict=Verdict.REFUTED,
            evidence=["tests/FooTest.php:3"],
            files_read=["tests/FooTest.php"],
            defect_ids=["a", "b"],
        )
        for name in ("a", "b")
    ]
    assert {item.verdict for item in _settle(site, raws)} == {Verdict.UNPROVEN}


def test_un_fallo_del_verificador_deja_el_sitio_entero_sin_verificar() -> None:
    from agent_review.domain.models import UNREAD_FAILED

    class Roto(_SiteVerifier):
        def verify_site(self, findings, **kwargs):
            raise ValueError("respuesta rota")

    result = _corre_sitio(Roto(), {"correctness": [_sitio("a")], "security": [_sitio("b", 4)]})
    assert {finding.id for finding in result["merged"]} == {"a", "b"}
    assert {item.reason for item in result["verifications"].values()} == {
        f"{UNREAD_FAILED}: respuesta rota"
    }


def test_un_reintento_reusa_los_veredictos_del_sitio_y_los_funde_igual() -> None:
    from langgraph.checkpoint.memory import InMemorySaver

    from agent_review.ports.verifier import Verdict, VerificationResult

    verifier = _SiteVerifier(("a", "b"))
    graph = build_graph(
        vcs=FakeVcs(),
        reviewers=[
            StaticReviewer("correctness", [_sitio("a")]),
            StaticReviewer("security", [_sitio("b", 4)]),
            StaticReviewer("testing", [_sitio("nuevo", 5)]),
        ],
        policy=PolicyEngine.from_file("tests/fixtures/autonomy.yaml"),
        verifier=verifier,
        verifier_require_verified_for=["P0", "P1"],
    ).compile(checkpointer=InMemorySaver(), interrupt_before=["verify"])
    config = {"configurable": {"thread_id": "reintento-096"}}
    graph.invoke(
        {
            "request": {"repo": "r", "pr_id": 1, "head_sha": "abc", "diff_hash": "d"},
            "findings": [],
        },
        config,
    )
    # Lo que dejó un intento anterior: el sitio juzgado, menos un hallazgo.
    previos = {
        name: VerificationResult(
            finding_id=name, verdict=Verdict.UNPROVEN, reason="previo", defect_ids=["a", "b"]
        )
        for name in ("a", "b")
    }
    graph.update_state(config, {"verifications": previos}, as_node="merge")
    graph.invoke(None, config)
    state = graph.get_state(config).values
    assert verifier.sites == [["nuevo"]], "solo se paga lo que falta"
    assert {finding.id for finding in state["merged"]} == {"a", "nuevo"}
    assert state["verifications"]["a"].reason == "previo"
