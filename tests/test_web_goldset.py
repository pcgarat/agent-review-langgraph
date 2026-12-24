"""Lanzar el gold set desde el panel encola una review por caso."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from panel_accounts import sesion_id

from agent_review.eval_runs import MemoryEvalRunStore
from agent_review.queue import InMemoryReviewQueue
from agent_review.web import main as web_main


def _caso(root: Path) -> None:
    case = root / "mini"
    case.mkdir()
    (case / "labels.yaml").write_text(
        "case: mini-titulo\npr_id: 4\nhead_sha: abc123\nbase_sha: def456\n",
        encoding="utf-8",
    )
    (case / "diff.patch").write_text(
        "--- a/a.py\n+++ b/a.py\n@@ -1 +1 @@\n-v\n+n\n",
        encoding="utf-8",
    )


def test_lista_y_encola_con_la_clave_ya_resuelta(tmp_path: Path) -> None:
    _caso(tmp_path)
    queue = InMemoryReviewQueue()
    client = TestClient(web_main.app)
    with client as c:
        web_main.app.state.goldset_root = tmp_path
        web_main.app.state.goldset_queue = queue
        web_main.app.state.eval_run_store = MemoryEvalRunStore()
        listed = c.get("/api/goldset", headers={"X-Panel-Session": sesion_id()})
        response = c.post(
            "/api/goldset/launch",
            headers={"X-Panel-Session": sesion_id()},
            json={"confirm": True},
        )
    store = web_main.app.state.eval_run_store
    web_main.app.state.goldset_root = None
    web_main.app.state.goldset_queue = None
    web_main.app.state.eval_run_store = None
    assert listed.status_code == 200
    [caso] = listed.json()["cases"]
    assert {key: caso[key] for key in ("name", "title", "pr_id")} == {
        "name": "mini",
        "title": "mini-titulo",
        "pr_id": 4,
    }
    assert response.status_code == 202
    body = response.json()
    assert body["status"] == "encolada"
    assert body["actor"] == "ana"
    assert body["run_id"].startswith("ev-")
    saved = store.get(body["run_id"])
    assert saved is not None
    assert saved.conclusion == ""
    assert saved.cells[0].status == "abierta"
    run = body["runs"][0]
    assert run["case"] == "mini"
    assert run["repo"] == "goldset/mini"
    assert run["review_key"].startswith("goldset/mini:4:abc123:gold-")
    queued = queue.dequeue()
    assert queued is not None
    assert queued.review_key == run["review_key"]
    assert queued.engine == "llm"
    assert queued.goldset == "mini"
    assert queued.launch is False
    assert queued.eval_run_id == body["run_id"]


def test_sin_casos_no_encola(tmp_path: Path) -> None:
    queue = InMemoryReviewQueue()
    client = TestClient(web_main.app)
    with client as c:
        web_main.app.state.goldset_root = tmp_path
        web_main.app.state.goldset_queue = queue
        response = c.post(
            "/api/goldset/launch",
            headers={"X-Panel-Session": sesion_id()},
            json={"confirm": True},
        )
    web_main.app.state.goldset_root = None
    web_main.app.state.goldset_queue = None
    assert response.status_code == 404
    assert queue.dequeue() is None


def test_sin_confirmar_no_encola_y_dice_lo_que_costaria(tmp_path: Path) -> None:
    """083 D2: la API exige la confirmación, no solo el botón."""
    _caso(tmp_path)
    queue = InMemoryReviewQueue()
    client = TestClient(web_main.app)
    with client as c:
        web_main.app.state.goldset_root = tmp_path
        web_main.app.state.goldset_queue = queue
        web_main.app.state.eval_run_store = MemoryEvalRunStore()
        sin_cuerpo = c.post("/api/goldset/launch", headers={"X-Panel-Session": sesion_id()})
        con_no = c.post(
            "/api/goldset/launch",
            headers={"X-Panel-Session": sesion_id()},
            json={"confirm": False},
        )
    store = web_main.app.state.eval_run_store
    web_main.app.state.goldset_root = None
    web_main.app.state.goldset_queue = None
    web_main.app.state.eval_run_store = None
    for response in (sin_cuerpo, con_no):
        assert response.status_code == 409
        estimate = response.json()["estimate"]
        assert estimate["spends"] is True
        assert estimate["cases"] == 1
        assert estimate["at_least"] is True
    assert queue.dequeue() is None
    assert store.list_runs() == []


def test_el_lanzamiento_no_bloquea_el_bucle_de_eventos(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Redis y Postgres van en otro hilo: uno lento no para el resto de la API."""
    _caso(tmp_path)
    hilos: dict[str, int] = {}
    leer_confirmacion = web_main._confirmed

    async def confirmed(request: Any) -> bool:
        hilos["bucle"] = threading.get_ident()
        return await leer_confirmacion(request)

    def launch_cases(*_args: Any, **_kwargs: Any) -> list[Any]:
        hilos["lanzamiento"] = threading.get_ident()
        return []

    monkeypatch.setattr(web_main, "_confirmed", confirmed)
    monkeypatch.setattr(web_main, "launch_cases", launch_cases)
    with TestClient(web_main.app) as c:
        web_main.app.state.goldset_root = tmp_path
        web_main.app.state.goldset_queue = InMemoryReviewQueue()
        web_main.app.state.eval_run_store = MemoryEvalRunStore()
        response = c.post(
            "/api/goldset/launch",
            headers={"X-Panel-Session": sesion_id()},
            json={"confirm": True},
        )
    web_main.app.state.goldset_root = None
    web_main.app.state.goldset_queue = None
    web_main.app.state.eval_run_store = None
    assert response.status_code == 202
    assert hilos["lanzamiento"] != hilos["bucle"]


def test_el_lector_no_lanza(tmp_path: Path) -> None:
    _caso(tmp_path)
    queue = InMemoryReviewQueue()
    client = TestClient(web_main.app)
    with client as c:
        web_main.app.state.goldset_root = tmp_path
        web_main.app.state.goldset_queue = queue
        response = c.post("/api/goldset/launch", headers={"X-Panel-Session": sesion_id("leo")})
    web_main.app.state.goldset_root = None
    web_main.app.state.goldset_queue = None
    assert response.status_code == 403
    assert queue.dequeue() is None


def test_un_caso_ilegible_es_400(tmp_path: Path) -> None:
    case = tmp_path / "roto"
    case.mkdir()
    (case / "labels.yaml").write_text("case: ''\n", encoding="utf-8")
    (case / "diff.patch").write_text("diff\n", encoding="utf-8")
    client = TestClient(web_main.app)
    with client as c:
        web_main.app.state.goldset_root = tmp_path
        response = c.get("/api/goldset", headers={"X-Panel-Session": sesion_id()})
    web_main.app.state.goldset_root = None
    assert response.status_code == 400


def test_la_corrida_se_lee_y_un_id_ajeno_es_404() -> None:
    store = MemoryEvalRunStore()
    run_id = store.open_run(
        mode="replay",
        origin="cli",
        command="eval",
        config={"name": "fabrica"},
        guide_hash="sha256:1",
        cells=[("s-reembolso", "fabrica", "")],
        frozen=True,
    )
    store.close_cell(
        run_id,
        case_name="s-reembolso",
        config_name="fabrica",
        report={"metrics": {"recall": 1}},
    )
    client = TestClient(web_main.app)
    with client as c:
        web_main.app.state.eval_run_store = store
        listed = c.get("/api/eval-runs", headers={"X-Panel-Session": sesion_id()})
        detail = c.get(f"/api/eval-runs/{run_id}", headers={"X-Panel-Session": sesion_id()})
        missing = c.get("/api/eval-runs/ev-noesta", headers={"X-Panel-Session": sesion_id()})
    web_main.app.state.eval_run_store = None
    assert listed.status_code == 200
    assert listed.json()["runs"][0]["id"] == run_id
    assert "report" not in listed.json()["runs"][0]
    assert listed.json()["runs"][0]["cases"] == ["s-reembolso"]
    assert detail.status_code == 200
    assert detail.json()["conclusion"] == "base"
    assert detail.json()["cells"][0]["report"]["metrics"]["recall"] == 1
    assert missing.status_code == 404
