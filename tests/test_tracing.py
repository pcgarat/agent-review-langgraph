"""Trazas de la review en LangSmith (079, bloque B).

Ningún test sale a la red. El cliente que graba es un `Client` real con las opciones
de producción (`client_options`): solo cambia el último paso, el envío, así que el
anonimizador y el recorte que se prueban son los de verdad.
"""

from __future__ import annotations

import json
import time
from collections.abc import Iterator
from typing import Any

import pytest
import requests
from langgraph.checkpoint.memory import InMemorySaver
from langsmith import Client, traceable
from langsmith import utils as ls_utils
from langsmith.schemas import LangSmithInfo

from agent_review import tracing
from agent_review.domain.models import (
    AutofixClass,
    DecisionOutcome,
    Finding,
    FindingDecision,
    HitlDecision,
    Owner,
    ReviewerResult,
    ReviewRequest,
    Severity,
)
from agent_review.graph.build import build_graph
from agent_review.paused_store import InMemoryPausedStore
from agent_review.policy.engine import PolicyEngine
from agent_review.ports.vcs import InlineAnchor, PullRequestInfo, ReviewMarker
from agent_review.queue import InMemoryReviewQueue
from agent_review.settings import Settings
from agent_review.worker.main import _consume, process_request

_KEY = "lsv2_pt_" + "a" * 32
_SECRET = "twg-secreto-de-prueba-123456"
# Una línea del diff que no puede salir entera en ningún *run* (decisión 8).
_CODE = "contrasena_del_banco = obtener_saldo(cuenta)"


class RecordingClient(Client):
    """`Client` con las opciones de producción que guarda lo que enviaría."""

    def __init__(self, key: Any) -> None:
        super().__init__(
            **tracing.client_options(key),
            auto_batch_tracing=False,
            info=LangSmithInfo(),
        )
        self.posts: list[dict[str, Any]] = []
        self.patches: list[dict[str, Any]] = []

    def _create_run(self, run_create: dict, **kwargs: Any) -> None:
        del kwargs
        self.posts.append(run_create)

    def _update_run(self, run_update: dict, **kwargs: Any) -> None:
        del kwargs
        self.patches.append(run_update)

    def runs(self) -> list[dict[str, Any]]:
        """Cada *run* con su alta y su cierre juntos."""
        merged: dict[str, dict[str, Any]] = {}
        for post in self.posts:
            merged[str(post["id"])] = dict(post)
        for patch in self.patches:
            run = merged.setdefault(str(patch["id"]), {})
            for field, value in patch.items():
                if value is not None:
                    run[field] = value
        return list(merged.values())


@pytest.fixture
def recorded(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[RecordingClient]]:
    made: list[RecordingClient] = []

    def factory(key: Any) -> RecordingClient:
        client = RecordingClient(key)
        made.append(client)
        return client

    monkeypatch.setattr(tracing.CLIENTS, "factory", factory)
    tracing.CLIENTS.close(0)
    yield made
    tracing.CLIENTS.close(0)


@pytest.fixture(autouse=True)
def sin_trazas_del_entorno(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    for name in ("LANGSMITH_TRACING", "LANGCHAIN_TRACING_V2", "LANGCHAIN_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    ls_utils.get_env_var.cache_clear()
    yield
    ls_utils.get_env_var.cache_clear()
    tracing.CLIENTS.close(0)


def _settings(**overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "langsmith_enabled": True,
        "langsmith_api_key": _KEY,
        "langsmith_endpoint": "https://eu.api.smith.langchain.com",
        "twg_bbc_token": _SECRET,
    }
    values.update(overrides)
    return Settings(**values)


class _Vcs:
    def __init__(self) -> None:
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
        return f"diff --git a/a.php b/a.php\n--- a/a.php\n+++ b/a.php\n@@ -0,0 +1,1 @@\n+{_CODE}\n"

    def resolve_inline_anchor(self, repo: str, pr_id: int, *, path: str, text: str):
        del repo, pr_id, text
        return InlineAnchor(path=path, line=1)

    def post_inline_comment(
        self, repo: str, pr_id: int, *, path: str, line: int, body: str, from_line=None
    ) -> None:
        del repo, pr_id, path, line, from_line
        self.inlines.append(body)

    def post_comment(self, repo: str, pr_id: int, body: str) -> None:
        del repo, pr_id
        self.comments.append(body)

    def post_task(self, repo: str, pr_id: int, body: str) -> None:  # pragma: no cover
        del repo, pr_id, body

    def list_review_markers(self, repo: str, pr_id: int) -> list[ReviewMarker]:
        del repo, pr_id
        return [ReviewMarker(id="", body=body) for body in self.inlines + self.comments]


@traceable(run_type="llm", name="modelo-falso")
def _fake_model_call(persona: str) -> str:
    """Hace de llamada al modelo: tiene que colgar de la rama de su persona (R3)."""
    return f"respuesta de {persona}"


class _Persona:
    def __init__(self, name: str) -> None:
        self.name = name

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
        _fake_model_call(self.name)
        return ReviewerResult(
            findings=[
                Finding(
                    id=f"f-{self.name}",
                    title="Saldo puede ser nulo",
                    severity=Severity.P2,
                    file="a.php",
                    line=1,
                    why_it_matters="Riesgo de null dereference",
                    autofix_class=AutofixClass.ADVISORY,
                    owner=Owner.HUMAN,
                    failure_scenario="escenario de prueba",
                    confidence=75,
                    evidence=["a.php:1 $x"],
                )
            ]
        )


def _graph(vcs: _Vcs, *, action: str = "report", personas: tuple[str, ...] = ("correctness",)):
    policy = PolicyEngine(
        {"version": 7, "default_action": action, "rules": []},
        max_autonomy="fix_with_approval",
    )
    return build_graph(
        vcs=vcs, reviewers=[_Persona(name) for name in personas], policy=policy
    ).compile(checkpointer=InMemorySaver())


def _request(**overrides: Any) -> ReviewRequest:
    values: dict[str, Any] = {
        "repo": "cqm/emotivoo-v2",
        "pr_id": 1,
        "head_sha": "abc",
        "pipeline_id": "7",
    }
    values.update(overrides)
    return ReviewRequest(**values)


def _review(settings: Settings | None, request: ReviewRequest, graph: Any, **kwargs: Any):
    snapshot = {"engine": "llm", "models": {"reviewer": "modelo-x", "verifier": None}}
    with tracing.job_context(settings, request, snapshot):
        return process_request(graph, request, dial_snapshot=snapshot, **kwargs)


def _roots(runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [run for run in runs if run.get("parent_run_id") is None]


def _metadata(run: dict[str, Any]) -> dict[str, Any]:
    return (run.get("extra") or {}).get("metadata") or {}


# --- dial apagado --------------------------------------------------------------


def test_dial_apagado_no_emite_ni_con_langsmith_tracing_en_el_entorno(
    monkeypatch: pytest.MonkeyPatch, recorded: list[RecordingClient]
) -> None:
    """Criterio 4: con el dial apagado no sale nada, aunque el entorno pida trazar."""
    sent: list[Any] = []
    monkeypatch.setattr(
        requests.adapters.HTTPAdapter, "send", lambda self, request, **kw: sent.append(request)
    )
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    monkeypatch.setenv("LANGCHAIN_TRACING_V2", "true")
    monkeypatch.setenv("LANGSMITH_API_KEY", _KEY)
    monkeypatch.setenv("LANGSMITH_ENDPOINT", "http://127.0.0.1:9")
    ls_utils.get_env_var.cache_clear()

    outcome = _review(_settings(langsmith_enabled=False), _request(), _graph(_Vcs()))

    from langchain_core.tracers.langchain import wait_for_all_tracers

    wait_for_all_tracers()
    assert not outcome.paused
    assert recorded == [], "no se monta ningún cliente"
    assert sent == [], "ni una petición a LangSmith"


def test_sin_ajustes_el_contexto_queda_apagado(recorded: list[RecordingClient]) -> None:
    """Un grafo inyectado (tests, `run_forever` sin runtime) no traza."""
    _review(None, _request(), _graph(_Vcs()))
    assert recorded == []


def test_sin_clave_no_hay_cliente(recorded: list[RecordingClient]) -> None:
    """Un despliegue que perdió la clave sigue revisando, sin traza."""
    outcome = _review(_settings(langsmith_api_key=""), _request(), _graph(_Vcs()))
    assert not outcome.paused
    assert recorded == []


# --- el árbol ------------------------------------------------------------------


def test_una_review_deja_el_arbol_de_sus_nodos(recorded: list[RecordingClient]) -> None:
    """Checkpoint B: la pasada es una traza con sus nodos, sus metadatos y etiquetas."""
    request = _request()
    _review(_settings(), request, _graph(_Vcs()))

    [client] = recorded
    runs = client.runs()
    [root] = _roots(runs)
    names = {run["name"] for run in runs}
    assert {"scope", "reviewer", "merge", "policy", "publish"} <= names
    assert all(run["trace_id"] == root["trace_id"] for run in runs)
    assert all(run.get("session_name") == "agent-review" for run in client.posts)

    metadata = _metadata(root)
    assert metadata["review_key"] == request.review_key
    assert metadata["thread_id"] == request.thread_id
    assert metadata["repo"] == "cqm/emotivoo-v2"
    assert metadata["engine"] == "llm"
    assert metadata["model_reviewer"] == "modelo-x"
    assert "model_verifier" not in metadata
    assert "llm" in (root.get("tags") or [])
    # Cada nodo hereda el hilo: así LangSmith junta las pasadas de la review.
    assert all(_metadata(run).get("thread_id") == request.thread_id for run in runs)


def test_el_fan_out_cuelga_cada_persona_de_su_traza(recorded: list[RecordingClient]) -> None:
    """R3: las ramas del `Send` y lo que llaman dentro no salen sueltos."""
    _review(_settings(), _request(), _graph(_Vcs(), personas=("correctness", "security")))

    runs = recorded[0].runs()
    [root] = _roots(runs)
    by_id = {str(run["id"]): run for run in runs}
    reviewers = [run for run in runs if run["name"] == "reviewer"]
    models = [run for run in runs if run["name"] == "modelo-falso"]
    assert len(reviewers) == 2
    assert len(models) == 2
    for model in models:
        assert model["trace_id"] == root["trace_id"]
        ancestors = []
        parent = model.get("parent_run_id")
        while parent is not None:
            ancestors.append(by_id[str(parent)]["name"])
            parent = by_id[str(parent)].get("parent_run_id")
        assert "reviewer" in ancestors, f"el modelo cuelga de {ancestors}"


def test_ningun_run_lleva_el_diff_ni_un_secreto(recorded: list[RecordingClient]) -> None:
    """Decisiones 7 y 8: el estado sale recortado y los secretos, tapados."""
    request = _request()

    @traceable(name="con-secreto")
    def leak(text: str) -> str:
        return text

    with tracing.job_context(_settings(), request, None):
        leak(f"token {_SECRET} y Authorization: Bearer abcdefgh12345678")
        process_request(_graph(_Vcs()), request)

    sent = json.dumps(recorded[0].posts + recorded[0].patches, default=str)
    assert _SECRET not in sent
    assert "abcdefgh12345678" not in sent
    assert _CODE not in sent, "el diff sale como tamaño y huella"
    assert "sha256:" in sent
    for run in recorded[0].runs():
        size = len(json.dumps(run, default=str).encode())
        assert size < 1_000_000, f"run {run['name']} de {size} bytes"


def test_modo_metadatos_deja_el_arbol_sin_contenido(recorded: list[RecordingClient]) -> None:
    """Q2: `metadatos` quita entradas y salidas y conserva metadatos y tokens."""
    request = _request()

    @traceable(run_type="llm", name="modelo-con-tokens")
    def model(prompt: str) -> str:
        from langsmith.run_helpers import get_current_run_tree

        run = get_current_run_tree()
        assert run is not None
        run.set(usage_metadata={"input_tokens": 11, "output_tokens": 3, "total_tokens": 14})
        return "respuesta"

    with tracing.job_context(_settings(langsmith_payloads="metadatos"), request, None):
        model(_CODE)
        process_request(_graph(_Vcs()), request)

    runs = recorded[0].runs()
    assert {"scope", "reviewer", "publish"} <= {run["name"] for run in runs}
    sent = json.dumps(recorded[0].posts + recorded[0].patches, default=str)
    assert _CODE not in sent
    assert "respuesta" not in sent
    [llm] = [run for run in runs if run["name"] == "modelo-con-tokens"]
    assert _metadata(llm)["usage_metadata"]["input_tokens"] == 11
    assert _metadata(llm)["review_key"] == request.review_key


# --- pausa y reanudación ---------------------------------------------------------


def test_pausa_y_reanudacion_comparten_el_hilo(recorded: list[RecordingClient]) -> None:
    """Criterio 2: dos trazas raíz, una por `graph.invoke`, con el mismo `thread_id`."""
    graph = _graph(_Vcs(), action="escalate")
    paused = InMemoryPausedStore()
    request = _request()

    first = _review(_settings(), request, graph, paused=paused)
    assert first.paused
    decision = HitlDecision(
        review_key=request.review_key,
        actor="alice",
        items=[FindingDecision(finding_id="f-correctness", outcome=DecisionOutcome.REJECTED)],
    )
    resumed = _review(
        _settings(), request.model_copy(update={"decision": decision}), graph, paused=paused
    )
    assert not resumed.paused

    roots = _roots(recorded[0].runs())
    assert len(roots) == 2
    assert roots[0]["trace_id"] != roots[1]["trace_id"]
    assert {_metadata(root)["thread_id"] for root in roots} == {request.thread_id}


def test_la_pasada_degradada_es_otro_hilo_con_la_misma_review(
    recorded: list[RecordingClient],
) -> None:
    """Decisión 5: `:partial` es otro hilo; `review_key` y la etiqueta la encuentran."""
    request = _request(degraded=True)
    _review(_settings(), request, _graph(_Vcs()))

    [root] = _roots(recorded[0].runs())
    assert _metadata(root)["thread_id"] == f"{request.review_key}:partial"
    assert _metadata(root)["review_key"] == request.review_key
    assert "degradada" in root["tags"]


# --- el worker -------------------------------------------------------------------


def test_consume_traza_la_review_con_los_ajustes_del_job(
    monkeypatch: pytest.MonkeyPatch, recorded: list[RecordingClient]
) -> None:
    """LS6: el job corre dentro del contexto de sus ajustes y vacía la cola al terminar."""
    flushed: list[float] = []
    monkeypatch.setattr(
        tracing, "flush", lambda timeout=tracing.FLUSH_TIMEOUT_S: flushed.append(timeout)
    )
    queue = InMemoryReviewQueue()
    request = _request(goldset="pr_3")

    _consume(
        queue,
        _graph(_Vcs()),
        request,
        max_attempts=1,
        dial_snapshot={"engine": "llm", "models": {}},
        trace_settings=_settings(),
    )

    [root] = _roots(recorded[0].runs())
    assert _metadata(root)["goldset"] == "pr_3"
    assert {"llm", "goldset"} <= set(root["tags"])
    assert flushed, "el finally del job vacía la cola de trazas"


def test_consume_sin_ajustes_de_traza_no_traza(recorded: list[RecordingClient]) -> None:
    _consume(InMemoryReviewQueue(), _graph(_Vcs()), _request(), max_attempts=1)
    assert recorded == []


# --- LangSmith no responde -------------------------------------------------------


def test_langsmith_inalcanzable_no_tumba_la_review(monkeypatch: pytest.MonkeyPatch) -> None:
    """Criterio 5: el envío en fondo falla y la review termina igual, sin esperar."""
    tracing.CLIENTS.close(0)
    vcs = _Vcs()
    started = time.monotonic()
    outcome = _review(_settings(langsmith_endpoint="http://127.0.0.1:9"), _request(), _graph(vcs))
    tracing.flush(timeout=0.5)
    tracing.close(timeout=0.5)

    assert not outcome.paused
    assert vcs.comments, "la review publicó su resumen"
    assert time.monotonic() - started < 30


class _TooManyRequests(requests.Session):
    def __init__(self) -> None:
        super().__init__()
        self.calls = 0

    def request(self, method: str, url: str, *args: Any, **kwargs: Any) -> requests.Response:
        del method, args, kwargs
        self.calls += 1
        response = requests.Response()
        response.status_code = 429
        response.url = url
        response._content = b'{"detail":"Monthly unique traces usage limit exceeded"}'
        return response


def test_langsmith_responde_429_y_la_review_sigue(monkeypatch: pytest.MonkeyPatch) -> None:
    """Decisión 6 y Q4: pasado el cupo, LangSmith rechaza y la review no se entera."""
    session = _TooManyRequests()
    monkeypatch.setattr(
        tracing.CLIENTS,
        "factory",
        lambda key: Client(**tracing.client_options(key), session=session, info=LangSmithInfo()),
    )
    tracing.CLIENTS.close(0)
    vcs = _Vcs()

    outcome = _review(_settings(), _request(), _graph(vcs))
    tracing.flush(timeout=2)
    tracing.close(timeout=0.5)

    assert not outcome.paused
    assert vcs.comments
    assert session.calls > 0, "el cliente intentó enviar"


# --- el cliente ------------------------------------------------------------------


def test_el_cliente_se_reutiliza_y_un_cambio_de_dial_lo_sustituye(
    recorded: list[RecordingClient],
) -> None:
    """Decisión 6: un hilo de envío por par, no uno por job."""
    request = _request()
    with tracing.job_context(_settings(), request):
        pass
    with tracing.job_context(_settings(), request):
        pass
    assert len(recorded) == 1
    with tracing.job_context(
        _settings(langsmith_endpoint="https://api.smith.langchain.com"), request
    ):
        pass
    assert len(recorded) == 2
    assert recorded[1].api_url == "https://api.smith.langchain.com"


def test_un_fallo_al_montar_el_cliente_deja_la_review_sin_traza(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def broken(key: Any) -> Client:
        raise ValueError("endpoint ilegible")

    monkeypatch.setattr(tracing.CLIENTS, "factory", broken)
    tracing.CLIENTS.close(0)
    outcome = _review(_settings(), _request(), _graph(_Vcs()))
    assert not outcome.paused


def test_redact_tapa_secretos_y_credenciales_habituales() -> None:
    text = (
        f"x {_SECRET} ghp_{'b' * 36} sk-{'c' * 20} "
        "https://x-access-token:supersecreto@github.com/o/r.git "
        '"Authorization": "Bearer zzzzzzzzzzzz"'
    )
    cleaned = tracing.redact(text, [_SECRET])
    for leaked in (_SECRET, "ghp_bbbb", "sk-cccc", "supersecreto", "zzzzzzzzzzzz"):
        assert leaked not in cleaned
    assert "https://x-access-token:***@github.com/o/r.git" in cleaned


def test_known_secrets_son_los_del_contrato() -> None:
    secrets = tracing.known_secrets(_settings())
    assert _SECRET in secrets
    assert _KEY in secrets
    assert "https://eu.api.smith.langchain.com" not in secrets
