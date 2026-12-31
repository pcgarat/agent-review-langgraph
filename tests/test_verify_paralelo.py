"""`verify` en paralelo (080 D3): orden, sumas, contexto de la traza y errores."""

from __future__ import annotations

import contextvars
import threading
import time
from typing import Any

import pytest
from test_graph import FakeVcs, StaticReviewer, make_finding

from agent_review.domain.models import Finding, Severity, ToolUsage
from agent_review.graph.build import _check_all, _Checked, build_graph
from agent_review.policy.engine import PolicyEngine
from agent_review.ports.verifier import Verdict, VerificationResult

_TRAZA: contextvars.ContextVar[str] = contextvars.ContextVar("traza", default="sin padre")


def _job(finding_id: str) -> tuple[str, Finding, dict[str, Any]]:
    return finding_id, make_finding(title=finding_id).model_copy(update={"id": finding_id}), {}


def _checked(finding_id: str, tokens: int = 10) -> _Checked:
    return _Checked(
        results=(VerificationResult(finding_id=finding_id, verdict=Verdict.REFUTED, reason="ok"),),
        tokens=tokens,
        cached=tokens // 2,
        usage=ToolUsage(turns=1, tool_calls=1, bytes_served=1, files_read=[finding_id]),
    )


class _Forking:
    """Verificador con `fork`: cuenta cuántas instancias se crean."""

    def __init__(self) -> None:
        self.forks = 0
        self._lock = threading.Lock()

    def fork(self) -> _Forking:
        with self._lock:
            self.forks += 1
        return self


def test_con_ancho_uno_va_en_serie_y_sin_hilos() -> None:
    threads: list[str] = []

    def check(port: Any, finding: Finding, extra: dict[str, Any]) -> _Checked:
        threads.append(threading.current_thread().name)
        return _checked(finding.id)

    port = _Forking()
    done = _check_all(port, [_job("a"), _job("b")], check, width=1)
    assert list(done) == ["a", "b"]
    assert set(threads) == {threading.current_thread().name}
    assert port.forks == 0


def test_sin_fork_va_en_serie() -> None:
    threads: list[str] = []

    def check(port: Any, finding: Finding, extra: dict[str, Any]) -> _Checked:
        threads.append(threading.current_thread().name)
        return _checked(finding.id)

    _check_all(object(), [_job("a"), _job("b"), _job("c")], check, width=3)
    assert set(threads) == {threading.current_thread().name}


def test_nunca_pasa_del_ancho_y_cada_rama_usa_su_fork() -> None:
    running = 0
    peak = 0
    lock = threading.Lock()

    def check(port: Any, finding: Finding, extra: dict[str, Any]) -> _Checked:
        nonlocal running, peak
        with lock:
            running += 1
            peak = max(peak, running)
        time.sleep(0.02)
        with lock:
            running -= 1
        return _checked(finding.id)

    port = _Forking()
    jobs = [_job(name) for name in "abcdefg"]
    done = _check_all(port, jobs, check, width=3)
    assert set(done) == set("abcdefg")
    assert peak == 3
    assert port.forks == 7


def test_cada_rama_hereda_el_contexto_del_nodo() -> None:
    # ADR-0075: la traza y el dial de LangSmith viajan en `contextvars`.
    seen: list[str] = []

    def check(port: Any, finding: Finding, extra: dict[str, Any]) -> _Checked:
        seen.append(_TRAZA.get())
        return _checked(finding.id)

    token = _TRAZA.set("nodo verify")
    try:
        _check_all(_Forking(), [_job("a"), _job("b"), _job("c")], check, width=3)
    finally:
        _TRAZA.reset(token)
    assert seen == ["nodo verify"] * 3


def test_un_error_para_el_reparto_y_relanza_el_del_primer_candidato() -> None:
    launched: list[str] = []
    release_a = threading.Event()

    def check(port: Any, finding: Finding, extra: dict[str, Any]) -> _Checked:
        launched.append(finding.id)
        if finding.id == "a":
            release_a.wait(timeout=2)
            raise TimeoutError("a")
        if finding.id == "b":
            try:
                raise ConnectionError("b")
            finally:
                release_a.set()
        return _checked(finding.id)

    with pytest.raises(TimeoutError, match="a"):
        _check_all(_Forking(), [_job(name) for name in "abcd"], check, width=2)
    # Tras el primer fallo no sale ningún candidato más.
    assert sorted(launched) == ["a", "b"]


class _SlowVerifier:
    """Verificador de grafo: el primer candidato tarda más, así llega el último."""

    name = "verifier"

    def __init__(self, calls: list[str]) -> None:
        self.calls = calls
        self.last_tokens = 0
        self.last_cached: int | None = None
        self.last_tool_usage: ToolUsage | None = None

    def fork(self) -> _SlowVerifier:
        return _SlowVerifier(self.calls)

    def verify(self, finding: Finding, **kwargs: Any) -> VerificationResult:
        del kwargs
        self.calls.append(finding.id)
        time.sleep(0.05 if finding.id == "p0" else 0.0)
        self.last_tokens = {"p0": 100, "p1": 20, "p1x": 3}[finding.id]
        self.last_cached = self.last_tokens // 2
        self.last_tool_usage = ToolUsage(
            turns=1, tool_calls=2, bytes_served=10, files_read=[f"{finding.id}.py"]
        )
        return VerificationResult(
            finding_id=finding.id,
            verdict=Verdict.REFUTED,
            evidence=["tests/FooTest.php:3 ok"],
            files_read=["tests/FooTest.php"],
            reason=finding.id,
        )


def _run_graph(width: int) -> dict[str, Any]:
    p0 = make_finding(title="critico", severity=Severity.P0).model_copy(update={"id": "p0"})
    p1 = make_finding(title="alto", severity=Severity.P1).model_copy(update={"id": "p1"})
    p1x = make_finding(title="alto-extra", severity=Severity.P1).model_copy(update={"id": "p1x"})
    graph = build_graph(
        vcs=FakeVcs(),
        reviewers=[StaticReviewer("correctness", [p0, p1, p1x])],
        policy=PolicyEngine.from_file("tests/fixtures/autonomy.yaml"),
        verifier=_SlowVerifier([]),
        verifier_max_findings=3,
        verifier_max_concurrent=width,
        verifier_require_verified_for=["P0", "P1"],
    ).compile()
    return graph.invoke({"request": {"repo": "r", "pr_id": 7, "head_sha": "abc"}, "findings": []})


def test_el_resultado_no_depende_del_orden_de_llegada() -> None:
    serie = _run_graph(1)
    paralelo = _run_graph(3)
    assert list(paralelo["verifications"]) == list(serie["verifications"])
    assert [f.id for f in paralelo["merged"]] == [f.id for f in serie["merged"]]
    assert paralelo["node_tokens"]["verify"] == serie["node_tokens"]["verify"] == 123
    assert paralelo["cached_tokens"]["verify"] == serie["cached_tokens"]["verify"] == 61
    assert paralelo["tool_usage"]["verify"] == serie["tool_usage"]["verify"]
    assert paralelo["tool_usage"]["verify"].files_read == ["p0.py", "p1.py", "p1x.py"]
