"""El gold set se carga desde su directorio y no habla con un VCS real."""

from __future__ import annotations

from pathlib import Path

import pytest

from agent_review.adapters.context_factory import build_reader_factory
from agent_review.adapters.context_fixture import FixtureContextReader
from agent_review.domain.models import ReviewRequest
from agent_review.eval_runs import MemoryEvalRunStore
from agent_review.goldset import (
    GoldsetError,
    GoldsetVcs,
    _goldset_candidates,
    bind_goldset_job,
    goldset_root,
    goldset_settings,
    launch_cases,
    list_cases,
    load_case,
    request_for,
)
from agent_review.ports.vcs import VcsPort
from agent_review.queue import InMemoryReviewQueue
from agent_review.settings import Settings


def _caso(root: Path, name: str = "mini", *, pr_id: int = 4) -> None:
    case = root / name
    case.mkdir()
    (case / "labels.yaml").write_text(
        f"case: {name}-titulo\npr_id: {pr_id}\nhead_sha: abc123\nbase_sha: def456\n",
        encoding="utf-8",
    )
    (case / "diff.patch").write_text(
        "diff --git a/src/a.py b/src/a.py\n--- a/src/a.py\n+++ b/src/a.py\n"
        "@@ -1 +1 @@\n-viejo\n+nuevo\n",
        encoding="utf-8",
    )
    head = case / "fixtures" / "head" / "src"
    head.mkdir(parents=True)
    (head / "a.py").write_text("nuevo\n", encoding="utf-8")
    base = case / "fixtures" / "base" / "src"
    base.mkdir(parents=True)
    (base / "a.py").write_text("viejo\n", encoding="utf-8")


def test_la_raiz_usa_el_directorio_que_existe(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = tmp_path / "repo" / "tests" / "eval"
    imagen = tmp_path / "app" / "tests" / "eval"
    imagen.mkdir(parents=True)
    monkeypatch.setattr("agent_review.goldset._goldset_candidates", lambda: (repo, imagen))
    assert goldset_root() == imagen
    repo.mkdir(parents=True)
    assert goldset_root() == repo


def test_los_candidatos_cubren_el_repo_y_la_imagen() -> None:
    candidatos = _goldset_candidates()
    assert Path("/app/tests/eval/gold") in candidatos
    assert any(
        path.name == "gold" and (path / "s-reembolso" / "labels.yaml").is_file()
        for path in candidatos
    )


def test_el_caso_versionado_carga_diff_sha_y_arbol() -> None:
    case = load_case("s-reembolso")
    assert case.title == "s-reembolso"
    assert case.pr_id == 1
    assert case.head_sha == "head"
    assert "diff --git" in case.diff
    assert case.head is not None
    text = GoldsetVcs(case).get_file("goldset/s-reembolso", "reembolso.py", ref=case.head_sha)
    assert "dia > corte" in text


def test_un_nombre_que_sale_del_directorio_no_carga(tmp_path: Path) -> None:
    _caso(tmp_path)
    with pytest.raises(GoldsetError):
        load_case("../mini", root=tmp_path)
    with pytest.raises(GoldsetError):
        load_case("no-esta", root=tmp_path)


def test_el_vcs_sirve_los_dos_lados_y_no_escribe(tmp_path: Path) -> None:
    _caso(tmp_path)
    vcs = GoldsetVcs(load_case("mini", root=tmp_path))
    assert isinstance(vcs, VcsPort)
    assert "nuevo" in vcs.get_diff("goldset/mini", 4)
    assert vcs.get_file("goldset/mini", "src/a.py", ref="abc123") == "nuevo\n"
    assert vcs.get_file("goldset/mini", "src/a.py", ref="def456") == "viejo\n"
    assert vcs.get_file("goldset/mini", "../secrets.env", ref="abc123") == ""
    assert vcs.get_pull_request("goldset/mini", 4).url == ""
    assert vcs.list_review_markers("goldset/mini", 4) == []
    vcs.post_comment("goldset/mini", 4, "no sale")
    vcs.post_inline_comment(
        "goldset/mini", 4, path="src/a.py", line=1, body="tampoco", commit_id="abc"
    )
    assert vcs.resolve_inline_anchor("goldset/mini", 4, path="src/a.py", text="nuevo") is not None


def test_el_lector_es_el_arbol_del_caso_aunque_haya_sandbox(tmp_path: Path) -> None:
    _caso(tmp_path)
    case = load_case("mini", root=tmp_path)
    settings = Settings(sandbox_runner_url="http://sandbox.invalid")
    reader = build_reader_factory(settings, vcs=GoldsetVcs(case), diff=case.diff, denylist=())(
        "goldset/mini", case.head_sha, case.base_sha
    )
    assert isinstance(reader, FixtureContextReader)
    found = reader.read_file("src/a.py")
    assert found is not None
    assert found.content == "nuevo\n"


def test_el_job_fuerza_llm_sin_canal_y_baja_el_techo(tmp_path: Path) -> None:
    _caso(tmp_path)
    request = ReviewRequest(
        repo="otro/repo",
        pr_id=1,
        head_sha="",
        engine="claude",
        goldset="mini",
    )
    bound, vcs, chat = bind_goldset_job(request, None, object(), root=tmp_path)
    assert bound.engine == "llm"
    assert isinstance(vcs, GoldsetVcs)
    assert chat is None
    assert goldset_settings(Settings(max_autonomy="fix_auto")).max_autonomy == "report"
    assert goldset_settings(Settings()).max_autonomy == "report"


def test_un_borrado_no_carga_el_caso(tmp_path: Path) -> None:
    request = ReviewRequest(
        repo="goldset/mini",
        pr_id=4,
        head_sha="abc123",
        goldset="mini",
        forget=True,
    )
    bound, vcs, chat = bind_goldset_job(request, None, "canal", root=tmp_path)
    assert bound is request
    assert vcs is None
    assert chat == "canal"


def test_lanzar_encola_una_ejecucion_nueva_por_caso(tmp_path: Path) -> None:
    _caso(tmp_path)
    _caso(tmp_path, "otro", pr_id=8)
    queue = InMemoryReviewQueue()
    first = launch_cases(queue, actor="ana", root=tmp_path)
    second = launch_cases(queue, actor="ana", root=tmp_path)
    assert [item.goldset for item in first] == ["mini", "otro"]
    assert first[0].review_key != second[0].review_key
    assert first[0].head_sha == "abc123"
    assert first[0].launch is False
    assert first[0].repo == "goldset/mini"
    queued = queue.dequeue()
    assert queued is not None
    assert queued.review_key == first[0].review_key
    names = [case.name for case in list_cases(tmp_path)]
    assert names == ["mini", "otro"]
    assert request_for(load_case("mini", root=tmp_path)).pipeline_id.startswith("gold-")


def test_un_enqueue_a_medias_cierra_lo_que_no_salio(tmp_path: Path) -> None:
    _caso(tmp_path)
    _caso(tmp_path, "otro", pr_id=8)

    class _Corta(InMemoryReviewQueue):
        def __init__(self) -> None:
            super().__init__()
            self.n = 0

        def enqueue(self, request: ReviewRequest) -> None:
            self.n += 1
            if self.n == 2:
                raise RuntimeError("redis")
            super().enqueue(request)

    store = MemoryEvalRunStore()
    with pytest.raises(RuntimeError, match="redis"):
        launch_cases(_Corta(), actor="ana", root=tmp_path, runs=store)
    runs = store.list_runs()
    assert len(runs) == 1
    run = store.get(str(runs[0]["id"]))
    assert run is not None
    assert run.status == "abierta"
    closed = [cell for cell in run.cells if cell.status == "cerrada"]
    opened = [cell for cell in run.cells if cell.status == "abierta"]
    assert len(closed) == 1
    assert closed[0].invalid == "encolado incompleto"
    assert closed[0].report is None
    assert len(opened) == 1


def test_un_arbol_enlazado_fuera_del_caso_no_se_sirve(tmp_path: Path) -> None:
    _caso(tmp_path)
    outside = tmp_path / "fuera"
    outside.mkdir()
    (outside / "secreto.txt").write_text("no", encoding="utf-8")
    head = tmp_path / "mini" / "fixtures" / "head"
    escaped = tmp_path / "mini" / "fixtures" / "enlace"
    escaped.symlink_to(outside, target_is_directory=True)
    # El árbol declarado es el que se sale: se ignora y no se lee.
    head.rename(tmp_path / "head-real")
    escaped.rename(head)
    case = load_case("mini", root=tmp_path)
    assert case.head is None
    assert GoldsetVcs(case).get_file("goldset/mini", "secreto.txt", ref="abc123") == ""


def test_un_caso_sin_fichero_de_diff_es_un_caso_roto(tmp_path: Path) -> None:
    _caso(tmp_path)
    (tmp_path / "mini" / "diff.patch").unlink()
    with pytest.raises(GoldsetError, match="diff.patch"):
        load_case("mini", root=tmp_path)


def test_un_labels_que_no_es_yaml_es_un_caso_roto(tmp_path: Path) -> None:
    _caso(tmp_path)
    (tmp_path / "mini" / "labels.yaml").write_text("case: [sin cerrar\n", encoding="utf-8")
    with pytest.raises(GoldsetError, match="labels.yaml ilegible"):
        load_case("mini", root=tmp_path)


def test_un_diff_que_no_es_utf8_es_un_caso_roto(tmp_path: Path) -> None:
    _caso(tmp_path)
    (tmp_path / "mini" / "diff.patch").write_bytes(b"diff \xff\xfe\n")
    with pytest.raises(GoldsetError, match="diff.patch"):
        load_case("mini", root=tmp_path)


def test_un_caso_sin_diff_no_entra_en_la_lista(tmp_path: Path) -> None:
    case = tmp_path / "roto"
    case.mkdir()
    (case / "labels.yaml").write_text("case: roto\npr_id: 1\n", encoding="utf-8")
    (case / "diff.patch").write_text("   \n", encoding="utf-8")
    with pytest.raises(GoldsetError, match="diff"):
        list_cases(tmp_path)


# --- 070 C2: el caso declara lo que su PR dice y cómo se parte ---


def _caso_con_pr(root: Path, extra: str) -> None:
    """Un caso con bloque `pr:` en `labels.yaml`, como el de la forma del 107."""
    _caso(root)
    labels = root / "mini" / "labels.yaml"
    labels.write_text(
        labels.read_text(encoding="utf-8") + extra,
        encoding="utf-8",
    )


def test_sin_bloque_pr_el_titulo_es_el_caso_y_no_hay_cuerpo(tmp_path: Path) -> None:
    _caso(tmp_path)
    case = load_case("mini", root=tmp_path)
    # Sin bloque, el título del PR es el nombre del caso y el cuerpo va vacío.
    assert case.pr_title == "mini"
    assert case.pr_description == ""
    info = GoldsetVcs(case).get_pull_request("goldset/mini", 4)
    assert info.title == "mini"
    assert info.description == ""


def test_el_bloque_pr_da_titulo_y_cuerpo(tmp_path: Path) -> None:
    _caso_con_pr(
        tmp_path,
        'pr:\n  title: "La tienda cierra pedidos"\n'
        '  description: "El envío es gratis a partir del umbral."\n',
    )
    case = load_case("mini", root=tmp_path)
    info = GoldsetVcs(case).get_pull_request("goldset/mini", 4)
    assert info.title == "La tienda cierra pedidos"
    assert info.description == "El envío es gratis a partir del umbral."


def test_un_pr_ilegible_no_carga(tmp_path: Path) -> None:
    _caso_con_pr(tmp_path, "pr: no-es-un-mapa\n")
    with pytest.raises(GoldsetError, match="pr ilegible"):
        load_case("mini", root=tmp_path)
