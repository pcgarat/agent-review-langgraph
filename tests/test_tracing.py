"""Trazas de la review en LangSmith (079, bloques B y C).

Ningún test sale a la red. El cliente que graba es un `Client` real con las opciones
de producción (`client_options`): solo cambia el último paso, el envío, así que el
anonimizador y el recorte que se prueban son los de verdad.
"""

from __future__ import annotations

import importlib
import json
import sys
import time
from collections.abc import Callable, Iterator
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
import requests
import yaml
from context_fakes import APP, APP_TEXT, build_fixture_reader
from langgraph.checkpoint.memory import InMemorySaver
from langsmith import Client, traceable
from langsmith import utils as ls_utils
from langsmith.schemas import LangSmithInfo

from agent_review import tracing
from agent_review.adapters.claude_artifact import ClaudeArtifactReviewer, ClaudeArtifactStore
from agent_review.adapters.claude_client import HttpClaudeRunner
from agent_review.adapters.openai_llm import OpenAiCompatibleLlm
from agent_review.adapters.tool_loop import ReviewToolsOptions, run_tool_loop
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
from agent_review.models_config import load_models_config
from agent_review.models_registry import ModelRegistry, TracedLlm
from agent_review.paused_store import InMemoryPausedStore
from agent_review.policy.engine import PolicyEngine
from agent_review.ports.claude import ClaudeQuotaExceeded
from agent_review.ports.context import ContextLimits
from agent_review.ports.llm import LlmReply, LlmTruncatedError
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
        del repo, pr_id, path, line, commit_id, from_line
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
    assert metadata["thread_id"] == "cqm~emotivoo-v2:1:abc:7"
    assert metadata["repo"] == "cqm/emotivoo-v2"
    assert metadata["engine"] == "llm"
    assert metadata["model_reviewer"] == "modelo-x"
    assert "model_verifier" not in metadata
    assert "llm" in (root.get("tags") or [])
    # Cada nodo hereda el hilo: así LangSmith junta las pasadas de la review. Sin
    # `/`, que la interfaz de LangSmith lista pero no abre (decisión 5, enmienda).
    assert all(_metadata(run).get("thread_id") == "cqm~emotivoo-v2:1:abc:7" for run in runs)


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
    assert {_metadata(root)["thread_id"] for root in roots} == {
        tracing.langsmith_thread(request.thread_id)
    }


def test_la_pasada_degradada_es_otro_hilo_con_la_misma_review(
    recorded: list[RecordingClient],
) -> None:
    """Decisión 5: `:partial` es otro hilo; `review_key` y la etiqueta la encuentran."""
    request = _request(degraded=True)
    _review(_settings(), request, _graph(_Vcs()))

    [root] = _roots(recorded[0].runs())
    assert _metadata(root)["thread_id"] == "cqm~emotivoo-v2:1:abc:7:partial"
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

    def unreachable(self: Any, request: Any, **kwargs: Any) -> Any:
        raise requests.ConnectionError("LangSmith no responde")

    # El endpoint es el publicado (solo vale la API de LangSmith); falla la red.
    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", unreachable)
    tracing.CLIENTS.close(0)
    vcs = _Vcs()
    started = time.monotonic()
    outcome = _review(_settings(), _request(), _graph(vcs))
    assert tracing.CLIENTS._client is not None, "la review montó el cliente"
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


def test_known_secrets_incluye_el_token_de_twg_sustituido(tmp_path: Path) -> None:
    """El worker usa el token del fichero; `TWG_BBC_TOKEN` se queda con el anterior."""
    rotated = "ATATT3xFfGF0rotadodesdeelpanel"
    token_file = tmp_path / "twg-token"
    token_file.write_text(rotated + "\n", encoding="utf-8")

    secrets = tracing.known_secrets(_settings(twg_bbc_token_file=str(token_file)))

    assert rotated in secrets
    assert _SECRET in secrets
    assert rotated not in tracing.redact(f"error con {rotated}", secrets)


@pytest.mark.parametrize(
    "text",
    [
        "acme~desk-booking-application:12:abcdef",
        "task-implementation-details",
        "risk-assessment-for-the-change",
    ],
)
def test_redact_no_tapa_palabras_que_contienen_un_prefijo_de_token(text: str) -> None:
    """`sk-` dentro de `desk-` no es una clave: el hilo y el repo salen intactos."""
    assert tracing.redact(text, []) == text


@pytest.mark.parametrize(
    "endpoint",
    ["https://eu.api.smith.langchain.com", "https://api.smith.langchain.com/"],
)
def test_endpoint_de_langsmith_valido(endpoint: str) -> None:
    assert tracing.endpoint_problem(endpoint) is None


@pytest.mark.parametrize(
    "endpoint",
    [
        "",
        "   ",
        "http://eu.api.smith.langchain.com",
        "https://attacker.example",
        "https://api.smith.langchain.com.attacker.example",
        "https://evilapi.smith.langchain.com",
        "https://user:pass@eu.api.smith.langchain.com",
        "https://eu.api.smith.langchain.com:8443",
    ],
)
def test_endpoint_de_langsmith_que_no_vale(endpoint: str) -> None:
    """El endpoint recibe la clave y los prompts: solo la API https de LangSmith.

    Vacío tampoco: el SDK lo toma por ausente y manda las trazas a EE. UU.
    """
    assert tracing.endpoint_problem(endpoint) is not None
    assert tracing.client_key(_settings(langsmith_endpoint=endpoint)) is None


# --- bloque C: las fronteras -----------------------------------------------------


class _Model:
    """`LlmPort` falso: guarda lo que recibe y responde con `usage`."""

    def __init__(
        self,
        replies: list[LlmReply] | None = None,
        error: BaseException | None = None,
    ) -> None:
        self.replies = replies or [
            LlmReply(
                text='{"findings": []}',
                prompt_tokens=120,
                completion_tokens=40,
                reasoning_tokens=25,
                cached_tokens=100,
                finish_reason="stop",
            )
        ]
        self.error = error
        self.calls: list[dict[str, Any]] = []

    def complete(self, **kwargs: Any) -> LlmReply:
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        return self.replies[min(len(self.calls), len(self.replies)) - 1]


def _traced(inner: Any) -> TracedLlm:
    return TracedLlm(inner, name="modelo-a", provider="nan", api_model="deepseek-v4-flash")


@traceable(name="reviewer")
def _in_node(call: Callable[[], Any]) -> Any:
    """Hace de nodo: el *run* de la frontera tiene que colgar de él."""
    return call()


def _named(runs: list[dict[str, Any]], name: str) -> list[dict[str, Any]]:
    return [run for run in runs if run["name"] == name]


def _seconds(run: dict[str, Any]) -> float:
    """Duración de un *run*: el SDK manda las fechas como texto ISO."""
    start, end = (datetime.fromisoformat(str(run[key])) for key in ("start_time", "end_time"))
    return (end - start).total_seconds()


def _sent(client: RecordingClient) -> str:
    return json.dumps(client.posts + client.patches, default=str)


def test_el_modelo_deja_un_run_llm_con_su_usage(recorded: list[RecordingClient]) -> None:
    """LS8: prompt, respuesta, tokens traducidos y proveedor, colgado de su nodo."""
    model = _traced(_Model())
    with tracing.job_context(_settings(), _request()):
        reply = _in_node(
            lambda: model.complete(system="Eres un revisor.", prompt="Revisa.", max_tokens=900)
        )

    assert reply.text == '{"findings": []}'
    runs = recorded[0].runs()
    [node] = _named(runs, "reviewer")
    [llm] = _named(runs, "modelo-a")
    assert llm["run_type"] == "llm"
    assert str(llm["parent_run_id"]) == str(node["id"])
    assert llm["inputs"]["messages"] == [
        {"role": "system", "content": "Eres un revisor."},
        {"role": "user", "content": "Revisa."},
    ]
    assert llm["outputs"]["choices"][0]["message"]["content"] == '{"findings": []}'
    assert llm["outputs"]["choices"][0]["finish_reason"] == "stop"
    metadata = _metadata(llm)
    assert metadata["ls_provider"] == "nan"
    assert metadata["ls_model_name"] == "deepseek-v4-flash"
    assert metadata["ls_max_tokens"] == 900
    assert metadata["usage_metadata"] == {
        "input_tokens": 120,
        "output_tokens": 40,
        "total_tokens": 160,
        "input_token_details": {"cache_read": 100},
        "output_token_details": {"reasoning": 25},
    }
    assert _seconds(llm) >= 0


def test_cache_no_medida_no_se_inventa_un_cero() -> None:
    usage = tracing.usage_metadata(LlmReply(text="", prompt_tokens=3, completion_tokens=1))
    assert usage == {"input_tokens": 3, "output_tokens": 1, "total_tokens": 4}


def test_el_registro_envuelve_el_adaptador_y_traduce_el_usage_del_proveedor(
    recorded: list[RecordingClient],
) -> None:
    """`ModelRegistry._build` siempre devuelve `TracedLlm`; el `usage` sale del JSON real."""
    config = load_models_config(
        yaml.safe_load(
            "version: 1\n"
            "providers:\n"
            "  nan: {base_url: 'https://api.nan.test/v1', api_key: sk-prueba}\n"
            "models:\n"
            "  modelo-a: {provider: nan, kind: chat, api_model: deepseek-v4-flash}\n"
        )
    )
    registry = ModelRegistry(config, env={}, roles={"correctness": "modelo-a"})
    port = registry.port_for("correctness")
    assert isinstance(port, TracedLlm)
    assert isinstance(port.inner, OpenAiCompatibleLlm)

    def provider(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "hola"}, "finish_reason": "stop"}],
                "usage": {
                    "prompt_tokens": 50,
                    "completion_tokens": 9,
                    "prompt_tokens_details": {"cached_tokens": 32},
                    "completion_tokens_details": {"reasoning_tokens": 4},
                },
            },
        )

    port.inner._client = httpx.Client(transport=httpx.MockTransport(provider))
    with tracing.job_context(_settings(), _request()):
        reply = port.complete(system="s", prompt="p", max_tokens=100)

    [llm] = _named(recorded[0].runs(), "modelo-a")
    usage = _metadata(llm)["usage_metadata"]
    assert usage["input_tokens"] == reply.prompt_tokens == 50
    assert usage["output_tokens"] == reply.completion_tokens == 9
    assert usage["input_token_details"] == {"cache_read": 32}
    assert usage["output_token_details"] == {"reasoning": reply.reasoning_tokens}
    assert _metadata(llm)["ls_model_name"] == "deepseek-v4-flash"


def test_un_llm_error_cierra_el_run_con_error_y_se_relanza_tal_cual(
    recorded: list[RecordingClient],
) -> None:
    """LS8: el bucle distingue el corte por presupuesto; el decorador no lo cambia."""
    original = LlmTruncatedError("corte sin contenido", capped_from=4000)
    model = _traced(_Model(error=original))
    with tracing.job_context(_settings(), _request()), pytest.raises(LlmTruncatedError) as raised:
        model.complete(system="s", prompt="p", max_tokens=100)

    assert raised.value is original
    assert raised.value.capped_from == 4000
    [llm] = _named(recorded[0].runs(), "modelo-a")
    assert "LlmTruncatedError" in llm["error"]
    assert "usage_metadata" not in _metadata(llm)


def test_sin_traza_el_decorador_no_emite_y_delega_igual(recorded: list[RecordingClient]) -> None:
    inner = _Model()
    model = _traced(inner)
    reply = model.complete(system="s", prompt="p", max_tokens=10)
    with tracing.job_context(_settings(langsmith_enabled=False), _request()):
        model.complete(system="s", prompt="p", max_tokens=10)

    assert reply.total_tokens == 160
    assert len(inner.calls) == 2
    assert recorded == []
    # Lo que el adaptador expone además de `complete` sigue a la vista.
    assert model.calls is inner.calls


def test_un_fallo_del_sdk_al_abrir_el_run_no_tumba_la_llamada(
    monkeypatch: pytest.MonkeyPatch, recorded: list[RecordingClient]
) -> None:
    import langsmith

    def broken(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("SDK roto")

    monkeypatch.setattr(langsmith, "trace", broken)
    inner = _Model()
    with tracing.job_context(_settings(), _request()):
        reply = _traced(inner).complete(system="s", prompt="p", max_tokens=10)
    assert reply.text == '{"findings": []}'
    assert len(inner.calls) == 1


def _harness() -> Any:
    """El harness del gold set vive en `tests/eval`, fuera del `sys.path` de este fichero."""
    folder = str(Path(__file__).resolve().parent / "eval")
    if folder not in sys.path:
        sys.path.insert(0, folder)
    return importlib.import_module("harness")


def test_las_grabaciones_del_gold_set_no_cambian_con_el_decorador(
    recorded: list[RecordingClient],
) -> None:
    """LS11 y ADR-0017: con y sin `TracedLlm`, la misma llamada y el mismo *fingerprint*."""
    harness = _harness()
    call = {
        "system": "Eres un revisor.",
        "prompt": "Revisa el PR.",
        "max_tokens": 4000,
        "json_mode": "json_schema",
        "response_schema": {"type": "object"},
    }

    def record(port: Any) -> Any:
        recording = harness.Recording(case="pr_3", case_fingerprint="sha256:caso", calls={})
        harness.RecordingLlm(port, recording, role="correctness").complete(**call)
        return recording

    bare = _Model()
    plain = record(bare)
    wrapped = _Model()
    with tracing.job_context(_settings(), _request(goldset="pr_3")):
        traced = record(_traced(wrapped))

    assert _named(recorded[0].runs(), "modelo-a"), "la llamada se trazó"
    assert list(traced.calls) == list(plain.calls)
    assert wrapped.calls == bare.calls
    assert "on_reasoning" not in wrapped.calls[0], "solo se pasa si alguien escucha"


def test_ninguna_frontera_saca_un_secreto(recorded: list[RecordingClient]) -> None:
    """Criterio 7: modelo, lectura y runner pasan por el anonimizador."""
    model = _traced(_Model(replies=[LlmReply(text=f"eco {_SECRET}", prompt_tokens=1)]))

    def runner_ok(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(200, json={"stdout": f"stdout con {_SECRET}"})

    runner = HttpClaudeRunner(
        url="http://claude-runner",
        token=_SECRET,
        timeout_s=1,
        client=httpx.Client(transport=httpx.MockTransport(runner_ok)),
    )
    with tracing.job_context(_settings(), _request()):
        model.complete(system=f"clave {_SECRET}", prompt="ghp_" + "x" * 36, max_tokens=10)
        runner.run(repo="r", pr_id=1, head_sha="h", base_sha="b", instructions=f"usa {_SECRET}")

    sent = _sent(recorded[0])
    assert {"modelo-a", "claude-runner"} <= {run["name"] for run in recorded[0].runs()}
    assert _SECRET not in sent
    assert "ghp_xxxx" not in sent


def test_el_prompt_del_modelo_pasa_entero_aunque_sea_grande(
    recorded: list[RecordingClient],
) -> None:
    """Decisión 3 del plan: el tope de 256 KiB es para el estado, no para el prompt."""
    prompt = (_CODE + "\n") * (tracing.MAX_TEXT_BYTES // len(_CODE) + 10)
    assert len(prompt.encode()) > tracing.MAX_TEXT_BYTES
    with tracing.job_context(_settings(), _request()):
        _traced(_Model()).complete(system="s", prompt=prompt, max_tokens=10)

    [llm] = _named(recorded[0].runs(), "modelo-a")
    assert llm["inputs"]["messages"][1]["content"] == prompt


def test_modo_metadatos_conserva_los_tokens_del_modelo(recorded: list[RecordingClient]) -> None:
    """LS11: sin prompt ni respuesta, pero con `usage_metadata` y el modelo."""
    with tracing.job_context(_settings(langsmith_payloads="metadatos"), _request()):
        _traced(_Model()).complete(system="s", prompt=_CODE, max_tokens=10)

    [llm] = _named(recorded[0].runs(), "modelo-a")
    assert _CODE not in _sent(recorded[0])
    assert '{"findings": []}' not in _sent(recorded[0])
    assert _metadata(llm)["usage_metadata"]["output_tokens"] == 40
    assert _metadata(llm)["ls_model_name"] == "deepseek-v4-flash"


def test_cada_lectura_del_bucle_es_un_run_tool_con_ruta_y_tamano(
    tmp_path: Path, recorded: list[RecordingClient]
) -> None:
    """LS9: la herramienta da nombre al *run*; el contenido no viaja, el tamaño sí."""
    model = _traced(
        _Model(
            replies=[
                LlmReply(text=json.dumps({"tools": [{"tool": "read_file", "path": APP}]})),
                LlmReply(text=json.dumps({"tools": [{"tool": "borrar", "path": APP}]})),
                LlmReply(text=json.dumps({"findings": []})),
            ]
        )
    )
    with tracing.job_context(_settings(), _request()):
        _in_node(
            lambda: run_tool_loop(
                model,
                system="Eres un revisor.",
                prompt="Revisa el PR.",
                reader=build_fixture_reader(tmp_path),
                limits=ContextLimits(),
                options=ReviewToolsOptions(),
                is_final=lambda data: "findings" in data,
                review_key="r:1",
            )
        )

    runs = recorded[0].runs()
    [node] = _named(runs, "reviewer")
    [read] = _named(runs, "read_file")
    [unknown] = _named(runs, "borrar")
    assert read["run_type"] == "tool"
    assert str(read["parent_run_id"]) == str(node["id"])
    assert read["inputs"] == {"tool": "read_file", "args": {"tool": "read_file", "path": APP}}
    assert read["outputs"]["bytes_served"] >= len(APP_TEXT.strip())
    assert read["outputs"]["error"] is False
    assert unknown["outputs"]["error"] is True
    assert len(_named(runs, "modelo-a")) == 3
    # El fichero leído va en el prompt del turno siguiente, no en el *run* de la lectura.
    assert APP_TEXT.strip() not in json.dumps(read, default=str)


def test_la_llamada_al_runner_es_un_run_con_su_duracion(recorded: list[RecordingClient]) -> None:
    """LS10: la duración y el resultado; ni tokens ni el token del runner."""

    def ok(request: httpx.Request) -> httpx.Response:
        del request
        time.sleep(0.01)
        return httpx.Response(200, json={"stdout": "[]"})

    runner = HttpClaudeRunner(
        url="http://claude-runner",
        token="t",
        timeout_s=1,
        client=httpx.Client(transport=httpx.MockTransport(ok)),
    )
    with tracing.job_context(_settings(), _request()):
        assert runner.run(repo="r", pr_id=1, head_sha="h", base_sha="b", model="opus") == "[]"

    [run] = _named(recorded[0].runs(), "claude-runner")
    assert run["outputs"] == {"stdout": "[]"}
    assert run["inputs"]["head_sha"] == "h"
    assert _metadata(run)["ls_model_name"] == "opus"
    assert "usage_metadata" not in _metadata(run)
    assert _seconds(run) >= 0.01


def test_un_fallo_del_runner_queda_en_el_run_y_se_relanza(
    recorded: list[RecordingClient],
) -> None:
    def cupo(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(429, text="quota")

    runner = HttpClaudeRunner(
        url="http://claude-runner",
        token="t",
        timeout_s=1,
        client=httpx.Client(transport=httpx.MockTransport(cupo)),
    )
    with tracing.job_context(_settings(), _request()), pytest.raises(ClaudeQuotaExceeded):
        runner.run(repo="r", pr_id=1, head_sha="h", base_sha="b")

    [run] = _named(recorded[0].runs(), "claude-runner")
    assert "ClaudeQuotaExceeded" in run["error"]


def test_una_review_del_motor_claude_deja_sus_nodos_y_la_llamada_al_runner(
    tmp_path: Path, recorded: list[RecordingClient]
) -> None:
    """Criterio 3: la llamada va antes del grafo, como traza propia en el mismo hilo."""
    calls: list[str] = []

    def ok(request: httpx.Request) -> httpx.Response:
        calls.append(json.loads(request.content)["head_sha"])
        stdout = json.dumps({"status": "complete", "findings": [], "pre_existing_findings": []})
        return httpx.Response(200, json={"stdout": stdout})

    store = ClaudeArtifactStore(root=tmp_path)
    runner = HttpClaudeRunner(
        url="http://claude-runner",
        token="t",
        timeout_s=1,
        client=httpx.Client(transport=httpx.MockTransport(ok)),
    )
    graph = build_graph(
        vcs=_Vcs(),
        reviewers=[ClaudeArtifactReviewer(store)],
        policy=PolicyEngine({"version": 7, "default_action": "report", "rules": []}),
    ).compile(checkpointer=InMemorySaver())
    request = _request()
    snapshot = {"engine": "claude", "models": {}}

    with tracing.job_context(_settings(), request, snapshot):
        outcome = process_request(
            graph,
            request,
            claude_runner=runner,
            claude_store=store,
            dial_snapshot=snapshot,
        )

    assert not outcome.paused
    assert calls == [request.head_sha]
    runs = recorded[0].runs()
    [call] = _named(runs, "claude-runner")
    assert call.get("parent_run_id") is None
    assert {"scope", "reviewer", "publish"} <= {run["name"] for run in runs}
    assert {_metadata(root)["thread_id"] for root in _roots(runs)} == {
        tracing.langsmith_thread(request.thread_id)
    }
    assert "claude" in call["tags"]


# --- el hilo de LangSmith ---------------------------------------------------------


def test_el_hilo_de_langsmith_no_lleva_barra() -> None:
    """Enmienda a la decisión 5: LangSmith lista un hilo con `/` pero no lo abre."""
    assert tracing.langsmith_thread("cqm/emotivoo-v2:42:abc:7") == "cqm~emotivoo-v2:42:abc:7"
    assert tracing.langsmith_thread("goldset/s-reembolso:1:head:gold-1:partial") == (
        "goldset~s-reembolso:1:head:gold-1:partial"
    )


def test_el_checkpointer_conserva_su_hilo(recorded: list[RecordingClient]) -> None:
    """Solo cambia el hilo de LangSmith: el estado sigue bajo la `review_key`."""
    graph = _graph(_Vcs())
    request = _request()
    _review(_settings(), request, graph)

    state = graph.get_state({"configurable": {"thread_id": request.thread_id}})
    assert state.values["request"].review_key == request.review_key
    renamed = graph.get_state(
        {"configurable": {"thread_id": tracing.langsmith_thread(request.thread_id)}}
    )
    assert not renamed.values
