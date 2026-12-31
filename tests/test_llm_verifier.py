"""VF5: LlmVerifier sobre el bucle *ReAct* de 016 (009 §5.4).

Sin red: el modelo es un `LlmPort` guionizado y el lector es el
`FixtureContextReader`. Se prueba el camino feliz (read_file → veredicto) y el
cierre sin veredicto al agotar el tope.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from context_fakes import APP, DIFF, build_fixture_reader

from agent_review.adapters.context_fixture import FixtureContextReader
from agent_review.adapters.llm_verifier import LlmVerifier
from agent_review.adapters.tool_loop import citation_path
from agent_review.domain.models import (
    AutofixClass,
    Finding,
    Impact,
    Owner,
    Severity,
    Trigger,
    Verification,
)
from agent_review.graph.build import _adjudicate, _retitle
from agent_review.ports.context import ContextLimits, ContextReaderPort
from agent_review.ports.llm import LlmReply
from agent_review.ports.verifier import Verdict


class ScriptedLlm:
    """Devuelve respuestas en orden; se repite la ultima."""

    def __init__(self, *responses: str) -> None:
        self._responses = list(responses) or ["{}"]
        self.calls: list[dict[str, Any]] = []

    def complete(
        self,
        *,
        system: str,
        prompt: str,
        max_tokens: int,
        json_mode: str | None = None,
        response_schema: dict[str, Any] | None = None,
        on_reasoning: Any = None,
    ) -> LlmReply:
        del response_schema, on_reasoning
        index = min(len(self.calls), len(self._responses) - 1)
        self.calls.append(
            {"system": system, "prompt": prompt, "max_tokens": max_tokens, "json_mode": json_mode}
        )
        return LlmReply(text=self._responses[index], prompt_tokens=10, completion_tokens=5)


def _finding() -> Finding:
    return Finding(
        id="f-loop",
        title="bucle infinito en route",
        severity=Severity.P1,
        file=APP,
        line=3,
        why_it_matters="el bucle no termina",
        autofix_class=AutofixClass.MANUAL,
        owner=Owner.HUMAN,
        confidence=75,
        evidence=[f"{APP}:3 needle = 1"],
        failure_scenario=f"estado con intentos -> {APP}:3 -> bucle sin fin",
    )


def _tools(*entries: dict[str, Any]) -> str:
    return json.dumps({"tools": list(entries)})


def _verdict(**fields: Any) -> str:
    payload = {
        "verdict": "refuted",
        "evidence": [f"{APP}:3 needle = 1"],
        "reason": "el codigo termina",
        **fields,
    }
    return json.dumps(payload)


def test_prompt_refuta_y_pide_json(tmp_path: Path) -> None:
    llm = ScriptedLlm(_verdict())
    verifier = LlmVerifier(llm, build_fixture_reader(tmp_path))
    verifier.verify(_finding(), repo="r", head_sha="abc", diff=DIFF)

    system = llm.calls[0]["system"]
    assert "REFUTAR" in system
    assert "read_diff" not in system
    assert llm.calls[0]["json_mode"] == "json_object"
    prompt = llm.calls[0]["prompt"]
    assert "Hallazgos a verificar:" in prompt
    assert "intenta refutarlo" not in prompt
    assert "bucle infinito" in prompt
    assert APP in prompt
    assert "needle" in prompt or "hunk" in prompt.lower() or "diff" in prompt


def test_read_file_y_veredicto_citan_fichero_servido(tmp_path: Path) -> None:
    # Aceptacion VF5: pide read_file, emite veredicto; la evidencia cita lo servido.
    reader = build_fixture_reader(tmp_path)
    llm = ScriptedLlm(
        _tools({"tool": "read_file", "path": APP}),
        _verdict(verdict="refuted", evidence=[f"{APP}:3 needle = 1"]),
    )
    result = LlmVerifier(llm, reader).verify(_finding(), repo="r", head_sha="abc", diff=DIFF)

    assert result.verdict is Verdict.REFUTED
    assert APP in result.files_read
    assert result.evidence
    assert all(citation_path(c) in result.files_read for c in result.evidence)
    assert "<tool_result>" in llm.calls[-1]["prompt"]


def test_sin_veredicto_en_el_tope_queda_unproven(tmp_path: Path) -> None:
    # Aceptacion VF5: agotado el tope sin objeto final → UNPROVEN.
    reader = build_fixture_reader(tmp_path)
    # Solo pide herramientas; el turno final forzado tampoco emite veredicto.
    llm = ScriptedLlm(_tools({"tool": "read_file", "path": APP}))
    result = LlmVerifier(llm, reader, limits=ContextLimits(max_turns=1, max_calls=8)).verify(
        _finding(), repo="r", head_sha="abc", diff=DIFF
    )

    assert result.verdict is Verdict.UNPROVEN
    assert "sin veredicto" in result.reason
    assert APP in result.files_read


def test_tope_de_llamadas_y_bytes_deja_unproven(tmp_path: Path) -> None:
    # 009 VF7 / criterio 8: VERIFIER_MAX_TOOL_CALLS / _CONTEXT_BYTES cortan a UNPROVEN.
    reader = build_fixture_reader(tmp_path)
    llm = ScriptedLlm(_tools({"tool": "read_file", "path": APP}))
    # max_calls=0: ninguna herramienta; el turno forzado sigue pidiendo tools → UNPROVEN.
    by_calls = LlmVerifier(llm, reader, limits=ContextLimits(max_turns=4, max_calls=0)).verify(
        _finding(), repo="r", head_sha="abc", diff=DIFF
    )
    assert by_calls.verdict is Verdict.UNPROVEN

    llm_bytes = ScriptedLlm(_tools({"tool": "read_file", "path": APP}))
    by_bytes = LlmVerifier(
        llm_bytes, reader, limits=ContextLimits(max_turns=4, max_calls=8, max_bytes=1)
    ).verify(_finding(), repo="r", head_sha="abc", diff=DIFF)
    assert by_bytes.verdict is Verdict.UNPROVEN


def test_reserve_false_deja_unproven(tmp_path: Path) -> None:
    # 073 D2: sin saldo para el primer turno no hay llamada; un veredicto escrito
    # sin poder leer gasta tokens y no informa.
    from agent_review.domain.models import UNREAD_NO_BUDGET

    class RejectBudget:
        def reserve(self, review_key: str, tokens: int) -> bool:
            del review_key, tokens
            return False

        def commit(self, review_key: str, reserved: int, actual: int) -> None:
            del review_key, reserved, actual

        def remaining(self, review_key: str) -> int:
            del review_key
            return 10_000

    reader = build_fixture_reader(tmp_path)
    llm = ScriptedLlm(_tools({"tool": "read_file", "path": APP}))
    result = LlmVerifier(llm, reader, budget=RejectBudget()).verify(
        _finding(), repo="r", head_sha="abc", diff=DIFF, review_key="r:1"
    )
    assert result.verdict is Verdict.UNPROVEN
    assert result.reason == UNREAD_NO_BUDGET
    assert llm.calls == [], "sin turno con herramientas no hay llamada"


def test_caso_c_bucle_fix_wait_queda_refutado(tmp_path: Path) -> None:
    # 009 VF11 / criterio 3: leer la ruta real desmiente «bucle infinito»;
    # el hallazgo se conserva en merged (V6).
    from agent_review.graph.build import build_graph
    from agent_review.policy.engine import PolicyEngine
    from agent_review.ports.vcs import InlineAnchor, PullRequestInfo

    fixture = Path(__file__).parent / "fixtures" / "verifier_case_c" / "route.py"
    root = tmp_path / "repo"
    path = "src/agent_review/graph/build.py"
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(fixture.read_text(encoding="utf-8"), encoding="utf-8")
    reader = FixtureContextReader(root)

    finding = Finding(
        id="caso-c",
        title="_route_fix_wait es un bucle infinito",
        severity=Severity.P1,
        file=path,
        line=1,
        why_it_matters="el grafo nunca saldria de fix_wait",
        autofix_class=AutofixClass.MANUAL,
        owner=Owner.HUMAN,
        confidence=75,
        evidence=[f"{path}:1 return fix_dispatch"],
        failure_scenario=f"siempre hay FAILED -> {path}:1 -> vuelve a fix_dispatch sin fin",
    )
    llm = ScriptedLlm(
        _tools({"tool": "read_file", "path": path}),
        _verdict(
            verdict="refuted",
            evidence=[f"{path}:1 attempts < fix_max_attempts"],
            reason="cada vuelta consume un intento; el bucle termina",
        ),
    )
    verifier = LlmVerifier(llm, reader)

    class _Vcs:
        def get_pull_request(self, repo: str, pr_id: int) -> PullRequestInfo:
            return PullRequestInfo(
                repo=repo,
                pr_id=pr_id,
                title="t",
                source_branch="f",
                destination_branch="main",
                author="a",
                head_sha="abc",
                url="u",
            )

        def get_diff(self, repo: str, pr_id: int) -> str:
            del repo, pr_id
            from diff_helpers import added_lines_diff

            return added_lines_diff((path, 1))

        def resolve_inline_anchor(self, repo, pr_id, *, path, text):  # noqa: ANN001
            del repo, pr_id, text
            return InlineAnchor(path=path, line=1)

        def list_review_markers(self, repo: str, pr_id: int) -> list:
            del repo, pr_id
            return []

        def post_comment(self, repo, pr_id, body):  # noqa: ANN001
            del repo, pr_id, body

        def post_inline_comment(  # noqa: ANN001
            self, repo, pr_id, *, path, line, body, commit_id, from_line=None
        ):
            del repo, pr_id, path, line, body, commit_id, from_line

        def post_task(self, repo, pr_id, body):  # noqa: ANN001
            del repo, pr_id, body

    class _Reviewer:
        name = "correctness"

        def review(self, **kwargs):  # noqa: ANN003
            del kwargs
            from agent_review.domain.models import ReviewerResult

            return ReviewerResult(findings=[finding])

    graph = build_graph(
        vcs=_Vcs(),
        reviewers=[_Reviewer()],
        policy=PolicyEngine.from_file("tests/fixtures/autonomy.yaml"),
        verifier=verifier,
    ).compile()
    state = graph.invoke(
        {
            "request": {"repo": "r", "pr_id": 1, "head_sha": "abc"},
            "findings": [],
        }
    )
    assert len(state["merged"]) == 1
    assert state["merged"][0].id == "caso-c"
    assert state["merged"][0].verification is Verification.REFUTED
    assert state["verifications"]["caso-c"].verdict is Verdict.REFUTED
    assert path in state["verifications"]["caso-c"].files_read
    assert len(llm.calls) >= 2, "pidio read_file y luego el veredicto"


def test_confirmed_conserva_escenario_y_evidencia(tmp_path: Path) -> None:
    llm = ScriptedLlm(
        _verdict(
            verdict="confirmed",
            failure_scenario=f"intentos agotados -> {APP}:3 -> no avanza",
            evidence=[f"{APP}:3 needle = 1"],
            reason="la ruta falla",
        )
    )
    result = LlmVerifier(llm, build_fixture_reader(tmp_path)).verify(
        _finding(), repo="r", head_sha="abc", diff=DIFF
    )
    assert result.verdict is Verdict.CONFIRMED
    assert result.failure_scenario is not None
    assert "->" in result.failure_scenario
    assert result.evidence == [f"{APP}:3 needle = 1"]


def test_open_reader_recibe_base_sha_y_diff(tmp_path: Path) -> None:
    # 009 V8: la fabrica del worker necesita (repo, head_sha, base_sha, diff) para que
    # el modo degradado del lector pueda servir `ref=base` y sembrar los ficheros del
    # diff; sin ellos el verificador no puede comprobar `pre_existing`.
    seen: list[tuple[str, str, str, str]] = []

    def factory(repo: str, head_sha: str, base_sha: str, diff: str) -> ContextReaderPort:
        seen.append((repo, head_sha, base_sha, diff))
        return build_fixture_reader(tmp_path)

    LlmVerifier(ScriptedLlm(_verdict()), open_reader=factory).verify(
        _finding(), repo="r", head_sha="abc", base_sha="base1", diff=DIFF
    )
    assert seen == [("r", "abc", "base1", DIFF)]


# --- 048 D6: lo que el revisor no leyó -------------------------------------------


def _readings(*unread: str, served: tuple[str, ...] = ()) -> Any:
    from agent_review.domain.models import FindingReadings

    return FindingReadings(served=list(served), unread_cited=list(unread))


def _confirmed(**fields: Any) -> str:
    return _verdict(
        verdict="confirmed",
        impact="failure",
        trigger="code",
        failure_scenario=f"estado -> {APP}:3 -> bucle sin fin",
        **fields,
    )


def test_el_prompt_lleva_served_y_unread_cited(tmp_path: Path) -> None:
    llm = ScriptedLlm(_verdict())
    LlmVerifier(llm, build_fixture_reader(tmp_path)).verify(
        _finding(),
        repo="r",
        head_sha="abc",
        diff=DIFF,
        readings=_readings("README.md:1", served=(f"{APP}:1-4",)),
    )
    prompt = llm.calls[0]["prompt"]
    payload = json.loads(prompt.split("Hallazgos a verificar:\n", 1)[1])
    assert payload["served"] == [f"{APP}:1-4"]
    assert payload["unread_cited"] == ["README.md:1"]


def test_sin_lecturas_las_listas_van_vacias(tmp_path: Path) -> None:
    llm = ScriptedLlm(_verdict())
    LlmVerifier(llm, build_fixture_reader(tmp_path)).verify(
        _finding(), repo="r", head_sha="abc", diff=DIFF
    )
    payload = json.loads(llm.calls[0]["prompt"].split("Hallazgos a verificar:\n", 1)[1])
    assert payload["served"] == []
    assert payload["unread_cited"] == []


def test_confirmed_sin_leer_lo_citado_no_se_acepta_y_el_turno_sigue(tmp_path: Path) -> None:
    llm = ScriptedLlm(
        _confirmed(),
        _tools({"tool": "read_file", "path": "README.md"}),
        _confirmed(),
    )
    result = LlmVerifier(llm, build_fixture_reader(tmp_path)).verify(
        _finding(), repo="r", head_sha="abc", diff=DIFF, readings=_readings("README.md:1")
    )
    assert "README.md" in llm.calls[1]["prompt"]
    assert "no se acepta todavia" in llm.calls[1]["prompt"]
    assert result.verdict is Verdict.CONFIRMED
    assert "README.md" in result.files_read


def test_con_el_cupo_agotado_queda_unproven_y_nombra_la_ruta(tmp_path: Path) -> None:
    llm = ScriptedLlm(_confirmed())
    result = LlmVerifier(
        llm, build_fixture_reader(tmp_path), limits=ContextLimits(max_turns=1)
    ).verify(_finding(), repo="r", head_sha="abc", diff=DIFF, readings=_readings("README.md:1"))
    assert result.verdict is Verdict.UNPROVEN
    assert "`README.md`" in result.reason


def test_una_ruta_citada_que_no_existe_ni_esta_en_el_diff_se_ignora(tmp_path: Path) -> None:
    # 073 D3 (enmienda del 2026-12-12): una cita que ni casa con el diff ni existe
    # se ignora; el hallazgo pasa al modelo en vez de cerrarse sin llamar.
    llm = ScriptedLlm(_confirmed())
    result = LlmVerifier(llm, build_fixture_reader(tmp_path)).verify(
        _finding(), repo="r", head_sha="abc", diff=DIFF, readings=_readings("src/inventado.py:9")
    )
    assert result.verdict is Verdict.CONFIRMED
    assert len(llm.calls) == 1


def test_una_ruta_que_ahora_no_se_puede_leer_no_cierra_el_hallazgo(tmp_path: Path) -> None:
    # Un VCS caído no es «no existe en head»: el bucle corre y el modelo decide.
    from agent_review.ports.context import ReadUnavailable

    class Flaky(FixtureContextReader):
        def read_file(self, path: str, **kwargs: Any) -> Any:
            if path == "src/otro.py":
                raise ReadUnavailable("no se pudo leer src/otro.py (head) ahora")
            return super().read_file(path, **kwargs)

    llm = ScriptedLlm(_verdict(verdict="refuted"))
    build_fixture_reader(tmp_path)
    reader = Flaky(tmp_path)
    result = LlmVerifier(llm, reader).verify(
        _finding(), repo="r", head_sha="abc", diff=DIFF, readings=_readings("src/otro.py:10")
    )
    assert result.verdict is Verdict.REFUTED
    assert len(llm.calls) == 1


def test_refuted_se_acepta_sin_leer_lo_citado(tmp_path: Path) -> None:
    llm = ScriptedLlm(_verdict(verdict="refuted"))
    result = LlmVerifier(llm, build_fixture_reader(tmp_path)).verify(
        _finding(), repo="r", head_sha="abc", diff=DIFF, readings=_readings("README.md:1")
    )
    assert result.verdict is Verdict.REFUTED
    assert len(llm.calls) == 1


def test_citar_una_linea_del_hunk_vale_como_cita_servida(tmp_path: Path) -> None:
    llm = ScriptedLlm(_confirmed(evidence=[f"{APP}:3 needle = 1"]))
    raw = LlmVerifier(llm, build_fixture_reader(tmp_path)).verify(
        _finding(), repo="r", head_sha="abc", diff=DIFF
    )
    assert raw.files_read == []
    assert raw.diff_ranges == {APP: [(1, 4)]}
    assert _adjudicate(raw).verdict is Verdict.CONFIRMED
    outside = raw.model_copy(update={"evidence": [f"{APP}:9 otra"]})
    assert _adjudicate(outside).verdict is Verdict.UNPROVEN


def _adjudicated(verdict: str, evidence: list[str]):
    from agent_review.ports.verifier import VerificationResult

    return _adjudicate(
        VerificationResult(
            finding_id="f1",
            verdict=Verdict(verdict),
            evidence=evidence,
            files_read=[APP],
            failure_scenario=f"entrada vacía -> {APP}:3 -> resultado incorrecto",
            reason="motivo",
        )
    )


NOTE = "diff: - needle = 0 / + needle = 1"


def test_una_nota_junto_a_una_cita_servida_no_anula_la_confirmacion() -> None:
    # 088 AF38: el modelo mezcla citas y notas; solo las citas son la prueba.
    result = _adjudicated("confirmed", [f"{APP}:3 needle = 1", NOTE])
    assert result.verdict is Verdict.CONFIRMED
    assert result.evidence == [f"{APP}:3 needle = 1"]


def test_solo_notas_no_confirman() -> None:
    assert _adjudicated("confirmed", [NOTE]).verdict is Verdict.UNPROVEN


def test_una_nota_no_tapa_una_cita_a_un_fichero_no_leido() -> None:
    result = _adjudicated("confirmed", [f"{APP}:3 needle = 1", NOTE, "src/no_leido.py:1 x"])
    assert result.verdict is Verdict.UNPROVEN


def test_refutar_con_una_nota_sigue_sin_probarse() -> None:
    # Refutar retira el hallazgo: pide que toda la evidencia sea cita servida.
    assert _adjudicated("refuted", [f"{APP}:3 needle = 1", NOTE]).verdict is Verdict.UNPROVEN
    assert _adjudicated("refuted", [f"{APP}:3 needle = 1"]).verdict is Verdict.REFUTED


# --- 073 A/B: presupuesto propio y rutas abreviadas ------------------------------


class _RecordingBudget:
    """`BudgetPort` en memoria que anota reservas y devoluciones."""

    def __init__(self, total: int) -> None:
        self.total = total
        self.committed = 0
        self.reserved = 0
        self.reservations: list[int] = []
        self.releases: list[int] = []

    def reserve(self, review_key: str, tokens: int) -> bool:
        del review_key
        if self.committed + self.reserved + tokens > self.total:
            return False
        self.reserved += tokens
        self.reservations.append(tokens)
        return True

    def commit(self, review_key: str, reserved: int, actual: int) -> None:
        del review_key
        self.reserved = max(0, self.reserved - reserved)
        self.releases.append(reserved)
        self.committed += actual

    def remaining(self, review_key: str) -> int:
        del review_key
        return max(0, self.total - self.committed - self.reserved)


def test_con_el_presupuesto_de_la_review_agotado_el_verificador_sigue_leyendo(
    tmp_path: Path,
) -> None:
    # 073 D1: el verificador gasta de su contador. Con el de la review lleno, el
    # suyo sigue teniendo turnos con herramientas.
    review_budget = _RecordingBudget(total=10)
    assert review_budget.reserve("r:1", 10)
    review_budget.commit("r:1", 10, 10)  # agotado: no queda saldo
    verifier_budget = _RecordingBudget(total=1_000_000)
    llm = ScriptedLlm(
        _tools({"tool": "read_file", "path": APP}),
        _verdict(verdict="refuted", evidence=[f"{APP}:3 needle = 1"]),
    )
    result = LlmVerifier(llm, build_fixture_reader(tmp_path), budget=verifier_budget).verify(
        _finding(), repo="r", head_sha="abc", diff=DIFF, review_key="r:1"
    )
    assert result.verdict is Verdict.REFUTED
    assert APP in result.files_read
    assert verifier_budget.committed > 0
    assert len(llm.calls) == 2


def test_con_el_presupuesto_del_verificador_agotado_no_hay_llamada(tmp_path: Path) -> None:
    from agent_review.domain.models import UNREAD_NO_BUDGET

    budget = _RecordingBudget(total=1)
    budget.reserve("r:1", 1)
    budget.commit("r:1", 1, 1)  # agotado: no cabe ni el primer turno
    llm = ScriptedLlm(_verdict(verdict="refuted"))
    result = LlmVerifier(llm, build_fixture_reader(tmp_path), budget=budget).verify(
        _finding(), repo="r", head_sha="abc", diff=DIFF, review_key="r:1"
    )
    assert result.verdict is Verdict.UNPROVEN
    assert result.reason == UNREAD_NO_BUDGET
    assert llm.calls == []


def test_la_comprobacion_previa_es_la_reserva_del_primer_turno(tmp_path: Path) -> None:
    # 073 D2 y 080 D3: la comprobación reserva y esa reserva es la del primer turno;
    # al final solo cuenta lo que se gasta.
    budget = _RecordingBudget(total=1_000_000)
    llm = ScriptedLlm(_verdict(verdict="refuted"))
    LlmVerifier(llm, build_fixture_reader(tmp_path), budget=budget).verify(
        _finding(), repo="r", head_sha="abc", diff=DIFF, review_key="r:1"
    )
    assert len(budget.reservations) == 1
    assert budget.releases == budget.reservations
    assert budget.reserved == 0
    assert budget.committed == 15


def test_la_reserva_no_se_suelta_entre_la_comprobacion_y_el_primer_turno(
    tmp_path: Path,
) -> None:
    # 080 D3: si la comprobación soltara su reserva antes del primer turno, otra
    # rama en paralelo podría gastarla y este turno caería al final forzado.
    budget = _RecordingBudget(total=1_000_000)
    seen: list[tuple[list[int], list[int]]] = []

    class Watching(ScriptedLlm):
        def complete(self, **kwargs: Any) -> LlmReply:
            seen.append((list(budget.reservations), list(budget.releases)))
            return super().complete(**kwargs)

    LlmVerifier(Watching(_verdict()), build_fixture_reader(tmp_path), budget=budget).verify(
        _finding(), repo="r", head_sha="abc", diff=DIFF, review_key="r:1"
    )
    reservations, releases = seen[0]
    assert len(reservations) == 1
    assert releases == []


def test_fork_comparte_el_modelo_y_no_el_ultimo_gasto(tmp_path: Path) -> None:
    llm = ScriptedLlm(_verdict(verdict="refuted"))
    verifier = LlmVerifier(llm, build_fixture_reader(tmp_path))
    verifier.verify(_finding(), repo="r", head_sha="abc", diff=DIFF)
    clone = verifier.fork()
    assert clone is not verifier
    assert clone.last_tokens == 0
    assert clone.last_cached is None
    assert clone.last_tool_usage is None
    assert verifier.last_tokens == 15
    clone.verify(_finding(), repo="r", head_sha="abc", diff=DIFF)
    assert len(llm.calls) == 2


def test_resolve_cited_igual_sufijo_unico_y_sin_forma_de_ruta() -> None:
    from agent_review.adapters.llm_verifier import resolve_cited

    diff_paths = ["src/agent_review/worker/main.py", "src/agent_review/graph/build.py"]
    assert resolve_cited("src/agent_review/worker/main.py", diff_paths) == (
        "src/agent_review/worker/main.py"
    )
    assert resolve_cited("worker/main.py", diff_paths) == "src/agent_review/worker/main.py"
    # Dos candidatas: no se adivina.
    two = ["a/worker/main.py", "b/worker/main.py"]
    assert resolve_cited("worker/main.py", two) is None
    # Sin forma de ruta de fichero.
    assert resolve_cited("/api/reviews/org/repo", diff_paths) is None
    assert resolve_cited("main", diff_paths) is None
    assert resolve_cited("dos palabras.py", diff_paths) is None


def test_una_cita_abreviada_se_resuelve_contra_el_diff(tmp_path: Path) -> None:
    # 073 D3: `app.py` casa con `src/app.py` del diff y se conserva para leerla.
    llm = ScriptedLlm(
        _tools({"tool": "read_file", "path": APP}),
        _confirmed(evidence=[f"{APP}:3 needle = 1"]),
    )
    result = LlmVerifier(llm, build_fixture_reader(tmp_path)).verify(
        _finding(), repo="r", head_sha="abc", diff=DIFF, readings=_readings("app.py:3")
    )
    assert result.verdict is Verdict.CONFIRMED
    assert APP in result.files_read


def test_una_ruta_completa_fuera_del_diff_que_existe_se_conserva(tmp_path: Path) -> None:
    # Enmienda del 2026-12-12: el llamador de otro fichero no está en el diff y
    # hay que leerlo para confirmar.
    reader = build_fixture_reader(tmp_path)
    llm = ScriptedLlm(
        _tools({"tool": "read_file", "path": "README.md"}),
        _confirmed(evidence=[f"{APP}:3 needle = 1"]),
    )
    result = LlmVerifier(llm, reader).verify(
        _finding(), repo="r", head_sha="abc", diff=DIFF, readings=_readings("README.md:1")
    )
    assert result.verdict is Verdict.CONFIRMED
    assert "README.md" in result.files_read


def test_la_comprobacion_previa_incluye_el_protocolo_de_herramientas(tmp_path: Path) -> None:
    # 073 D2: el primer turno real lleva el protocolo de herramientas pegado al
    # system; la comprobación previa usa el mismo system efectivo para no pasar
    # y caer luego al turno final forzado.
    from agent_review.adapters.llm_verifier import _build_prompt, _with_protected_policy
    from agent_review.adapters.tool_loop import _with_protocol
    from agent_review.node_prompts import VERIFIER_INSTRUCTIONS, VERIFIER_SYSTEM
    from agent_review.ports.context import reader_capabilities
    from agent_review.tokens import estimate_tokens

    reader = build_fixture_reader(tmp_path)
    finding = _finding()
    readings = _readings()
    system = _with_protected_policy(VERIFIER_SYSTEM)
    prompt = _build_prompt([finding], DIFF, VERIFIER_INSTRUCTIONS, readings, [])
    effective = _with_protocol(
        system, read_state=False, read_diff=False, capabilities=reader_capabilities(reader)
    )
    # El total cubre el system efímero (con protocolo) y el prompt, pero no si se
    # midiera solo el system base: la reserva del turno real lo necesita.
    assert estimate_tokens(effective, prompt) > estimate_tokens(system, prompt)
    probe = estimate_tokens(effective, prompt) + 100
    budget = _RecordingBudget(total=probe)
    llm = ScriptedLlm(_verdict(verdict="refuted"))
    result = LlmVerifier(llm, reader, budget=budget, max_tokens=100).verify(
        finding,
        repo="r",
        head_sha="abc",
        diff=DIFF,
        review_key="r:1",
        readings=readings,
    )
    # La comprobación previa cabe con el system efectivo. Si midiera el base, el
    # primer `reserve` del bucle fallaría y saldría «sin veredicto», no «refuted».
    assert result.verdict is Verdict.REFUTED
    assert len(llm.calls) == 1


# --- 096: un sitio, un veredicto por defecto --------------------------------


def _sitio(*names: str) -> list[Finding]:
    return [_finding().model_copy(update={"id": name, "title": f"titulo {name}"}) for name in names]


def _defects(*defects: dict[str, Any]) -> str:
    base = {"verdict": "refuted", "evidence": [f"{APP}:3 needle = 1"], "reason": "termina"}
    return json.dumps({"defects": [{**base, **defect} for defect in defects]})


def _juzga(tmp_path: Path, llm: ScriptedLlm, findings: list[Finding], **kwargs: Any):
    return LlmVerifier(llm, build_fixture_reader(tmp_path)).verify_site(
        findings, repo="r", head_sha="abc", diff=DIFF, **kwargs
    )


def test_un_sitio_gasta_una_llamada_y_reparte_un_veredicto_por_defecto(tmp_path: Path) -> None:
    llm = ScriptedLlm(
        _defects({"ids": ["a", "c"]}, {"ids": ["b"], "verdict": "unproven", "reason": "no se"})
    )
    a, b, c = _juzga(tmp_path, llm, _sitio("a", "b", "c"))
    assert len(llm.calls) == 1
    payload = json.loads(llm.calls[0]["prompt"].split("Hallazgos a verificar:\n", 1)[1])
    assert [item["id"] for item in payload["findings"]] == ["a", "b", "c"]
    assert (a.verdict, b.verdict, c.verdict) == (
        Verdict.REFUTED,
        Verdict.UNPROVEN,
        Verdict.REFUTED,
    )
    assert a.defect_ids == c.defect_ids == ["a", "c"]
    assert b.defect_ids == [], "va solo: no hay nada que fundir"


def test_un_grupo_de_varios_ficheros_recibe_el_hunk_de_cada_uno(tmp_path: Path) -> None:
    # 096 D8: el agrupador junta hallazgos de ficheros distintos.
    otro = DIFF.replace(APP, "src/otro.py")
    llm = ScriptedLlm(_defects({"ids": ["a", "b", "c"]}))
    a, b = _sitio("a", "b")
    c = a.model_copy(update={"id": "c", "file": "src/sin_diff.py"})
    results = LlmVerifier(llm, build_fixture_reader(tmp_path)).verify_site(
        [a, b.model_copy(update={"file": "src/otro.py"}), c],
        repo="r",
        head_sha="abc",
        diff=DIFF + otro,
    )
    payload = json.loads(llm.calls[0]["prompt"].split("Hallazgos a verificar:\n", 1)[1])
    assert DIFF.strip() in payload["hunk"] and otro.strip() in payload["hunk"]
    assert "(sin hunk de src/sin_diff.py en el diff)" in payload["hunk"]
    assert all(set(item.diff_ranges) == {APP, "src/otro.py"} for item in results)
    assert results[0].defect_ids == ["a", "b", "c"]


def test_un_id_sin_nombrar_o_repetido_se_pide_otra_vez_y_si_no_queda_solo(tmp_path: Path) -> None:
    from agent_review.adapters.llm_verifier import NO_VERDICT_REPEATED, NO_VERDICT_UNNAMED

    mala = _defects({"ids": ["a", "b", "inventado"]}, {"ids": ["b", "c"]})
    llm = ScriptedLlm(mala)
    a, b, c, d = _juzga(tmp_path, llm, _sitio("a", "b", "c", "d"))
    # Se pide una vez más; los sueltos, aparte, con su propia vuelta de corrección.
    assert len(llm.calls) == 4
    assert "Revisa: b, d." in llm.calls[1]["prompt"]
    assert b.verdict is d.verdict is Verdict.UNPROVEN
    assert (b.reason, d.reason) == (NO_VERDICT_REPEATED, NO_VERDICT_UNNAMED)
    assert a.verdict is c.verdict is Verdict.REFUTED
    assert [item.defect_ids for item in (a, b, c, d)] == [[], [], [], []]

    corregida = ScriptedLlm(mala, _defects({"ids": ["a", "b"]}, {"ids": ["c", "d"]}))
    results = _juzga(tmp_path, corregida, _sitio("a", "b", "c", "d"))
    assert [item.defect_ids for item in results] == [["a", "b"]] * 2 + [["c", "d"]] * 2


def test_los_que_la_respuesta_no_nombra_se_juzgan_aparte(tmp_path: Path) -> None:
    # 099: sin veredicto se publicaban degradados sin que nadie los hubiera mirado.
    corta = _defects({"ids": ["a"]})
    llm = ScriptedLlm(corta, corta, _defects({"ids": ["b"], "reason": "lo mira aparte"}))
    verifier = LlmVerifier(llm, build_fixture_reader(tmp_path))
    a, b = verifier.verify_site(_sitio("a", "b"), repo="r", head_sha="abc", diff=DIFF)
    assert a.verdict is b.verdict is Verdict.REFUTED
    assert b.reason == "lo mira aparte"
    aparte = json.loads(llm.calls[2]["prompt"].split("Hallazgos a verificar:\n", 1)[1])
    assert [item["id"] for item in aparte["findings"]] == ["b"], "los ya juzgados no se repiten"
    assert verifier.last_tokens == 3 * 15, "el nodo lee la suma de las dos llamadas"
    assert verifier.last_tool_usage is not None and verifier.last_tool_usage.turns == 3


def test_un_sitio_sin_ningun_veredicto_se_pregunta_en_dos_mitades(tmp_path: Path) -> None:
    # 099: un sitio de trece agotó los turnos y salió entero publicado sin que nadie lo mirara.
    class SoloPocos(ScriptedLlm):
        def complete(self, **kwargs: Any) -> LlmReply:  # type: ignore[override]
            text = kwargs["prompt"].split("Hallazgos a verificar:\n", 1)[1]
            payload, _end = json.JSONDecoder().raw_decode(text)
            ids = [item["id"] for item in payload["findings"]]
            self._responses = [_defects({"ids": ids}) if len(ids) < 3 else '{"tools": []}']
            return super().complete(**kwargs)

    limits = ContextLimits(max_turns=1, max_calls=1)
    verifier = LlmVerifier(SoloPocos(), build_fixture_reader(tmp_path), limits=limits)
    results = verifier.verify_site(_sitio("a", "b", "c"), repo="r", head_sha="abc", diff=DIFF)
    assert [item.verdict for item in results] == [Verdict.REFUTED] * 3
    assert [item.defect_ids for item in results] == [["a", "b"], ["a", "b"], []]


def test_un_veredicto_suelto_no_vale_para_varios_hallazgos(tmp_path: Path) -> None:
    # Con el contrato viejo no se sabe de cuál habla. Con uno solo, sí.
    llm = ScriptedLlm(_verdict(), _verdict(), "{}")
    limits = ContextLimits(max_turns=1, max_calls=1)
    verifier = LlmVerifier(llm, build_fixture_reader(tmp_path), limits=limits)
    results = verifier.verify_site(_sitio("a", "b"), repo="r", head_sha="abc", diff=DIFF)
    assert {item.verdict for item in results} == {Verdict.UNPROVEN}
    (solo,) = _juzga(tmp_path, ScriptedLlm(_verdict()), _sitio("a"))
    assert solo.verdict is Verdict.REFUTED


def test_confirmar_un_defecto_exige_leer_lo_que_cito_cualquiera_de_los_suyos(
    tmp_path: Path,
) -> None:
    escenario = f"estado -> {APP}:3 -> bucle sin fin"
    llm = ScriptedLlm(
        _defects(
            {"ids": ["a", "b"], "verdict": "confirmed", "failure_scenario": escenario},
            {"ids": ["c"], "verdict": "confirmed", "failure_scenario": escenario},
        )
    )
    reader = build_fixture_reader(tmp_path)
    a, b, c = LlmVerifier(llm, reader, limits=ContextLimits(max_turns=1, max_calls=1)).verify_site(
        _sitio("a", "b", "c"),
        repo="r",
        head_sha="abc",
        diff=DIFF,
        readings={"b": _readings("README.md:1")},
    )
    assert a.verdict is b.verdict is Verdict.UNPROVEN
    assert "README.md" in a.reason
    assert c.verdict is Verdict.CONFIRMED, "su defecto no cita nada sin leer"


# --- 097: qué consecuencia tiene, y citas sin línea ---------------------------


def test_un_confirmado_dice_su_impacto_y_los_demas_no(tmp_path: Path) -> None:
    llm = ScriptedLlm(
        _defects(
            {"ids": ["a"], "verdict": "confirmed", "impact": " Upkeep "},
            {"ids": ["b"], "verdict": "refuted", "impact": "upkeep"},
        )
    )
    a, b = _juzga(tmp_path, llm, _sitio("a", "b"))
    assert (a.impact, b.impact) == (Impact.UPKEEP, None)


def test_un_confirmado_sin_impacto_se_pide_una_vez_y_si_no_queda_vacio(tmp_path: Path) -> None:
    mala = _defects({"ids": ["a"], "verdict": "confirmed", "impact": "grave"})
    llm = ScriptedLlm(mala)
    (a,) = _juzga(tmp_path, llm, _sitio("a"))
    assert len(llm.calls) == 2
    assert "failure, upkeep, intended, preexisting. Revisa: a." in llm.calls[1]["prompt"]
    assert (a.verdict, a.impact) == (Verdict.CONFIRMED, None)

    buena = _defects({"ids": ["a"], "verdict": "confirmed", "impact": "failure"})
    (a,) = _juzga(tmp_path, ScriptedLlm(mala, buena), _sitio("a"))
    assert a.impact is Impact.FAILURE


def test_una_cita_sin_linea_se_completa_con_lo_que_el_lector_sirve(tmp_path: Path) -> None:
    llm = ScriptedLlm(
        _tools({"tool": "read_file", "path": APP}),
        _defects({"ids": ["a"], "evidence": ["app.py -- import os needle = 1", "app.py: nada"]}),
    )
    (a,) = _juzga(tmp_path, llm, _sitio("a"))
    assert a.evidence == [f"{APP}:1 import os needle = 1", "app.py: nada"]


# --- 097, enmienda: el cambio entero y las citas que no prueban ---------------


OTRO = "README.md"
DIFF_OTRO = DIFF.replace(APP, OTRO)


def test_un_fichero_que_el_pr_cambia_se_lee_con_su_diff_una_vez(tmp_path: Path) -> None:
    # D10: la causa puede estar en otro fichero del cambio, y en `head` parece de siempre.
    leer = _tools({"tool": "read_file", "path": OTRO}, {"tool": "read_file", "path": APP})
    llm = ScriptedLlm(leer, leer, _defects({"ids": ["a"]}))
    LlmVerifier(llm, build_fixture_reader(tmp_path)).verify_site(
        _sitio("a"), repo="r", head_sha="abc", diff=DIFF + DIFF_OTRO
    )
    marca = "[este PR cambia este fichero; su diff:]"
    inicial, primera, segunda = (call["prompt"] for call in llm.calls)
    assert marca not in inicial, "no lo paga quien no lo abre"
    assert primera.count(marca) == 1, "el de los hallazgos ya va en la pregunta"
    assert primera.split(marca, 1)[1].lstrip().startswith(DIFF_OTRO.strip()[:40])
    assert segunda.count(marca) <= 1, "no se repite en otra lectura"


def test_una_cita_a_lo_que_solo_salio_en_un_grep_se_devuelve_una_vez(tmp_path: Path) -> None:
    # D13: el `grep` no es prueba, pero el fallo es real; se le pide abrir el fichero.
    ficha = {
        "ids": ["a"],
        "verdict": "confirmed",
        "impact": "failure",
        "failure_scenario": f"estado -> {APP}:3 -> bucle",
    }
    mala = _defects({**ficha, "evidence": [f"{APP}:3 needle = 1", f"{OTRO}:1 texto"]})
    llm = ScriptedLlm(mala)
    (a,) = _juzga(tmp_path, llm, _sitio("a"))
    assert len(llm.calls) == 2, "una vez: insistir gastaría los turnos"
    aviso = llm.calls[1]["prompt"]
    assert f"quita la cita: {OTRO}:1 texto." in aviso
    assert f"{APP}:3 needle" not in aviso.split("quita la cita", 1)[1]
    assert _adjudicate(a).verdict is Verdict.UNPROVEN

    llm = ScriptedLlm(mala, _tools({"tool": "read_file", "path": OTRO}), mala)
    (a,) = _juzga(tmp_path, llm, _sitio("a"))
    assert len(llm.calls) == 3
    assert _adjudicate(a).verdict is Verdict.CONFIRMED


# --- 099: quién da la entrada y el escenario que falta ------------------------


def _fallo(**fields: Any) -> dict[str, Any]:
    return {
        "ids": ["a"],
        "verdict": "confirmed",
        "impact": "failure",
        "trigger": "contract",
        "failure_scenario": f"estado -> {APP}:3 -> bucle",
        "evidence": [f"{APP}:3 needle = 1"],
        **fields,
    }


def test_un_fallo_dice_quien_da_la_entrada_y_si_falta_se_pide_una_vez(tmp_path: Path) -> None:
    llm = ScriptedLlm(_defects(_fallo(trigger="nadie")))
    (a,) = _juzga(tmp_path, llm, _sitio("a"))
    assert len(llm.calls) == 2
    assert "code, contract, outside, assumed. Revisa: a." in llm.calls[1]["prompt"]
    assert (a.impact, a.trigger) == (Impact.FAILURE, None), "si insiste, no retiene nada"

    (a,) = _juzga(tmp_path, ScriptedLlm(_defects(_fallo(trigger=" Outside "))), _sitio("a"))
    assert a.trigger is Trigger.OUTSIDE


@pytest.mark.parametrize("impact", ["upkeep", "intended", "preexisting"])
def test_lo_que_no_es_un_fallo_no_tiene_que_decir_quien_da_la_entrada(
    tmp_path: Path, impact: str
) -> None:
    llm = ScriptedLlm(_defects(_fallo(impact=impact, trigger="", failure_scenario="")))
    _juzga(tmp_path, llm, _sitio("a"))
    assert len(llm.calls) == 1


def test_un_escenario_sin_tres_partes_se_devuelve_una_vez(tmp_path: Path) -> None:
    # Antes salía `unproven` y se publicaba un escalón por debajo, con las citas buenas.
    corto = _defects(_fallo(failure_scenario=f"estado -> {APP}:3 falla"))
    llm = ScriptedLlm(corto, _defects(_fallo()))
    (a,) = _juzga(tmp_path, llm, _sitio("a"))
    assert "tres partes" in llm.calls[1]["prompt"]
    assert _adjudicate(a).verdict is Verdict.CONFIRMED

    llm = ScriptedLlm(corto)
    (a,) = _juzga(tmp_path, llm, _sitio("a"))
    assert len(llm.calls) == 2, "una vez: insistir gastaría los turnos"
    assert _adjudicate(a).confirmed_without_scenario


def test_todo_lo_que_falta_se_pide_en_la_misma_vuelta(tmp_path: Path) -> None:
    mala = _fallo(trigger="", failure_scenario="", evidence=[f"{OTRO}:1 texto"])
    llm = ScriptedLlm(_defects(mala))
    _juzga(tmp_path, llm, _sitio("a"))
    assert len(llm.calls) == 2
    aviso = llm.calls[1]["prompt"]
    assert all(texto in aviso for texto in ("lleva trigger", "tres partes", "quita la cita"))


def test_un_fallo_con_la_entrada_supuesta_es_cierto_y_no_un_fallo(tmp_path: Path) -> None:
    llm = ScriptedLlm(_defects(_fallo(trigger="assumed", failure_scenario="")))
    (a,) = _juzga(tmp_path, llm, _sitio("a"))
    assert len(llm.calls) == 1, "sin entrada no hay escenario que pedir"
    juzgado = _adjudicate(a)
    assert (juzgado.verdict, juzgado.impact) == (Verdict.CONFIRMED, Impact.UNREACHED)


def test_un_defecto_mal_contado_se_confirma_con_su_titulo(tmp_path: Path) -> None:
    bien = "La pantalla anuncia un commit que no se hizo"
    ficha = _fallo(title=f"  {bien} ", reason="el commit se omite y se anuncia igual")
    (a,) = _juzga(tmp_path, ScriptedLlm(_defects(ficha)), _sitio("a"))
    original = _sitio("a")[0]
    con_arreglo = original.model_copy(update={"suggested_fix": "Pon un break"})
    (publicado,) = _retitle([con_arreglo], {"a": _adjudicate(a)}, grounded=())
    assert (publicado.title, publicado.why_it_matters) == (bien, ficha["reason"])
    assert (publicado.id, publicado.severity) == (original.id, original.severity)
    assert publicado.suggested_fix is None, "arreglaba lo que decía el título viejo"
    assert _retitle([con_arreglo], {"a": _adjudicate(a)}, grounded=["a"]) == [con_arreglo]

    # Sin título nuevo, o sin confirmar, el hallazgo se queda como lo escribió el revisor.
    for cambio in ({"title": ""}, {"title": None}, {"title": bien, "verdict": "refuted"}):
        (a,) = _juzga(tmp_path, ScriptedLlm(_defects({**ficha, **cambio})), _sitio("a"))
        assert _retitle([original], {"a": _adjudicate(a)}, grounded=()) == [original]


def test_un_titulo_corregido_no_choca_con_otro_de_la_misma_linea(tmp_path: Path) -> None:
    # La política distingue los hallazgos por fichero, línea y título: con dos iguales, el
    # segundo se queda sin decisión y la review no se publica.
    a, b = _sitio("a", "b")
    for titulo in (b.title, "uno nuevo para los dos"):
        dos = [{**_fallo(title=titulo, reason="leido"), "ids": [name]} for name in ("a", "b")]
        juzgados = _juzga(tmp_path, ScriptedLlm(_defects(*dos)), [a, b])
        titulados = _retitle([a, b], {item.finding_id: item for item in juzgados}, grounded=())
        assert len({item.title for item in titulados}) == 2


def test_si_falla_la_segunda_pregunta_no_se_pierde_la_primera(tmp_path: Path) -> None:
    corta = _defects({"ids": ["a"]})

    class SeCorta(ScriptedLlm):
        def complete(self, **kwargs: Any) -> LlmReply:  # type: ignore[override]
            if len(self.calls) == 2:
                raise RuntimeError("400")
            return super().complete(**kwargs)

    verifier = LlmVerifier(SeCorta(corta), build_fixture_reader(tmp_path))
    a, b = verifier.verify_site(_sitio("a", "b"), repo="r", head_sha="abc", diff=DIFF)
    assert (a.verdict, b.verdict) == (Verdict.REFUTED, Verdict.UNPROVEN)
    assert verifier.last_tokens == 2 * 15, "lo gastado se cuenta una vez"


def test_sin_impact_se_pide_todo_en_la_misma_vuelta(tmp_path: Path) -> None:
    llm = ScriptedLlm(_defects({"ids": ["a"], "verdict": "confirmed"}))
    _juzga(tmp_path, llm, _sitio("a"))
    pega = llm.calls[1]["prompt"]
    assert "lleva impact" in pega and "lleva trigger" in pega and "tres partes" in pega


def test_un_fallo_confirmado_sin_ninguna_cita_se_devuelve(tmp_path: Path) -> None:
    llm = ScriptedLlm(
        _defects({"ids": ["a"], "verdict": "confirmed", "impact": "failure", "evidence": ["ver"]})
    )
    _juzga(tmp_path, llm, _sitio("a"))
    assert len(llm.calls) == 2
    assert "a no trae ninguna cita ruta:linea" in llm.calls[1]["prompt"]


@pytest.mark.parametrize(
    "fields",
    [{"verdict": "confirmed", "impact": "upkeep"}, {"verdict": "refuted"}, {"verdict": "unproven"}],
)
def test_lo_que_no_se_publica_no_gasta_otro_turno_por_la_cita(
    tmp_path: Path, fields: dict[str, Any]
) -> None:
    llm = ScriptedLlm(_defects({"ids": ["a"], "evidence": [f"{OTRO}:1 texto"], **fields}))
    _juzga(tmp_path, llm, _sitio("a"))
    assert len(llm.calls) == 1


def test_lo_grave_se_devuelve_aunque_el_modelo_diga_que_es_de_mantenimiento(tmp_path: Path) -> None:
    # 097 D4: un `P0` cuenta como fallo diga lo que diga `impact`; su cita también.
    llm = ScriptedLlm(
        _defects(
            {
                "ids": ["a"],
                "verdict": "confirmed",
                "impact": "upkeep",
                "evidence": [f"{OTRO}:1 texto"],
            }
        )
    )
    (grave,) = _sitio("a")
    _juzga(tmp_path, llm, [grave.model_copy(update={"severity": Severity.P0})])
    assert len(llm.calls) == 2


def test_solo_el_unproven_del_modelo_queda_sin_decidir(tmp_path: Path) -> None:
    # D14: caer por la cita, o no contestar, no es «leí y no lo puedo decidir».
    llm = ScriptedLlm(
        _defects(
            {"ids": ["a"], "verdict": "unproven"},
            {"ids": ["b"], "evidence": [f"{OTRO}:1 texto"]},
        )
    )
    a, b, c = _juzga(tmp_path, llm, _sitio("a", "b", "c"))
    assert (a.undecided, b.undecided, c.undecided) == (True, False, False)
    assert _adjudicate(b).verdict is Verdict.UNPROVEN
    assert not _adjudicate(b).undecided
