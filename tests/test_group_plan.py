"""Pares, presupuesto y anclaje de un resultado guardado (060 D6–D10)."""

from __future__ import annotations

from agent_review.adapters.llm_reviewer import LlmReviewer
from agent_review.diff_source import DiffUnreadable
from agent_review.domain.models import (
    AutofixClass,
    FileClass,
    Finding,
    Owner,
    ReviewCoverage,
    ReviewerResult,
    Severity,
    SkipReason,
)
from agent_review.gate import SURFACE_PATTERNS
from agent_review.graph.build import _group_summary, _merge_notes, build_graph
from agent_review.group_diff import Group
from agent_review.group_plan import assign_budget, assign_pages, enters, plan_pairs, reanchor
from agent_review.group_review_store import GroupKey, MemoryGroupReviewStore
from agent_review.policy.engine import PolicyEngine
from agent_review.ports.llm import LlmReply
from agent_review.ports.vcs import PullRequestInfo
from agent_review.verification.l0 import CITE_MISSING


def _group(group_id: str, kind: FileClass, *paths: str, churn: int = 1, batches: int = 1) -> Group:
    return Group(
        id=group_id,
        paths=list(paths),
        file_class=kind,
        churn=churn,
        chars=100,
        batches=batches,
    )


def _finding(path: str, line: int, cite: str) -> Finding:
    return Finding(
        id="f1",
        title="Algo",
        severity=Severity.P3,
        file=path,
        line=line,
        why_it_matters="importa",
        autofix_class=AutofixClass.MANUAL,
        owner=Owner.DOWNSTREAM_RESOLVER,
        confidence=75,
        evidence=[f"{path}:{line} {cite}"],
    )


def test_un_grupo_lite_de_tests_solo_lleva_correctness() -> None:
    groups = [_group("aaaa", FileClass.TEST, "tests/test_a.py")]
    classes = {"tests/test_a.py": FileClass.TEST}
    pairs = plan_pairs(
        groups,
        ["correctness", "testing", "security"],
        classes,
        {"aaaa": "lite"},
    )
    assert [pair.role for pair in pairs] == ["correctness"]


def test_security_entra_en_codigo_y_no_en_documentacion() -> None:
    groups = [
        _group("code", FileClass.CODE, "src/a.py", churn=5),
        _group("docs", FileClass.DOCS, "README.md", churn=1),
    ]
    classes = {"src/a.py": FileClass.CODE, "README.md": FileClass.DOCS}
    pairs = plan_pairs(
        groups,
        ["correctness", "security", "project_standards"],
        classes,
        {"code": "full", "docs": "lite"},
    )
    code = [pair.role for pair in pairs if pair.group_id == "code"]
    assert code == ["correctness", "security", "project_standards"]
    assert [pair.role for pair in pairs if pair.group_id == "docs"] == ["correctness"]


def test_el_presupuesto_no_lanza_el_par_que_no_cabe() -> None:
    groups = [
        _group("cfg", FileClass.CONFIG, "settings.py", churn=1, batches=1),
        _group("code", FileClass.CODE, "src/a.py", churn=9, batches=4),
    ]
    classes = {"settings.py": FileClass.CONFIG, "src/a.py": FileClass.CODE}
    pairs = plan_pairs(groups, ["correctness"], classes, {"cfg": "full", "code": "full"})
    launched = assign_budget(pairs, 100, batch_chars=40)
    assert [pair.group_id for pair in launched] == ["cfg"]
    assert launched[0].quota == 100


def test_el_cupo_de_paginas_se_parte_y_no_vuelve() -> None:
    groups = [
        _group("a", FileClass.CODE, "a.py", churn=2),
        _group("b", FileClass.CODE, "b.py", churn=1),
    ]
    classes = {"a.py": FileClass.CODE, "b.py": FileClass.CODE}
    pairs = plan_pairs(groups, ["correctness"], classes, {"a": "full", "b": "full"})
    assign_pages(pairs, {"correctness": 3})
    assert [pair.pages for pair in pairs] == [2, 1]


def test_un_hallazgo_guardado_que_no_ancla_se_marca() -> None:
    diff = "diff --git a/a.py b/a.py\n--- a/a.py\n+++ b/a.py\n@@ -1 +1,2 @@\n keep\n+nueva\n"
    kept, unanchored = reanchor(
        [_finding("a.py", 2, "nueva"), _finding("a.py", 9, "no esta")], diff
    )
    assert [item.line for item in kept] == [2, 9]
    assert unanchored == {kept[1].id: CITE_MISSING}
    store = MemoryGroupReviewStore()
    key = GroupKey("acme/app", 1, "abc", "correctness", "fp", "m")
    store.put(key, [kept[0].model_dump(mode="json")])
    assert store.get(key) is not None
    assert store.get(GroupKey("acme/app", 1, "otro", "correctness", "fp", "m")) is None


class _Llm:
    def complete(self, **kwargs: object) -> object:
        raise AssertionError("un fork no llama solo")


def test_dos_forks_no_comparten_tokens_ni_diff() -> None:
    original = LlmReviewer(llm=_Llm(), name="correctness", guide="guia")  # type: ignore[arg-type]
    original.tokens_used = 9
    original._diff = "completo"
    other = original.fork()
    other.tokens_used = 3
    other._diff = "grupo"
    assert original.tokens_used == 9
    assert original._diff == "completo"
    assert other._diff == "grupo"


class _Vcs:
    def __init__(self, diff: str) -> None:
        self._diff = diff
        self.comments: list[str] = []

    def get_pull_request(self, repo: str, pr_id: int) -> PullRequestInfo:
        return PullRequestInfo(
            repo=repo,
            pr_id=pr_id,
            title="t",
            source_branch="f",
            destination_branch="main",
            author="a",
            head_sha="abc",
            base_sha="def",
        )

    def get_diff(self, repo: str, pr_id: int) -> str:
        del repo, pr_id
        return self._diff

    def merge_base(self, repo: str, *, head_sha: str, base_sha: str) -> str | None:
        del repo, head_sha, base_sha
        return None

    def list_review_markers(self, repo: str, pr_id: int) -> list:
        del repo, pr_id
        return []

    def resolve_inline_anchor(self, repo: str, pr_id: int, *, path: str, text: str):
        del repo, pr_id, path, text
        return None

    def post_comment(self, repo: str, pr_id: int, body: str) -> None:
        del repo, pr_id
        self.comments.append(body)

    def post_inline_comment(self, *args: object, **kwargs: object) -> None:
        del args, kwargs

    def post_task(self, *args: object, **kwargs: object) -> None:
        del args, kwargs

    def get_file(self, repo: str, path: str, *, ref: str) -> str:
        del repo, ref
        return ""


def _big(path: str) -> str:
    body = "".join(f"+linea {index} de {path}\n" for index in range(30))
    return f"diff --git a/{path} b/{path}\n--- a/{path}\n+++ b/{path}\n@@ -0,0 +1,30 @@\n{body}"


class _Rec:
    def __init__(self, sink: list[str]) -> None:
        self.name = "correctness"
        self.sink = sink
        self.grounded = False

    def fork(self) -> _Rec:
        return _Rec(self.sink)

    def review(self, *, diff: str, **kwargs: object) -> ReviewerResult:
        del kwargs
        self.sink.append(diff)
        return ReviewerResult()


def test_auto_parte_en_grupos_y_entero_no() -> None:
    diff = _big("src/a/a.py") + _big("src/b/b.py")
    policy = PolicyEngine.from_file("tests/fixtures/autonomy.yaml")
    sink: list[str] = []
    graph = build_graph(
        vcs=_Vcs(diff),
        reviewers=[_Rec(sink)],  # type: ignore[list-item]
        policy=policy,
        diff_strategy="auto",
        batch_max_chars=200,
        budget_total=2_000_000,
    ).compile()
    graph.invoke({"request": {"repo": "acme/app", "pr_id": 1, "head_sha": "abc"}})
    assert len(sink) == 2
    assert any("src/a/a.py" in item and "src/b/b.py" not in item for item in sink)
    assert any("src/b/b.py" in item and "src/a/a.py" not in item for item in sink)

    whole: list[str] = []
    entero = build_graph(
        vcs=_Vcs(diff),
        reviewers=[_Rec(whole)],  # type: ignore[list-item]
        policy=policy,
    ).compile()
    entero.invoke({"request": {"repo": "acme/app", "pr_id": 1, "head_sha": "abc"}})
    assert len(whole) == 1
    assert "src/a/a.py" in whole[0] and "src/b/b.py" in whole[0]


def test_sin_diff_se_comenta_y_no_se_revisa() -> None:
    vcs = _Vcs("")

    def _boom(self: _Vcs, repo: str, pr_id: int) -> str:
        del self, repo, pr_id
        raise DiffUnreadable("no hay fuente")

    vcs.get_diff = _boom.__get__(vcs, _Vcs)  # type: ignore[method-assign]

    class _Stop:
        name = "correctness"
        grounded = False

        def fork(self) -> _Stop:
            return self

        def review(self, **kwargs: object) -> ReviewerResult:
            del kwargs
            raise AssertionError("no hay diff: no se revisa")

    policy = PolicyEngine.from_file("tests/fixtures/autonomy.yaml")
    graph = build_graph(
        vcs=vcs,
        reviewers=[_Stop()],  # type: ignore[list-item]
        policy=policy,
    ).compile()
    graph.invoke({"request": {"repo": "acme/app", "pr_id": 1, "head_sha": "abc"}})
    assert len(vcs.comments) == 1
    assert "No se pudo leer el diff" in vcs.comments[0]


def test_seams_recibe_la_arista_y_un_solo_grupo_no_la_llama() -> None:
    a_body = "def widget_name():\n    return 1\n" + "".join(f"x{i} = {i}\n" for i in range(40))
    b_body = "from a import widget_name\nwidget_name()\n" + "".join(
        f"y{i} = {i}\n" for i in range(40)
    )
    diff = _py("src/a/a.py", a_body) + _py("src/b/b.py", b_body)
    files = {"src/a/a.py": a_body, "src/b/b.py": b_body}

    class _Files(_Vcs):
        def get_file(self, repo: str, path: str, *, ref: str) -> str:
            del repo, ref
            return files.get(path, "")

    class _Seams:
        def __init__(self) -> None:
            self.prompts: list[str] = []

        def complete(self, *, prompt: str, **kwargs: object) -> LlmReply:
            del kwargs
            self.prompts.append(prompt)
            return LlmReply(text='{"findings": []}')

    policy = PolicyEngine.from_file("tests/fixtures/autonomy.yaml")
    seams = _Seams()
    sink: list[str] = []
    graph = build_graph(
        vcs=_Files(diff),
        reviewers=[_Rec(sink)],  # type: ignore[list-item]
        policy=policy,
        diff_strategy="auto",
        batch_max_chars=200,
        budget_total=2_000_000,
        seams_llm=seams,  # type: ignore[arg-type]
    ).compile()
    graph.invoke({"request": {"repo": "acme/app", "pr_id": 7, "head_sha": "abc"}})
    assert seams.prompts
    assert "widget_name" in seams.prompts[0]

    alone = _Seams()
    build_graph(
        vcs=_Files(_py("src/a/a.py", a_body)),
        reviewers=[_Rec([])],  # type: ignore[list-item]
        policy=policy,
        diff_strategy="auto",
        batch_max_chars=200,
        budget_total=2_000_000,
        seams_llm=alone,  # type: ignore[arg-type]
    ).compile().invoke({"request": {"repo": "acme/app", "pr_id": 8, "head_sha": "abc"}})
    assert alone.prompts == []


def test_un_par_guardado_no_vuelve_a_llamar_al_modelo() -> None:
    diff = _big("src/a/a.py") + _big("src/b/b.py")
    policy = PolicyEngine.from_file("tests/fixtures/autonomy.yaml")
    store = MemoryGroupReviewStore()
    calls: list[str] = []

    class _Once:
        name = "correctness"
        grounded = False

        def fork(self) -> _Once:
            return _Once()

        def review(self, *, diff: str, **kwargs: object) -> ReviewerResult:
            del kwargs
            calls.append(diff)
            return ReviewerResult(
                coverage=ReviewCoverage(skipped={"src/a/a.py": SkipReason.BUDGET})
            )

    vcs = _Vcs(diff)
    graph = build_graph(
        vcs=vcs,
        reviewers=[_Once()],  # type: ignore[list-item]
        policy=policy,
        diff_strategy="auto",
        batch_max_chars=200,
        budget_total=2_000_000,
        group_store=store,
    ).compile()
    request = {"request": {"repo": "acme/app", "pr_id": 4, "head_sha": "abc"}}
    graph.invoke(request)
    first = len(calls)
    assert first == 2
    graph.invoke(request)
    assert len(calls) == first
    assert "presupuesto agotado" in vcs.comments[-1]


def test_las_notas_de_una_persona_se_juntan() -> None:
    merged = _merge_notes(
        {"correctness": {"residual_risks": ["uno"], "testing_gaps": []}},
        {"correctness": {"residual_risks": ["dos"], "testing_gaps": ["hueco"]}},
    )
    assert merged["correctness"]["residual_risks"] == ["uno", "dos"]
    assert merged["correctness"]["testing_gaps"] == ["hueco"]


def test_el_resumen_no_atribuye_una_reduccion_por_sufijo() -> None:
    state = {
        "groups": [{"id": "g", "paths": ["a.py", "b.py"], "depth": "full", "batches": 2}],
        "group_visits": {"g": ["correctness"]},
        "coverage": ReviewCoverage(
            reductions=["espacios interiores en src/a.py", "espacios interiores en a.py"],
            skipped={"a.py": SkipReason.BUDGET},
        ),
        "diff": "x" * 10,
    }
    lines, _cut, _suggest = _group_summary(state, large_chars=100)  # type: ignore[arg-type]
    text = "\n".join(lines)
    assert "src/a.py" not in text
    assert "espacios interiores en a.py" in text
    assert "Ficheros sin revisar: 1" in text


def test_la_persona_de_migracion_no_entra_en_codigo_suelto() -> None:
    patterns = SURFACE_PATTERNS["data_migration"]
    assert not enters(
        "deployment_verification",
        ["src/a.py"],
        {"src/a.py": FileClass.CODE},
        depth="full",
        patterns=patterns,
    )
    assert enters(
        "deployment_verification",
        ["db/migrate/001_init.rb"],
        {"db/migrate/001_init.rb": FileClass.CODE},
        depth="full",
        patterns=patterns,
    )


def test_read_diff_indexa_el_diff_entero_y_calla_sin_paginas() -> None:
    full = _big("src/a/a.py") + _big("src/b/b.py")
    group = _big("src/a/a.py")

    class _Llm:
        def complete(self, **kwargs: object) -> LlmReply:
            del kwargs
            return LlmReply(text='{"findings": []}')

    reviewer = LlmReviewer(llm=_Llm(), name="correctness", guide="guia")  # type: ignore[arg-type]
    reviewer._page_diff = full
    reviewer._diff_pages_per_review = 2
    reviewer.review(
        repo="acme/app",
        pr_id=1,
        diff=group,
        head_sha="abc",
        review_key="k",
    )
    assert reviewer._pages is not None
    assert "src/b/b.py" in reviewer._pages._blocks
    assert reviewer._offers_read_diff()
    reviewer._diff_pages_per_review = 0
    assert not reviewer._offers_read_diff()


def _py(path: str, body: str) -> str:
    lines = body.splitlines()
    hunk = "".join(f"+{line}\n" for line in lines)
    return (
        f"diff --git a/{path} b/{path}\n"
        f"--- /dev/null\n"
        f"+++ b/{path}\n"
        f"@@ -0,0 +1,{len(lines)} @@\n"
        f"{hunk}"
    )
