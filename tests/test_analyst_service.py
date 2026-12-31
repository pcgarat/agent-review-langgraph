"""La sesión del analista de principio a fin, con todos los puertos falsos (090)."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from agent_review.analyst.model import (
    CANCELLED,
    DONE,
    FAILED,
    NO_GAIN,
    PREPARING,
    QUEUED,
    AnalystError,
    AnalystSession,
    GuardResult,
    Outcome,
    SessionRequest,
    Usage,
    branch_of,
    new_session_id,
)
from agent_review.analyst.ports import GatewayGrant, Prepared
from agent_review.analyst.service import ABANDONED, Service
from agent_review.analyst.verdict import BETTER, NOT_JUDGED, Verdict

_CLAVE = "clave-de-sesion-de-prueba"
_TOKEN = "token-de-github-de-prueba"


class Mundo:
    """Todos los puertos en uno, con lo que cada test quiere cambiar."""

    def __init__(self) -> None:
        self.sessions: dict[str, AnalystSession] = {}
        self.items: list[str] = []
        self.inflight: list[str] = []
        self.cancel: set[str] = set()
        self.log: list[dict[str, Any]] = []
        self.calls: list[str] = []
        self.outcome = Outcome(True, "Mejora el verificador", "Sube el recall", "# Informe")
        self.result = GuardResult(files=("tests/eval/candidatas/x.yaml",))
        self.has_commits = True
        self.missing = ""
        self.fence = ""
        self.on_claude: Callable[[AnalystSession], None] = lambda _s: None
        self.published: dict[str, Any] = {}
        self.seen_secrets: Sequence[str] = ()
        self.final: Usage | Exception = Usage(calls=7)
        self.now = 0.0
        self.applied: dict[str, Any] | Exception = {}
        self.on_apply: Callable[[AnalystSession, dict[str, Any]], None] = lambda _s, _kw: None
        self.on_publish: Callable[[AnalystSession], None] = lambda _s: None
        self.verdict = Verdict(BETTER, usage=Usage(calls=30))
        self.on_judge: Callable[[AnalystSession], None] = lambda _s: None

    # Almacén
    def get(self, session_id: str) -> AnalystSession | None:
        return self.sessions.get(session_id)

    def claim(self, session_id: str) -> AnalystSession | None:
        session = self.sessions.get(session_id)
        if session is None or session.state != QUEUED:
            return None
        session.state, session.started_at = PREPARING, datetime.now(UTC)
        return session

    def save(self, session: AnalystSession) -> None:
        self.sessions[session.id] = session

    def close_open(self, *, reason: str) -> list[str]:
        self.calls.append(f"close_open:{reason}")
        return []

    # Cola
    def dequeue(self, *, timeout_s: float = 5.0) -> str | None:
        del timeout_s
        if not self.items:
            return None
        self.inflight.append(self.items.pop(0))
        return self.inflight[-1]

    def ack(self) -> None:
        self.inflight.pop(0)

    def abandon_inflight(self) -> list[str]:
        found, self.inflight = self.inflight, []
        return found

    def cancel_requested(self, session_id: str) -> bool:
        return session_id in self.cancel

    def append_event(self, session_id: str, event: dict[str, Any]) -> None:
        del session_id
        self.log.append(event)

    # Pasarela
    def open(self, session_id: str, *, max_calls: int, ttl_s: float) -> GatewayGrant:
        self.calls.append(f"open:{max_calls}:{ttl_s:.0f}")
        return GatewayGrant("http://pasarela/v1", _CLAVE)

    def close(self, session_id: str) -> Usage:
        self.calls.append("close")
        if isinstance(self.final, Exception):
            raise self.final
        return self.final

    def usage(self, session_id: str) -> Usage:
        return Usage(calls=5)

    # Clon
    def prepare(self, session: AnalystSession) -> Prepared:
        self.calls.append("prepare")
        nada = Path("/nada")
        return Prepared(nada, nada, nada, branch_of(session.id), "base")

    def bundle(self, prepared: Prepared) -> Path | None:
        del prepared
        return Path("/nada/rama.bundle") if self.has_commits else None

    # Claude
    def run(self, session: AnalystSession, prepared: Prepared, grant: GatewayGrant, **kw: Any):
        self.calls.append("claude")
        self.on_claude(session)
        kw["cancelled"]()
        return self.outcome

    # Comprobación y PR
    def check(
        self, session: AnalystSession, prepared: Prepared, bundle: Path, secrets: Sequence[str]
    ) -> tuple[GuardResult, str]:
        self.seen_secrets = tuple(secrets)
        return self.result, "cabeza"

    def judge(self, session: AnalystSession, *, candidate: str, **kw: Any) -> Verdict:
        self.calls.append(f"juez:{session.state}:{session.head_sha}:{candidate}")
        self.on_judge(session)
        kw["on_progress"]("va por la mitad")
        return self.verdict

    def abandon(self) -> None:
        self.calls.append("abandon")

    def ready(self) -> str:
        return self.missing

    def publish(self, session: AnalystSession, **kw: Any) -> str:
        self.on_publish(session)
        self.published = kw
        return "https://github.example/pr/1"

    def auto_merge(self, session: AnalystSession, **kw: Any) -> None:
        raise AssertionError("lo pide quien aplica, no la sesión")

    def moved(self, base_sha: str) -> bool:
        raise AssertionError("lo pregunta quien aplica, no la sesión")

    # Lo que se aplica solo
    def apply(
        self, session: AnalystSession, result: GuardResult, secrets: Sequence[str], **kw: Any
    ) -> dict[str, Any]:
        assert session.pr_url, "sin el PR abierto no se aplica nada"
        self.on_apply(session, kw)
        if isinstance(self.applied, Exception):
            raise self.applied
        return self.applied

    def service(self) -> Service:
        return Service(
            store=self,  # type: ignore[arg-type]
            queue=self,  # type: ignore[arg-type]
            gateway=self,  # type: ignore[arg-type]
            workspace=self,
            claude=self,
            guard=self,
            judge=self,
            publisher=self,
            applier=self,
            body=lambda session, result: f"cuerpo {session.usage.calls}",
            secrets=lambda: [_TOKEN],
            fenced=lambda: self.fence,
            sweep=lambda: self.calls.append("sweep"),
            clock=lambda: self.now,
        )

    def nueva(self) -> AnalystSession:
        session = AnalystSession(new_session_id(), SessionRequest(max_calls=50, timeout_s=600))
        self.sessions[session.id] = session
        self.items.append(session.id)
        return session


@pytest.fixture
def mundo() -> Mundo:
    return Mundo()


def test_una_sesion_acaba_en_un_pr_con_el_gasto_de_la_pasarela(mundo: Mundo) -> None:
    session = mundo.nueva()
    mundo.service().poll_once()
    assert (session.state, session.pr_url) == (DONE, "https://github.example/pr/1")
    assert mundo.calls == [
        "sweep",
        "prepare",
        "open:50:900",
        "claude",
        "close",
        "sweep",
        "juez:juzgando:cabeza:",
    ]
    assert mundo.published["body"] == "cuerpo 7"
    assert mundo.published["head_sha"] == session.head_sha == "cabeza"
    assert session.started_at is not None and session.finished_at is not None
    assert mundo.inflight == []


def test_la_comprobacion_busca_tambien_la_clave_de_sesion(mundo: Mundo) -> None:
    mundo.nueva()
    mundo.service().poll_once()
    assert set(mundo.seen_secrets) == {_TOKEN, _CLAVE}


def test_sin_mejora_no_hay_pr_y_queda_lo_probado(mundo: Mundo) -> None:
    session = mundo.nueva()
    probado = {"nodo": "verifier", "hipotesis": "h", "resultado": "no concluyente"}
    mundo.outcome = Outcome(False, tried=(probado,))
    mundo.service().poll_once()
    assert session.state == NO_GAIN
    assert session.tried == [probado]
    assert mundo.published == {}


def test_una_rama_bloqueada_no_se_sube(mundo: Mundo) -> None:
    session = mundo.nueva()
    mundo.result = GuardResult(blocked=("abc123 lleva un secreto en a.py",))
    mundo.service().poll_once()
    assert session.state == FAILED
    assert "a.py" in session.error
    assert mundo.published == {}


def test_una_rama_que_toca_el_examen_lo_deja_escrito(mundo: Mundo) -> None:
    session = mundo.nueva()
    mundo.result = GuardResult(protected=("scripts/eval.py",))
    mundo.service().poll_once()
    assert (session.state, session.protected) == (DONE, ["scripts/eval.py"])


@pytest.mark.parametrize("campo", ["missing", "fence"])
def test_sin_token_o_sin_red_cerrada_no_se_gasta(mundo: Mundo, campo: str) -> None:
    session = mundo.nueva()
    setattr(mundo, campo, "falta algo")
    mundo.service().poll_once()
    assert (session.state, session.error) == (FAILED, "falta algo")
    assert mundo.calls == []


def test_cancelar_antes_de_empezar_no_prepara_nada(mundo: Mundo) -> None:
    session = mundo.nueva()
    mundo.cancel.add(session.id)
    mundo.service().poll_once()
    assert session.state == CANCELLED
    assert mundo.calls == []


def test_cancelar_mientras_acaba_claude_no_abre_el_pr(mundo: Mundo) -> None:
    session = mundo.nueva()
    mundo.on_claude = lambda s: mundo.cancel.add(s.id)
    mundo.service().poll_once()
    assert session.state == CANCELLED
    assert mundo.published == {}


def test_un_fallo_cierra_la_pasarela_y_no_ensena_secretos(mundo: Mundo) -> None:
    session = mundo.nueva()

    def _fallo(_s: AnalystSession) -> None:
        raise AnalystError(f"no se pudo con {_TOKEN} ni con {_CLAVE}")

    mundo.on_claude = _fallo
    mundo.service().poll_once()
    assert mundo.calls[-1] == "close"
    assert session.state == FAILED
    assert session.usage.calls == 7
    assert _TOKEN not in session.error and _CLAVE not in session.error


def test_un_fallo_inesperado_no_tumba_el_servicio(mundo: Mundo) -> None:
    session = mundo.nueva()

    def _fallo(_s: AnalystSession) -> None:
        raise RuntimeError(_TOKEN)

    mundo.on_claude = _fallo
    mundo.service().poll_once()
    assert (session.state, session.error) == (FAILED, "fallo inesperado (RuntimeError)")
    assert mundo.inflight == []


def test_dice_que_mejora_sin_commits(mundo: Mundo) -> None:
    session = mundo.nueva()
    mundo.has_commits = False
    mundo.service().poll_once()
    assert session.state == FAILED
    assert "no tiene commits" in session.error


def test_lo_que_quedo_a_medias_acaba_fallida_y_no_se_repite(mundo: Mundo) -> None:
    session = mundo.nueva()
    mundo.inflight.append(mundo.items.pop(0))
    mundo.service().close_abandoned()
    assert (session.state, session.error) == (FAILED, ABANDONED)
    # El encargo al `juez` se retira antes de cerrar la sesión: si falla, se repite todo.
    assert mundo.calls == ["abandon", f"close_open:{ABANDONED}"]


@pytest.mark.parametrize("final", [Usage(), AnalystError("la pasarela no contesta")])
def test_el_gasto_visto_no_se_pierde_si_la_pasarela_se_cae(
    mundo: Mundo, final: Usage | Exception
) -> None:
    session = mundo.nueva()
    mundo.final = final

    def _pasa_un_rato(_s: AnalystSession) -> None:
        mundo.now += 60

    mundo.on_claude = _pasa_un_rato
    mundo.service().poll_once()
    assert (session.state, session.usage.calls) == (DONE, 5)


def test_la_clave_de_sesion_no_sale_en_el_repr() -> None:
    assert _CLAVE not in repr(GatewayGrant("http://pasarela/v1", _CLAVE))


def test_una_cancelada_en_cola_no_se_reabre(mundo: Mundo) -> None:
    session = mundo.nueva()
    session.state = CANCELLED
    mundo.service().poll_once()
    assert session.state == CANCELLED
    assert session.started_at is None
    assert (mundo.calls, mundo.log, mundo.inflight) == ([], [], [])


def test_se_reclama_antes_de_mirar_nada(mundo: Mundo) -> None:
    """Con la sesión aún en cola, `web` podría cerrarla mientras el servicio la guarda."""
    session = mundo.nueva()
    visto: list[str] = []

    def _ready() -> str:
        visto.append(session.state)
        return "falta algo"

    mundo.ready = _ready  # type: ignore[method-assign]
    mundo.service().poll_once()
    assert visto == [PREPARING]
    assert session.state == FAILED


def test_el_pr_se_abre_con_lo_que_diga_el_juez(mundo: Mundo) -> None:
    session = mundo.nueva()
    mundo.outcome = replace(mundo.outcome, candidate="mejor")
    mundo.verdict = Verdict(NOT_JUDGED, "el juez no contesta")
    mundo.service().poll_once()
    assert mundo.calls[-1] == "juez:juzgando:cabeza:mejor"
    # Sin su visto bueno también hay PR: es una propuesta (D8).
    assert (session.state, session.verdict["reason"]) == (DONE, "el juez no contesta")
    assert "va por la mitad" in [event["text"] for event in mundo.log]


def test_cancelar_mientras_juzga_no_abre_el_pr(mundo: Mundo) -> None:
    session = mundo.nueva()
    mundo.on_judge = lambda s: mundo.cancel.add(s.id)
    mundo.service().poll_once()
    assert session.state == CANCELLED
    assert mundo.published == {}


def test_una_rama_bloqueada_no_llega_al_juez(mundo: Mundo) -> None:
    mundo.nueva()
    mundo.result = GuardResult(blocked=("lleva un secreto",))
    mundo.service().poll_once()
    assert not any(call.startswith("juez") for call in mundo.calls)


def test_lo_aplicado_queda_en_la_sesion_y_en_los_pasos(mundo: Mundo) -> None:
    session = mundo.nueva()
    mundo.applied = {"level": "aplica-todo", "revision": 59, "auto_merge": True, "missing": []}
    mundo.service().poll_once()
    assert (session.state, session.applied) == (DONE, mundo.applied)
    textos = " ".join(str(event["text"]) for event in mundo.log)
    assert "revisión 59" in textos and "aceptará el PR" in textos


def test_un_fallo_al_aplicar_no_pierde_el_pr(mundo: Mundo) -> None:
    session = mundo.nueva()
    mundo.applied = RuntimeError("postgresql://u:clave@base")
    mundo.service().poll_once()
    assert (session.state, session.pr_url) == (DONE, "https://github.example/pr/1")
    assert session.applied["missing"] == ["fallo inesperado al aplicar (RuntimeError)"]


def test_lo_publicado_sobrevive_a_un_reinicio_a_mitad(mundo: Mundo) -> None:
    """Sin esto, la revisión sigue en vigor y «Deshacer» ya no sabe cuál es."""
    session = mundo.nueva()
    guardado: list[dict[str, Any]] = []
    publicado = {"level": "aplica-todo", "revision": 59, "changed": ["x"], "missing": []}

    def _cae(s: AnalystSession, kw: dict[str, Any]) -> None:
        save, mundo.save = mundo.save, lambda s: guardado.append(dict(s.applied))  # type: ignore[method-assign]
        kw["on_published"](publicado)
        mundo.save = save  # type: ignore[method-assign]
        raise RuntimeError("se cayó GitHub")

    mundo.on_apply = _cae
    mundo.service().poll_once()
    assert guardado == [publicado]
    # Y un fallo posterior no lo borra.
    assert session.applied["revision"] == 59
    assert session.applied["missing"] == ["fallo inesperado al aplicar (RuntimeError)"]


def test_quien_aplica_ve_la_cancelacion_pedida_mientras_se_abre_el_pr(mundo: Mundo) -> None:
    session = mundo.nueva()
    visto: list[bool] = []
    mundo.on_publish = lambda s: mundo.cancel.add(s.id)
    mundo.on_apply = lambda _s, kw: visto.append(kw["cancelled"]())
    mundo.service().poll_once()
    assert visto == [True]
    assert mundo.published["cancelled"]() is True
    # El PR ya está abierto: la sesión lo enseña en vez de decir que no lo hay.
    assert (session.state, session.pr_url) == (DONE, "https://github.example/pr/1")


def test_sin_mejora_no_se_aplica_nada(mundo: Mundo) -> None:
    session = mundo.nueva()
    mundo.outcome = Outcome(False, summary="nada")
    mundo.applied = AssertionError("no hay nada que aplicar")
    mundo.service().poll_once()
    assert (session.state, session.applied) == (NO_GAIN, {})
