"""El gold set desde el escritorio: casos, trabajos, candidatas y comparar (083 GE9–GE12)."""

from __future__ import annotations

import io
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from panel_accounts import sesion_id

from agent_review.eval_jobs import EvalRequest, run_eval
from agent_review.eval_queue import InMemoryEvalQueue
from agent_review.eval_recordings import MemoryRecordingStore
from agent_review.eval_runs import MemoryEvalRunStore
from agent_review.web import main as web_main

GOLD = Path(__file__).resolve().parents[1] / "tests" / "eval" / "gold"
_STATE = (
    "eval_queue",
    "eval_recording_store",
    "eval_run_store",
    "goldset_root",
    "gold_commit_ready",
    "gold_code_digest",
    "gold_commit",
    "gold_push_preview",
    "gold_push",
)


@pytest.fixture
def estado() -> Iterator[dict[str, Any]]:
    state = {
        "eval_queue": InMemoryEvalQueue(),
        "eval_recording_store": MemoryRecordingStore(),
        "eval_run_store": MemoryEvalRunStore(),
    }
    for name, value in state.items():
        setattr(web_main.app.state, name, value)
    try:
        yield state
    finally:
        for name in _STATE:
            setattr(web_main.app.state, name, None)


def _headers(user: str = "ana") -> dict[str, str]:
    return {"X-Panel-Session": sesion_id(user)}


def _candidata(store: MemoryRecordingStore, *, name: str = "recorded.json", text: str = "") -> str:
    existing = GOLD / "s-reembolso" / name
    origen = existing if existing.is_file() else GOLD / "s-reembolso" / "recorded.json"
    contenido = json.loads(origen.read_text(encoding="utf-8"))
    if text:
        # La huella es la del prompt: cambiar la respuesta por una JSON válida
        # deja la candidata medible (093 D1) y sigue difiriendo de la oficial.
        contenido["order"][0]["text"] = json.dumps(
            {"reviewer": "correctness", "findings": [], "nota": text}
        )
    return store.add(
        case_name="s-reembolso",
        recording_name=name,
        case_fingerprint=str(contenido["case_fingerprint"]),
        config={"tools": name != "recorded.json"},
        model="modelo-x",
        content=contenido,
    )


# --- GE9 ----------------------------------------------------------------------


def test_la_lista_trae_etiquetas_grabaciones_y_candidatas(estado: dict[str, Any]) -> None:
    candidata = _candidata(estado["eval_recording_store"])
    with TestClient(web_main.app) as client:
        response = client.get("/api/goldset", headers=_headers())
    assert response.status_code == 200
    body = response.json()
    assert body["candidates_available"] is True
    casos = {row["name"]: row for row in body["cases"]}
    reembolso = casos["s-reembolso"]
    assert reembolso["size"] == "S"
    assert reembolso["labels"]["expected"] >= 1
    grabaciones = {row["name"]: row for row in reembolso["recordings"]}
    assert grabaciones["recorded.json"]["fingerprint_ok"] is True
    assert grabaciones["recorded.json"]["calls"] >= 1
    [resumen] = reembolso["candidates"]
    assert resumen["id"] == candidata
    assert resumen["model"] == "modelo-x"
    assert "content" not in resumen
    # `l-nomina` no tiene grabación de `correctness`: solo la del grafo de
    # producción (088 AF6) y la completa (088 AF13).
    assert [row["name"] for row in casos["l-nomina"]["recordings"]] == [
        "recorded_completa.json",
        "recorded_grafo.json",
    ]


def test_sin_base_la_lista_sale_sin_candidatas(estado: dict[str, Any]) -> None:
    class _Caida(MemoryRecordingStore):
        def list(self, case_name: str | None = None) -> list[Any]:
            raise RuntimeError("la base no responde")

    web_main.app.state.eval_recording_store = _Caida()
    with TestClient(web_main.app) as client:
        response = client.get("/api/goldset", headers=_headers())
    assert response.status_code == 200
    assert response.json()["candidates_available"] is False


# --- GE10 ---------------------------------------------------------------------


def test_un_replay_se_encola_sin_confirmar(estado: dict[str, Any]) -> None:
    with TestClient(web_main.app) as client:
        response = client.post(
            "/api/eval/jobs",
            headers=_headers(),
            json={"mode": "report", "cases": ["s-reembolso"], "verifier": True},
        )
        assert response.status_code == 202
        body = response.json()
        assert body["estimate"]["spends"] is False
        status = client.get(f"/api/eval/jobs/{body['job_id']}", headers=_headers("leo"))
    assert status.status_code == 200
    assert status.json()["state"] == "en cola"
    assert status.json()["actor"] == "ana"
    job = estado["eval_queue"].dequeue()
    pedida = EvalRequest.from_dict(job.request)
    assert pedida.origin == "escritorio"
    assert pedida.sink == "candidate"
    # Como `make eval VERIFIER=1`: el verificador implica herramientas.
    assert pedida.tools is True
    assert pedida.recording == "recorded_tools.json"


@pytest.mark.parametrize("mode", ["record", "live"])
def test_lo_que_gasta_no_se_encola_sin_confirmar(estado: dict[str, Any], mode: str) -> None:
    pedido = {"mode": mode, "cases": ["s-reembolso"]}
    with TestClient(web_main.app) as client:
        sin = client.post("/api/eval/jobs", headers=_headers(), json=pedido)
        assert estado["eval_queue"].pending() == 0
        con = client.post("/api/eval/jobs", headers=_headers(), json={**pedido, "confirm": True})
    assert sin.status_code == 409
    estimate = sin.json()["estimate"]
    assert estimate["spends"] is True
    assert estimate["calls"] >= 1
    assert estimate["at_least"] is True
    assert con.status_code == 202
    assert estado["eval_queue"].pending() == 1


@pytest.mark.parametrize(
    ("pedido", "user", "code"),
    [
        ({"cases": ["no-existe"]}, "ana", 400),
        ({"cases": ["../fuera"]}, "ana", 400),
        ({"mode": "buscar"}, "ana", 422),
        ({"otro": 1}, "ana", 422),
        ({"mode": "live", "candidate": "gr-00000000"}, "ana", 404),
        ({}, "leo", 403),
    ],
)
def test_una_medida_mal_pedida_no_se_encola(
    estado: dict[str, Any], pedido: dict[str, Any], user: str, code: int
) -> None:
    with TestClient(web_main.app) as client:
        response = client.post("/api/eval/jobs", headers=_headers(user), json=pedido)
    assert response.status_code == code
    assert estado["eval_queue"].pending() == 0


def test_un_replay_con_candidata_toma_sus_herramientas(estado: dict[str, Any]) -> None:
    candidata = _candidata(estado["eval_recording_store"], name="recorded_tools.json")
    with TestClient(web_main.app) as client:
        response = client.post("/api/eval/jobs", headers=_headers(), json={"candidate": candidata})
    assert response.status_code == 202
    pedida = EvalRequest.from_dict(estado["eval_queue"].dequeue().request)
    assert pedida.candidate == candidata
    assert pedida.tools is True
    assert pedida.recording == "recorded_tools.json"


def test_un_trabajo_que_no_existe_es_404(estado: dict[str, Any]) -> None:
    with TestClient(web_main.app) as client:
        assert client.get("/api/eval/jobs/ej-00000000", headers=_headers()).status_code == 404
        assert client.get("/api/eval/jobs/nada", headers=_headers()).status_code == 404


# --- GE11 ---------------------------------------------------------------------


def test_una_candidata_trae_su_diferencia_y_la_orden_de_promoverla(
    estado: dict[str, Any],
) -> None:
    igual = _candidata(estado["eval_recording_store"])
    distinta = _candidata(estado["eval_recording_store"], text="otra respuesta")
    with TestClient(web_main.app) as client:
        misma = client.get(f"/api/eval/candidates/{igual}", headers=_headers()).json()
        otra = client.get(f"/api/eval/candidates/{distinta}", headers=_headers()).json()
        nada = client.get("/api/eval/candidates/gr-00000000", headers=_headers())
    assert misma["same"] is True
    assert misma["diff"] == []
    assert misma["fingerprint_ok"] is True
    assert misma["promote"] == f"make eval-promover CANDIDATA={igual}"
    assert otra["same"] is False
    assert any("otra respuesta" in line for line in otra["diff"])
    assert otra["versioned"]["name"] == "recorded.json"
    assert nada.status_code == 404


# --- GE12 ---------------------------------------------------------------------


def test_comparar_dos_corridas_celda_a_celda(estado: dict[str, Any]) -> None:
    runs = estado["eval_run_store"]

    def _corrida(*cases: str) -> str:
        outcome = run_eval(
            EvalRequest(cases=cases, config="correctness"),
            out=io.StringIO(),
            err=io.StringIO(),
            store=runs,
        )
        assert outcome.run_id is not None
        return outcome.run_id

    una = _corrida("s-reembolso", "m-pedido")
    otra = _corrida("s-reembolso")
    with TestClient(web_main.app) as client:
        response = client.get(f"/api/eval-runs/{una}/compare/{otra}", headers=_headers())
        ajena = client.get(f"/api/eval-runs/{una}/compare/ev-00000000", headers=_headers())
    assert response.status_code == 200
    cells = {row["case"]: row for row in response.json()["cells"]}
    assert cells["s-reembolso"]["verdict"] == "no concluyente"
    assert cells["s-reembolso"]["recall"] == cells["s-reembolso"]["baseline_recall"]
    assert cells["m-pedido"]["verdict"] == ""
    assert "no tiene esta celda" in cells["m-pedido"]["reason"]
    assert ajena.status_code == 404


# --- 088 AF39: el escritorio elige qué se mide ------------------------------


def _encolada(client: TestClient, estado: dict[str, Any], pedido: dict[str, Any]) -> EvalRequest:
    response = client.post("/api/eval/jobs", headers=_headers(), json=pedido)
    assert response.status_code == 202, response.json()
    return EvalRequest.from_dict(estado["eval_queue"].dequeue().request)


def test_sin_configuracion_se_mide_como_en_la_consola(estado: dict[str, Any]) -> None:
    with TestClient(web_main.app) as client:
        grafo = _encolada(client, estado, {"cases": ["s-reembolso"]})
        revisor = _encolada(client, estado, {"cases": ["s-reembolso"], "tools": True})
    assert (grafo.config, grafo.recording) == ("grafo", "recorded_grafo.json")
    assert (revisor.config, revisor.recording) == ("correctness", "recorded_tools.json")


def test_el_escritorio_pide_la_configuracion(estado: dict[str, Any]) -> None:
    with TestClient(web_main.app) as client:
        grafo = _encolada(client, estado, {"cases": ["s-reembolso"], "config": "grafo"})
        revisor = _encolada(client, estado, {"cases": ["s-reembolso"], "config": "correctness"})
        verificada = _encolada(
            client, estado, {"cases": ["s-reembolso"], "config": "correctness", "verifier": True}
        )
    assert (grafo.config, grafo.tools, grafo.verifier) == ("grafo", False, False)
    assert (revisor.config, revisor.recording) == ("correctness", "recorded.json")
    assert (verificada.tools, verificada.recording) == (True, "recorded_tools.json")


def test_estimar_el_grafo_en_vivo_cuenta_el_orquestador(estado: dict[str, Any]) -> None:
    pedido = {"mode": "live", "cases": ["s-reembolso"], "config": "grafo"}
    with TestClient(web_main.app) as client:
        response = client.post("/api/eval/jobs", headers=_headers(), json=pedido)
    assert response.status_code == 409
    assert response.json()["estimate"]["orchestrator_calls"] >= 1


def test_una_candidata_del_grafo_se_mide_con_el_grafo(estado: dict[str, Any]) -> None:
    candidata = _candidata(estado["eval_recording_store"], name="recorded_grafo.json")
    with TestClient(web_main.app) as client:
        pedida = _encolada(client, estado, {"candidate": candidata})
        otra = client.post(
            "/api/eval/jobs",
            headers=_headers(),
            json={"candidate": candidata, "config": "correctness"},
        )
    assert (pedida.config, pedida.recording, pedida.tools) == (
        "grafo",
        "recorded_grafo.json",
        False,
    )
    assert otra.status_code == 400
    assert "se mide con grafo" in otra.json()["detail"]


@pytest.mark.parametrize(
    ("pedido", "detalle"),
    [
        ({"config": "grafo", "tools": True}, "son de la configuración correctness"),
        ({"config": "grafo", "verifier": True}, "son de la configuración correctness"),
        ({"mode": "banco", "config": "grafo"}, "no mide el grafo"),
    ],
)
def test_combinaciones_que_no_valen_con_el_grafo(
    estado: dict[str, Any], pedido: dict[str, Any], detalle: str
) -> None:
    with TestClient(web_main.app) as client:
        response = client.post(
            "/api/eval/jobs", headers=_headers(), json={"cases": ["s-reembolso"], **pedido}
        )
    assert response.status_code == 400
    assert detalle in response.json()["detail"]
    assert estado["eval_queue"].pending() == 0


def test_la_comparativa_no_lleva_configuracion(estado: dict[str, Any]) -> None:
    with TestClient(web_main.app) as client:
        pedida = _encolada(client, estado, {"mode": "banco", "cases": ["s-reembolso"]})
    assert pedida.config == "correctness"


def test_una_candidata_de_la_grabacion_completa_se_repite_como_completa(
    estado: dict[str, Any],
) -> None:
    candidata = _candidata(estado["eval_recording_store"], name="recorded_completa.json")
    pedida = None
    with TestClient(web_main.app) as client:
        pedida = _encolada(client, estado, {"candidate": candidata})
    assert pedida.config == "completa"
    assert pedida.recording == "recorded_completa.json"


def _gold_copia(tmp_path: Path) -> Path:
    import shutil

    root = tmp_path / "gold"
    shutil.copytree(GOLD / "s-reembolso", root / "s-reembolso")
    return root


def test_promote_sin_confirm_no_escribe(estado: dict[str, Any], tmp_path: Path) -> None:
    root = _gold_copia(tmp_path)
    web_main.app.state.goldset_root = root
    candidata = _candidata(estado["eval_recording_store"], text="otra respuesta")
    antes = (root / "s-reembolso" / "recorded.json").read_bytes()
    with TestClient(web_main.app) as client:
        response = client.post(
            f"/api/eval/candidates/{candidata}/promote",
            headers=_headers(),
            json={},
        )
    assert response.status_code == 409
    assert (root / "s-reembolso" / "recorded.json").read_bytes() == antes


def test_promote_rota_avisa_hacer_up_si_web_lleva_otro_codigo(
    estado: dict[str, Any], tmp_path: Path
) -> None:
    root = _gold_copia(tmp_path)
    web_main.app.state.goldset_root = root
    web_main.app.state.gold_commit_ready = lambda: {"ready": True, "reason": "", "branch": "x"}
    web_main.app.state.gold_code_digest = lambda: "sha256:otro-codigo"
    store = estado["eval_recording_store"]
    candidata = _candidata(store, text="otra respuesta")
    rota = store.get(candidata)
    assert rota is not None
    rota.content["order"][0]["fingerprint"] = "sha256:" + "0" * 64
    with TestClient(web_main.app) as client:
        response = client.post(
            f"/api/eval/candidates/{candidata}/promote",
            headers=_headers(),
            json={"confirm": True},
        )
    assert response.status_code == 409
    assert "make up" in response.json()["detail"]


def test_la_ficha_dice_si_web_lleva_el_codigo_de_la_rama(estado: dict[str, Any]) -> None:
    from agent_review.eval_runs import measure_digest

    def _no() -> dict[str, object]:
        raise AssertionError("abrir la ficha no comprueba si se puede commitear")

    def _caido() -> str:
        raise HTTPException(503, "stack-status no responde")

    web_main.app.state.gold_commit_ready = _no
    candidata = _candidata(estado["eval_recording_store"])
    vistos: list[object] = []
    with TestClient(web_main.app) as client:
        for huella in (measure_digest, lambda: "sha256:otro-codigo", lambda: "", _caido):
            web_main.app.state.gold_code_digest = huella
            response = client.get(f"/api/eval/candidates/{candidata}", headers=_headers())
            assert response.status_code == 200
            vistos.append(response.json()["code_matches"])
    assert vistos == [True, False, None, None]


def test_la_huella_de_la_rama_se_pide_con_un_tope_corto(
    estado: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    pedidas: list[tuple[str, float | None]] = []

    def _request(method: str, url: str, **kwargs: Any) -> httpx.Response:
        pedidas.append((f"{method} {url}", kwargs["timeout"].read))
        raise httpx.ReadTimeout("lento")

    monkeypatch.setenv("STACK_STATUS_URL", "http://stack-status:8097")
    monkeypatch.setattr("agent_review.web.eval_api.httpx.request", _request)
    candidata = _candidata(estado["eval_recording_store"])
    with TestClient(web_main.app) as client:
        response = client.get(f"/api/eval/candidates/{candidata}", headers=_headers())
    assert response.status_code == 200
    assert response.json()["code_matches"] is None
    [(pedida, tope)] = pedidas
    assert pedida.endswith("/gold/code-digest")
    assert tope is not None and tope <= 5


def test_la_ficha_dice_cual_es_la_oficial_y_si_se_puede_medir(
    estado: dict[str, Any],
) -> None:
    store = estado["eval_recording_store"]
    oficial = _candidata(store)
    otra = _candidata(store, text="otra respuesta")
    web_main.app.state.gold_commit_ready = lambda: {"ready": True, "reason": "", "branch": "x"}
    with TestClient(web_main.app) as client:
        desde_oficial = client.get(f"/api/eval/candidates/{oficial}", headers=_headers()).json()
        desde_otra = client.get(f"/api/eval/candidates/{otra}", headers=_headers()).json()
    assert desde_oficial["measurable"] is True
    assert desde_oficial["measure_error"] == ""
    assert desde_oficial["official"]["id"] == oficial
    assert desde_oficial["official"]["created_at"]
    assert desde_otra["measurable"] is True
    assert desde_otra["official"]["id"] == oficial


def test_la_ficha_dice_por_que_no_se_puede_medir(estado: dict[str, Any]) -> None:
    store = estado["eval_recording_store"]
    candidata = _candidata(store, text="otra respuesta")
    rota = store.get(candidata)
    assert rota is not None
    rota.content["order"][0]["fingerprint"] = "sha256:" + "0" * 64
    web_main.app.state.gold_commit_ready = lambda: {"ready": True, "reason": "", "branch": "x"}
    with TestClient(web_main.app) as client:
        body = client.get(f"/api/eval/candidates/{candidata}", headers=_headers()).json()
    assert body["measurable"] is False
    assert body["measure_error"] != ""


def test_promote_se_niega_si_la_candidata_no_se_puede_medir(
    estado: dict[str, Any], tmp_path: Path
) -> None:
    root = _gold_copia(tmp_path)
    web_main.app.state.goldset_root = root
    web_main.app.state.gold_commit_ready = lambda: {"ready": True, "reason": "", "branch": "x"}
    store = estado["eval_recording_store"]
    candidata = _candidata(store, text="otra respuesta")
    rota = store.get(candidata)
    assert rota is not None
    rota.content["order"][0]["fingerprint"] = "sha256:" + "0" * 64
    antes = (root / "s-reembolso" / "recorded.json").read_bytes()
    with TestClient(web_main.app) as client:
        response = client.post(
            f"/api/eval/candidates/{candidata}/promote",
            headers=_headers(),
            json={"confirm": True},
        )
    assert response.status_code == 409
    assert "no se puede medir" in response.json()["detail"]
    assert (root / "s-reembolso" / "recorded.json").read_bytes() == antes
    found = store.get(candidata)
    assert found is not None and found.promoted_at is None


def test_promote_escribe_y_pide_el_commit(estado: dict[str, Any], tmp_path: Path) -> None:
    root = _gold_copia(tmp_path)
    web_main.app.state.goldset_root = root
    visto: dict[str, str] = {}

    def _commit(path: str, message: str, body: str) -> dict[str, str]:
        visto["path"] = path
        visto["message"] = message
        visto["body"] = body
        return {"sha": "abc1234", "branch": "trabajo", "path": path, "created": "true"}

    web_main.app.state.gold_commit_ready = lambda: {
        "ready": True,
        "reason": "",
        "branch": "trabajo",
    }
    web_main.app.state.gold_commit = _commit
    candidata = _candidata(estado["eval_recording_store"], text="otra respuesta")
    with TestClient(web_main.app) as client:
        response = client.post(
            f"/api/eval/candidates/{candidata}/promote",
            headers=_headers(),
            json={"confirm": True},
        )
        otra = client.post(
            f"/api/eval/candidates/{candidata}/promote",
            headers=_headers("leo"),
            json={"confirm": True},
        )
    assert response.status_code == 200
    body = response.json()
    assert body["committed"] is True
    assert body["sha"] == "abc1234"
    assert visto["path"] == "tests/eval/gold/s-reembolso/recorded.json"
    assert candidata in visto["message"]
    assert "ana" in visto["body"]
    assert "otra respuesta" in (root / "s-reembolso" / "recorded.json").read_text(encoding="utf-8")
    found = estado["eval_recording_store"].get(candidata)
    assert found is not None and found.promoted_at is not None
    assert otra.status_code == 403


def test_promote_no_escribe_si_no_se_puede_commitear(
    estado: dict[str, Any], tmp_path: Path
) -> None:
    root = _gold_copia(tmp_path)
    web_main.app.state.goldset_root = root
    web_main.app.state.gold_commit_ready = lambda: {
        "ready": False,
        "reason": "git no tiene user.name y user.email: no se puede commitear",
        "branch": "",
    }
    candidata = _candidata(estado["eval_recording_store"], text="otra respuesta")
    antes = (root / "s-reembolso" / "recorded.json").read_bytes()
    with TestClient(web_main.app) as client:
        response = client.post(
            f"/api/eval/candidates/{candidata}/promote",
            headers=_headers(),
            json={"confirm": True},
        )
    assert response.status_code == 409
    assert (root / "s-reembolso" / "recorded.json").read_bytes() == antes


def test_push_pide_confirm_y_devuelve_la_vista(estado: dict[str, Any]) -> None:
    web_main.app.state.gold_push_preview = lambda: {
        "branch": "trabajo",
        "head": "abc123",
        "commits": [{"sha": "abc", "subject": "uno"}],
        "can_push": True,
        "reason": "",
    }
    subido: list[tuple[str, str]] = []

    def _push(branch: str, head: str) -> dict[str, object]:
        subido.append((branch, head))
        return {"branch": branch, "pushed": 1}

    web_main.app.state.gold_push = _push
    with TestClient(web_main.app) as client:
        vista = client.get("/api/eval/push", headers=_headers())
        sin = client.post("/api/eval/push", headers=_headers(), json={})
        a_ciegas = client.post("/api/eval/push", headers=_headers(), json={"confirm": True})
        con = client.post(
            "/api/eval/push",
            headers=_headers(),
            json={"confirm": True, "branch": "trabajo", "head": "abc123"},
        )
        lector = client.get("/api/eval/push", headers=_headers("leo"))
    assert vista.status_code == 200
    assert vista.json()["commits"][0]["subject"] == "uno"
    assert sin.status_code == 409
    assert a_ciegas.status_code == 409
    assert con.status_code == 200
    assert con.json()["pushed"] == 1
    assert subido == [("trabajo", "abc123")]
    assert lector.status_code == 403


def test_si_la_base_cae_al_marcarla_la_oficial_queda_como_estaba(
    estado: dict[str, Any], tmp_path: Path
) -> None:
    class _CaeAlMarcar(MemoryRecordingStore):
        def mark_promoted(self, candidate_id: str) -> None:
            raise RuntimeError("statement timeout")

    root = _gold_copia(tmp_path)
    web_main.app.state.goldset_root = root
    web_main.app.state.eval_recording_store = _CaeAlMarcar()
    web_main.app.state.gold_commit_ready = lambda: {"ready": True, "reason": "", "branch": "x"}
    pedidos: list[str] = []
    web_main.app.state.gold_commit = lambda path, message, body: pedidos.append(path) or {}
    candidata = _candidata(web_main.app.state.eval_recording_store, text="otra respuesta")
    antes = (root / "s-reembolso" / "recorded.json").read_bytes()
    with TestClient(web_main.app) as client:
        response = client.post(
            f"/api/eval/candidates/{candidata}/promote",
            headers=_headers(),
            json={"confirm": True},
        )
    assert response.status_code == 503
    assert "queda como estaba" in response.json()["detail"]
    assert (root / "s-reembolso" / "recorded.json").read_bytes() == antes
    assert pedidos == []


@pytest.mark.parametrize(
    ("fallo", "codigo"),
    [
        (httpx.ReadTimeout("lento"), 504),
        (httpx.RemoteProtocolError("cortado"), 504),
        (httpx.ConnectError("no está"), 503),
        (httpx.ConnectTimeout("no está"), 503),
    ],
)
def test_un_push_sin_respuesta_no_se_da_por_fallido(
    estado: dict[str, Any], monkeypatch: pytest.MonkeyPatch, fallo: Exception, codigo: int
) -> None:
    """Solo es seguro que no se hizo si ni siquiera se llegó a conectar."""
    esperas: list[httpx.Timeout] = []

    def _request(method: str, url: str, **kwargs: Any) -> httpx.Response:
        esperas.append(kwargs["timeout"])
        raise fallo

    monkeypatch.setenv("STACK_STATUS_URL", "http://stack-status:8097")
    monkeypatch.setattr(httpx, "request", _request)
    with TestClient(web_main.app) as client:
        response = client.post(
            "/api/eval/push",
            headers=_headers(),
            json={"confirm": True, "branch": "trabajo", "head": "abc123"},
        )
        vista = client.get("/api/eval/push", headers=_headers())
    assert response.status_code == codigo
    assert vista.status_code == 503
    # Más que los 60 s que `stack-status` concede a git.
    assert esperas[0].read is not None and esperas[0].read > 120


def test_un_commit_sin_respuesta_se_dice_que_no_se_sabe(
    estado: dict[str, Any], tmp_path: Path
) -> None:
    from fastapi import HTTPException

    def _commit(path: str, message: str, body: str) -> dict[str, str]:
        raise HTTPException(504, "stack-status no llegó a contestar")

    web_main.app.state.goldset_root = _gold_copia(tmp_path)
    web_main.app.state.gold_commit_ready = lambda: {"ready": True, "reason": "", "branch": "x"}
    web_main.app.state.gold_commit = _commit
    candidata = _candidata(estado["eval_recording_store"], text="otra respuesta")
    with TestClient(web_main.app) as client:
        body = client.post(
            f"/api/eval/candidates/{candidata}/promote",
            headers=_headers(),
            json={"confirm": True},
        ).json()
    assert body["committed"] is False
    assert body["commit_unknown"] is True
