"""Casos apartados del gold set (088 D7 y D11).

Los casos con Postgres se saltan sin `PANEL_CONFIG_TEST_DATABASE_URL`, como los de
`test_eval_recordings.py`.
"""

from __future__ import annotations

import dataclasses
import inspect
import logging
import os
import shutil
import sys
from pathlib import Path
from typing import Any

import pytest

from agent_review import eval_heldout
from agent_review.eval_heldout import (
    MAX_CASE_BYTES,
    CaseContent,
    HeldoutRefused,
    HeldoutStore,
    HeldoutSummary,
    MemoryHeldoutStore,
    PostgresHeldoutStore,
    read_case_dir,
    try_heldout,
)
from agent_review.migrations import MIGRATIONS, Migration

_URL = os.environ.get("PANEL_CONFIG_TEST_DATABASE_URL", "").strip()
_ROOT = Path(__file__).resolve().parents[1]
_GOLD = _ROOT / "tests" / "eval" / "gold"
_MODEL = _GOLD / "s-reembolso"


def _migration_29() -> Migration:
    [migration] = [item for item in MIGRATIONS if item.version == 29]
    assert migration.name == "casos_apartados"
    return migration


def _new_case(parent: Path, name: str = "x-apartado", *, marker: str = "nuevo") -> Path:
    """Un caso nuevo hecho a partir de uno del gold set, con otro nombre y otro diff."""
    target = parent / name
    shutil.copytree(_MODEL, target)
    for recording in target.glob("recorded*.json"):
        recording.unlink()
    labels = target / "labels.yaml"
    text = labels.read_text(encoding="utf-8")
    labels.write_text(text.replace("case: s-reembolso", f"case: {name}", 1), encoding="utf-8")
    diff = target / "diff.patch"
    diff.write_text(diff.read_text(encoding="utf-8") + f"\n# {marker}\n", encoding="utf-8")
    return target


@pytest.fixture(params=["memoria", "postgres"])
def store(request: pytest.FixtureRequest) -> Any:
    if request.param == "memoria":
        return MemoryHeldoutStore()
    if not _URL:
        pytest.skip("define PANEL_CONFIG_TEST_DATABASE_URL para probar con Postgres")
    import psycopg

    # Solo la tabla de esta migración: las demás son de `test_migrations.py`.
    with psycopg.connect(_URL, autocommit=True) as conn:
        conn.execute("DROP TABLE IF EXISTS eval_heldout_cases")
        _migration_29().apply(conn)
    found = try_heldout(_URL)
    assert isinstance(found, PostgresHeldoutStore)
    return found


def test_el_caso_de_modelo_es_del_gold_set() -> None:
    assert "case: s-reembolso" in (_MODEL / "labels.yaml").read_text(encoding="utf-8")


def test_un_caso_de_fuera_del_repo_se_lee_entero(tmp_path: Path) -> None:
    content = read_case_dir(_new_case(tmp_path))
    assert content.name == "x-apartado"
    assert content.case_fingerprint.startswith("sha256:")
    assert {"labels.yaml", "diff.patch"} <= set(content.files)
    assert any(path.startswith("fixtures/head/") for path in content.files)
    assert content.size > 0


def test_las_grabaciones_y_los_binarios_entran_y_git_no(tmp_path: Path) -> None:
    case = _new_case(tmp_path)
    (case / "recorded_grafo.json").write_text('{"calls": {}}\n', encoding="utf-8")
    (case / "fixtures" / "head" / "logo.bin").write_bytes(b"\xff\x00\xfe")
    (case / ".git").mkdir()
    (case / ".git" / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    content = read_case_dir(case)
    assert content.files["recorded_grafo.json"]["encoding"] == "utf-8"
    assert content.files["fixtures/head/logo.bin"]["encoding"] == "base64"
    assert not any(path.startswith(".git/") for path in content.files)


@pytest.mark.parametrize("where", ["gold", "repo"])
def test_un_directorio_del_repo_no_se_aparta(where: str) -> None:
    directory = _MODEL if where == "gold" else _ROOT / "tests" / "eval"
    with pytest.raises(HeldoutRefused, match="dentro del repo"):
        read_case_dir(directory)


def test_un_caso_con_el_nombre_o_el_diff_de_uno_del_gold_set_no_se_aparta(
    tmp_path: Path,
) -> None:
    same_name = tmp_path / "a"
    same_name.mkdir()
    case = _new_case(same_name, "s-reembolso")
    with pytest.raises(HeldoutRefused, match="ya hay un caso s-reembolso"):
        read_case_dir(case)
    same_diff = _new_case(tmp_path, "x-copia")
    shutil.copy(_MODEL / "diff.patch", same_diff / "diff.patch")
    with pytest.raises(HeldoutRefused, match="del caso s-reembolso"):
        read_case_dir(same_diff)


def test_un_caso_que_el_harness_no_carga_no_se_aparta(tmp_path: Path) -> None:
    case = _new_case(tmp_path)
    (case / "diff.patch").unlink()
    with pytest.raises(HeldoutRefused, match=r"diff\.patch"):
        read_case_dir(case)
    broken = _new_case(tmp_path, "x-roto")
    labels = broken / "labels.yaml"
    labels.write_text(labels.read_text(encoding="utf-8") + "\nexpected: [{id: a}]\n")
    with pytest.raises(HeldoutRefused, match="no carga con el harness"):
        read_case_dir(broken)


def test_un_enlace_no_se_aparta(tmp_path: Path) -> None:
    case = _new_case(tmp_path)
    (case / "fixtures" / "head" / "fuera").symlink_to(_ROOT / "README.md")
    with pytest.raises(HeldoutRefused, match="es un enlace"):
        read_case_dir(case)


def test_un_caso_demasiado_grande_no_se_aparta(tmp_path: Path) -> None:
    case = _new_case(tmp_path)
    (case / "fixtures" / "head" / "grande.txt").write_text("a" * (MAX_CASE_BYTES + 1))
    with pytest.raises(HeldoutRefused, match="tope"):
        read_case_dir(case)


def test_cargar_otra_vez_el_mismo_nombre_sube_la_version(
    store: HeldoutStore, tmp_path: Path
) -> None:
    first = read_case_dir(_new_case(tmp_path / "1"))
    second = read_case_dir(_new_case(tmp_path / "2", marker="cambiado"))
    other = read_case_dir(_new_case(tmp_path / "3", "y-otro", marker="otro"))
    assert store.add(first) == 1
    assert store.add(second) == 2
    assert store.add(other) == 1
    listed = store.list()
    assert [(item.name, item.version) for item in listed] == [("x-apartado", 2), ("y-otro", 1)]
    [apartado, _otro] = listed
    assert apartado.files == len(second.files)
    assert apartado.bytes == second.size
    assert apartado.first_loaded_at <= apartado.loaded_at


def test_la_lista_no_trae_etiquetas_ni_codigo(store: HeldoutStore, tmp_path: Path) -> None:
    """La frontera de D11: lo que puede llegar a una consola es nombre, versión,
    tamaño y fechas."""
    store.add(read_case_dir(_new_case(tmp_path)))
    [summary] = store.list()
    assert set(summary.to_dict()) == {
        "name",
        "version",
        "files",
        "bytes",
        "loaded_at",
        "first_loaded_at",
    }
    assert {field.name for field in dataclasses.fields(HeldoutSummary)} == {
        "name",
        "version",
        "files",
        "bytes",
        "loaded_at",
        "first_loaded_at",
    }


def test_ningun_metodo_publico_devuelve_el_contenido() -> None:
    """Solo `add`, `list` y `materialize`; el contenido sale a un directorio."""
    for cls in (MemoryHeldoutStore, PostgresHeldoutStore):
        public = {
            name
            for name, _ in inspect.getmembers(cls, inspect.isfunction)
            if not name.startswith("_")
        }
        assert public <= {"add", "list", "materialize", "ping"}, cls
    assert "content" not in eval_heldout._SUMMARY_COLUMNS


def test_materializar_escribe_la_ultima_version_fuera_del_repo(
    store: HeldoutStore, tmp_path: Path
) -> None:
    store.add(read_case_dir(_new_case(tmp_path / "1")))
    case = _new_case(tmp_path / "2", marker="cambiado")
    (case / "fixtures" / "head" / "logo.bin").write_bytes(b"\xff\x00\xfe")
    latest = read_case_dir(case)
    store.add(latest)
    target = tmp_path / "medida"
    [found] = store.materialize(target)
    assert (found.name, found.version) == ("x-apartado", 2)
    assert found.case_fingerprint == latest.case_fingerprint
    assert found.path == target / "x-apartado"
    assert (found.path / "diff.patch").read_text(encoding="utf-8").endswith("# cambiado\n")
    assert (found.path / "fixtures" / "head" / "logo.bin").read_bytes() == b"\xff\x00\xfe"
    # Lo materializado vuelve a cargar con el harness y con la misma huella.
    assert read_case_dir(found.path).case_fingerprint == latest.case_fingerprint


def test_materializar_no_escribe_en_el_repo_ni_en_un_directorio_lleno(
    store: HeldoutStore, tmp_path: Path
) -> None:
    store.add(read_case_dir(_new_case(tmp_path / "1")))
    with pytest.raises(HeldoutRefused, match="dentro del repo"):
        store.materialize(_ROOT / "tests" / "eval" / "apartados")
    assert not (_ROOT / "tests" / "eval" / "apartados").exists()
    full = tmp_path / "lleno"
    full.mkdir()
    (full / "algo").write_text("x")
    with pytest.raises(HeldoutRefused, match="no está vacío"):
        store.materialize(full)


def test_un_contenido_con_rutas_fuera_del_caso_no_se_escribe(tmp_path: Path) -> None:
    store = MemoryHeldoutStore()
    store.add(
        CaseContent(
            name="x-malo",
            case_fingerprint="sha256:x",
            files={"../fuera.txt": {"encoding": "utf-8", "data": "x"}},
        )
    )
    with pytest.raises(HeldoutRefused, match="fuera del caso"):
        store.materialize(tmp_path / "medida")
    assert not (tmp_path / "fuera.txt").exists()


def test_sin_base_no_hay_almacen() -> None:
    assert try_heldout("") is None
    assert try_heldout("postgresql://nadie@127.0.0.1:1/x") is None


def _eval_cli() -> Any:
    import importlib.util

    spec = importlib.util.spec_from_file_location("eval_cli_apartar", _ROOT / "scripts" / "eval.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_el_script_aparta_y_solo_dice_nombre_version_y_tamano(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    memory = MemoryHeldoutStore()
    monkeypatch.setattr(eval_heldout, "try_heldout", lambda *_a, **_k: memory)
    cli = _eval_cli()
    case = _new_case(tmp_path / "1")
    assert cli.main(["apartar", "--caso", str(case)]) == 0
    assert cli.main(["apartar", "--caso", str(_new_case(tmp_path / "2", marker="b"))]) == 0
    out = capsys.readouterr().out
    assert "Apartado x-apartado v1:" in out and "Apartado x-apartado v2:" in out
    # Ni etiquetas ni código del caso en la salida.
    assert "corte-exclusivo" not in out and "reembolso" not in out
    assert [(item.name, item.version) for item in memory.list()] == [("x-apartado", 2)]


def test_el_script_sale_2_con_el_motivo(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    cli = _eval_cli()
    assert cli.main(["apartar"]) == 2
    assert "apartar pide --caso" in capsys.readouterr().err
    assert cli.main(["apartar", "--caso", str(_MODEL)]) == 2
    assert "no se aparta:" in capsys.readouterr().err
    monkeypatch.setattr(eval_heldout, "try_heldout", lambda *_a, **_k: None)
    assert cli.main(["apartar", "--caso", str(_new_case(tmp_path))]) == 2
    assert "la base no responde" in capsys.readouterr().err


def _visto(gold: Path, source: Path, name: str) -> Path:
    target = gold / name
    shutil.copytree(source, target)
    labels = target / "labels.yaml"
    text = labels.read_text(encoding="utf-8")
    labels.write_text(text.replace(f"case: {source.name}", f"case: {name}", 1), encoding="utf-8")
    return target


class _Run:
    tokens = 12
    usage = {"calls": 3}
    usage_by_role = {"correctness": {"calls": 3}}


def _clean_report(*, matched: tuple[str, ...] = ("corte-exclusivo",)) -> Any:
    class _Report:
        counts = {
            "tp": 1,
            "fn": 0,
            "fp_labeled": 0,
            "published": 1,
            "fp_p0_p1": 0,
            "fp_p0_p1_unknown": 0,
        }
        missing = ()
        skipped: dict[str, int] = {}

    report = _Report()
    report.matched = matched  # type: ignore[attr-defined]
    return report


def test_la_medida_de_los_apartados_solo_da_agregados(tmp_path: Path) -> None:
    memory = MemoryHeldoutStore()
    memory.add(read_case_dir(_new_case(tmp_path / "caso")))
    gold = tmp_path / "gold"
    _visto(gold, _MODEL, "s-visto")

    def score(_directory: Path) -> tuple[Any, Any]:
        return _clean_report(), _Run()

    text = eval_heldout.measure_heldout(store=memory, score=score, gold=gold)
    assert "vistos: 1 caso(s)" in text
    assert "apartados: 1 caso(s)" in text
    assert "veredicto: aprobada" in text
    assert "x-apartado" not in text
    assert "s-visto" not in text
    assert "corte-exclusivo" not in text
    assert "reembolso" not in text


def test_medir_los_apartados_no_escribe_nada_en_la_consola(
    tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    memory = MemoryHeldoutStore()
    memory.add(read_case_dir(_new_case(tmp_path / "caso")))
    gold = tmp_path / "gold"
    _visto(gold, _MODEL, "s-visto")
    log = logging.getLogger("agent_review.graph.build")
    salida = logging.StreamHandler()  # como la consola del worker: directo a stderr
    log.addHandler(salida)

    def score(directory: Path) -> tuple[Any, Any]:
        if "x-apartado" in str(directory):
            log.warning("review parcial, sin revisar: secreto.py=failed")
            log.error("Verificador fallo en correctness-secreto-py-3")
            print("secreto.py")
            print("secreto.py", file=sys.stderr)
        return _clean_report(), _Run()

    try:
        eval_heldout.measure_heldout(store=memory, score=score, gold=gold)
    finally:
        log.removeHandler(salida)
    out, err = capfd.readouterr()
    assert "secreto" not in out + err
    assert logging.root.manager.disable == logging.NOTSET


def test_un_p0_perdido_tumba_el_veredicto_sin_nombrar_el_caso(tmp_path: Path) -> None:
    memory = MemoryHeldoutStore()
    memory.add(read_case_dir(_new_case(tmp_path / "caso")))
    gold = tmp_path / "gold"
    _visto(gold, _GOLD / "m-sesion", "s-visto")

    def score(_directory: Path) -> tuple[Any, Any]:
        return _clean_report(matched=()), _Run()

    text = eval_heldout.measure_heldout(store=memory, score=score, gold=gold)
    assert "veredicto: controles fallidos" in text
    assert "s-visto" not in text
    assert "m-sesion" not in text
    assert "token-en-bitacora" not in text
    assert "x-apartado" not in text


def test_un_p0_p1_sin_anotar_tumba_el_veredicto_sin_nombrar_el_caso(tmp_path: Path) -> None:
    memory = MemoryHeldoutStore()
    memory.add(read_case_dir(_new_case(tmp_path / "caso")))
    gold = tmp_path / "gold"
    _visto(gold, _MODEL, "s-visto")

    def score(_directory: Path) -> tuple[Any, Any]:
        report = _clean_report()
        report.counts = {**report.counts, "fp_p0_p1_unknown": 1}
        return report, _Run()

    text = eval_heldout.measure_heldout(store=memory, score=score, gold=gold)
    assert "veredicto: controles fallidos" in text
    assert "s-visto" not in text
    assert "x-apartado" not in text


def test_un_nombre_que_no_vale_no_se_aparta_ni_se_guarda(tmp_path: Path) -> None:
    case = _new_case(tmp_path, "x-apartado")
    labels = case / "labels.yaml"
    labels.write_text(
        labels.read_text(encoding="utf-8").replace("case: x-apartado", "case: ../fuera", 1),
        encoding="utf-8",
    )
    with pytest.raises(HeldoutRefused, match="el nombre va"):
        read_case_dir(case)
    store = MemoryHeldoutStore()
    with pytest.raises(HeldoutRefused, match="el nombre va"):
        store.add(CaseContent(name="../fuera", case_fingerprint="sha256:x", files={}))


def test_el_script_apartados_no_filtra_el_nombre_si_la_medida_revienta(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(**_kwargs: object) -> str:
        raise RuntimeError("x-apartado /tmp/eval-apartados-secreto")

    monkeypatch.setattr(eval_heldout, "measure_heldout", boom)
    cli = _eval_cli()
    assert cli.main(["apartados"]) == 2
    err = capsys.readouterr().err
    assert "la medida no se pudo completar" in err
    assert "x-apartado" not in err
    assert "eval-apartados-secreto" not in err


def test_el_script_apartados_sale_2_sin_casos(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(eval_heldout, "try_heldout", lambda *_a, **_k: MemoryHeldoutStore())
    cli = _eval_cli()
    assert cli.main(["apartados"]) == 2
    assert "no hay casos apartados" in capsys.readouterr().err
