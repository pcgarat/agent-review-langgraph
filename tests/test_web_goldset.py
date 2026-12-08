"""Lanzar el gold set desde el panel encola una review por caso."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
from panel_accounts import sesion_id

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
        listed = c.get("/api/goldset", headers={"X-Panel-Session": sesion_id()})
        response = c.post("/api/goldset/launch", headers={"X-Panel-Session": sesion_id()})
    web_main.app.state.goldset_root = None
    web_main.app.state.goldset_queue = None
    assert listed.status_code == 200
    assert listed.json() == {"cases": [{"name": "mini", "title": "mini-titulo", "pr_id": 4}]}
    assert response.status_code == 202
    body = response.json()
    assert body["status"] == "encolada"
    assert body["actor"] == "ana"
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


def test_sin_casos_no_encola(tmp_path: Path) -> None:
    queue = InMemoryReviewQueue()
    client = TestClient(web_main.app)
    with client as c:
        web_main.app.state.goldset_root = tmp_path
        web_main.app.state.goldset_queue = queue
        response = c.post("/api/goldset/launch", headers={"X-Panel-Session": sesion_id()})
    web_main.app.state.goldset_root = None
    web_main.app.state.goldset_queue = None
    assert response.status_code == 404
    assert queue.dequeue() is None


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
