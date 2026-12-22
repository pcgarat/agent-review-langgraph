"""API de la ficha de una review (iniciativa 029, bloque A: A1-A3).

Cubre el recurso agregado `GET /api/reviews/{review_key}` con sus tres causas de
`404` y su caso contrario, la ausencia de streams (solo se informa de la
disponibilidad) y las revisiones fijadas en `GET /api/config`. Los fakes se
inyectan en `app.state`, como en `test_web.py`: ni Redis ni Postgres.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from panel_accounts import AuthedClient

from agent_review.claude_activity import ClaudeActivity
from agent_review.config_store import MemoryConfigStore
from agent_review.domain.models import FindingAction, PendingDecision, Severity
from agent_review.domain.trace import ReviewTrace, TraceNode
from agent_review.ports.reasoning import InMemoryReasoningSink
from agent_review.settings import get_settings
from agent_review.web.main import app
from agent_review.web.read_model import (
    ActiveNode,
    ActiveReview,
    DeadLetterItem,
    PanelState,
    ParkedItem,
    PausedGroups,
    PausedItem,
    QueueItem,
    RedisPanelReadModel,
    ReviewPresence,
    presence_from_state,
)
from agent_review.web.runner_client import RunnerConsoleClient

client = AuthedClient(app)

_MOMENT = datetime(2026, 10, 16, 10, 0, tzinfo=UTC)
_REVIEW_KEY = "cqm/emotivoo-v2:42:abc:7"
_FIX_KEY = "cqm/emotivoo-v2:39:bbb:4"
_DEAD_KEY = "cqm/emotivoo-v2:38:ccc:3"


class FakeReadModel:
    """Read model en memoria con trazas, log y revisiones fijadas configurables."""

    def __init__(self) -> None:
        self.panel_state = PanelState(generated_at=_MOMENT)
        self.traces: dict[str, ReviewTrace] = {}
        self.extra_notes: dict[str, list[str]] = {}
        self.journal_lines: dict[str, list[str]] = {}
        self.pins: list[tuple[str, int]] | None = []
        self.choices: dict[str, tuple[str, dict[str, str | None]]] = {}
        self.segments: dict[str, list[dict[str, object]]] = {}
        # Reviews que siguen en cola, en curso, aparcadas o en pausa (040 D4).
        self.in_flight: set[str] = set()

    def state(self) -> PanelState:
        return self.panel_state

    def presence(self, review_key: str) -> ReviewPresence:
        ops = presence_from_state(self.panel_state, review_key)
        if review_key in self.in_flight:
            return ops.model_copy(update={"tracked": True})
        return ops

    def trace(self, review_key: str) -> ReviewTrace | None:
        return self.traces.get(review_key)

    def notes(self, review_key: str) -> list[str]:
        return self.extra_notes.get(review_key, [])

    def journal(self, review_key: str) -> list[str]:
        return self.journal_lines.get(review_key, [])

    def dial_pins(self) -> list[tuple[str, int]] | None:
        return self.pins

    def review_choice(self, review_key: str) -> tuple[str, dict[str, str | None]] | None:
        return self.choices.get(review_key)

    def dial_segments(self, review_key: str) -> list[dict[str, object]]:
        return self.segments.get(review_key, [])


class _ConsoleProhibida(RunnerConsoleClient):
    """Cliente que falla si alguien abre el stream: la ficha solo pregunta si existe."""

    def __init__(self) -> None:
        super().__init__(base_url="http://runner", token="t0k")

    def open(self, run_key: str):  # type: ignore[no-untyped-def]
        raise AssertionError(f"la ficha no debe abrir el SSE de {run_key}")


def _pending(finding_id: str = "f1") -> PendingDecision:
    return PendingDecision(
        finding_id=finding_id,
        proposed_action=FindingAction.ESCALATE,
        reason="r",
        matched_rule="rule",
        policy_version="1",
        title="Falta validar el DNI",
        file="src/App.php",
        line=10,
        severity=Severity.P1,
        why_it_matters="un DNI mal formado llega a la base de datos",
    )


def _trace(review_key: str = _REVIEW_KEY) -> ReviewTrace:
    return ReviewTrace(
        review_key=review_key,
        thread_id=review_key,
        state="completed",
        nodes=[
            TraceNode(name="scope", index=0, started_at=_MOMENT, writes=["scope"]),
            TraceNode(name="reviewer", index=1, started_at=_MOMENT),
        ],
        next=[],
        pause_kind=None,
        updated_at=_MOMENT,
    )


@pytest.fixture
def model(monkeypatch: pytest.MonkeyPatch) -> FakeReadModel:
    fake = FakeReadModel()
    monkeypatch.setattr(app.state, "read_model", fake, raising=False)
    monkeypatch.setattr(app.state, "console", _ConsoleProhibida(), raising=False)
    monkeypatch.setattr(app.state, "reasoning", None, raising=False)
    # Sin anuncio del worker: la ficha no abre Redis para comparar modelos.
    monkeypatch.setattr(app.state, "engines_reader", lambda: None, raising=False)
    # El motor por defecto de los tests es `llm`: sin CLI no hay actividad que enseñar.
    monkeypatch.setattr(get_settings(), "review_engine", "llm")
    return fake


# --- A1: el recurso agregado -----------------------------------------------------


def test_la_ficha_devuelve_todos_los_campos(model: FakeReadModel) -> None:
    model.traces[_REVIEW_KEY] = _trace()
    model.extra_notes[_REVIEW_KEY] = ["Fuente estática standards: missing."]
    model.journal_lines[_REVIEW_KEY] = ["empieza el nodo scope"]
    model.panel_state.paused = PausedGroups(
        human=[
            PausedItem(
                review_key=_REVIEW_KEY,
                kind="human",
                created_at=_MOMENT,
                state="PAUSED",
                pending=[_pending()],
                command_hint="agent_review decide …",
            )
        ]
    )

    response = client.get(f"/api/reviews/{_REVIEW_KEY}")

    assert response.status_code == 200
    body = response.json()
    assert body["review_key"] == _REVIEW_KEY
    assert body["trace"]["state"] == "completed"
    assert [node["name"] for node in body["trace"]["nodes"]] == ["scope", "reviewer"]
    assert body["paused"]["kind"] == "human"
    assert body["paused"]["pending"][0]["finding_id"] == "f1"
    assert body["notes"] == ["Fuente estática standards: missing."]
    assert body["journal"] == ["empieza el nodo scope"]
    # Sin pausa de fix no hay run_key: la consola no está disponible aunque el
    # cliente del runner sí lo esté.
    assert body["console_available"] is False
    assert body["reasoning_available"] is False
    assert body["claude"] is None


def test_la_ficha_con_todo_poblado_incluye_canales_y_claude(
    model: FakeReadModel, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """El caso completo de A1: traza, pausa, log, consola, razonamiento y CLI."""
    from agent_review.ports.reasoning import InMemoryReasoningSink, ReasoningEvent

    monkeypatch.setattr(get_settings(), "review_engine", "claude")
    session = tmp_path / "session.json"
    monkeypatch.setattr(get_settings(), "claude_session_path", str(session))
    sha = "d" * 40
    key = f"acme/app:9:{sha}"
    model.traces[key] = _trace(key)
    model.extra_notes[key] = ["Fuente estática standards: missing."]
    model.journal_lines[key] = ["empieza el CLI"]
    model.panel_state.paused = PausedGroups(
        fix=[
            PausedItem(
                review_key=key,
                kind="fix",
                created_at=_MOMENT,
                state="VERIFYING",
                jobs=[{"run_key": "r:f2:1", "finding_id": "f2"}],
            )
        ]
    )
    sink = InMemoryReasoningSink()
    sink.emit(key, ReasoningEvent("start", "correctness", 1, 1))
    monkeypatch.setattr(app.state, "reasoning", sink, raising=False)
    activity = ClaudeActivity(session, repo="acme/app", pr_id=9, head_sha=sha)
    activity.start()
    # El runner crea el log vacío antes de la primera línea: sin contenido no hay
    # nada que seguir por SSE (`events_available` es `False`, ADR-0036).
    activity.append('{"evento": "primera linea"}')

    body = client.get(f"/api/reviews/{key}").json()

    assert set(body) == {
        "review_key",
        "trace",
        "paused",
        "in_dead",
        "tracked",
        "notes",
        "journal",
        "console_available",
        "reasoning_available",
        "engine",
        "models",
        "claude",
        "running",
        "dial_segments",
        "dial_revision_changed",
        "pinned_drift",
        "launch",
        "langsmith_url",
    }
    assert body["paused"]["kind"] == "fix"
    assert body["console_available"] is True
    assert body["reasoning_available"] is True
    assert body["claude"]["available"] is True
    assert body["claude"]["events_available"] is True
    # `start()` deja creado el fichero de líneas aunque aún no tenga texto.
    assert body["claude"]["download_available"] is True


def test_la_ficha_sin_traza_pero_con_log_es_200(model: FakeReadModel) -> None:
    model.extra_notes[_REVIEW_KEY] = ["Claude: empieza el CLI para abc."]

    response = client.get(f"/api/reviews/{_REVIEW_KEY}")

    assert response.status_code == 200
    body = response.json()
    assert body["trace"] is None
    assert body["paused"] is None
    assert body["notes"] == ["Claude: empieza el CLI para abc."]


def test_la_consola_esta_disponible_con_un_run_key_de_fix(model: FakeReadModel) -> None:
    model.traces[_FIX_KEY] = _trace(_FIX_KEY)
    model.panel_state.paused = PausedGroups(
        fix=[
            PausedItem(
                review_key=_FIX_KEY,
                kind="fix",
                created_at=_MOMENT,
                state="VERIFYING",
                jobs=[{"run_key": "r:f2:1", "finding_id": "f2"}],
            )
        ]
    )

    body = client.get(f"/api/reviews/{_FIX_KEY}").json()

    assert body["console_available"] is True
    assert body["paused"]["kind"] == "fix"


def test_el_razonamiento_se_informa_si_hay_lector_y_eventos(
    model: FakeReadModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    from agent_review.ports.reasoning import ReasoningEvent

    model.traces[_REVIEW_KEY] = _trace()
    sink = InMemoryReasoningSink()
    sink.emit(_REVIEW_KEY, ReasoningEvent("start", "correctness", 1, 1))
    monkeypatch.setattr(app.state, "reasoning", sink, raising=False)

    assert client.get(f"/api/reviews/{_REVIEW_KEY}").json()["reasoning_available"] is True


def test_el_claude_de_la_ficha_sale_de_la_actividad_del_cli(
    model: FakeReadModel, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(get_settings(), "review_engine", "claude")
    session = tmp_path / "session.json"
    monkeypatch.setattr(get_settings(), "claude_session_path", str(session))
    sha = "c" * 40
    key = f"acme/app:9:{sha}"
    model.extra_notes[key] = ["Claude: empieza el CLI."]
    activity = ClaudeActivity(session, repo="acme/app", pr_id=9, head_sha=sha)
    activity.start()
    activity.append('{"type":"system"}')

    body = client.get(f"/api/reviews/{key}").json()

    assert body["claude"] == {
        "available": True,
        "events_available": True,
        "download_available": True,
    }


def test_el_claude_no_aplica_fuera_del_motor_claude(model: FakeReadModel) -> None:
    model.traces[_REVIEW_KEY] = _trace()

    assert client.get(f"/api/reviews/{_REVIEW_KEY}").json()["claude"] is None


# --- A2: 404 y sus casos contrarios ----------------------------------------------


def test_sin_traza_ni_log_ni_descarte_es_404(model: FakeReadModel) -> None:
    response = client.get("/api/reviews/no:existe")

    assert response.status_code == 404
    assert "Sin recorrido" in response.json()["detail"]


def test_un_log_en_blanco_no_cuenta_como_contenido(model: FakeReadModel) -> None:
    model.extra_notes[_REVIEW_KEY] = ["   "]
    model.journal_lines[_REVIEW_KEY] = [""]

    assert client.get(f"/api/reviews/{_REVIEW_KEY}").status_code == 404


def test_una_traza_sola_es_200(model: FakeReadModel) -> None:
    model.traces[_REVIEW_KEY] = _trace()

    response = client.get(f"/api/reviews/{_REVIEW_KEY}")

    assert response.status_code == 200
    assert response.json()["trace"]["review_key"] == _REVIEW_KEY


@pytest.mark.parametrize("sitio", ["queue", "parked", "active", "human", "fix"])
def test_una_review_operativa_sin_recorrido_no_es_404(model: FakeReadModel, sitio: str) -> None:
    """El cuadro de mando enlaza la review antes de que exista un recorrido."""
    if sitio == "queue":
        model.panel_state.queue = [QueueItem(review_key=_REVIEW_KEY)]
    elif sitio == "parked":
        model.panel_state.parked = [ParkedItem(review_key=_REVIEW_KEY, reason="session")]
    elif sitio == "active":
        model.panel_state.active = [
            ActiveReview(
                review_key=_REVIEW_KEY,
                nodes=[ActiveNode(node="scope", started_at=_MOMENT)],
            )
        ]
    elif sitio == "human":
        model.panel_state.paused = PausedGroups(
            human=[
                PausedItem(review_key=_REVIEW_KEY, kind="human", created_at=_MOMENT, state="PAUSED")
            ]
        )
    else:
        model.panel_state.paused = PausedGroups(
            fix=[
                PausedItem(
                    review_key=_REVIEW_KEY, kind="fix", created_at=_MOMENT, state="VERIFYING"
                )
            ]
        )

    response = client.get(f"/api/reviews/{_REVIEW_KEY}")

    assert response.status_code == 200
    body = response.json()
    assert body["trace"] is None
    assert body["notes"] == [] and body["journal"] == []
    if sitio == "active":
        assert body["running"][0]["node"] == "scope"
        assert body["paused"] is None
    elif sitio in ("human", "fix"):
        assert body["paused"]["kind"] == sitio
        assert body["running"] == []
    else:
        assert body["paused"] is None
        assert body["running"] == []


def test_un_descarte_sin_traza_es_200_con_trace_nulo(model: FakeReadModel) -> None:
    model.panel_state.dead = [
        DeadLetterItem(
            review_key=_DEAD_KEY,
            attempts=3,
            reason="twg caido",
            discarded_at=_MOMENT,
            error="RuntimeError: twg caido",
        )
    ]

    response = client.get(f"/api/reviews/{_DEAD_KEY}")

    assert response.status_code == 200
    body = response.json()
    assert body["trace"] is None
    assert body["notes"] == [] and body["journal"] == []


def test_la_ficha_dice_si_la_review_esta_en_descartes(model: FakeReadModel) -> None:
    """Un descarte y una review en cola o en curso no se ven iguales."""
    model.panel_state.dead = [
        DeadLetterItem(
            review_key=_DEAD_KEY,
            attempts=3,
            reason="twg caido",
            discarded_at=_MOMENT,
            error="RuntimeError: twg caido",
        )
    ]
    model.panel_state.queue = [QueueItem(review_key=_REVIEW_KEY)]
    model.panel_state.active = [
        ActiveReview(
            review_key=_FIX_KEY,
            nodes=[ActiveNode(node="scope", started_at=_MOMENT)],
        )
    ]

    dead = client.get(f"/api/reviews/{_DEAD_KEY}")
    queued = client.get(f"/api/reviews/{_REVIEW_KEY}")
    running = client.get(f"/api/reviews/{_FIX_KEY}")

    assert dead.status_code == 200
    assert queued.status_code == 200
    assert running.status_code == 200
    assert dead.json()["in_dead"] is True
    assert queued.json()["in_dead"] is False
    assert running.json()["in_dead"] is False


def test_la_ficha_exige_sesion() -> None:
    assert TestClient(app).get(f"/api/reviews/{_REVIEW_KEY}").status_code == 401


def test_la_ficha_no_cambia_el_404_de_una_ruta_inexistente() -> None:
    assert client.get("/api/inexistente").status_code == 404


def test_la_ficha_informa_el_nodo_en_curso(model: FakeReadModel) -> None:
    model.traces[_REVIEW_KEY] = _trace()
    model.panel_state.active = [
        ActiveReview(
            review_key=_REVIEW_KEY,
            nodes=[ActiveNode(node="reviewer", started_at=_MOMENT, branches=2)],
        )
    ]

    body = client.get(f"/api/reviews/{_REVIEW_KEY}").json()

    assert body["running"][0]["node"] == "reviewer"
    assert body["running"][0]["branches"] == 2
    assert str(body["running"][0]["started_at"]).startswith("2026-10-16T10:00:00")


def test_una_review_sin_nodo_en_curso_trae_running_vacio(model: FakeReadModel) -> None:
    model.traces[_REVIEW_KEY] = _trace()

    assert client.get(f"/api/reviews/{_REVIEW_KEY}").json()["running"] == []


# --- A3: revisiones fijadas en la configuración ----------------------------------


def _config(model: FakeReadModel, monkeypatch: pytest.MonkeyPatch) -> dict[str, object]:
    monkeypatch.setattr(app.state, "config_store", MemoryConfigStore(), raising=False)
    response = client.get("/api/config")
    assert response.status_code == 200
    return response.json()


def test_config_lleva_las_revisiones_fijadas(
    model: FakeReadModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    model.pins = [(_REVIEW_KEY, 4), (_FIX_KEY, 2)]

    body = _config(model, monkeypatch)

    assert body["pins"] == [
        {"review_key": _REVIEW_KEY, "revision": 4},
        {"review_key": _FIX_KEY, "revision": 2},
    ]


def test_config_con_pins_vacio_publica_la_lista(
    model: FakeReadModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    model.pins = []

    body = _config(model, monkeypatch)

    assert body["pins"] == [], "«ninguna review fijó revisión» sí es una respuesta"


def test_config_omite_pins_si_no_se_pudieron_leer(
    model: FakeReadModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    model.pins = None

    body = _config(model, monkeypatch)

    assert "pins" not in body, "un fallo de lectura no puede parecer una lista vacía"
    assert body["revision"] == 0


# --- 036: el motor y los modelos son los de la review -------------------------------


def test_la_ficha_de_una_review_claude_se_pinta_claude_aunque_el_web_sea_llm(
    model: FakeReadModel,
) -> None:
    model.traces[_REVIEW_KEY] = _trace()
    model.choices[_REVIEW_KEY] = ("claude", {"cli": "deepseek-v4-flash"})

    body = client.get(f"/api/reviews/{_REVIEW_KEY}").json()

    assert body["engine"] == "claude"
    assert body["models"] == {"cli": "deepseek-v4-flash"}
    assert body["claude"]["available"] is True


def test_la_ficha_de_una_review_llm_dice_el_modelo_de_cada_rol(
    model: FakeReadModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "review_engine", "claude")
    model.traces[_REVIEW_KEY] = _trace()
    model.choices[_REVIEW_KEY] = ("llm", {"correctness": "modelo-a", "security": None})

    body = client.get(f"/api/reviews/{_REVIEW_KEY}").json()

    assert body["engine"] == "llm"
    assert body["models"] == {"correctness": "modelo-a", "security": None}
    assert body["claude"] is None


def test_presence_no_recorre_el_resto_del_panel() -> None:
    """La ficha lee la clave pedida. El presupuesto y el resto de las claves no se escanean."""
    import json

    import fakeredis

    from agent_review.domain.models import ReviewRequest
    from agent_review.queue import DEAD_LETTER_KEY, QUEUE_KEY

    client_redis = fakeredis.FakeRedis(decode_responses=True)
    request = ReviewRequest(repo="cqm/emotivoo-v2", pr_id=42, head_sha="abc", pipeline_id="7")
    client_redis.rpush(QUEUE_KEY, request.model_dump_json())
    client_redis.hset(
        f"reviews:active:{request.review_key}",
        "scope",
        json.dumps({"node": "scope", "started_at": "2026-12-04T10:00:00+00:00", "branches": 1}),
    )
    client_redis.rpush(
        DEAD_LETTER_KEY,
        json.dumps({"review_key": "cqm/emotivoo-v2:1:dead:1", "attempts": 3, "reason": "x"}),
    )
    client_redis.set("budget:otra", "9")
    model = RedisPanelReadModel(url="", client=client_redis)  # type: ignore[arg-type]

    def _scan(pattern: str) -> list[str]:
        raise AssertionError(pattern)

    model._scan = _scan  # type: ignore[method-assign]

    ops = model.presence(request.review_key)
    dead = model.presence("cqm/emotivoo-v2:1:dead:1")
    missing = model.presence("cqm/emotivoo-v2:9:no:1")

    assert ops.tracked is True
    assert ops.running[0].node == "scope"
    assert ops.in_dead is False
    assert dead.in_dead is True
    assert dead.tracked is False
    assert missing.tracked is False
    assert missing.in_dead is False


def test_sin_rastro_del_motor_la_ficha_usa_el_de_fabrica(
    model: FakeReadModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    model.traces[_REVIEW_KEY] = _trace()
    monkeypatch.setattr(app.state, "config_store", MemoryConfigStore(), raising=False)

    body = client.get(f"/api/reviews/{_REVIEW_KEY}").json()

    assert body["engine"] == "llm"
    assert body["models"] == {}


def test_sin_rastro_del_motor_la_ficha_usa_el_publicado(
    model: FakeReadModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    """039: el motor no sale del entorno del `web`, sino de lo publicado."""
    model.traces[_REVIEW_KEY] = _trace()
    store = MemoryConfigStore()
    store.publish(expected=0, overrides={"review_engine": "claude"}, actor="ana")
    monkeypatch.setattr(app.state, "config_store", store, raising=False)

    body = client.get(f"/api/reviews/{_REVIEW_KEY}").json()

    assert body["engine"] == "claude"


# --- 040 D3, D4: tramos de diales y aviso de motor o modelos fijados ---------------


def test_la_ficha_dice_que_revision_uso_cada_tramo(model: FakeReadModel) -> None:
    model.traces[_REVIEW_KEY] = _trace()
    model.segments[_REVIEW_KEY] = [
        {"revision": 3, "at": None},
        {"revision": 5, "at": "2026-12-05T10:00:00+00:00"},
    ]

    body = client.get(f"/api/reviews/{_REVIEW_KEY}").json()

    assert body["dial_segments"] == [
        {"revision": 3, "at": None},
        {"revision": 5, "at": "2026-12-05T10:00:00+00:00"},
    ]
    assert body["dial_revision_changed"] is True


def test_launch_es_el_documento_del_primer_tramo(
    model: FakeReadModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Dos tramos: la foto es el documento del primero, no el del último."""
    model.traces[_REVIEW_KEY] = _trace()
    store = MemoryConfigStore()
    first = store.publish(expected=0, overrides={"llm_max_findings": 2}, actor="ana")
    second = store.publish(
        expected=first.revision,
        overrides={"llm_max_findings": 9, "review_engine": "claude"},
        actor="luis",
    )
    model.segments[_REVIEW_KEY] = [
        {"revision": first.revision, "at": "2026-12-04T09:00:00+00:00"},
        {"revision": second.revision, "at": "2026-12-05T10:00:00+00:00"},
    ]
    monkeypatch.setattr(app.state, "config_store", store, raising=False)

    body = client.get(f"/api/reviews/{_REVIEW_KEY}").json()

    assert body["launch"] == {
        "revision": first.revision,
        "at": "2026-12-04T09:00:00+00:00",
        "actor": "ana",
        "overrides": {"llm_max_findings": 2},
    }
    assert body["launch"]["overrides"] != second.overrides
    assert [segment["revision"] for segment in body["dial_segments"]] == [
        first.revision,
        second.revision,
    ]


def test_sin_tramo_launch_es_nulo(model: FakeReadModel, monkeypatch: pytest.MonkeyPatch) -> None:
    """El worker aún no tomó el job: lo publicado ahora no es la foto del arranque."""
    model.traces[_REVIEW_KEY] = _trace()
    store = MemoryConfigStore()
    store.publish(expected=0, overrides={"review_engine": "claude"}, actor="ana")
    monkeypatch.setattr(app.state, "config_store", store, raising=False)

    body = client.get(f"/api/reviews/{_REVIEW_KEY}").json()

    assert body["launch"] is None
    assert body["dial_segments"] == []
    assert body["engine"] == "claude"


def test_sin_la_revision_del_primer_tramo_launch_es_nulo(
    model: FakeReadModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    """La fila ya no está: la ficha sigue, sin presentar otro documento como arranque."""
    model.traces[_REVIEW_KEY] = _trace()
    model.extra_notes[_REVIEW_KEY] = ["sigue el log"]
    model.segments[_REVIEW_KEY] = [
        {"revision": 4, "at": "2026-12-04T09:00:00+00:00"},
        {"revision": 5, "at": "2026-12-05T10:00:00+00:00"},
    ]
    store = MemoryConfigStore()
    store.publish(expected=0, overrides={"llm_max_findings": 2}, actor="ana")
    monkeypatch.setattr(app.state, "config_store", store, raising=False)

    response = client.get(f"/api/reviews/{_REVIEW_KEY}")

    assert response.status_code == 200
    body = response.json()
    assert body["launch"] is None
    assert body["notes"] == ["sigue el log"]
    assert body["trace"]["state"] == "completed"
    assert [segment["revision"] for segment in body["dial_segments"]] == [4, 5]


def test_sin_foto_la_ficha_no_trae_tramos(model: FakeReadModel) -> None:
    model.traces[_REVIEW_KEY] = _trace()

    body = client.get(f"/api/reviews/{_REVIEW_KEY}").json()

    assert body["dial_segments"] == []
    assert body["dial_revision_changed"] is False
    assert body["pinned_drift"] is None


def test_la_ficha_avisa_si_el_motor_del_hilo_no_es_el_publicado(
    model: FakeReadModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    model.traces[_REVIEW_KEY] = _trace()
    model.choices[_REVIEW_KEY] = ("llm", {"correctness": "modelo-a"})
    model.in_flight.add(_REVIEW_KEY)
    store = MemoryConfigStore()
    store.publish(expected=0, overrides={"review_engine": "claude"}, actor="ana")
    monkeypatch.setattr(app.state, "config_store", store, raising=False)

    body = client.get(f"/api/reviews/{_REVIEW_KEY}").json()

    assert body["engine"] == "llm"
    assert body["pinned_drift"] == (
        "Corre con `llm`; lo publicado es `claude`. Relanza para cambiar."
    )


def test_la_ficha_avisa_si_un_modelo_del_hilo_no_es_el_publicado(
    model: FakeReadModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    model.traces[_REVIEW_KEY] = _trace()
    model.choices[_REVIEW_KEY] = ("llm", {"correctness": "modelo-a", "security": "modelo-b"})
    model.in_flight.add(_REVIEW_KEY)
    store = MemoryConfigStore()
    store.publish(
        expected=0,
        overrides={"review_engine": "llm", "llm_model_correctness": "modelo-c"},
        actor="ana",
    )
    monkeypatch.setattr(app.state, "config_store", store, raising=False)
    body = client.get(f"/api/reviews/{_REVIEW_KEY}").json()

    assert "security=modelo-b" in body["pinned_drift"]
    assert "correctness=modelo-a" in body["pinned_drift"]
    assert "correctness=modelo-c" in body["pinned_drift"]


def test_una_review_terminada_no_avisa_aunque_difiera(
    model: FakeReadModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ya no va a correr más: el aviso solo sería ruido en el historial."""
    model.traces[_REVIEW_KEY] = _trace()
    model.choices[_REVIEW_KEY] = ("llm", {"correctness": "modelo-a"})
    store = MemoryConfigStore()
    store.publish(expected=0, overrides={"review_engine": "claude"}, actor="ana")
    monkeypatch.setattr(app.state, "config_store", store, raising=False)

    body = client.get(f"/api/reviews/{_REVIEW_KEY}").json()

    assert body["engine"] == "llm"
    assert body["pinned_drift"] is None


def test_sin_diferencias_la_ficha_no_avisa(
    model: FakeReadModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "review_engine", "claude")
    model.traces[_REVIEW_KEY] = _trace()
    model.choices[_REVIEW_KEY] = ("claude", {"cli": "claude"})
    model.in_flight.add(_REVIEW_KEY)
    store = MemoryConfigStore()
    store.publish(
        expected=0, overrides={"review_engine": "claude", "claude_model": "claude"}, actor="ana"
    )
    monkeypatch.setattr(app.state, "config_store", store, raising=False)

    body = client.get(f"/api/reviews/{_REVIEW_KEY}").json()

    assert body["pinned_drift"] is None


# --- 079 D9: «Abrir en LangSmith» ------------------------------------------------

_PROJECT_URL = "https://eu.smith.langchain.com/o/0f1e/projects/p/9a8b"


def _publish(monkeypatch: pytest.MonkeyPatch, **overrides: object) -> None:
    store = MemoryConfigStore()
    store.publish(expected=0, overrides=overrides, actor="ana")
    monkeypatch.setattr(app.state, "config_store", store, raising=False)


def test_sin_dial_de_langsmith_la_ficha_no_enlaza(
    model: FakeReadModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    model.traces[_REVIEW_KEY] = _trace()
    _publish(monkeypatch, langsmith_project_url=_PROJECT_URL)

    assert client.get(f"/api/reviews/{_REVIEW_KEY}").json()["langsmith_url"] is None


def test_con_el_dial_y_sin_url_publicada_la_ficha_no_enlaza(
    model: FakeReadModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    """La clave es de solo escritura: sin la URL copiada no hay con qué componerla."""
    model.traces[_REVIEW_KEY] = _trace()
    _publish(monkeypatch, langsmith_enabled=True)

    assert client.get(f"/api/reviews/{_REVIEW_KEY}").json()["langsmith_url"] is None


def test_con_el_dial_y_la_url_la_ficha_enlaza_al_hilo_de_la_review(
    model: FakeReadModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Criterio 9: la URL del proyecto, sin sus filtros, más el hilo codificado."""
    model.traces[_REVIEW_KEY] = _trace()
    _publish(
        monkeypatch,
        langsmith_enabled=True,
        langsmith_project_url=f"{_PROJECT_URL}/?timeModel=%7B%7D#runs",
    )

    body = client.get(f"/api/reviews/{_REVIEW_KEY}").json()

    # El hilo de LangSmith lleva `~` en vez de `/`: con `/` la interfaz no lo abre.
    assert body["langsmith_url"] == f"{_PROJECT_URL}/t/cqm~emotivoo-v2%3A42%3Aabc%3A7"


def test_la_ficha_enlaza_aunque_la_review_aun_no_tenga_recorrido(
    model: FakeReadModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Una review en cola ya tiene hilo: el enlace no depende del checkpointer."""
    model.in_flight.add(_REVIEW_KEY)
    _publish(monkeypatch, langsmith_enabled=True, langsmith_project_url=_PROJECT_URL)

    body = client.get(f"/api/reviews/{_REVIEW_KEY}").json()

    assert body["trace"] is None
    assert body["langsmith_url"].startswith(f"{_PROJECT_URL}/t/")


def test_sin_pasada_completa_la_ficha_enlaza_al_hilo_degradado(
    model: FakeReadModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    """La pasada degradada traza bajo `:partial`: el hilo de `review_key` está vacío."""
    model.traces[f"{_REVIEW_KEY}:partial"] = _trace()
    # El recorrido de la ficha es el del hilo completo; el journal la mantiene viva.
    model.journal_lines[_REVIEW_KEY] = ["pasada degradada: los artefactos no llegaron"]
    _publish(monkeypatch, langsmith_enabled=True, langsmith_project_url=_PROJECT_URL)

    body = client.get(f"/api/reviews/{_REVIEW_KEY}").json()

    assert body["trace"] is None
    assert body["langsmith_url"] == f"{_PROJECT_URL}/t/cqm~emotivoo-v2%3A42%3Aabc%3A7%3Apartial"


def test_con_pasada_completa_la_ficha_enlaza_al_hilo_completo(
    model: FakeReadModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    model.traces[_REVIEW_KEY] = _trace()
    model.traces[f"{_REVIEW_KEY}:partial"] = _trace()
    _publish(monkeypatch, langsmith_enabled=True, langsmith_project_url=_PROJECT_URL)

    body = client.get(f"/api/reviews/{_REVIEW_KEY}").json()

    assert body["langsmith_url"] == f"{_PROJECT_URL}/t/cqm~emotivoo-v2%3A42%3Aabc%3A7"
