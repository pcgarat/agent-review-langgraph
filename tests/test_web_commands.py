"""OP29-OP34: comandos del panel (019, bloque 5).

Cubre la semantica por estado (spec §5.4/§5.5) en el `CommandService` y los
endpoints que la exponen:

- **Cancelar antes de publicar** (en cola, en vuelo o pausa humana): limpio, sin
  comentarios; deja la marca y encola el `request` marcado si estaba pausado.
- **Cancelar despues de publicar** (pausa de fix): solo lo pendiente (`CANCELLED_PENDING`),
  la wave se reanuda como no verificable y los comentarios del PR se quedan.
- **Reintentar**: reencola un descarte de la DLQ con `attempts=0`.
- **Reanudar**: reencola la reanudacion de una pausa humana (resuelve como `expired`).
- El rol `lector` no ejecuta comandos (`403`) y un comando que no aplica da `409`.
"""

from __future__ import annotations

import fakeredis
import pytest
from fastapi.testclient import TestClient
from panel_accounts import sesion_id

from agent_review.domain.models import (
    ApprovalRequest,
    DecisionOutcome,
    FindingAction,
    FindingDecision,
    FixWaitRequest,
    PendingDecision,
    ReviewRequest,
    Severity,
    VerifyJob,
)
from agent_review.domain.paused import PauseKind
from agent_review.paused_store import InMemoryPausedStore
from agent_review.queue import InFlight, InMemoryReviewQueue, RedisReviewQueue
from agent_review.web import main as web_main
from agent_review.web.commands import (
    CommandEffect,
    CommandError,
    CommandService,
    build_command_service,
)
from agent_review.worker.cancel import RedisCancellation

_REVIEW_KEY = "cqm/emotivoo-v2:42:abc:7"


def _marker() -> RedisCancellation:
    return RedisCancellation(url="redis://localhost:6379/0", client=fakeredis.FakeRedis())


def _service() -> tuple[
    CommandService, InMemoryReviewQueue, InMemoryPausedStore, RedisCancellation
]:
    queue = InMemoryReviewQueue()
    paused = InMemoryPausedStore()
    marker = _marker()
    return (
        build_command_service(queue=queue, paused=paused, cancellation=marker),
        queue,
        paused,
        marker,
    )


def _request(**overrides: object) -> ReviewRequest:
    base = ReviewRequest(repo="cqm/emotivoo-v2", pr_id=42, head_sha="abc", pipeline_id="7")
    return base.model_copy(update=overrides)


def _pause_human(paused: InMemoryPausedStore, request: ReviewRequest) -> None:
    approval = ApprovalRequest(
        review_key=request.review_key,
        repo=request.repo,
        pr_id=request.pr_id,
        head_sha=request.head_sha,
        pending=[
            PendingDecision(
                finding_id="f1",
                proposed_action=FindingAction.ESCALATE,
                reason="r",
                matched_rule="rule",
                policy_version="1",
                title="t",
                file="f.php",
                line=1,
                severity=Severity.P1,
            )
        ],
    )
    paused.pause(request, approval, kind=PauseKind.HUMAN)


def _pause_fix(paused: InMemoryPausedStore, request: ReviewRequest) -> None:
    wave = FixWaitRequest(
        review_key=request.review_key,
        repo=request.repo,
        pr_id=request.pr_id,
        head_sha=request.head_sha,
        jobs=[
            VerifyJob(
                run_key="r:f2:1",
                finding_id="f2",
                attempt=1,
                repo=request.repo,
                head_sha=request.head_sha,
                patch="",
            )
        ],
    )
    paused.pause(request, wave, kind=PauseKind.FIX)


# --- OP29/OP30: cancelar por estado ----------------------------------------------


def test_cancelar_una_review_en_cola_deja_la_marca_y_no_publica() -> None:
    service, queue, _paused, marker = _service()

    effect = service.cancel(_REVIEW_KEY, actor="ana")

    assert effect is CommandEffect.CANCELLED
    assert marker.is_cancelled(_REVIEW_KEY) is True
    assert queue.dequeue() is None, "no se encola nada: la frontera de nodo aborta"


def test_cancelar_una_pausa_humana_encola_el_request_marcado() -> None:
    """Antes de publicar: cancelacion limpia; el worker aborta al desencolar."""
    service, queue, paused, marker = _service()
    _pause_human(paused, _request())

    effect = service.cancel(_REVIEW_KEY, actor="ana")

    assert effect is CommandEffect.CANCELLED
    assert marker.is_cancelled(_REVIEW_KEY) is True
    queued = queue.dequeue()
    assert queued is not None and queued.cancelled is True


def test_cancelar_una_pausa_de_fix_solo_cancela_lo_pendiente() -> None:
    """Despues de publicar: los comentarios se quedan; la wave se descarta (W6/R2).

    Sin marca: el worker abortaria con ella el propio job que resuelve la wave.
    """
    service, queue, paused, marker = _service()
    _pause_fix(paused, _request())

    effect = service.cancel(_REVIEW_KEY, actor="ana")

    assert effect is CommandEffect.CANCELLED_PENDING
    assert marker.is_cancelled(_REVIEW_KEY) is False
    queued = queue.dequeue()
    assert queued is not None and queued.cancelled is False
    assert queued.fix_resolution is not None
    assert [item.outcome for item in queued.fix_resolution.items] == ["error"]


# --- OP31: reintentar ------------------------------------------------------------


def test_reintentar_un_descarte_lo_reencola_con_attempts_cero() -> None:
    service, queue, _paused, _marker = _service()
    queue.dead_letter(_request(attempts=3), reason="intentos agotados")

    effect = service.retry(_REVIEW_KEY, actor="ana")

    assert effect is CommandEffect.RETRIED
    queued = queue.dequeue()
    assert queued is not None and queued.attempts == 0


def test_reintentar_saca_el_descarte_de_la_dlq_y_un_segundo_clic_da_409() -> None:
    service, queue, _paused, _marker = _service()
    queue.dead_letter(_request(attempts=3), reason="intentos agotados")

    service.retry(_REVIEW_KEY, actor="ana")

    assert queue.dead_letters() == []
    with pytest.raises(CommandError, match="DLQ"):
        service.retry(_REVIEW_KEY, actor="ana")
    assert len(queue) == 1, "una sola copia encolada"


def test_reintentar_sobre_redis_saca_solo_el_descarte_de_la_review() -> None:
    queue = RedisReviewQueue(url="redis://localhost:6379/0")
    queue._client = fakeredis.FakeRedis()
    queue.dead_letter(_request(attempts=3), reason="a")
    queue.dead_letter(_request(pipeline_id="8", attempts=3), reason="b")

    entry = queue.take_dead_letter(_REVIEW_KEY)

    assert entry is not None and entry["review_key"] == _REVIEW_KEY
    assert [e["review_key"] for e in queue.dead_letters()] == ["cqm/emotivoo-v2:42:abc:8"]
    assert queue.take_dead_letter(_REVIEW_KEY) is None


def test_si_reencolar_falla_el_descarte_vuelve_a_la_dlq() -> None:
    class _BrokenQueue(InMemoryReviewQueue):
        def enqueue(self, request: ReviewRequest) -> None:
            raise RuntimeError("redis caido")

    queue = _BrokenQueue()
    queue.dead_letter(_request(attempts=3), reason="intentos agotados")
    service = build_command_service(
        queue=queue, paused=InMemoryPausedStore(), cancellation=_marker()
    )

    with pytest.raises(RuntimeError):
        service.retry(_REVIEW_KEY, actor="ana")

    assert [e["review_key"] for e in queue.dead_letters()] == [_REVIEW_KEY]


def test_reintentar_retira_la_marca_de_una_review_cancelada() -> None:
    """Sin retirarla, el worker abortaria el reintento al desencolarlo."""
    service, queue, _paused, marker = _service()
    marker.mark(_REVIEW_KEY)
    queue.dead_letter(_request(attempts=3), reason="intentos agotados")

    service.retry(_REVIEW_KEY, actor="ana")

    assert marker.is_cancelled(_REVIEW_KEY) is False


def test_reintentar_algo_que_no_esta_en_la_dlq_falla() -> None:
    service, _queue, _paused, _marker = _service()

    with pytest.raises(CommandError, match="DLQ"):
        service.retry(_REVIEW_KEY, actor="ana")


# --- OP32: reanudar --------------------------------------------------------------


def test_reanudar_una_pausa_humana_encola_la_reanudacion() -> None:
    service, queue, paused, _marker = _service()
    _pause_human(paused, _request())

    effect = service.resume(_REVIEW_KEY, actor="ana")

    assert effect is CommandEffect.RESUMED
    queued = queue.dequeue()
    assert queued is not None and queued.decision is not None
    assert queued.decision.actor == "ana"
    assert all(item.outcome.value == "expired" for item in queued.decision.items)


def test_reanudar_una_pausa_de_fix_falla() -> None:
    service, _queue, paused, _marker = _service()
    _pause_fix(paused, _request())

    with pytest.raises(CommandError, match="humana"):
        service.resume(_REVIEW_KEY, actor="ana")


# --- 022: decidir desde el panel --------------------------------------------------


def test_decidir_cubre_los_pendientes_y_encola_la_decision() -> None:
    service, queue, paused, _marker = _service()
    _pause_human(paused, _request())

    effect = service.decide(
        _REVIEW_KEY,
        actor="ana",
        items=[FindingDecision(finding_id="f1", outcome=DecisionOutcome.REJECTED, note="falso")],
    )

    assert effect is CommandEffect.DECIDED
    queued = queue.dequeue()
    assert queued is not None and queued.decision is not None
    assert queued.decision.actor == "ana"
    assert [(i.finding_id, i.outcome) for i in queued.decision.items] == [
        ("f1", DecisionOutcome.REJECTED)
    ]
    assert queued.decision.items[0].note == "falso"


def test_decidir_sin_items_falla_y_no_encola() -> None:
    service, queue, paused, _marker = _service()
    _pause_human(paused, _request())

    with pytest.raises(CommandError, match="ninguna decision"):
        service.decide(_REVIEW_KEY, actor="ana", items=[])
    assert queue.dequeue() is None


def test_decidir_sin_cubrir_todos_los_pendientes_falla() -> None:
    service, queue, paused, _marker = _service()
    approval = ApprovalRequest(
        review_key=_REVIEW_KEY,
        repo="cqm/emotivoo-v2",
        pr_id=42,
        head_sha="abc",
        pending=[
            PendingDecision(
                finding_id=fid,
                proposed_action=FindingAction.ESCALATE,
                reason="r",
                matched_rule="rule",
                policy_version="1",
                title="t",
                file="f.php",
                line=1,
                severity=Severity.P1,
            )
            for fid in ("f1", "f2")
        ],
    )
    paused.pause(_request(), approval, kind=PauseKind.HUMAN)

    with pytest.raises(CommandError, match="Faltan"):
        service.decide(
            _REVIEW_KEY,
            actor="ana",
            items=[FindingDecision(finding_id="f1", outcome=DecisionOutcome.APPROVED)],
        )
    assert queue.dequeue() is None


def test_decidir_con_finding_ajeno_falla() -> None:
    service, _queue, paused, _marker = _service()
    _pause_human(paused, _request())

    with pytest.raises(CommandError, match="ajeno"):
        service.decide(
            _REVIEW_KEY,
            actor="ana",
            items=[FindingDecision(finding_id="otro", outcome=DecisionOutcome.APPROVED)],
        )


def test_decidir_no_acepta_expired_como_decision_humana() -> None:
    service, _queue, paused, _marker = _service()
    _pause_human(paused, _request())

    with pytest.raises(CommandError, match="expired"):
        service.decide(
            _REVIEW_KEY,
            actor="ana",
            items=[FindingDecision(finding_id="f1", outcome=DecisionOutcome.EXPIRED)],
        )


def test_decidir_una_pausa_de_fix_falla() -> None:
    service, _queue, paused, _marker = _service()
    _pause_fix(paused, _request())

    with pytest.raises(CommandError, match="humana"):
        service.decide(_REVIEW_KEY, actor="ana", items=[])


def test_decidir_una_review_que_no_esta_pausada_falla() -> None:
    service, _queue, _paused, _marker = _service()

    with pytest.raises(CommandError, match="pausada"):
        service.decide(_REVIEW_KEY, actor="ana", items=[])


# --- OP34: endpoints -------------------------------------------------------------


@pytest.fixture
def client() -> TestClient:
    test_client = TestClient(web_main.app)
    return test_client


def test_el_rol_lector_no_ejecuta_comandos(client: TestClient) -> None:
    with client as _c:
        response = _c.post(
            f"/api/reviews/{_REVIEW_KEY}/cancel",
            headers={"X-Panel-Session": sesion_id("leo")},
            json={"actor": "ana"},
        )
    assert response.status_code == 403


def test_cancelar_por_http_devuelve_el_efecto_y_audita_al_actor(client: TestClient) -> None:
    service, _queue, _paused, marker = _service()
    with client as _c:
        web_main.app.state.commands = service
        response = _c.post(
            f"/api/reviews/{_REVIEW_KEY}/cancel",
            headers={"X-Panel-Session": sesion_id()},
            json={"actor": "ana"},
        )
    assert response.status_code == 200
    assert response.json()["effect"] == "cancelled"
    assert response.json()["actor"] == "ana"
    assert marker.is_cancelled(_REVIEW_KEY) is True


def test_el_actor_del_cuerpo_no_suplanta_al_de_la_sesion(client: TestClient) -> None:
    service, _queue, _paused, _marker = _service()
    with client as _c:
        web_main.app.state.commands = service
        response = _c.post(
            f"/api/reviews/{_REVIEW_KEY}/cancel",
            headers={"X-Panel-Session": sesion_id()},
            json={"actor": "jefe"},
        )
    assert response.status_code == 200
    assert response.json()["actor"] == "ana"


def test_un_comando_que_no_aplica_responde_409(client: TestClient) -> None:
    service, _queue, _paused, _marker = _service()
    with client as _c:
        web_main.app.state.commands = service
        response = _c.post(
            f"/api/reviews/{_REVIEW_KEY}/retry",
            headers={"X-Panel-Session": sesion_id()},
            json={"actor": "ana"},
        )
    assert response.status_code == 409


# --- CSRF: los comandos por cookie exigen JSON del mismo origen --------------------


def _cookie_post(client: TestClient, *, headers: dict[str, str], **kwargs: object) -> int:
    service, _queue, _paused, _marker = _service()
    with client as _c:
        web_main.app.state.commands = service
        _c.cookies.set("panel_session", sesion_id())
        response = _c.post(f"/api/reviews/{_REVIEW_KEY}/cancel", headers=headers, **kwargs)
    return response.status_code


def test_un_formulario_de_otra_web_no_ejecuta_comandos(client: TestClient) -> None:
    status_code = _cookie_post(
        client,
        headers={"Content-Type": "text/plain", "Origin": "https://evil.example"},
        content=b'{"actor": "x"}',
    )
    assert status_code == 403


def test_un_fetch_json_de_otro_origen_no_ejecuta_comandos(client: TestClient) -> None:
    status_code = _cookie_post(
        client, headers={"Origin": "https://evil.example"}, json={"actor": "ana"}
    )
    assert status_code == 403


def test_un_comando_por_cookie_sin_json_se_rechaza(client: TestClient) -> None:
    assert _cookie_post(client, headers={}, data={"actor": "ana"}) == 403


def test_la_ui_del_mismo_origen_ejecuta_comandos_por_cookie(client: TestClient) -> None:
    status_code = _cookie_post(
        client,
        headers={"Origin": "http://testserver", "Sec-Fetch-Site": "same-origin"},
        json={"actor": "ana"},
    )
    assert status_code == 200


# --- 022: endpoint de decision ----------------------------------------------------


def test_decidir_por_http_encola_la_decision_y_audita_al_actor(client: TestClient) -> None:
    service, queue, paused, _marker = _service()
    _pause_human(paused, _request())
    with client as c:
        web_main.app.state.commands = service
        response = c.post(
            f"/api/reviews/{_REVIEW_KEY}/decision",
            headers={"X-Panel-Session": sesion_id()},
            json={"items": [{"finding_id": "f1", "outcome": "approved", "note": "adelante"}]},
        )
    assert response.status_code == 200
    assert response.json()["effect"] == "decided"
    assert response.json()["actor"] == "ana"
    queued = queue.dequeue()
    assert queued is not None and queued.decision is not None
    assert queued.decision.actor == "ana"


def test_el_actor_del_cuerpo_no_suplanta_al_de_la_sesion_al_decidir(client: TestClient) -> None:
    service, queue, paused, _marker = _service()
    _pause_human(paused, _request())
    with client as c:
        web_main.app.state.commands = service
        response = c.post(
            f"/api/reviews/{_REVIEW_KEY}/decision",
            headers={"X-Panel-Session": sesion_id()},
            json={
                "actor": "jefe",
                "items": [{"finding_id": "f1", "outcome": "approved"}],
            },
        )
    assert response.status_code == 200
    assert response.json()["actor"] == "ana"
    queued = queue.dequeue()
    assert queued is not None and queued.decision is not None
    assert queued.decision.actor == "ana"


def test_decidir_una_decision_incompleta_por_http_da_409(client: TestClient) -> None:
    service, queue, paused, _marker = _service()
    _pause_human(paused, _request())
    with client as c:
        web_main.app.state.commands = service
        response = c.post(
            f"/api/reviews/{_REVIEW_KEY}/decision",
            headers={"X-Panel-Session": sesion_id()},
            json={"items": []},
        )
    assert response.status_code == 409
    assert queue.dequeue() is None


def test_decidir_con_un_cuerpo_sin_items_da_400(client: TestClient) -> None:
    service, _queue, _paused, _marker = _service()
    with client as c:
        web_main.app.state.commands = service
        response = c.post(
            f"/api/reviews/{_REVIEW_KEY}/decision",
            headers={"X-Panel-Session": sesion_id()},
            json={"outcome": "approved"},
        )
    assert response.status_code == 400


def test_decidir_con_un_item_que_no_es_objeto_da_400(client: TestClient) -> None:
    service, _queue, _paused, _marker = _service()
    with client as c:
        web_main.app.state.commands = service
        response = c.post(
            f"/api/reviews/{_REVIEW_KEY}/decision",
            headers={"X-Panel-Session": sesion_id()},
            json={"items": ["x"]},
        )
    assert response.status_code == 400


def test_decidir_con_un_item_invalido_da_400(client: TestClient) -> None:
    service, _queue, _paused, _marker = _service()
    with client as c:
        web_main.app.state.commands = service
        response = c.post(
            f"/api/reviews/{_REVIEW_KEY}/decision",
            headers={"X-Panel-Session": sesion_id()},
            json={"items": [{"finding_id": "f1", "outcome": "inventado"}]},
        )
    assert response.status_code == 400


def test_eliminar_sube_la_generacion_y_encola_el_borrado() -> None:
    service, queue, _paused, _marker = _service()
    queue.enqueue(_request())
    queue.dead_letter(_request(), reason="intentos agotados")

    effect = service.forget(_REVIEW_KEY, actor="ana")

    assert effect.value == "forgotten"
    assert queue.generation(_REVIEW_KEY) == 1
    assert queue.dead_letter_count == 0
    job = queue.dequeue()
    assert job is not None
    assert job.forget is True
    assert job.generation == 1
    assert job.review_key == _REVIEW_KEY
    assert queue.dequeue() is None


def test_relanzar_encola_el_borrado_con_el_motor_publicado() -> None:
    service, queue, _paused, _marker = _service()

    effect = service.relaunch(_REVIEW_KEY, actor="ana", engine="claude")

    assert effect.value == "relaunched"
    job = queue.dequeue()
    assert job is not None
    assert job.forget is True
    assert job.relaunch is True
    assert job.engine == "claude"
    assert job.review_key == _REVIEW_KEY
    assert queue.dequeue() is None


def test_eliminar_una_clave_sin_commit_no_encola() -> None:
    service, queue, _paused, _marker = _service()
    with pytest.raises(CommandError):
        service.forget("sin-commit", actor="ana")
    assert queue.dequeue() is None


# --- 074 H42: no se borra una review que un worker esta ejecutando ---------------


@pytest.mark.parametrize("command", ["forget", "relaunch"])
def test_eliminar_o_relanzar_una_review_en_vuelo_da_409_sin_subir_la_generacion(
    command: str,
) -> None:
    service, queue, _paused, _marker = _service()
    queue.enqueue(_request())
    assert queue.dequeue() is not None, "el worker la tiene sin confirmar"

    with pytest.raises(CommandError, match="sigue en un worker"):
        if command == "forget":
            service.forget(_REVIEW_KEY, actor="ana")
        else:
            service.relaunch(_REVIEW_KEY, actor="ana", engine="llm")

    assert queue.generation(_REVIEW_KEY) == 0
    assert len(queue) == 0, "no se encola el borrado"


def test_al_confirmar_el_job_la_review_ya_se_puede_eliminar() -> None:
    service, queue, _paused, _marker = _service()
    queue.enqueue(_request())
    queue.dequeue()
    queue.ack()

    assert service.forget(_REVIEW_KEY, actor="ana") is CommandEffect.FORGOTTEN
    assert queue.generation(_REVIEW_KEY) == 1


def test_una_review_solo_en_cola_se_sigue_retirando_al_eliminar() -> None:
    service, queue, _paused, _marker = _service()
    queue.enqueue(_request())

    service.forget(_REVIEW_KEY, actor="ana")

    job = queue.dequeue()
    assert job is not None and job.forget is True
    assert queue.dequeue() is None, "la copia en cola se retiró"


def _redis_queue(worker_id: str = "w1") -> RedisReviewQueue:
    queue = RedisReviewQueue(url="redis://localhost:6379/0", worker_id=worker_id)
    queue._client = fakeredis.FakeRedis(decode_responses=True)
    return queue


def test_en_redis_cuenta_el_job_de_cualquier_worker_y_no_el_de_la_cola() -> None:
    web = _redis_queue("web")
    worker = _redis_queue("w2")
    worker._client = web._client
    web.enqueue(_request())
    web.enqueue(_request(pipeline_id="8"))

    assert web.in_flight(_REVIEW_KEY) is None, "solo en cola no esta en vuelo"
    taken = worker.dequeue(timeout_s=1)
    assert taken is not None and taken.review_key == _REVIEW_KEY

    assert web.in_flight(_REVIEW_KEY) is InFlight.REVIEW
    assert web.in_flight("cqm/emotivoo-v2:42:abc:8") is None
    worker.ack()
    assert web.in_flight(_REVIEW_KEY) is None


def test_en_redis_un_lanzamiento_sin_sha_cuenta_hasta_que_lleva_el_suyo() -> None:
    web = _redis_queue("web")
    worker = _redis_queue("w2")
    worker._client = web._client
    launch = ReviewRequest(
        repo="cqm/emotivoo-v2", pr_id=42, head_sha="", pipeline_id="panel", launch=True
    )
    web.enqueue(launch)
    taken = worker.dequeue(timeout_s=1)
    assert taken is not None

    assert web.in_flight("cqm/emotivoo-v2:42:abc:panel") is InFlight.REVIEW
    assert web.in_flight("cqm/emotivoo-v2:42:def:panel") is InFlight.REVIEW
    assert web.in_flight("cqm/emotivoo-v2:42:abc:7") is None, "otro pipeline"
    assert web.in_flight("cqm/emotivoo-v2:43:abc:panel") is None, "otro PR"

    worker.rekey_inflight(taken.model_copy(update={"head_sha": "abc"}))
    assert web.in_flight("cqm/emotivoo-v2:42:abc:panel") is InFlight.REVIEW
    assert web.in_flight("cqm/emotivoo-v2:42:def:panel") is None
    worker.ack()
    assert web.in_flight("cqm/emotivoo-v2:42:abc:panel") is None
    assert web._client.llen("reviews:jobs:processing:w2") == 0


def test_eliminar_mientras_otro_borrado_corre_lo_dice_sin_pedir_cancelar() -> None:
    service, queue, _paused, _marker = _service()
    queue.enqueue(_request(forget=True, generation=1))
    queue.dequeue()

    with pytest.raises(CommandError, match="ya se esta eliminando") as caught:
        service.relaunch(_REVIEW_KEY, actor="ana", engine="llm")

    assert "canc" not in str(caught.value)


def test_si_un_worker_la_toma_mientras_se_elimina_da_409_y_no_encola() -> None:
    class _Racy(InMemoryReviewQueue):
        def bump_generation(self, review_key: str) -> int:
            bumped = super().bump_generation(review_key)
            assert self.dequeue() is not None, "el worker la toma justo ahora"
            return bumped

    queue = _Racy()
    service = build_command_service(
        queue=queue, paused=InMemoryPausedStore(), cancellation=_marker()
    )
    queue.enqueue(_request())

    with pytest.raises(CommandError, match="mientras se eliminaba"):
        service.forget(_REVIEW_KEY, actor="ana")

    queue.ack()
    assert queue.dequeue() is None, "no se encola el borrado"


def test_eliminar_en_vuelo_por_http_da_409(client: TestClient) -> None:
    service, queue, _paused, _marker = _service()
    queue.enqueue(_request())
    queue.dequeue()
    with client as c:
        web_main.app.state.commands = service
        response = c.post(
            f"/api/reviews/{_REVIEW_KEY}/forget",
            headers={"X-Panel-Session": sesion_id()},
            json={"actor": "ana"},
        )
    assert response.status_code == 409
    assert "sigue en un worker" in response.json()["detail"]
    assert queue.generation(_REVIEW_KEY) == 0


# --- 074 H29: un caso del gold set que no carga no se borra ----------------------


def _goldset_key(name: str) -> str:
    return ReviewRequest(
        repo=f"goldset/{name}", pr_id=1, head_sha="head", pipeline_id="gold-1"
    ).review_key


def test_relanzar_un_caso_que_no_carga_da_409_y_no_borra(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    case = tmp_path / "roto"
    case.mkdir()
    (case / "labels.yaml").write_text(
        "case: roto\npr_id: 1\nhead_sha: head\nbase_sha: base\n", encoding="utf-8"
    )
    monkeypatch.setattr("agent_review.goldset.goldset_root", lambda: tmp_path)
    service, queue, _paused, _marker = _service()
    key = _goldset_key("roto")

    with pytest.raises(CommandError, match="diff.patch"):
        service.relaunch(key, actor="ana", engine="llm")

    assert queue.generation(key) == 0
    assert len(queue) == 0


def test_relanzar_un_caso_con_labels_ilegible_da_409_y_no_borra(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    case = tmp_path / "roto"
    case.mkdir()
    (case / "labels.yaml").write_text("case: [sin cerrar\n", encoding="utf-8")
    (case / "diff.patch").write_text("diff --git a/x b/x\n", encoding="utf-8")
    monkeypatch.setattr("agent_review.goldset.goldset_root", lambda: tmp_path)
    service, queue, _paused, _marker = _service()
    key = _goldset_key("roto")

    with pytest.raises(CommandError, match="labels.yaml ilegible"):
        service.relaunch(key, actor="ana", engine="llm")

    assert queue.generation(key) == 0
    assert len(queue) == 0


def test_relanzar_un_caso_que_carga_encola_el_borrado_con_el_caso() -> None:
    service, queue, _paused, _marker = _service()
    key = _goldset_key("s-reembolso")

    assert service.relaunch(key, actor="ana", engine="llm") is CommandEffect.RELAUNCHED

    job = queue.dequeue()
    assert job is not None and job.goldset == "s-reembolso" and job.relaunch is True


def test_el_lector_no_decide(client: TestClient) -> None:
    service, _queue, _paused, _marker = _service()
    with client as c:
        web_main.app.state.commands = service
        response = c.post(
            f"/api/reviews/{_REVIEW_KEY}/decision",
            headers={"X-Panel-Session": sesion_id("leo")},
            json={"items": [{"finding_id": "f1", "outcome": "approved"}]},
        )
    assert response.status_code == 403


# --- Olvidar por HTTP (ADR-0034): lo que solo cubre la ruta -----------------------


def test_olvidar_por_http_retira_la_transcripcion_del_volumen(tmp_path, monkeypatch) -> None:
    """El servicio encola el borrado; la transcripcion la retira el panel.

    Es lo unico del endpoint que el `CommandService` no puede hacer: el fichero
    vive en el volumen que monta el `web`, y el worker no lo ve.
    """
    from agent_review.claude_activity import ClaudeActivity, activity_paths
    from agent_review.settings import Settings

    session = tmp_path / "session.json"
    activity = ClaudeActivity(session, repo="cqm/emotivoo-v2", pr_id=42, head_sha="abc")
    activity.start()
    activity.append('{"linea": 1}')
    status_path, log_path = activity_paths(
        session, repo="cqm/emotivoo-v2", pr_id=42, head_sha="abc"
    )
    assert log_path.is_file()

    monkeypatch.setattr(
        web_main, "_settings", lambda: Settings(_env_file=None, claude_session_path=str(session))
    )
    service, queue, _paused, _marker = _service()
    client = TestClient(web_main.app)
    with client as c:
        web_main.app.state.commands = service
        response = c.post(
            f"/api/reviews/{_REVIEW_KEY}/forget",
            headers={"X-Panel-Session": sesion_id()},
            json={"actor": "ana"},
        )

    assert response.status_code == 200
    assert response.json()["effect"] == "forgotten"
    assert not log_path.exists(), "la transcripcion tiene que desaparecer del panel"
    assert not status_path.exists()
    # Y el worker tiene el job para borrar hilo y artefacto.
    job = queue.dequeue()
    assert job is not None
    assert job.forget is True


def test_olvidar_por_http_no_rompe_si_no_hay_transcripcion(tmp_path, monkeypatch) -> None:
    """Olvidar una review sin conversacion sigue devolviendo `200`."""
    from agent_review.settings import Settings

    monkeypatch.setattr(
        web_main,
        "_settings",
        lambda: Settings(_env_file=None, claude_session_path=str(tmp_path / "session.json")),
    )
    service, queue, _paused, _marker = _service()
    client = TestClient(web_main.app)
    with client as c:
        web_main.app.state.commands = service
        response = c.post(
            f"/api/reviews/{_REVIEW_KEY}/forget",
            headers={"X-Panel-Session": sesion_id()},
            json={"actor": "ana"},
        )
    assert response.status_code == 200
    assert queue.dequeue() is not None


def test_el_lector_no_olvida(client: TestClient) -> None:
    """Olvidar borra estado: no es cosa de un `lector`."""
    service, queue, _paused, _marker = _service()
    with client as c:
        web_main.app.state.commands = service
        response = c.post(
            f"/api/reviews/{_REVIEW_KEY}/forget",
            headers={"X-Panel-Session": sesion_id("leo")},
            json={"actor": "ana"},
        )
    assert response.status_code == 403
    assert queue.dequeue() is None


def test_olvidar_una_clave_sin_commit_da_409(client: TestClient) -> None:
    service, queue, _paused, _marker = _service()
    with client as c:
        web_main.app.state.commands = service
        response = c.post(
            "/api/reviews/sin-commit/forget",
            headers={"X-Panel-Session": sesion_id()},
            json={"actor": "ana"},
        )
    assert response.status_code == 409
    assert queue.dequeue() is None
