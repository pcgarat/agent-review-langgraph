from __future__ import annotations

import importlib
import time
from pathlib import Path

import pytest
from dials import SIN_MODELOS, sin_modelos
from diff_helpers import added_lines_diff
from documents import yaml_document

from agent_review.adapters.claude_artifact import ClaudeArtifactStore
from agent_review.adapters.diff_parser import best_line, file_key, parse_unified_diff
from agent_review.adapters.llm_grouper import LlmGrouper
from agent_review.adapters.llm_reviewer import LlmReviewer
from agent_review.adapters.llm_verifier import LlmVerifier
from agent_review.adapters.tooling_reviewer import ToolingReviewer
from agent_review.adapters.tooling_source import FileToolingOutputSource
from agent_review.domain.models import (
    ApprovalRequest,
    AutofixClass,
    DecisionOutcome,
    Finding,
    FindingDecision,
    HitlDecision,
    Owner,
    ReviewerResult,
    ReviewOutcome,
    ReviewRequest,
    Severity,
)
from agent_review.domain.pending import InMemoryPendingStore, PendingStatus
from agent_review.errors import PermanentError
from agent_review.eval_runs import MemoryEvalRunStore
from agent_review.graph.build import build_approval as graph_build_approval
from agent_review.graph.build import build_graph, render_pause_notice
from agent_review.idempotency import InMemoryIdempotencyStore
from agent_review.models_config import ModelsConfig
from agent_review.models_registry import Problem
from agent_review.paused_store import InMemoryPausedStore
from agent_review.pending_store import RedisPendingStore
from agent_review.policy.engine import PolicyEngine
from agent_review.ports.vcs import InlineAnchor, PullRequestInfo
from agent_review.profile import expected_tools
from agent_review.queue import InFlight, InMemoryFixQueue, InMemoryReviewQueue
from agent_review.settings import Settings
from agent_review.worker.main import (
    LLM_REVIEW_ROLES,
    _consume,
    _eval_store_for,
    _mount_or_requeue,
    _score_eval,
    _with_base_sha,
    build_pending,
    build_registry,
    build_reviewers,
    build_runtime,
    build_verifier,
    process_request,
    resolve_launch,
    run_forever,
    start_heartbeat,
    sweep_expired,
    sweep_pending,
    validate_models,
    verification_enabled,
)

FIXTURES = Path(__file__).parent / "fixtures"
DIFF = (FIXTURES / "diff_emotivoo.diff").read_text(encoding="utf-8")
PHPSTAN = (FIXTURES / "phpstan" / "analysis.json").read_text(encoding="utf-8")


class FakeVcs:
    def __init__(self) -> None:
        self.inlines: list[str] = []
        self.comments: list[str] = []

    def get_pull_request(self, repo: str, pr_id: int) -> PullRequestInfo:
        return PullRequestInfo(
            repo=repo,
            pr_id=pr_id,
            title="t",
            source_branch="f",
            destination_branch="main",
            author="a",
            head_sha="h",
            url="https://example.test/pr",
        )

    def get_diff(self, repo: str, pr_id: int) -> str:
        del repo, pr_id
        # Cubrir a.php:1 (OneShot / HITL) y a.php:40 (B5 mismo titulo).
        return added_lines_diff(("a.php", 1), ("a.php", 40))

    def get_file(self, repo: str, path: str, *, ref: str) -> str:
        del repo, path, ref
        return "$x = 1;\n"

    def resolve_inline_anchor(
        self, repo: str, pr_id: int, *, path: str, text: str
    ) -> InlineAnchor | None:
        del repo, pr_id, text
        return InlineAnchor(path=path, line=1)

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
        del repo, pr_id, line, commit_id, from_line
        self.inlines.append(f"{path}:{body}")

    def post_comment(self, repo: str, pr_id: int, body: str) -> None:
        del repo, pr_id
        self.comments.append(body)

    def post_task(self, repo: str, pr_id: int, body: str) -> None:
        del repo, pr_id, body

    def list_review_markers(self, repo: str, pr_id: int) -> list:
        del repo, pr_id
        return []


class OneShotReviewer:
    name = "standards"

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
        del repo, pr_id, diff, head_sha
        return ReviewerResult(
            findings=[
                Finding(
                    id="w1",
                    title="Naming",
                    severity=Severity.P3,
                    file="a.php",
                    line=1,
                    why_it_matters="Claridad",
                    autofix_class=AutofixClass.ADVISORY,
                    owner=Owner.HUMAN,
                    failure_scenario="escenario de prueba",
                    confidence=75,
                    evidence=["a.php:1 $x"],
                )
            ]
        )


def test_worker_procesa_cola_y_publica_inline() -> None:
    queue = InMemoryReviewQueue()
    vcs = FakeVcs()
    policy = PolicyEngine.from_file("tests/fixtures/autonomy.yaml")
    graph = build_graph(vcs=vcs, reviewers=[OneShotReviewer()], policy=policy).compile()

    queue.enqueue(ReviewRequest(repo="cqm/emotivoo-v2", pr_id=9, head_sha="deadbeef"))
    request = queue.dequeue()
    assert request is not None
    process_request(graph, request)

    assert len(vcs.inlines) == 1
    assert vcs.comments


def test_una_pasada_degradada_sin_artefacto_no_sale_completa() -> None:
    """El #7 de punta a punta: el artefacto ausente tiene que verse en el resultado.

    `build_runtime` recibe `degraded=True` y con eso el `ToolingReviewer` declara
    `MISSING`. Sin eso, `unavailable_sources` queda vacio y `complete` da `True`:
    el PR se publicaria como revisado entero sin que PHPStan hubiera corrido.
    """
    from agent_review.adapters.tooling_reviewer import ToolingReviewer
    from agent_review.domain.models import ToolingSourceStatus

    class _Missing:
        def read(self, tool: str, *, repo: str, pr_id: int, head_sha: str):
            del tool, repo, pr_id, head_sha
            return ToolingSourceStatus.MISSING, ""

    vcs = FakeVcs()
    policy = PolicyEngine.from_file("tests/fixtures/autonomy.yaml")
    degradada = build_graph(
        vcs=vcs, reviewers=[ToolingReviewer(source=_Missing(), required=True)], policy=policy
    ).compile()
    normal = build_graph(
        vcs=vcs, reviewers=[ToolingReviewer(source=_Missing())], policy=policy
    ).compile()

    request = ReviewRequest(repo="cqm/emotivoo-v2", pr_id=9, head_sha="deadbeef")
    outcome = process_request(degradada, request.model_copy(update={"degraded": True}))
    assert outcome.unavailable_sources["standards"] is ToolingSourceStatus.MISSING
    assert outcome.complete is False

    # La misma ausencia en una review normal no la marca incompleta: ahi la
    # persona simplemente no participa y empezar no exige el artefacto.
    limpia = process_request(normal, request.model_copy(update={"head_sha": "cafe"}))
    assert limpia.unavailable_sources == {}
    assert limpia.complete is True


def test_build_vcs_eligio_github_segun_el_proveedor() -> None:
    from agent_review.adapters.github_vcs import GithubVcsAdapter
    from agent_review.worker.main import build_vcs

    settings = Settings(
        vcs_provider="github",
        github_owner="cqm",
        github_repo="emotivoo-v2",
        github_token="ghp_x",
    )
    assert isinstance(build_vcs(settings), GithubVcsAdapter)


def test_build_vcs_github_sin_token_falla_ruidoso() -> None:
    from agent_review.worker.main import build_vcs

    settings = Settings(vcs_provider="github", github_token="")
    with pytest.raises(RuntimeError, match="GITHUB_TOKEN"):
        build_vcs(settings)


class _DiffVcs:
    """VCS minimo que ancla como `twg prs diff-line` sobre el diff dado."""

    def __init__(self, diff: str) -> None:
        self._files = parse_unified_diff(diff)
        self.inlines: list[str] = []
        self.comments: list[str] = []

    def get_pull_request(self, repo: str, pr_id: int) -> PullRequestInfo:
        return PullRequestInfo(
            repo=repo,
            pr_id=pr_id,
            title="Transfer",
            source_branch="f",
            destination_branch="main",
            author="a",
            head_sha="h",
            url="https://example.test/pr",
        )

    def get_diff(self, repo: str, pr_id: int) -> str:
        del repo, pr_id
        return DIFF

    def resolve_inline_anchor(self, repo: str, pr_id: int, *, path: str, text: str):
        del repo, pr_id
        key = file_key(self._files, path)
        if key is None:
            return None
        line = best_line(self._files[key].added, hint=None, needle=text)
        return InlineAnchor(path=key, line=line) if line else None

    def post_inline_comment(
        self,
        repo: str,
        pr_id: int,
        *,
        path: str,
        line: int,
        body: str,
        commit_id: str,
        from_line=None,
    ) -> None:
        del repo, pr_id, commit_id, from_line
        self.inlines.append(f"{path}:{line}")

    def post_comment(self, repo: str, pr_id: int, body: str) -> None:
        del repo, pr_id
        self.comments.append(body)

    def post_task(self, repo: str, pr_id: int, body: str) -> None:
        del repo, pr_id, body

    def list_review_markers(self, repo: str, pr_id: int) -> list:
        del repo, pr_id
        return []


def _settings_for(tmp_path: Path) -> Settings:
    profile = tmp_path / "profile.yaml"
    profile.write_text("repo: cqm/emotivoo-v2\nchecks:\n  typecheck: make stan\n", encoding="utf-8")
    return Settings(**sin_modelos(repo_profile=yaml_document(profile)))


def test_build_reviewers_activa_tooling_desde_el_perfil(tmp_path: Path) -> None:
    reviewers = build_reviewers(_settings_for(tmp_path))
    assert len(reviewers) == 1
    assert isinstance(reviewers[0], ToolingReviewer)


def test_build_reviewers_cae_a_null_sin_perfil(tmp_path: Path) -> None:
    settings = Settings(**sin_modelos(repo_profile=yaml_document(tmp_path / "no-existe.yaml")))
    reviewers = build_reviewers(settings)
    assert [r.name for r in reviewers] == ["null"]


def test_build_reviewers_sin_roles_activos_no_monta_el_vcs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # El bucle de lectura viene encendido de fábrica, pero sin un rol con modelo
    # nadie lee: montar el VCS (y comprobar twg) sobraría.
    def no_vcs(settings: Settings) -> object:
        raise AssertionError("no debía montarse el VCS")

    worker_module = importlib.import_module("agent_review.worker.main")
    monkeypatch.setattr(worker_module, "build_vcs", no_vcs)
    assert build_reviewers(_settings_for(tmp_path))[0].name == "standards"


def test_build_reviewers_cae_a_null_con_perfil_invalido(tmp_path: Path) -> None:
    del tmp_path
    # Un perfil publicado fuera de contrato (no pasaría la validación del panel,
    # pero puede venir de una migración vieja): la persona estática no se monta.
    invalid = {"repo": "r", "checks": ["typecheck"]}
    settings = Settings(**sin_modelos(repo_profile=invalid))
    assert [r.name for r in build_reviewers(settings)] == ["null"]


_PROFILE_WITH_CHECKS = "repo: cqm/emotivoo-v2\nchecks:\n  typecheck: make stan\n"

# Registro de un solo modelo para `correctness` y `fixer` (lo que era la vía `LLM_*`).
_ONE_MODEL = {
    "version": 1,
    "providers": {"p": {"base_url": "https://example.test/v1", "api_key": "${LLM_API_KEY}"}},
    "models": {"gpt-x": {"provider": "p", "kind": "chat"}},
}
_GPT = sin_modelos(llm_model_correctness="gpt-x", llm_model_fixer="gpt-x")


def test_build_reviewers_llm_apagado_solo_monta_las_deterministas(tmp_path: Path) -> None:
    profile = tmp_path / "profile.yaml"
    profile.write_text(_PROFILE_WITH_CHECKS, encoding="utf-8")
    settings = Settings(
        repo_profile=yaml_document(profile),
        models_registry=_ONE_MODEL,
        llm_reviewer_enabled=False,
        **_GPT,
    )
    names = [r.name for r in build_reviewers(settings)]
    assert names == ["standards"]


def test_build_reviewers_anade_correctness_si_se_habilita(tmp_path: Path) -> None:
    profile = tmp_path / "profile.yaml"
    profile.write_text(_PROFILE_WITH_CHECKS, encoding="utf-8")
    settings = Settings(
        repo_profile=yaml_document(profile),
        llm_reviewer_enabled=True,
        llm_api_key="k",
        models_registry=_ONE_MODEL,
        **_GPT,
    )
    names = [r.name for r in build_reviewers(settings, vcs=_DiffVcs(DIFF))]
    assert names == ["standards", "correctness"]


def test_build_reviewers_llm_habilitado_sin_modelo_no_se_crea(tmp_path: Path) -> None:
    profile = tmp_path / "profile.yaml"
    profile.write_text(_PROFILE_WITH_CHECKS, encoding="utf-8")
    settings = Settings(
        repo_profile=yaml_document(profile),
        llm_reviewer_enabled=True,
        models_registry=_ONE_MODEL,
        **SIN_MODELOS,
    )
    assert [r.name for r in build_reviewers(settings)] == ["standards"]


def test_build_reviewers_bindea_cada_rol_a_su_modelo(tmp_path: Path) -> None:
    # Con registro declarativo, cada rol usa SU modelo: `correctness` y `security`
    # pueden correr en modelos distintos. El fan-out los construye a ambos.
    profile = tmp_path / "profile.yaml"
    profile.write_text(_PROFILE_WITH_CHECKS, encoding="utf-8")
    config = tmp_path / "models.yaml"
    config.write_text(
        "version: 1\n"
        "providers:\n"
        "  p:\n"
        "    base_url: https://example.test/v1\n"
        "models:\n"
        "  modelo-a: {provider: p, kind: chat}\n"
        "  modelo-b: {provider: p, kind: chat, json_mode: json_schema}\n",
        encoding="utf-8",
    )
    settings = Settings(
        repo_profile=yaml_document(profile),
        llm_reviewer_enabled=True,
        models_registry=yaml_document(config),
        **sin_modelos(llm_model_correctness="modelo-a", llm_model_security="modelo-b"),
    )
    names = [r.name for r in build_reviewers(settings, vcs=_DiffVcs(DIFF))]
    assert names == ["standards", "correctness", "security"]


def test_build_reviewers_reparte_el_tope_blando_por_persona(tmp_path: Path) -> None:
    # B10: con 3 personas LLM y total 300.000, cada una recibe `2 * 300000 // 3`
    # (200.000). El puerto lo comparten; el tope blando acota a cada persona.
    profile = tmp_path / "profile.yaml"
    profile.write_text(_PROFILE_WITH_CHECKS, encoding="utf-8")
    config = tmp_path / "models.yaml"
    config.write_text(
        "version: 1\n"
        "providers:\n"
        "  p:\n"
        "    base_url: https://example.test/v1\n"
        "models:\n"
        "  m: {provider: p, kind: chat}\n",
        encoding="utf-8",
    )
    settings = Settings(
        repo_profile=yaml_document(profile),
        llm_reviewer_enabled=True,
        models_registry=yaml_document(config),
        **sin_modelos(llm_model_correctness="m", llm_model_security="m", llm_model_arch="m"),
        llm_budget_tokens_per_pr=300_000,
    )
    reviewers = build_reviewers(settings, vcs=_DiffVcs(DIFF))
    limites = {r.name: r._budget_limit for r in reviewers if isinstance(r, LlmReviewer)}
    assert limites == {"correctness": 200_000, "security": 200_000, "arch": 200_000}
    # El contador es **uno** compartido por el fan-out, no uno por persona (B1/B10).
    puertos = {id(r._budget) for r in reviewers if isinstance(r, LlmReviewer)}
    assert len(puertos) == 1


def test_build_reviewers_una_sola_persona_recibe_el_total(tmp_path: Path) -> None:
    # N=1: `2 * total // 1` no debe recortar por debajo del total declarado.
    profile = tmp_path / "profile.yaml"
    profile.write_text(_PROFILE_WITH_CHECKS, encoding="utf-8")
    settings = Settings(
        repo_profile=yaml_document(profile),
        llm_reviewer_enabled=True,
        llm_api_key="k",
        models_registry=_ONE_MODEL,
        **sin_modelos(llm_model_correctness="gpt-x"),
        llm_budget_tokens_per_pr=300_000,
    )
    reviewers = build_reviewers(settings, vcs=_DiffVcs(DIFF))
    reviewer = next(r for r in reviewers if r.name == "correctness")
    assert isinstance(reviewer, LlmReviewer)
    assert reviewer._budget_limit == 600_000, "2 * total con una sola persona da holgura"


def test_build_reviewers_herramientas_opt_in_por_rol(tmp_path: Path) -> None:
    # 014 RH8: REVIEW_TOOLS_ROLES vacio → sin fabrica; correctness en la lista → solo ese.
    profile = tmp_path / "profile.yaml"
    profile.write_text(_PROFILE_WITH_CHECKS, encoding="utf-8")
    config = tmp_path / "models.yaml"
    config.write_text(
        "version: 1\n"
        "providers:\n"
        "  p:\n"
        "    base_url: https://example.test/v1\n"
        "models:\n"
        "  m: {provider: p, kind: chat}\n",
        encoding="utf-8",
    )
    base = sin_modelos(
        repo_profile=yaml_document(profile),
        llm_reviewer_enabled=True,
        models_registry=yaml_document(config),
        llm_api_key="k",
        llm_model_correctness="m",
        llm_model_security="m",
    )
    sin = build_reviewers(Settings(**base, review_tools_roles=""))
    assert all(
        isinstance(r, LlmReviewer) and r._reader_factory is None
        for r in sin
        if isinstance(r, LlmReviewer)
    )

    con = build_reviewers(
        Settings(
            **base,
            review_tools_roles="correctness",
            review_tools_calls_per_turn=5,
            review_tools_strict_calls=True,
        ),
        vcs=FakeVcs(),
    )
    by_name = {r.name: r for r in con if isinstance(r, LlmReviewer)}
    assert by_name["correctness"]._reader_factory is not None
    assert by_name["correctness"]._tool_limits is not None
    assert by_name["correctness"]._tool_limits.max_turns == 40
    # 023 F1: los topes y las palancas llegan al reviewer desde `Settings`, no se
    # leen dentro del bucle.
    assert by_name["correctness"]._tool_limits.calls_per_turn == 5
    assert by_name["correctness"]._tool_options.strict_calls is True
    assert by_name["correctness"]._tool_options.grep_mode == "regex"
    assert by_name["security"]._reader_factory is None


def test_build_registry_sin_habilitar_no_bindea_roles() -> None:
    registry = build_registry(Settings(llm_reviewer_enabled=False))
    assert registry.port_for("correctness") is None
    assert registry.config.models == {}


def test_outcome_expone_verifications_y_el_log_cuenta(caplog: pytest.LogCaptureFixture) -> None:
    # 009 VF10: ReviewOutcome.verifications y el log de cierre con el recuento.
    import logging
    import sys

    from agent_review.domain.models import Verdict, VerificationResult
    from agent_review.graph.build import outcome_from_state

    worker_main = sys.modules["agent_review.worker.main"]
    request = ReviewRequest(repo="r", pr_id=1, head_sha="abc", pipeline_id="vf10")
    state = {
        "request": request,
        "merged": [],
        "decisions": [],
        "verifications": {
            "a": VerificationResult(finding_id="a", verdict=Verdict.CONFIRMED, reason="ok"),
            "b": VerificationResult(finding_id="b", verdict=Verdict.REFUTED, reason="no"),
            "c": VerificationResult(finding_id="c", verdict=Verdict.UNPROVEN, reason="?"),
        },
    }
    outcome = outcome_from_state(state)  # type: ignore[arg-type]
    assert set(outcome.verifications) == {"a", "b", "c"}
    assert outcome.verification_counts == {
        "confirmed": 1,
        "refuted": 1,
        "unproven": 1,
    }

    with caplog.at_level(logging.INFO, logger=worker_main.__name__):
        logged = worker_main._log_outcome(state)  # type: ignore[arg-type]
    assert logged.verification_counts == outcome.verification_counts
    assert "L2 confirmed=1 refuted=1 unproven=1" in caplog.text


def test_build_verifier_sin_binding_devuelve_none() -> None:
    # 009 VF8: sin rol verifier el grafo recibe None (paso directo).
    assert build_verifier(Settings(llm_model_verifier="")) is None


def test_build_verifier_con_binding_construye_el_puerto(tmp_path: Path) -> None:
    # 009 VF8: con binding independiente, el composition root arma un LlmVerifier.

    config = tmp_path / "models.yaml"
    config.write_text(
        """\
version: 1
providers:
  nan:
    base_url: https://api.nan.builders/v1
    api_key: ${LLM_API_KEY}
models:
  modelo-a: {provider: nan, kind: chat}
  modelo-v: {provider: nan, kind: chat}
""",
        encoding="utf-8",
    )
    settings = Settings(
        llm_reviewer_enabled=True,
        models_registry=yaml_document(config),
        llm_api_key="sk-test",
        llm_model_correctness="modelo-a",
        llm_model_verifier="modelo-v",
        llm_model_fixer="",
        verifier_max_tool_calls=3,
        verifier_max_context_bytes=1000,
    )
    registry = build_registry(settings)
    verifier = build_verifier(settings, registry=registry, vcs=FakeVcs())
    assert isinstance(verifier, LlmVerifier)
    assert verifier.name == "verifier"
    assert verifier._limits.max_calls == 3
    assert verifier._limits.max_bytes == 1000
    assert verifier._open_reader is not None


def test_build_verifier_tiene_su_propio_contador_y_cliente(tmp_path: Path) -> None:
    # 073 D1: el verificador gasta de `budget:verify` con su total, y reutiliza
    # el cliente de presupuesto compartido (no abre otro socket por review).
    from agent_review.adapters.budget_redis import VERIFY_KEY_PREFIX

    config = tmp_path / "models.yaml"
    config.write_text(
        """\
version: 1
providers:
  nan:
    base_url: https://api.nan.builders/v1
    api_key: ${LLM_API_KEY}
models:
  modelo-v: {provider: nan, kind: chat}
""",
        encoding="utf-8",
    )
    settings = Settings(
        llm_reviewer_enabled=True,
        models_registry=yaml_document(config),
        llm_api_key="sk-test",
        llm_model_verifier="modelo-v",
        verifier_budget_tokens=123_456,
        redis_url="redis://redis:6379/0",
    )
    fake_client = _register_script_client()
    registry = build_registry(settings)
    verifier = build_verifier(settings, registry=registry, vcs=FakeVcs(), budget_client=fake_client)
    assert isinstance(verifier, LlmVerifier)
    budget = verifier._budget
    assert budget is not None
    assert budget._prefix == VERIFY_KEY_PREFIX
    assert budget._total == 123_456
    assert budget._client is fake_client


class _Scripts:
    """Cliente minimo que solo responde a `register_script`."""

    def register_script(self, script: str) -> object:
        del script
        return object()


def _register_script_client() -> object:
    return _Scripts()


def _patch_build_runtime(monkeypatch: pytest.MonkeyPatch, captured: dict[str, object]) -> None:
    """Parchea el módulo real del worker (no el `main` reexportado en `__init__`)."""
    import sys

    worker_main = sys.modules["agent_review.worker.main"]

    def fake_build_graph(**kwargs):  # noqa: ANN003
        captured.update(kwargs)

        class _Builder:
            def compile(self, checkpointer=None):  # noqa: ANN001
                del checkpointer
                return "compiled"

        return _Builder()

    monkeypatch.setattr(worker_main, "build_graph", fake_build_graph)
    monkeypatch.setattr(worker_main, "build_checkpointer", lambda *a, **k: object())
    monkeypatch.setattr(worker_main, "build_vcs", lambda settings: FakeVcs())
    monkeypatch.setattr(worker_main, "build_chat", lambda settings: None)
    monkeypatch.setattr(worker_main, "build_progress", lambda settings: None)
    monkeypatch.setattr(worker_main, "build_cancellation", lambda settings: None)
    monkeypatch.setattr(worker_main, "validate_models", lambda registry: None)
    monkeypatch.setattr(worker_main, "build_reviewers", lambda *a, **k: [])


def test_build_runtime_no_pasa_el_cupo(monkeypatch: pytest.MonkeyPatch) -> None:
    # 088 AF16: el cupo del comentario es el de `ranking`; solo el barrido lo cambia.
    captured: dict[str, object] = {}
    _patch_build_runtime(monkeypatch, captured)
    build_runtime(Settings(llm_reviewer_enabled=False, database_url=""))
    assert captured
    assert "publish_quota" not in captured


def test_build_runtime_pasa_verifier_none_sin_binding(monkeypatch: pytest.MonkeyPatch) -> None:
    # 009 VF8: sin binding, build_graph recibe verifier=None.
    captured: dict[str, object] = {}
    _patch_build_runtime(monkeypatch, captured)
    build_runtime(Settings(llm_reviewer_enabled=False, database_url=""))
    assert captured.get("verifier") is None


def test_build_runtime_pasa_el_verifier_construido(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 009 VF8: con binding, el puerto llega a build_graph ya construido.

    config = tmp_path / "models.yaml"
    config.write_text(
        """\
version: 1
providers:
  nan:
    base_url: https://api.nan.builders/v1
    api_key: ${LLM_API_KEY}
models:
  modelo-a: {provider: nan, kind: chat}
  modelo-v: {provider: nan, kind: chat}
""",
        encoding="utf-8",
    )
    captured: dict[str, object] = {}
    _patch_build_runtime(monkeypatch, captured)
    settings = Settings(
        llm_reviewer_enabled=True,
        models_registry=yaml_document(config),
        llm_api_key="sk-test",
        **sin_modelos(llm_model_correctness="modelo-a", llm_model_verifier="modelo-v"),
        database_url="",
    )
    build_runtime(settings)
    assert isinstance(captured.get("verifier"), LlmVerifier)


def test_el_registro_sale_del_dial_y_no_de_llm_model() -> None:
    """040 D7: el registro es el dial `models_registry`; `LLM_MODEL` ya no existe.

    Sin nada publicado, el de fábrica (lo que sembró la migración 0006).
    """
    registry = build_registry(Settings(llm_reviewer_enabled=True, llm_api_key="k"))
    assert registry.model_for("correctness") == "deepseek-v4-flash"
    assert registry.model_for("verifier") == "glm5.3-flash"
    custom = build_registry(
        Settings(llm_reviewer_enabled=True, llm_api_key="k", models_registry=_ONE_MODEL, **_GPT)
    )
    assert custom.model_for("fixer") == "gpt-x"


class _StubRegistry:
    def __init__(self, problems: list[Problem], *, roles: dict[str, str] | None = None):
        self.config = ModelsConfig.model_construct(providers={}, models={})
        self.roles = {"r": "m"} if roles is None else roles
        self._problems = problems
        self.probed = False

    def probe(self) -> list[Problem]:
        self.probed = True
        return self._problems


def test_validate_models_falla_ante_un_problema_fatal() -> None:
    registry = _StubRegistry([Problem("p", "el modelo 'm' no aparece")])
    with pytest.raises(RuntimeError, match="no aparece"):
        validate_models(registry)  # type: ignore[arg-type]


def test_validate_models_solo_avisa_si_el_proveedor_no_responde(
    caplog: pytest.LogCaptureFixture,
) -> None:
    registry = _StubRegistry([Problem("p", "otro texto cualquiera", fatal=False)])
    validate_models(registry)  # type: ignore[arg-type]
    assert "otro texto cualquiera" in caplog.text


def test_validate_models_sin_diales_no_consulta() -> None:
    registry = _StubRegistry([], roles={})
    validate_models(registry)  # type: ignore[arg-type]
    assert not registry.probed


@pytest.mark.parametrize(
    ("enabled", "url", "expected"),
    [
        (True, "http://sandbox-runner:8099", True),
        (False, "http://sandbox-runner:8099", False),
        (True, "", False),
    ],
)
def test_verification_enabled_exige_sandbox_y_runner(
    enabled: bool, url: str, expected: bool
) -> None:
    settings = Settings(sandbox_enabled=enabled, sandbox_runner_url=url)
    assert verification_enabled(settings) is expected


def test_worker_hasta_formato_publica_salida_del_perfil(tmp_path: Path) -> None:
    # Se usa la plantilla de produccion (Settings) y el artefacto se deposita en
    # la ruta que resuelve, para ejercitar la ruta por defecto de extremo a extremo.
    profile = tmp_path / "profile.yaml"
    profile.write_text("repo: cqm/emotivoo-v2\nchecks:\n  typecheck: make stan\n", encoding="utf-8")
    settings = Settings(**sin_modelos(repo_profile=yaml_document(profile)))
    source = FileToolingOutputSource(template=settings.tooling_output_template, root=tmp_path)
    artifact = source.path_for("phpstan", repo="cqm/emotivoo-v2", pr_id=5, head_sha="abc")
    artifact.parent.mkdir(parents=True, exist_ok=True)
    artifact.write_text(PHPSTAN, encoding="utf-8")

    vcs = _DiffVcs(DIFF)
    reviewers = build_reviewers(settings, tooling_source=source)
    policy = PolicyEngine.from_file("tests/fixtures/autonomy.yaml")
    graph = build_graph(vcs=vcs, reviewers=reviewers, policy=policy).compile()

    graph.invoke(
        {
            "request": ReviewRequest(repo="cqm/emotivoo-v2", pr_id=5, head_sha="abc"),
            "findings": [],
        }
    )

    assert len(vcs.inlines) == 2, "los hallazgos del artefacto deben anclarse"


def test_worker_head_sha_vacio_no_publica_en_silencio(tmp_path: Path) -> None:
    # Un head_sha vacio no puede resolverse a un segmento `unknown` y salir verde:
    # la persona falla ruidoso, process_request propaga la excepcion y no publica.
    profile = tmp_path / "profile.yaml"
    profile.write_text("repo: cqm/emotivoo-v2\nchecks:\n  typecheck: make stan\n", encoding="utf-8")
    settings = Settings(**sin_modelos(repo_profile=yaml_document(profile)))
    source = FileToolingOutputSource(template=settings.tooling_output_template, root=tmp_path)
    vcs = _DiffVcs(DIFF)
    reviewers = build_reviewers(settings, tooling_source=source)
    policy = PolicyEngine.from_file("tests/fixtures/autonomy.yaml")
    graph = build_graph(vcs=vcs, reviewers=reviewers, policy=policy).compile()

    with pytest.raises(ValueError, match="head_sha"):
        process_request(graph, ReviewRequest(repo="cqm/emotivoo-v2", pr_id=5, head_sha=""))

    assert vcs.inlines == []
    assert vcs.comments == [], "ante sha vacio no se debe reportar 'sin hallazgos'"


def test_sweep_pending_encola_solo_las_degradadas(tmp_path: Path) -> None:
    # Una ingesta que nunca completa debe terminar ejecutandose (degradada), no
    # quedarse en PENDING para siempre.
    profile = tmp_path / "profile.yaml"
    profile.write_text("repo: cqm/emotivoo-v2\nchecks:\n  typecheck: make stan\n", encoding="utf-8")
    settings = Settings(repo_profile=yaml_document(profile))
    pending = InMemoryPendingStore(expected_tools=["phpstan", "php-cs-fixer"])
    queue = InMemoryReviewQueue()
    request = ReviewRequest(repo="cqm/emotivoo-v2", pr_id=5, head_sha="abc", pipeline_id="7")
    pending.observe(request, "phpstan", "{}", ttl_ready_s=0)

    enqueued = sweep_pending(settings, queue, pending=pending)

    assert [r.pipeline_id for r in enqueued] == ["7"]
    assert len(queue) == 1
    saved = pending.get(request.idempotency_key)
    assert saved is not None and saved.status is PendingStatus.DEGRADED
    assert saved.degraded_enqueued_at is not None
    assert sweep_pending(settings, queue, pending=pending) == []
    assert len(queue) == 1


class _FailingGraph:
    """Grafo que falla siempre, para ejercitar el reintento sin side effects."""

    def __init__(self) -> None:
        self.calls = 0

    def invoke(self, state):
        del state
        self.calls += 1
        raise RuntimeError("twg caido")


def test_with_base_sha_rellena_desde_el_vcs_si_falta() -> None:
    # 008 CX1: el webhook puede no mandar base_sha; el worker lo completa una vez.
    class _Vcs:
        def get_pull_request(self, repo: str, pr_id: int) -> PullRequestInfo:
            return PullRequestInfo(
                repo=repo,
                pr_id=pr_id,
                title="t",
                source_branch="f",
                destination_branch="main",
                author="a",
                head_sha="h",
                base_sha="base123",
            )

    request = ReviewRequest(repo="r", pr_id=1, head_sha="h")
    filled = _with_base_sha(request, _Vcs())
    assert filled.base_sha == "base123"
    assert _with_base_sha(filled, _Vcs()).base_sha == "base123"
    assert _with_base_sha(request, None).base_sha == ""


class _HeadVcs:
    def __init__(self, *, head: str = "abc123", base: str = "base123") -> None:
        self.calls = 0
        self._head = head
        self._base = base

    def get_pull_request(self, repo: str, pr_id: int) -> PullRequestInfo:
        self.calls += 1
        return PullRequestInfo(
            repo=repo,
            pr_id=pr_id,
            title="t",
            source_branch="f",
            destination_branch="main",
            author="a",
            head_sha=self._head,
            base_sha=self._base,
        )


def _launch(repo: str = "cqm/emotivoo-v2") -> ReviewRequest:
    return ReviewRequest(repo=repo, pr_id=9, head_sha="", pipeline_id="panel", launch=True)


def test_resolve_launch_lee_el_commit_y_no_repite_si_ya_lo_tiene() -> None:
    vcs = _HeadVcs()
    resolved = resolve_launch(_launch(), vcs, expected_repo="cqm/emotivoo-v2")
    assert resolved.head_sha == "abc123"
    assert resolved.base_sha == "base123"
    assert resolved.review_key == "cqm/emotivoo-v2:9:abc123:panel"
    assert resolve_launch(resolved, vcs).head_sha == "abc123"
    assert vcs.calls == 1


def test_resolve_launch_ignora_un_job_que_no_es_lanzamiento() -> None:
    normal = ReviewRequest(repo="r", pr_id=1, head_sha="")
    assert resolve_launch(normal, _HeadVcs()) is normal


def test_resolve_launch_rechaza_otro_repo_sin_llamar_al_vcs() -> None:
    vcs = _HeadVcs()
    with pytest.raises(PermanentError, match="no admitido"):
        resolve_launch(_launch("otro/repo"), vcs, expected_repo="cqm/emotivoo-v2")
    assert vcs.calls == 0


def test_resolve_launch_sin_vcs_o_sin_commit_es_permanente() -> None:
    with pytest.raises(PermanentError, match="No hay VCS"):
        resolve_launch(_launch(), None)
    with pytest.raises(PermanentError, match="no tiene commit"):
        resolve_launch(_launch(), _HeadVcs(head=""))


def test_consume_resuelve_el_lanzamiento_y_reencola_ese_commit() -> None:
    class _Stop:
        def __init__(self) -> None:
            self.request: ReviewRequest | None = None

        def invoke(self, state: dict[str, object], config: object = None) -> None:
            del config
            self.request = state["request"]  # type: ignore[assignment]
            raise RuntimeError("parar")

    graph = _Stop()
    queue = InMemoryReviewQueue()
    _consume(
        queue,
        graph,
        _launch(),
        max_attempts=3,
        vcs=_HeadVcs(),
        expected_repo="cqm/emotivoo-v2",
    )
    assert graph.request is not None
    assert graph.request.head_sha == "abc123"
    retried = queue.dequeue()
    assert retried is not None
    assert retried.head_sha == "abc123"
    assert retried.attempts == 1


def test_consume_olvida_la_ejecucion_sin_invocar_el_grafo(tmp_path: Path) -> None:
    class _Saver:
        def __init__(self) -> None:
            self.deleted: list[str] = []

        def delete_thread(self, thread_id: str) -> None:
            self.deleted.append(thread_id)

    class _Graph:
        def __init__(self) -> None:
            self.checkpointer = _Saver()

        def invoke(self, *_args: object, **_kwargs: object) -> None:
            raise AssertionError("eliminar no invoca el grafo")

    graph = _Graph()
    queue = InMemoryReviewQueue()
    store = ClaudeArtifactStore(root=tmp_path)
    request = ReviewRequest(repo="cqm/demo", pr_id=18, head_sha="abc", pipeline_id="panel")
    assert store.save("[]", repo=request.repo, pr_id=request.pr_id, head_sha=request.head_sha)
    queue.dead_letter(request, reason="intentos agotados")
    generation = queue.bump_generation(request.review_key)
    _consume(
        queue,
        graph,
        request.model_copy(update={"forget": True, "generation": generation}),
        max_attempts=3,
        claude_store=store,
    )

    assert request.review_key in graph.checkpointer.deleted
    assert f"{request.review_key}:partial" in graph.checkpointer.deleted
    assert store.load(repo=request.repo, pr_id=request.pr_id, head_sha=request.head_sha) is None
    assert queue.dead_letter_count == 0
    assert queue.dequeue() is None

    class _Boom:
        def invoke(self, *_args: object, **_kwargs: object) -> None:
            raise AssertionError("un job de la generacion anterior no corre")

    _consume(queue, _Boom(), request.model_copy(update={"generation": 0}), max_attempts=3)


def test_relanzar_borra_y_encola_un_lanzamiento_nuevo(tmp_path: Path) -> None:
    class _Graph:
        def __init__(self) -> None:
            self.checkpointer = type("Saver", (), {"delete_thread": lambda self, thread_id: None})()

        def invoke(self, *_args: object, **_kwargs: object) -> None:
            raise AssertionError("relanzar no invoca el grafo en el borrado")

    queue = InMemoryReviewQueue()
    request = ReviewRequest(
        repo="cqm/demo",
        pr_id=18,
        head_sha="abc",
        pipeline_id="ci",
        forget=True,
        relaunch=True,
        engine="claude",
    )
    _consume(
        queue,
        _Graph(),
        request,
        max_attempts=3,
        claude_store=ClaudeArtifactStore(root=tmp_path),
    )
    fresh = queue.dequeue()
    assert fresh is not None
    assert fresh.launch is True
    assert fresh.forget is False
    assert fresh.head_sha == ""
    assert fresh.engine == "claude"
    assert fresh.pipeline_id == "panel-claude"
    assert fresh.repo == "cqm/demo"
    assert fresh.pr_id == 18
    assert queue.dequeue() is None


def test_relanzar_un_caso_que_desaparecio_lo_dice_en_el_diario(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class _Graph:
        def __init__(self) -> None:
            self.checkpointer = type("Saver", (), {"delete_thread": lambda self, thread_id: None})()

        def invoke(self, *_args: object, **_kwargs: object) -> None:
            raise AssertionError("relanzar no invoca el grafo en el borrado")

    monkeypatch.setattr("agent_review.goldset.goldset_root", lambda: tmp_path)
    queue = InMemoryReviewQueue()
    request = ReviewRequest(
        repo="goldset/borrado",
        pr_id=1,
        head_sha="head",
        pipeline_id="gold-1",
        forget=True,
        relaunch=True,
        goldset="borrado",
    )
    _consume(
        queue,
        _Graph(),
        request,
        max_attempts=3,
        claude_store=ClaudeArtifactStore(root=tmp_path),
    )

    assert queue.dequeue() is None
    [line] = queue.journal(request.review_key)
    assert "No se relanzó el caso borrado" in line
    assert "no está en el gold set" in line


def test_un_lanzamiento_nuevo_adopta_la_generacion_vigente() -> None:
    class _Stop:
        def __init__(self) -> None:
            self.request: ReviewRequest | None = None

        def invoke(self, state: dict[str, object], config: object = None) -> None:
            del config
            self.request = state["request"]  # type: ignore[assignment]
            raise RuntimeError("parar")

    graph = _Stop()
    queue = InMemoryReviewQueue()
    resolved = "cqm/emotivoo-v2:9:abc123:panel"
    queue.bump_generation(resolved)
    _consume(
        queue,
        graph,
        _launch(),
        max_attempts=3,
        vcs=_HeadVcs(),
        expected_repo="cqm/emotivoo-v2",
    )

    assert graph.request is not None
    assert graph.request.review_key == resolved
    assert graph.request.generation == 1


def test_un_lanzamiento_resuelto_queda_en_vuelo_con_su_clave() -> None:
    class _Spy:
        def __init__(self) -> None:
            self.held: object = "sin mirar"

        def invoke(self, state: dict[str, object], config: object = None) -> None:
            del state, config
            self.held = queue.in_flight(resolved)
            raise RuntimeError("parar")

    graph = _Spy()
    queue = InMemoryReviewQueue()
    resolved = "cqm/emotivoo-v2:9:abc123:panel"
    queue.enqueue(_launch())
    taken = queue.dequeue()
    assert taken is not None
    assert queue.in_flight("cqm/emotivoo-v2:9:otro:panel") is InFlight.REVIEW, (
        "sin SHA cuenta para cualquier commit del PR"
    )

    _consume(queue, graph, taken, max_attempts=3, vcs=_HeadVcs(), expected_repo="cqm/emotivoo-v2")

    assert graph.held is InFlight.REVIEW
    assert queue.in_flight("cqm/emotivoo-v2:9:otro:panel") is None, "ya tiene su SHA"


def test_consume_no_resuelve_un_lanzamiento_ya_cancelado() -> None:
    class _Cancel:
        def is_cancelled(self, key: str) -> bool:
            return key.endswith("::panel")

    class _Stop:
        def invoke(self, state: object, config: object = None) -> None:
            del state, config
            raise AssertionError("no debe invocar el grafo")

    vcs = _HeadVcs()
    queue = InMemoryReviewQueue()
    _consume(queue, _Stop(), _launch(), max_attempts=3, vcs=vcs, cancel=_Cancel())
    assert vcs.calls == 0
    assert queue.dequeue() is None


def test_consume_reencola_con_intento_incremental_ante_excepcion() -> None:
    # Un fallo transitorio (twg/Teams) no puede perder el job: se reencola con el
    # contador incrementado para no reintentar infinitamente.
    queue = InMemoryReviewQueue()
    request = ReviewRequest(repo="r", pr_id=1, head_sha="a", pipeline_id="7")
    _consume(queue, _FailingGraph(), request, max_attempts=3)
    retried = queue.dequeue()
    assert retried is not None
    assert retried.attempts == 1
    assert retried.review_key == request.review_key


def test_consume_descarta_el_job_al_agotar_intentos() -> None:
    queue = InMemoryReviewQueue()
    request = ReviewRequest(repo="r", pr_id=1, head_sha="a", pipeline_id="7", attempts=2)
    _consume(queue, _FailingGraph(), request, max_attempts=3)
    assert queue.dequeue() is None, "agotado el tope, el job se descarta"
    dead = queue.dead_letters()
    assert len(dead) == 1, "el job descartado queda en la DLQ, no solo en el log"
    assert dead[0]["review_key"] == request.review_key


def _corrida(request: ReviewRequest) -> tuple[MemoryEvalRunStore, str]:
    store = MemoryEvalRunStore()
    run_id = store.open_run(
        mode="muestra",
        origin="escritorio",
        command="launch",
        config={"name": "publicada"},
        guide_hash="",
        cells=[(request.goldset, "publicada", request.review_key)],
    )
    return store, run_id


def test_la_dlq_generica_cierra_la_celda() -> None:
    request = ReviewRequest(
        repo="goldset/s-reembolso",
        pr_id=1,
        head_sha="a",
        pipeline_id="7",
        attempts=2,
        goldset="s-reembolso",
    )
    store, run_id = _corrida(request)
    request = request.model_copy(update={"eval_run_id": run_id})
    _consume(InMemoryReviewQueue(), _FailingGraph(), request, max_attempts=3, eval_runs=store)
    run = store.get(run_id)
    assert run is not None
    assert run.status == "cerrada"
    assert run.cells[0].report is None
    assert "intentos agotados" in run.cells[0].invalid


def test_cancelar_cierra_la_celda_sin_informe() -> None:
    request = ReviewRequest(
        repo="goldset/s-reembolso",
        pr_id=1,
        head_sha="a",
        pipeline_id="7",
        goldset="s-reembolso",
        cancelled=True,
    )
    store, run_id = _corrida(request)
    request = request.model_copy(update={"eval_run_id": run_id})
    _consume(InMemoryReviewQueue(), _FailingGraph(), request, max_attempts=3, eval_runs=store)
    run = store.get(run_id)
    assert run is not None
    assert run.status == "cerrada"
    assert run.cells[0].invalid == "cancelada"
    assert run.cells[0].report is None


class _SinHilo:
    checkpointer = None


def test_puntuar_al_cerrar_y_no_en_pausa() -> None:
    request = ReviewRequest(
        repo="goldset/s-reembolso",
        pr_id=1,
        head_sha="head",
        pipeline_id="gold-1",
        goldset="s-reembolso",
    )
    store, run_id = _corrida(request)
    request = request.model_copy(update={"eval_run_id": run_id})
    _score_eval(
        store,
        request,
        ReviewOutcome(request=request, paused=True),
        _SinHilo(),
        Settings(),
        None,
    )
    paused = store.get(run_id)
    assert paused is not None
    assert paused.status == "abierta"
    _score_eval(
        store,
        request,
        ReviewOutcome(request=request, paused=False),
        _SinHilo(),
        Settings(),
        None,
    )
    closed = store.get(run_id)
    assert closed is not None
    assert closed.status == "cerrada"
    assert closed.conclusion == "muestra"
    assert closed.cells[0].report is not None


def test_un_ping_fallido_no_deja_el_almacen_en_none(monkeypatch: pytest.MonkeyPatch) -> None:
    request = ReviewRequest(repo="r", pr_id=1, head_sha="a", pipeline_id="7", eval_run_id="ev-1")
    sentinel = object()
    monkeypatch.setattr("agent_review.eval_runs.try_store", lambda *_a, **_k: sentinel)
    assert _eval_store_for(None, request, "postgres://local") is sentinel
    assert _eval_store_for(sentinel, request, "postgres://local") is sentinel
    sin_corrida = ReviewRequest(repo="r", pr_id=1, head_sha="a", pipeline_id="7")
    assert _eval_store_for(None, sin_corrida, "postgres://local") is None


def test_expected_tools_perfil_distinto_del_env_es_intencional(tmp_path: Path) -> None:
    # B4: el perfil manda. Con el `.env` en su valor por defecto, un perfil que
    # declara `expected_tools` no debe quedar tapado por el env.
    profile = tmp_path / "profile.yaml"
    profile.write_text(
        "repo: cqm/emotivoo-v2\nexpected_tools:\n  - phpstan\n  - rector\n", encoding="utf-8"
    )
    settings = Settings(repo_profile=yaml_document(profile))
    assert expected_tools(settings) == ["phpstan", "rector"]


def test_expected_tools_env_explicito_manda_sobre_el_perfil(tmp_path: Path) -> None:
    profile = tmp_path / "profile.yaml"
    profile.write_text("repo: r\nexpected_tools:\n  - phpstan\n", encoding="utf-8")
    settings = Settings(repo_profile=yaml_document(profile), expected_tools="psalm")
    assert expected_tools(settings) == ["psalm"]


def test_expected_tools_api_y_worker_coinciden(tmp_path: Path) -> None:
    # La barrera de la API y la del worker deben ver el mismo conjunto (B4).
    profile = tmp_path / "profile.yaml"
    profile.write_text("repo: r\nexpected_tools:\n  - phpstan\n  - rector\n", encoding="utf-8")
    settings = Settings(repo_profile=yaml_document(profile))
    assert expected_tools(settings) == ["phpstan", "rector"]


def test_heartbeat_refresca_el_fichero_desde_un_hilo(tmp_path: Path) -> None:
    # B7: el latido debe seguir refrescandose mientras el worker esta ocupado en
    # una review larga (B3 es secuencial), no solo entre polls.
    path = tmp_path / "heartbeat"
    start_heartbeat(str(path), interval_s=0.01)
    deadline = time.monotonic() + 2.0
    while not path.exists() and time.monotonic() < deadline:
        time.sleep(0.005)
    assert path.exists(), "el hilo de latido debe crear el fichero sin intervencion del bucle"
    first = path.read_text(encoding="utf-8")
    deadline = time.monotonic() + 2.0
    while path.read_text(encoding="utf-8") == first and time.monotonic() < deadline:
        time.sleep(0.005)
    assert path.read_text(encoding="utf-8") != first, "el latido debe refrescarse periodicamente"


class _CountingReviewer:
    """Persona que cuenta cuantas veces se le llama (para medir re-ejecuciones)."""

    name = "correctness"

    def __init__(self, finding: Finding) -> None:
        self._finding = finding
        self.calls = 0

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
        del repo, pr_id, diff, head_sha
        self.calls += 1
        return ReviewerResult(findings=[self._finding])


def _escalating_finding() -> Finding:
    return Finding(
        id="w1",
        title="Naming",
        severity=Severity.P3,
        file="a.php",
        line=1,
        why_it_matters="Claridad",
        autofix_class=AutofixClass.ADVISORY,
        owner=Owner.HUMAN,
        failure_scenario="escenario de prueba",
        confidence=75,
        evidence=["a.php:1 $x"],
    )


def _hitl_graph(vcs: FakeVcs, reviewer: _CountingReviewer):
    from langgraph.checkpoint.memory import InMemorySaver

    return build_graph(
        vcs=vcs,
        reviewers=[reviewer],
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


def test_worker_reentrega_pausada_no_reejecuta_scope_ni_personas() -> None:
    # §4.3: re-invocar con input mientras esta pausada re-ejecuta scope+personas
    # (fuga de tokens). La reentrega sin decision debe ser no-op.
    reviewer = _CountingReviewer(_escalating_finding())
    graph = _hitl_graph(FakeVcs(), reviewer)
    request = ReviewRequest(repo="cqm/emotivoo-v2", pr_id=9, head_sha="deadbeef")

    first = process_request(graph, request)
    assert first.paused, "las decisiones pendientes deben pausar la review"
    assert reviewer.calls == 1

    second = process_request(graph, request)
    assert second.paused
    assert reviewer.calls == 1, "la reentrega pausada no debe re-ejecutar las personas"


def test_worker_resume_aplica_command_y_publica() -> None:
    reviewer = _CountingReviewer(_escalating_finding())
    vcs = FakeVcs()
    graph = _hitl_graph(vcs, reviewer)
    request = ReviewRequest(repo="cqm/emotivoo-v2", pr_id=9, head_sha="deadbeef")
    process_request(graph, request)
    assert vcs.inlines == [] and vcs.comments == []

    decision = HitlDecision(
        review_key=request.review_key,
        actor="alice",
        items=[FindingDecision(finding_id="w1", outcome=DecisionOutcome.APPROVED)],
    )
    outcome = process_request(graph, request.model_copy(update={"decision": decision}))

    assert not outcome.paused
    assert outcome.human_decisions is not None
    assert len(vcs.inlines) == 1, "tras decidir se publica el inline"
    assert vcs.comments, "y el resumen"
    assert reviewer.calls == 1, "reanudar no vuelve a ejecutar las personas"


def test_worker_doble_decision_es_noop() -> None:
    reviewer = _CountingReviewer(_escalating_finding())
    vcs = FakeVcs()
    graph = _hitl_graph(vcs, reviewer)
    request = ReviewRequest(repo="cqm/emotivoo-v2", pr_id=9, head_sha="deadbeef")
    process_request(graph, request)

    decision = HitlDecision(
        review_key=request.review_key,
        actor="alice",
        items=[FindingDecision(finding_id="w1", outcome=DecisionOutcome.APPROVED)],
    )
    process_request(graph, request.model_copy(update={"decision": decision}))
    published = (len(vcs.inlines), len(vcs.comments))

    repeated = process_request(graph, request.model_copy(update={"decision": decision}))

    assert not repeated.paused
    assert (len(vcs.inlines), len(vcs.comments)) == published, "no se republica"
    assert reviewer.calls == 1


class _RecordingChat:
    def __init__(self) -> None:
        self.pending: list[ApprovalRequest] = []
        self.pending_links: list[str | None] = []
        self.notices: list[str] = []

    def notify(
        self,
        *,
        repo: str,
        pr_id: int,
        review_key: str,
        title: str,
        body: str,
        link: str | None = None,
    ) -> None:
        del repo, pr_id, review_key, body, link
        self.notices.append(title)

    def notify_decision_pending(
        self,
        *,
        repo: str,
        pr_id: int,
        review_key: str,
        approval: ApprovalRequest,
        link: str | None = None,
    ) -> None:
        del repo, pr_id, review_key
        self.pending.append(approval)
        self.pending_links.append(link)


def test_pausa_escribe_el_inbox_y_avisa_sin_publicar() -> None:
    from agent_review.paused_store import InMemoryPausedStore

    reviewer = _CountingReviewer(_escalating_finding())
    vcs = FakeVcs()
    chat = _RecordingChat()
    paused_store = InMemoryPausedStore()
    graph = _hitl_graph(vcs, reviewer)
    request = ReviewRequest(repo="cqm/emotivoo-v2", pr_id=9, head_sha="deadbeef")

    outcome = process_request(graph, request, paused=paused_store, chat=chat)

    assert outcome.paused
    assert vcs.inlines == [] and vcs.comments == [], "la pausa no publica los hallazgos"
    recorded = paused_store.get(request.review_key)
    assert recorded is not None and recorded.approval.pending[0].finding_id == "w1"
    # El aviso lleva la `ApprovalRequest` estructurada (C12), no un texto.
    assert len(chat.pending) == 1
    approval = chat.pending[0]
    assert approval.review_key == request.review_key
    assert [item.finding_id for item in approval.pending] == ["w1"]
    assert approval.command_hint.strip()


def test_la_pausa_deja_el_aviso_en_la_outbox_sin_red() -> None:
    """T1: el egress es una outbox, no una llamada HTTP.

    El worker deja un `ChatNotice` de pausa observable en la cola (sin HTTP ni
    SDK); el bot lo consumira despues. Es el aviso de pausa con la carga
    **estructurada** (C12) el que viaja.
    """
    from agent_review.chat_outbox import InMemoryChatOutbox, OutboxChatAdapter
    from agent_review.paused_store import InMemoryPausedStore

    outbox = InMemoryChatOutbox()
    review_key = ReviewRequest(repo="cqm/emotivoo-v2", pr_id=9, head_sha="deadbeef").review_key
    graph = _hitl_graph(FakeVcs(), _CountingReviewer(_escalating_finding()))

    outcome = process_request(
        graph,
        ReviewRequest(repo="cqm/emotivoo-v2", pr_id=9, head_sha="deadbeef"),
        paused=InMemoryPausedStore(),
        chat=OutboxChatAdapter(outbox=outbox),
    )

    assert outcome.paused
    notice = outbox.dequeue()
    assert notice is not None
    assert notice.kind == "pause"
    assert notice.review_key == review_key
    assert notice.repo == "cqm/emotivoo-v2" and notice.pr_id == 9
    assert notice.approval is not None
    assert [item.finding_id for item in notice.approval.pending] == ["w1"]
    assert len(outbox) == 0


def test_el_aviso_de_pausa_lleva_enlace_al_codigo_del_hallazgo() -> None:
    """T2: el canal pinta el enlace; quien conoce el permalink es el worker."""
    from agent_review.chat_outbox import InMemoryChatOutbox, OutboxChatAdapter
    from agent_review.paused_store import InMemoryPausedStore

    class VcsConPermalink(FakeVcs):
        def file_url(self, repo: str, path: str, *, ref: str, line: int) -> str | None:
            return f"https://bb/{repo}/src/{ref}/{path}#lines-{line}"

    outbox = InMemoryChatOutbox()
    request = ReviewRequest(repo="cqm/emotivoo-v2", pr_id=9, head_sha="deadbeef")
    graph = _hitl_graph(VcsConPermalink(), _CountingReviewer(_escalating_finding()))

    process_request(
        graph,
        request,
        paused=InMemoryPausedStore(),
        chat=OutboxChatAdapter(outbox=outbox),
        vcs=VcsConPermalink(),
    )

    notice = outbox.dequeue()
    assert notice is not None
    item = notice.approval.pending[0]
    assert item.code_url == f"https://bb/{request.repo}/src/deadbeef/{item.file}#lines-{item.line}"
    # El contexto del hallazgo viaja tambien para poder explicar el problema.
    assert item.why_it_matters


def test_un_vcs_sin_permalink_no_rompe_el_aviso() -> None:
    """Un doble de test (o un host sin URL web) deja el pendiente sin enlace."""
    from agent_review.chat_outbox import InMemoryChatOutbox, OutboxChatAdapter
    from agent_review.paused_store import InMemoryPausedStore

    outbox = InMemoryChatOutbox()
    graph = _hitl_graph(FakeVcs(), _CountingReviewer(_escalating_finding()))

    process_request(
        graph,
        ReviewRequest(repo="cqm/emotivoo-v2", pr_id=9, head_sha="deadbeef"),
        paused=InMemoryPausedStore(),
        chat=OutboxChatAdapter(outbox=outbox),
    )

    notice = outbox.dequeue()
    assert notice is not None and notice.approval is not None
    assert notice.approval.pending[0].code_url is None


def test_una_outbox_caida_no_tumba_la_pausa() -> None:
    """El respaldo real es el CLI (C9): un fallo del canal no rompe el worker."""
    import redis

    from agent_review.chat_outbox import OutboxChatAdapter, RedisChatOutbox
    from agent_review.paused_store import InMemoryPausedStore

    outbox = RedisChatOutbox(url="redis://localhost:6379/0")

    def _boom(*_args: object, **_kwargs: object) -> None:
        raise redis.exceptions.ConnectionError("redis caido")

    outbox._client.rpush = _boom  # type: ignore[method-assign]
    paused_store = InMemoryPausedStore()
    request = ReviewRequest(repo="cqm/emotivoo-v2", pr_id=9, head_sha="deadbeef")
    graph = _hitl_graph(FakeVcs(), _CountingReviewer(_escalating_finding()))

    outcome = process_request(
        graph, request, paused=paused_store, chat=OutboxChatAdapter(outbox=outbox)
    )

    assert outcome.paused
    assert paused_store.get(request.review_key) is not None, "la pausa queda registrada igual"


class _RaisingChat:
    """`ChatPort` cuyo aviso de pausa falla con la excepcion dada."""

    def __init__(self, exc: Exception) -> None:
        self._exc = exc

    def notify(self, **_kwargs: object) -> None:
        return None

    def notify_decision_pending(self, **_kwargs: object) -> None:
        raise self._exc


def test_un_fallo_permanente_del_aviso_de_pausa_no_tumba_la_pausa() -> None:
    from agent_review.paused_store import InMemoryPausedStore

    paused_store = InMemoryPausedStore()
    request = ReviewRequest(repo="cqm/emotivoo-v2", pr_id=9, head_sha="deadbeef")
    graph = _hitl_graph(FakeVcs(), _CountingReviewer(_escalating_finding()))

    outcome = process_request(
        graph, request, paused=paused_store, chat=_RaisingChat(ValueError("payload"))
    )

    assert outcome.paused
    assert paused_store.get(request.review_key) is not None


def test_un_fallo_transitorio_del_aviso_de_pausa_reintenta_el_job() -> None:
    from agent_review.errors import TransientError
    from agent_review.paused_store import InMemoryPausedStore

    paused_store = InMemoryPausedStore()
    request = ReviewRequest(repo="cqm/emotivoo-v2", pr_id=9, head_sha="deadbeef")
    graph = _hitl_graph(FakeVcs(), _CountingReviewer(_escalating_finding()))

    with pytest.raises(TransientError):
        process_request(
            graph, request, paused=paused_store, chat=_RaisingChat(TransientError("canal"))
        )

    assert paused_store.get(request.review_key) is not None, "la pausa se registro antes"


def test_sin_teams_no_hay_canal() -> None:
    from agent_review.worker.main import build_chat

    assert build_chat(Settings(teams_enabled=False)) is None


@pytest.mark.parametrize("redis_up", [True, False])
def test_con_teams_la_outbox_es_la_de_redis_aunque_redis_este_caido(
    monkeypatch: pytest.MonkeyPatch, redis_up: bool
) -> None:
    """Una outbox en memoria perderia todos los avisos hasta reiniciar el worker."""
    from agent_review.chat_outbox import OutboxChatAdapter, RedisChatOutbox
    from agent_review.worker.main import build_chat

    monkeypatch.setattr(RedisChatOutbox, "available", lambda self: redis_up)

    chat = build_chat(Settings(teams_enabled=True, redis_url="redis://localhost:6399/0"))

    assert isinstance(chat, OutboxChatAdapter)
    assert isinstance(chat._outbox, RedisChatOutbox)


def test_resume_borra_la_pausa_del_inbox() -> None:
    from agent_review.paused_store import InMemoryPausedStore

    reviewer = _CountingReviewer(_escalating_finding())
    paused_store = InMemoryPausedStore()
    graph = _hitl_graph(FakeVcs(), reviewer)
    request = ReviewRequest(repo="cqm/emotivoo-v2", pr_id=9, head_sha="deadbeef")
    process_request(graph, request, paused=paused_store)
    assert paused_store.get(request.review_key) is not None

    decision = HitlDecision(
        review_key=request.review_key,
        actor="alice",
        items=[FindingDecision(finding_id="w1", outcome=DecisionOutcome.APPROVED)],
    )
    process_request(graph, request.model_copy(update={"decision": decision}), paused=paused_store)

    assert paused_store.get(request.review_key) is None, "al decidir, el inbox se limpia"


def test_aviso_de_pausa_sin_marca_de_dedupe() -> None:
    # Si el aviso llevara el token de dedupe, el `publish` tras decidir lo leeria
    # como review ya publicada y no publicaria nada (spec §4.5).
    reviewer = _CountingReviewer(_escalating_finding())
    vcs = FakeVcs()
    graph = _hitl_graph(vcs, reviewer)
    request = ReviewRequest(repo="cqm/emotivoo-v2", pr_id=9, head_sha="deadbeef")
    process_request(graph, request)

    config = {"configurable": {"thread_id": request.thread_id}}
    approval = graph_build_approval(graph.get_state(config).values)
    assert approval is not None
    assert approval.pause_kind is None
    notice = render_pause_notice(approval)
    assert request.dedupe_token not in notice
    assert ":ok" not in notice and ":partial" not in notice


def test_sweep_expired_reencola_sin_decision() -> None:
    from datetime import UTC, datetime, timedelta

    from agent_review.domain.models import ApprovalRequest, FindingAction, PendingDecision, Severity
    from agent_review.paused_store import InMemoryPausedStore

    paused = InMemoryPausedStore(ttl_s=60.0)
    queue = InMemoryReviewQueue()
    request = ReviewRequest(repo="cqm/emotivoo-v2", pr_id=9, head_sha="deadbeef")
    approval = ApprovalRequest(
        review_key=request.review_key,
        repo=request.repo,
        pr_id=request.pr_id,
        head_sha=request.head_sha,
        pending=[
            PendingDecision(
                finding_id="w1",
                proposed_action=FindingAction.ESCALATE,
                reason="Tema protegido",
                matched_rule="default",
                policy_version="1",
                title="T",
                file="a.php",
                line=1,
                severity=Severity.P1,
            )
        ],
    )
    paused.pause(request, approval)

    # Recien creada: nada que expirar.
    assert sweep_expired(paused, queue) == []
    assert len(queue) == 0

    future = datetime.now(UTC) + timedelta(seconds=120)
    enqueued = sweep_expired(paused, queue, now=future)

    assert [r.review_key for r in enqueued] == [request.review_key]
    job = queue.dequeue()
    assert job is not None and job.decision is not None
    assert job.decision.actor == "system:ttl"
    assert job.decision.items[0].outcome is DecisionOutcome.EXPIRED
    assert paused.get(request.review_key) is not None, "el sweep no borra; lo limpia el resume"


def test_sweep_expired_en_publicacion_es_dropped() -> None:
    from datetime import UTC, datetime, timedelta

    from agent_review.domain.models import ApprovalRequest, FindingAction, PendingDecision, Severity
    from agent_review.paused_store import InMemoryPausedStore

    paused = InMemoryPausedStore(ttl_s=60.0)
    queue = InMemoryReviewQueue()
    request = ReviewRequest(repo="cqm/emotivoo-v2", pr_id=9, head_sha="deadbeef")
    approval = ApprovalRequest(
        review_key=request.review_key,
        repo=request.repo,
        pr_id=request.pr_id,
        head_sha=request.head_sha,
        pause_kind="publication",
        pending=[
            PendingDecision(
                finding_id="w1",
                proposed_action=FindingAction.PUBLISH,
                reason="publicar",
                matched_rule="claude",
                policy_version="1",
                title="T",
                file="a.php",
                line=1,
                severity=Severity.P1,
            )
        ],
    )
    paused.pause(request, approval)
    future = datetime.now(UTC) + timedelta(seconds=120)
    sweep_expired(paused, queue, now=future)
    job = queue.dequeue()
    assert job is not None and job.decision is not None
    assert job.decision.items[0].outcome is DecisionOutcome.DROPPED


# ---------------------------------------------------------------------------
# Fase 3-E7 (F17): worker kind-aware. La pausa de fix encola la wave y reanuda
# con el `FixResolutions`; nunca pasa por el HITL.
# ---------------------------------------------------------------------------


def _approve(finding_id: str) -> HitlDecision:
    return HitlDecision(
        review_key=ReviewRequest(repo="cqm/emotivoo-v2", pr_id=9, head_sha="deadbeef").review_key,
        actor="alice",
        items=[FindingDecision(finding_id=finding_id, outcome=DecisionOutcome.APPROVED)],
    )


class _FixVcs(FakeVcs):
    """VCS con `a.php:1` en el diff y su contenido, para que el parche valide."""

    def get_diff(self, repo: str, pr_id: int) -> str:
        del repo, pr_id
        return (
            "diff --git a/a.php b/a.php\n"
            "--- a/a.php\n"
            "+++ b/a.php\n"
            "@@ -1,1 +1,1 @@\n"
            "-$x = 0;\n"
            "+$x = 1;\n"
        )

    def get_file(self, repo: str, path: str, *, ref: str) -> str:
        del repo, path, ref
        return "$x = 0;\n"


def _fix_graph(vcs: FakeVcs):
    """Grafo con un hallazgo aprobable que pide fix y un fixer que propone parche."""
    from langgraph.checkpoint.memory import InMemorySaver

    from agent_review.fix.delivery import DiffFormatter
    from agent_review.fix.patch import build_patch

    class _Fixer:
        def propose(
            self,
            finding: Finding,
            *,
            source: str,
            previous,
            review_key: str = "",
        ) -> object:
            return build_patch(
                finding, source=source, start_line=1, end_line=1, replacement="+use X;"
            )

    finding = _escalating_finding().model_copy(
        update={"autofix_class": AutofixClass.GATED_AUTO, "severity": Severity.P2}
    )
    reviewer = _CountingReviewer(finding)
    return build_graph(
        vcs=vcs,
        reviewers=[reviewer],
        policy=PolicyEngine(
            {
                "version": 1,
                "default_action": "report",
                "guards": {"max_fixes_per_pr": 3, "max_fix_attempts": 2, "max_fix_lines": 30},
                "rules": [
                    {
                        "when": {"autofix_class": "gated_auto", "severity": ["P1", "P2"]},
                        "action": "fix_with_approval",
                        "reason": "fix seguro",
                    }
                ],
            },
            max_autonomy="fix_with_approval",
        ),
        fixer=_Fixer(),
        delivery=DiffFormatter(),
        fix_recipes=["typecheck"],
    ).compile(checkpointer=InMemorySaver())


def test_pausa_de_fix_registra_inbox_y_encola_la_wave() -> None:
    from agent_review.domain.paused import PauseKind
    from agent_review.paused_store import InMemoryPausedStore
    from agent_review.queue import InMemoryFixQueue

    vcs = _FixVcs()
    graph = _fix_graph(vcs)
    store = InMemoryPausedStore()
    fix_queue = InMemoryFixQueue()
    request = ReviewRequest(repo="cqm/emotivoo-v2", pr_id=9, head_sha="deadbeef")

    # 1) Sin decision: pausa humana (aun no hay wave).
    assert process_request(graph, request, paused=store, fix_queue=fix_queue).paused
    assert len(fix_queue) == 0
    assert store.get(request.review_key).kind is PauseKind.HUMAN

    # 2) Con aprobacion: el fix se despacha, se publica el resultado y pausa de fix.
    outcome = process_request(
        graph,
        request.model_copy(update={"decision": _approve("w1")}),
        paused=store,
        fix_queue=fix_queue,
    )

    assert outcome.paused, "ahora la review espera la wave (pausa de fix)"
    recorded = store.get(request.review_key)
    assert recorded is not None
    assert recorded.kind is PauseKind.FIX
    assert recorded.fix_request.jobs[0].finding_id == "w1"
    wave = fix_queue.dequeue()
    assert wave is not None and wave.review_key == request.review_key
    assert wave.wave.jobs[0].run_key.endswith(":w1:1")


def test_reentrega_pausada_de_fix_no_reejecuta_scope_ni_personas() -> None:
    from agent_review.paused_store import InMemoryPausedStore
    from agent_review.queue import InMemoryFixQueue

    graph = _fix_graph(_FixVcs())
    store = InMemoryPausedStore()
    fix_queue = InMemoryFixQueue()
    request = ReviewRequest(repo="cqm/emotivoo-v2", pr_id=9, head_sha="deadbeef")
    process_request(graph, request, paused=store, fix_queue=fix_queue)
    process_request(
        graph,
        request.model_copy(update={"decision": _approve("w1")}),
        paused=store,
        fix_queue=fix_queue,
    )
    assert len(fix_queue) == 1

    # Reentrega sin `fix_resolution`: no-op, no re-ejecuta ni re-encola.
    again = process_request(graph, request, paused=store, fix_queue=fix_queue)
    assert again.paused
    assert len(fix_queue) == 1, "la wave no se duplica"


def test_resume_de_fix_aplica_la_wave_y_publica_el_seguimiento() -> None:
    from agent_review.domain.models import CommandResult, FixResolution, FixResolutions
    from agent_review.paused_store import InMemoryPausedStore
    from agent_review.queue import InMemoryFixQueue

    vcs = _FixVcs()
    graph = _fix_graph(vcs)
    store = InMemoryPausedStore()
    fix_queue = InMemoryFixQueue()
    request = ReviewRequest(repo="cqm/emotivoo-v2", pr_id=9, head_sha="deadbeef")
    process_request(graph, request, paused=store, fix_queue=fix_queue)
    process_request(
        graph,
        request.model_copy(update={"decision": _approve("w1")}),
        paused=store,
        fix_queue=fix_queue,
    )
    followups_before = [c for c in vcs.comments if ":fix -->" in c]
    assert followups_before == []

    resolution = FixResolutions(
        items=[
            FixResolution(
                run_key=f"{request.review_key}:w1:1",
                outcome="passed",
                checks=[
                    CommandResult(recipe="typecheck", argv=["make"], exit_code=0, duration_s=1.0)
                ],
                image_digest="sha256:abc",
            )
        ]
    )
    outcome = process_request(
        graph,
        request.model_copy(update={"fix_resolution": resolution}),
        paused=store,
        fix_queue=fix_queue,
    )

    assert not outcome.paused
    assert outcome.fixes["w1"].status.value == "verified"
    followups = [c for c in vcs.comments if ":fix -->" in c]
    assert len(followups) == 1, "el seguimiento se publica una sola vez"
    assert store.get(request.review_key) is None, "el inbox se limpia al resolver"


def test_reconcile_repone_pausa_de_fix_y_reencola_la_wave() -> None:
    from agent_review.paused_store import InMemoryPausedStore
    from agent_review.queue import InMemoryFixQueue
    from agent_review.worker.main import reconcile_paused

    graph = _fix_graph(_FixVcs())
    # Pausa de fix sin inbox: el registro se "perdio" (worker caido tras el checkpoint).
    request = ReviewRequest(repo="cqm/emotivoo-v2", pr_id=9, head_sha="deadbeef")
    process_request(graph, request)
    process_request(graph, request.model_copy(update={"decision": _approve("w1")}))
    store = InMemoryPausedStore()
    fix_queue = InMemoryFixQueue()

    restored = reconcile_paused(graph, store, fix_queue=fix_queue)

    assert restored == [request.thread_id]
    assert store.get(request.review_key) is not None
    assert len(fix_queue) == 1, "reponer la pausa de fix re-encola la wave"
    assert reconcile_paused(graph, store, fix_queue=fix_queue) == [], "idempotente"
    assert len(fix_queue) == 1, "no se re-encola dos veces"
    assert store.get(request.review_key).kind.value == "fix"


def test_sweep_expired_no_toca_las_pausas_de_fix() -> None:
    from datetime import UTC, datetime, timedelta

    from agent_review.domain.models import FixWaitRequest
    from agent_review.paused_store import InMemoryPausedStore

    paused = InMemoryPausedStore(ttl_s=60.0)
    queue = InMemoryReviewQueue()
    request = ReviewRequest(repo="cqm/emotivoo-v2", pr_id=9, head_sha="deadbeef")
    from agent_review.domain.paused import PauseKind

    paused.pause(
        request,
        FixWaitRequest(review_key=request.review_key, repo=request.repo, pr_id=9, head_sha="x"),
        kind=PauseKind.FIX,
    )

    future = datetime.now(UTC) + timedelta(seconds=120)
    assert sweep_expired(paused, queue, now=future) == []
    assert len(queue) == 0, "una pausa de fix no se reanuda como 'sin decision'"


# ---------------------------------------------------------------------------
# Fase 3-E7 (F20): idempotencia y durabilidad del handoff.
# ---------------------------------------------------------------------------


def _paused_fix_setup():
    from agent_review.paused_store import InMemoryPausedStore
    from agent_review.queue import InMemoryFixQueue

    vcs = _FixVcs()
    graph = _fix_graph(vcs)
    store = InMemoryPausedStore()
    fix_queue = InMemoryFixQueue()
    request = ReviewRequest(repo="cqm/emotivoo-v2", pr_id=9, head_sha="deadbeef")
    process_request(graph, request, paused=store, fix_queue=fix_queue)
    process_request(
        graph,
        request.model_copy(update={"decision": _approve("w1")}),
        paused=store,
        fix_queue=fix_queue,
    )
    return graph, vcs, store, fix_queue, request


def test_resume_de_fix_con_run_key_ajeno_es_noop() -> None:
    """R2: una resolucion que el hilo no espera no se aplica."""
    from agent_review.domain.models import CommandResult, FixResolution, FixResolutions

    graph, vcs, store, fix_queue, request = _paused_fix_setup()
    stale = FixResolutions(
        items=[
            FixResolution(
                run_key=f"{request.review_key}:w9:1",  # de otra wave
                outcome="passed",
                checks=[CommandResult(recipe="t", argv=["x"], exit_code=0, duration_s=1.0)],
            )
        ]
    )

    outcome = process_request(
        graph,
        request.model_copy(update={"fix_resolution": stale}),
        paused=store,
        fix_queue=fix_queue,
    )

    assert outcome.paused, "no-op: el hilo sigue esperando su wave"
    assert store.get(request.review_key) is not None
    assert [c for c in vcs.comments if ":fix -->" in c] == []


def test_sweep_fix_expired_reanuda_como_no_verificable() -> None:
    from datetime import UTC, datetime, timedelta

    from agent_review.worker.main import sweep_fix_expired

    _, _, store, _, request = _paused_fix_setup()
    queue = InMemoryReviewQueue()
    # La pausa de fix usa `FIX_VERIFY_TTL_S`: se acorta para el test.
    current = store.get(request.review_key)
    assert current is not None
    current.ttl_s = 60.0

    assert sweep_fix_expired(store, queue) == []

    future = datetime.now(UTC) + timedelta(seconds=120)
    enqueued = sweep_fix_expired(store, queue, now=future)

    assert [r.review_key for r in enqueued] == [request.review_key]
    job = queue.dequeue()
    assert job is not None and job.fix_resolution is not None
    assert job.fix_resolution.items[0].outcome == "error"
    assert job.fix_resolution.items[0].run_key.endswith(":w1:1")
    assert store.get(request.review_key) is not None, "el sweep no borra; lo limpia el resume"


def test_sweep_fix_expired_es_idempotente() -> None:
    from datetime import UTC, datetime, timedelta

    from agent_review.worker.main import sweep_fix_expired

    _, _, store, _, request = _paused_fix_setup()
    queue = InMemoryReviewQueue()
    current = store.get(request.review_key)
    assert current is not None
    current.ttl_s = 60.0
    future = datetime.now(UTC) + timedelta(seconds=120)

    first = sweep_fix_expired(store, queue, now=future)
    second = sweep_fix_expired(store, queue, now=future)

    assert len(first) == 1
    assert second == [], "ya encolada; no se duplica el barrido"


def test_el_montaje_por_review_lleva_la_foto_publicada_al_grafo() -> None:
    """La costura que hace que lo publicado llegue a una review (027 W1)."""
    from agent_review.config_store import MemoryConfigStore
    from agent_review.worker.main import _review_runtime

    store = MemoryConfigStore()
    store.publish(expected=0, overrides={"llm_max_findings": 2}, actor="ana")
    request = ReviewRequest(repo="cqm/emotivoo-v2", pr_id=9, head_sha="deadbeef")

    mounted = _review_runtime(
        Settings(_env_file=None),
        store,
        None,
        request,
        vcs=FakeVcs(),
        chat=None,
        progress=None,
        registry=None,
        cancellation=None,
        budget_client=None,
    )

    assert mounted.dial_snapshot["revision"] == 1
    assert mounted.dial_snapshot["overrides"] == {"llm_max_findings": 2}
    assert mounted.dial_snapshot["engine"] == "llm"
    assert mounted.engine == "llm"
    assert mounted.cli_model is None
    assert mounted.ceilings == (None, None)
    assert mounted.graph is not None


def test_el_montaje_de_claude_manda_el_techo_y_el_modelo_y_sella_la_foto() -> None:
    """036 D2: el grafo claude también escribe su foto, para reanudar con su motor."""
    from agent_review.config_store import MemoryConfigStore
    from agent_review.worker.main import _review_runtime

    store = MemoryConfigStore()
    store.publish(
        expected=0,
        overrides={"claude_max_turns": 400, "claude_timeout_s": 7200},
        actor="ana",
    )
    request = ReviewRequest(repo="cqm/emotivoo-v2", pr_id=9, head_sha="deadbeef")

    mounted = _review_runtime(
        Settings(_env_file=None, review_engine="claude", claude_model="claude", database_url=""),
        store,
        None,
        request,
        vcs=FakeVcs(),
        chat=None,
        progress=None,
        registry=None,
        cancellation=None,
        budget_client=None,
    )

    assert mounted.dial_snapshot["engine"] == "claude"
    assert mounted.dial_snapshot["models"] == {"cli": "claude"}
    assert mounted.engine == "claude"
    assert mounted.cli_model == "claude"
    assert mounted.ceilings == (400, 7200.0)


class _SaverRoto:
    """Checkpointer que no contesta: `prepare_review` falla al leer el hilo."""

    def get_tuple(self, config: object) -> object:
        del config
        raise ConnectionError("postgres caido")


def _mount(queue: InMemoryReviewQueue, request: ReviewRequest) -> object:
    from agent_review.config_store import MemoryConfigStore

    return _mount_or_requeue(
        Settings(_env_file=None, database_url=""),
        MemoryConfigStore(),
        _SaverRoto(),
        queue,
        request,
        vcs=FakeVcs(),
        chat=None,
        progress=None,
        registry=None,
        cancellation=None,
        budget_client=None,
    )


def test_un_fallo_al_montar_la_review_reencola_en_vez_de_tumbar_el_bucle() -> None:
    """El job ya salio de la cola: montar mal no puede perderlo (027 F2).

    `_mount_or_requeue` es el paso que usa `run_forever`: devuelve `None` y el
    bucle sigue con el siguiente job, sin propagar la excepcion.
    """
    queue = InMemoryReviewQueue()
    request = ReviewRequest(repo="r", pr_id=1, head_sha="a")

    assert _mount(queue, request) is None

    retried = queue.dequeue()
    assert retried is not None, "un fallo al montar no puede perder el job"
    assert retried.attempts == 1


def test_reanudar_una_pausa_escribe_el_tramo_nuevo_en_la_foto() -> None:
    """040 D3: la decisión reanuda con la foto nueva en el mismo `Command`."""
    reviewer = _CountingReviewer(_escalating_finding())
    vcs = FakeVcs()
    graph = _hitl_graph(vcs, reviewer)
    request = ReviewRequest(repo="cqm/emotivoo-v2", pr_id=9, head_sha="deadbeef")
    first = {
        "revision": 1,
        "overrides": {},
        "engine": "llm",
        "models": {"correctness": "modelo-a"},
        "segments": [{"revision": 1, "at": "2026-12-05T09:00:00+00:00"}],
    }
    assert process_request(graph, request, dial_snapshot=first).paused
    second = {
        **first,
        "revision": 2,
        "segments": [*first["segments"], {"revision": 2, "at": "2026-12-05T10:00:00+00:00"}],
    }
    decision = HitlDecision(
        review_key=request.review_key,
        actor="alice",
        items=[FindingDecision(finding_id="w1", outcome=DecisionOutcome.APPROVED)],
    )

    outcome = process_request(
        graph, request.model_copy(update={"decision": decision}), dial_snapshot=second
    )

    assert not outcome.paused
    assert len(vcs.inlines) == 1, "la foto nueva no estorba a la reanudación"
    config = {"configurable": {"thread_id": request.thread_id}}
    stored = graph.get_state(config).values["dial_snapshot"]
    assert [segment["revision"] for segment in stored["segments"]] == [1, 2]
    assert stored["revision"] == 2


def test_continuar_un_hilo_a_medias_escribe_la_foto_nueva() -> None:
    """040 D3: sin `repin_dials`, todo hilo que se continúa recibe el tramo nuevo."""
    from types import SimpleNamespace

    class _Graph:
        checkpointer = object()

        def __init__(self) -> None:
            self.updates: list[object] = []

        def get_state(self, config: object) -> object:
            del config
            return SimpleNamespace(values={"findings": []}, next=("reviewer",), interrupts=())

        def update_state(self, config: object, values: object) -> None:
            del config
            self.updates.append(values)

        def invoke(self, state: object, config: object = None) -> object:
            del config
            assert state is None
            raise RuntimeError("basta")

    graph = _Graph()
    snapshot = {"revision": 2, "overrides": {}, "segments": [{"revision": 2, "at": None}]}
    request = ReviewRequest(repo="r", pr_id=1, head_sha="a")
    with pytest.raises(RuntimeError, match="basta"):
        process_request(graph, request, dial_snapshot=snapshot)  # type: ignore[arg-type]
    assert graph.updates == [{"dial_snapshot": snapshot}]


def test_un_job_viejo_con_repin_dials_se_monta_igual() -> None:
    """040 D3 retira `repin_dials`: un job que aún lo trae se valida y lo pierde."""
    queue = InMemoryReviewQueue()
    request = ReviewRequest.model_validate(
        {"repo": "r", "pr_id": 1, "head_sha": "a", "repin_dials": True}
    )

    assert _mount(queue, request) is None

    retried = queue.dequeue()
    assert retried is not None
    assert "repin_dials" not in retried.model_dump()


def test_una_review_incompleta_se_vuelve_a_ejecutar() -> None:
    from langgraph.checkpoint.memory import InMemorySaver

    from agent_review.domain.models import ToolingSourceStatus
    from agent_review.graph.build import build_graph

    class _UnaVezIncompleta:
        name = "standards"
        calls = 0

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
            self.calls += 1
            status = ToolingSourceStatus.MISSING if self.calls == 1 else None
            return ReviewerResult(findings=[], tooling_status=status)

    reviewer = _UnaVezIncompleta()
    graph = build_graph(
        vcs=FakeVcs(),
        reviewers=[reviewer],
        policy=PolicyEngine.from_file("tests/fixtures/autonomy.yaml"),
    ).compile(checkpointer=InMemorySaver())
    request = ReviewRequest(repo="r", pr_id=1, head_sha="abc", pipeline_id="panel")

    first = process_request(graph, request)
    second = process_request(graph, request)
    third = process_request(graph, request)

    assert first.complete is False
    assert reviewer.calls == 2
    assert second.complete is True
    assert third.complete is True
    assert reviewer.calls == 2


class _FlakyQueue:
    def __init__(self) -> None:
        self.requests: list[ReviewRequest] = []
        self.failures_left = 1

    def enqueue(self, request: ReviewRequest) -> None:
        if self.failures_left:
            self.failures_left -= 1
            raise RuntimeError("cola caida")
        self.requests.append(request)


def _expired_pending() -> tuple[InMemoryPendingStore, ReviewRequest]:
    pending = InMemoryPendingStore(expected_tools=["phpstan", "php-cs-fixer"])
    request = ReviewRequest(repo="cqm/emotivoo-v2", pr_id=5, head_sha="abc", pipeline_id="7")
    pending.observe(request, "phpstan", "{}", ttl_ready_s=0)
    return pending, request


def test_enqueue_que_falla_no_degrada_y_el_siguiente_barrido_la_ve() -> None:
    pending, request = _expired_pending()
    queue = _FlakyQueue()
    claims = InMemoryIdempotencyStore()
    settings = Settings(redis_url="")

    with pytest.raises(RuntimeError, match="cola caida"):
        sweep_pending(settings, queue, pending=pending, claims=claims)

    saved = pending.get(request.idempotency_key)
    assert saved is not None
    assert saved.status is PendingStatus.PENDING
    assert saved.degraded_enqueued_at is None
    assert queue.requests == []
    # El claim se libera: el reintento puede volver a tomarlo.
    claim_key = request.model_copy(update={"degraded": True}).thread_id
    assert claims.claim(claim_key) is True
    claims.release(claim_key)

    again = sweep_pending(settings, queue, pending=pending, claims=claims)
    assert [item.degraded for item in again] == [True]
    saved = pending.get(request.idempotency_key)
    assert saved is not None and saved.status is PendingStatus.DEGRADED
    assert saved.degraded_enqueued_at is not None


def test_degradada_antigua_se_encola_una_sola_vez() -> None:
    pending, request = _expired_pending()
    saved = pending.get(request.idempotency_key)
    assert saved is not None
    saved.status = PendingStatus.DEGRADED
    queue = InMemoryReviewQueue()
    settings = Settings(redis_url="")

    first = sweep_pending(settings, queue, pending=pending)
    second = sweep_pending(settings, queue, pending=pending)

    assert len(first) == 1 and first[0].degraded
    assert second == []
    assert len(queue) == 1


def test_un_claim_previo_no_duplica_la_review() -> None:
    pending, request = _expired_pending()
    claims = InMemoryIdempotencyStore()
    claim_key = request.model_copy(update={"degraded": True}).thread_id
    assert claims.claim(claim_key) is True
    queue = InMemoryReviewQueue()

    enqueued = sweep_pending(Settings(redis_url=""), queue, pending=pending, claims=claims)

    assert enqueued == []
    assert len(queue) == 0
    saved = pending.get(request.idempotency_key)
    assert saved is not None and saved.status is PendingStatus.DEGRADED
    assert saved.degraded_enqueued_at is not None


def test_build_pending_con_redis_no_cae_a_memoria(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(RedisPendingStore, "available", lambda self: False)
    store = build_pending(Settings(redis_url="redis://localhost:6379/0"))
    assert isinstance(store, RedisPendingStore)


def test_build_pending_sin_redis_es_memoria_nueva() -> None:
    first = build_pending(Settings(redis_url=""))
    second = build_pending(Settings(redis_url=""))
    assert isinstance(first, InMemoryPendingStore)
    assert isinstance(second, InMemoryPendingStore)
    assert first is not second


class _StopLoop(Exception):
    pass


class _FlightQueue(InMemoryReviewQueue):
    def __init__(self, request: ReviewRequest, *, fail: str = "") -> None:
        super().__init__()
        self._request = request
        self._served = False
        self.acks = 0
        self.fail = fail

    def __bool__(self) -> bool:
        # `run_forever` hace `queue or build_queue`: una cola vacía es falsy.
        return True

    def dequeue(self, *, timeout_s: float = 5.0) -> ReviewRequest | None:
        del timeout_s
        if not self._served:
            self._served = True
            return self._request
        raise _StopLoop

    def ack(self) -> None:
        self.acks += 1

    def enqueue(self, request: ReviewRequest) -> None:
        if self.fail == "enqueue":
            raise RuntimeError("enqueue")
        super().enqueue(request)

    def dead_letter(self, request: ReviewRequest, *, reason: str, error: str = "") -> None:
        if self.fail == "dlq":
            raise RuntimeError("dlq")
        super().dead_letter(request, reason=reason, error=error)

    def park(self, request: ReviewRequest, *, reason: str) -> None:
        if self.fail == "park":
            raise RuntimeError("park")
        super().park(request, reason=reason)


class _Runner:
    def __init__(self, *, up: bool, blocker: str | None = None) -> None:
        self._up = up
        self._blocker = blocker

    def healthy(self) -> bool:
        return self._up

    def blocker(self, model: str | None = None) -> str | None:
        del model
        return self._blocker


def _run_until_stop(
    monkeypatch: pytest.MonkeyPatch,
    queue: _FlightQueue,
    *,
    runner: _Runner,
    tmp_path: Path,
) -> None:
    worker_main = importlib.import_module("agent_review.worker.main")
    monkeypatch.setattr(worker_main, "start_heartbeat", lambda *args, **kwargs: None)
    monkeypatch.setattr(worker_main, "build_claude_runner", lambda settings: runner)
    settings = Settings(
        redis_url="",
        review_engine="claude",
        claude_artifact_root=str(tmp_path),
    )
    with pytest.raises(_StopLoop):
        run_forever(
            settings=settings,
            queue=queue,
            graph=object(),  # type: ignore[arg-type]
            pending=InMemoryPendingStore(),
            paused=InMemoryPausedStore(),
            fix_queue=InMemoryFixQueue(),
            poll_s=0.01,
        )


def test_ack_no_corre_si_la_dlq_falla(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    request = ReviewRequest(repo="cqm/emotivoo-v2", pr_id=5, head_sha="abc")
    queue = _FlightQueue(request, fail="dlq")
    _run_until_stop(monkeypatch, queue, runner=_Runner(up=False), tmp_path=tmp_path)
    assert queue.acks == 0


def test_ack_no_corre_si_park_falla(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    request = ReviewRequest(repo="cqm/emotivoo-v2", pr_id=5, head_sha="abc")
    queue = _FlightQueue(request, fail="park")
    _run_until_stop(
        monkeypatch, queue, runner=_Runner(up=True, blocker="session"), tmp_path=tmp_path
    )
    assert queue.acks == 0


def test_ack_no_corre_si_reencolar_dentro_de_consume_falla(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Un invoke que falla y un reencolado que también falla no confirman el job."""
    request = ReviewRequest(repo="cqm/emotivoo-v2", pr_id=5, head_sha="abc")
    queue = _FlightQueue(request, fail="enqueue")
    _run_until_stop(monkeypatch, queue, runner=_Runner(up=True), tmp_path=tmp_path)
    assert queue.acks == 0


def test_ack_no_corre_si_la_dlq_dentro_de_consume_falla(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    request = ReviewRequest(repo="cqm/emotivoo-v2", pr_id=5, head_sha="abc", attempts=2)
    queue = _FlightQueue(request, fail="dlq")
    _run_until_stop(monkeypatch, queue, runner=_Runner(up=True), tmp_path=tmp_path)
    assert queue.acks == 0


def test_un_barrido_que_falla_no_corta_el_siguiente() -> None:
    from agent_review.worker.main import _keep_going

    seen: list[str] = []

    def _boom() -> None:
        raise RuntimeError("redis")

    def _later() -> None:
        seen.append("later")

    _keep_going("barrido", _boom)
    _keep_going("poda", _later)
    assert seen == ["later"]


def test_ack_corre_si_dispatch_vuelve(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    request = ReviewRequest(repo="cqm/emotivoo-v2", pr_id=5, head_sha="abc", forget=True)
    queue = _FlightQueue(request)
    _run_until_stop(monkeypatch, queue, runner=_Runner(up=True), tmp_path=tmp_path)
    assert queue.acks == 1


# --- 088 AF1: lo que el worker pasa hoy a `build_graph` -----------------------
# Fija los argumentos antes de mover la fábrica a un módulo que comparte con el
# harness del gold set. Los valores esperados salen de `Settings` y del perfil,
# no de la función que se prueba.

_GRAPH_ARGS = {
    "vcs",
    "reviewers",
    "policy",
    "chat",
    "fixer",
    "verifier",
    "delivery",
    "fix_recipes",
    "scope_ignore",
    "scope_classes",
    "context_doc_paths",
    "context_docs",
    "scope_surfaces",
    "retry_policy",
    "verification_enabled",
    "budget_total",
    "progress",
    "cancel",
    "verifier_max_findings",
    "verifier_max_concurrent",
    "verifier_require_verified_for",
    "orchestrator",
    "orchestrator_guides",
    "list_solutions",
    "diff_strategy",
    "batch_max_chars",
    "moved_min_lines",
    "group_max_batches",
    "map_max_chars",
    "large_review_max_chars",
    "diff_pages_per_review",
    "git_diff",
    "diff_denylist",
    "group_store",
    "seams_llm",
    "seams_model",
    "grouper",
    "role_models",
}


def _factory_settings(tmp_path: Path, **overrides: object) -> Settings:
    """La fábrica con el LLM encendido y un perfil con check estático."""
    profile = tmp_path / "profile.yaml"
    profile.write_text(_PROFILE_WITH_CHECKS, encoding="utf-8")
    values: dict[str, object] = {
        "repo_profile": yaml_document(profile),
        "llm_reviewer_enabled": True,
        "llm_api_key": "k",
        "database_url": "",
        "sandbox_runner_url": "",
    }
    values.update(overrides)
    return Settings(**values)


def _captured_graph_args(
    monkeypatch: pytest.MonkeyPatch, settings: Settings, *, keep_reviewers: bool = True
) -> dict[str, object]:
    captured: dict[str, object] = {}
    _patch_build_runtime(monkeypatch, captured)
    if keep_reviewers:
        import sys

        worker_main = sys.modules["agent_review.worker.main"]
        monkeypatch.setattr(worker_main, "build_reviewers", build_reviewers)
    build_runtime(settings)
    return captured


def test_build_runtime_fija_los_argumentos_de_build_graph(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from agent_review.fix.delivery import DiffFormatter
    from agent_review.node_prompts import orchestrator_guide_texts
    from agent_review.profile import (
        context_denylist,
        context_doc_paths,
        context_docs,
        fix_recipes,
        load_profile,
        scope_classes,
        scope_surfaces,
    )

    # La fábrica no da modelo a `seams`: se le pone uno para fijar también ese camino.
    seams_model = build_registry(_factory_settings(tmp_path)).model_for("correctness")
    settings = _factory_settings(tmp_path, llm_model_seams=seams_model)
    args = _captured_graph_args(monkeypatch, settings)
    assert set(args) == _GRAPH_ARGS

    registry = build_registry(settings)
    profile = load_profile(settings)
    assert args["scope_ignore"] == settings.scope_ignore
    assert args["scope_classes"] == scope_classes(profile)
    assert args["context_docs"] == context_docs(profile)
    assert args["context_doc_paths"] == context_doc_paths(context_docs(profile))
    assert args["scope_surfaces"] == scope_surfaces(profile)
    assert args["diff_denylist"] == context_denylist(profile)
    assert args["fix_recipes"] == fix_recipes(settings)
    assert isinstance(args["delivery"], DiffFormatter)
    assert args["verification_enabled"] == verification_enabled(settings)
    assert args["budget_total"] == settings.llm_budget_tokens_per_pr
    assert args["verifier_max_findings"] == settings.verifier_max_findings
    assert args["verifier_max_concurrent"] == settings.verifier_max_concurrent
    assert args["verifier_require_verified_for"] == settings.verifier_require_verified_for_list
    assert args["diff_strategy"] == settings.llm_diff_strategy
    assert args["batch_max_chars"] == settings.llm_batch_max_chars
    assert args["moved_min_lines"] == settings.scope_moved_min_lines
    assert args["group_max_batches"] == settings.scope_group_max_batches
    assert args["map_max_chars"] == settings.scope_map_max_chars
    assert args["large_review_max_chars"] == settings.large_review_max_chars
    assert args["diff_pages_per_review"] == settings.review_tools_diff_pages_per_review
    # Sin runner ni base: no hay `git diff` del clon ni almacén de grupos.
    assert args["git_diff"] is None
    assert args["group_store"] is None
    retry = args["retry_policy"]
    assert retry.max_attempts == max(1, settings.node_retry_max_attempts)
    assert retry.initial_interval == settings.node_retry_initial_interval_s
    assert retry.backoff_factor == settings.node_retry_backoff_factor
    assert retry.max_interval == settings.node_retry_max_interval_s
    # Orquestador y costuras con su modelo; lista de soluciones solo con orquestador.
    assert args["orchestrator"] is not None
    assert args["orchestrator_guides"] == orchestrator_guide_texts(settings.node_prompts)
    assert args["list_solutions"] is not None
    assert args["seams_llm"] is not None
    assert args["seams_model"] == registry.model_for("seams")
    assert args["role_models"] == {role: registry.model_for(role) for role in registry.roles}
    # El agrupador gasta del contador del verificador (096 D8).
    grouper, verifier = args["grouper"], args["verifier"]
    assert isinstance(grouper, LlmGrouper) and isinstance(verifier, LlmVerifier)
    assert grouper._budget is verifier._budget
    assert args["chat"] is None
    assert args["progress"] is None
    assert args["cancel"] is None
    # El fixer no es de la fábrica compartida: sigue saliendo de `build_fixer`.
    assert (args["fixer"] is None) == (registry.port_for("fixer") is None)


def test_sin_modelo_de_agrupador_el_grafo_agrupa_por_cercania(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _factory_settings(tmp_path, llm_model_grouper="off")
    assert _captured_graph_args(monkeypatch, settings)["grouper"] is None


def test_el_worker_pasa_al_grafo_la_guia_del_orquestador_publicada(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """088 AF27: la guía de `select` publicada en `node_prompts` llega al grafo."""
    from agent_review.node_prompts import factory_document

    prompts = factory_document()
    prompts["select"] = {"guide": "Elige solo correctness y security."}
    settings = _factory_settings(tmp_path, node_prompts=prompts)
    args = _captured_graph_args(monkeypatch, settings)
    guides = args["orchestrator_guides"]
    assert guides["select"] == "Elige solo correctness y security."
    assert guides["depth"] == factory_document()["depth"]["guide"]
    assert guides["intent"] == factory_document()["intent"]["guide"]


def test_build_runtime_fija_las_personas_y_el_verificador(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from agent_review.node_prompts import role_body

    settings = _factory_settings(tmp_path)
    args = _captured_graph_args(monkeypatch, settings)
    registry = build_registry(settings)
    roles = [role for role in LLM_REVIEW_ROLES if registry.port_for(role) is not None]
    reviewers = args["reviewers"]
    assert isinstance(reviewers, list)
    assert [r.name for r in reviewers] == ["standards", *roles]
    llm_reviewers = [r for r in reviewers if isinstance(r, LlmReviewer)]
    tools_roles = set(settings.review_tools_roles_list)
    budgets = {id(r._budget) for r in llm_reviewers}
    assert len(budgets) == 1, "un contador compartido por todo el fan-out"
    for reviewer in llm_reviewers:
        assert reviewer._max_findings == settings.llm_max_findings
        assert reviewer._guide == role_body(settings.node_prompts, reviewer.name)["guide"].strip()
        assert reviewer._budget_limit == 2 * settings.llm_budget_tokens_per_pr // len(roles)
        assert reviewer._budget_total == settings.llm_budget_tokens_per_pr
        assert reviewer._batch_max_chars == settings.llm_batch_max_chars
        assert reviewer._context_max_chars == settings.llm_context_max_chars
        assert reviewer._batch_retries == settings.llm_batch_retries
        assert reviewer._notebook_chars == settings.review_tools_notebook_chars
        assert reviewer._diff_page_chars == settings.review_tools_diff_page_chars
        assert reviewer._diff_pages_per_batch == settings.review_tools_diff_pages_per_batch
        assert reviewer._diff_pages_per_review == settings.review_tools_diff_pages_per_review
        options = reviewer._tool_options
        assert options.grep_mode == settings.review_tools_grep_mode
        assert options.read_outline == settings.review_tools_read_outline
        assert options.read_state == settings.review_tools_read_state
        assert options.truncation_notice == settings.review_tools_truncation_notice
        assert options.strict_calls == settings.review_tools_strict_calls
        assert options.io_cache == settings.review_tools_io_cache
        assert options.precache_context == settings.review_tools_precache_context
        if reviewer.name in tools_roles:
            assert reviewer._reader_factory is not None
            limits = reviewer._tool_limits
            assert limits is not None
            assert limits.max_turns == settings.review_tools_max_turns
            assert limits.max_calls == settings.review_tools_max_calls
            assert limits.max_bytes == settings.review_tools_max_bytes
            assert limits.calls_per_turn == settings.review_tools_calls_per_turn
        else:
            assert reviewer._reader_factory is None
            assert reviewer._tool_limits is None

    verifier = args["verifier"]
    assert isinstance(verifier, LlmVerifier)
    prompts = role_body(settings.node_prompts, "verifier")
    assert verifier._instructions == prompts["instructions"]
    assert prompts["system"].strip() in verifier._system
    assert verifier._limits.max_calls == settings.verifier_max_tool_calls
    assert verifier._limits.max_bytes == settings.verifier_max_context_bytes
    assert verifier._budget is not None
    assert verifier._budget._total == settings.verifier_budget_tokens


def test_build_runtime_sin_orquestador_no_lista_soluciones(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _factory_settings(tmp_path, llm_model_orchestrator="", llm_model_seams="")
    args = _captured_graph_args(monkeypatch, settings)
    assert args["orchestrator"] is None
    assert args["list_solutions"] is None
    assert args["seams_llm"] is None
    assert args["seams_model"] == ""
