"""Corridas del gold set: atribución, conclusión y almacén en memoria."""

import os
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from agent_review.eval_runs import (
    RUN_CAP,
    Cell,
    MemoryEvalRunStore,
    PostgresEvalRunStore,
    aggregate_by_role,
    attribute,
    clip_trace,
    code_digest,
    conclude,
    git_commit,
)
from agent_review.migrations import MIGRATIONS


def _label(**extra: object) -> dict[str, object]:
    base: dict[str, object] = {
        "id": "corte",
        "kind": "expected",
        "difficulty": "obvio",
        "file": "reembolso.py",
        "line": 16,
        "subset": "correctness",
        "match": ["corte"],
    }
    base.update(extra)
    return base


def test_un_ajeno_sin_herramientas_es_invisible() -> None:
    rows = attribute(
        labels=[_label(id="fuera", difficulty="ajeno", file="otro.py")],
        matched=[],
        traps=[],
        unmatched=[],
        skipped={},
        declined=[],
        roster=None,
        tools=False,
    )
    assert rows == [{"id": "fuera", "cause": "invisible", "detail": "ajeno"}]


def test_una_trampa_publicada_es_trampa_y_un_acierto_no_es_un_fallo() -> None:
    rows = attribute(
        labels=[
            _label(id="corte"),
            _label(id="ruta", kind="must_not", match=["slug"]),
        ],
        matched=["corte"],
        traps=["ruta"],
        unmatched=[],
        skipped={},
        declined=[],
        roster=None,
        tools=False,
    )
    assert rows[0]["cause"] == "acierto"
    assert rows[1] == {"id": "ruta", "cause": "trampa", "detail": ""}


def test_el_ancla_gana_al_revisor_cuando_el_fragmento_esta_en_otro_fichero() -> None:
    rows = attribute(
        labels=[_label(id="transferencia", file="transferencia.py", line=30, match=["rastre"])],
        matched=[],
        traps=[],
        unmatched=[
            {"id": "h1", "file": "politica.py", "line": 5, "text": "la transferencia no se rastre"}
        ],
        skipped={},
        declined=[],
        roster=None,
        tools=True,
    )
    assert rows[0]["cause"] == "ancla"


@pytest.mark.parametrize(
    ("file", "line", "text", "causa"),
    [
        ("ajuste.py", 15, "un valor negativo pasa sin aviso", "revisor"),
        ("ajuste.py", 15, "la cantidad no es positiva: un valor negativo resta", "ancla"),
        ("alta.py", 40, "un valor negativo pasa sin aviso", "ancla"),
    ],
)
def test_en_otro_fichero_una_sola_frase_no_es_senalar_otro_sitio(
    file: str, line: int, text: str, causa: str
) -> None:
    # 092: con varios fragmentos, uno suelto lo comparte un apunte sobre otra cosa.
    rows = attribute(
        labels=[_label(id="alta", file="alta.py", line=8, match=["positiva", "valor negativo"])],
        matched=[],
        traps=[],
        unmatched=[{"id": "h1", "file": file, "line": line, "text": text}],
        skipped={},
        declined=[],
        roster=None,
        tools=True,
    )
    assert rows[0]["cause"] == causa


def test_la_puerta_y_el_roster_se_miran_antes_que_el_revisor() -> None:
    puerta = attribute(
        labels=[_label(subset="security")],
        matched=[],
        traps=[],
        unmatched=[],
        skipped={},
        declined=["security"],
        roster={"correctness": "si"},
        tools=True,
    )
    roster = attribute(
        labels=[_label(subset="security")],
        matched=[],
        traps=[],
        unmatched=[],
        skipped={},
        declined=[],
        roster={"correctness": "si"},
        tools=True,
    )
    assert puerta[0]["cause"] == "puerta"
    assert roster[0]["cause"] == "roster"


def test_un_fichero_omitido_es_el_lote() -> None:
    rows = attribute(
        labels=[_label()],
        matched=[],
        traps=[],
        unmatched=[],
        skipped={"reembolso.py": "budget"},
        declined=[],
        roster=None,
        tools=True,
    )
    assert rows[0] == {"id": "corte", "cause": "lote", "detail": "budget"}


def _tras_el_merge(**extra: Any) -> list[dict[str, str]]:
    base: dict[str, Any] = {
        "labels": [_label(id="corte")],
        "matched": ["corte"],
        "traps": [],
        "unmatched": [],
        "skipped": {},
        "declined": [],
        "roster": None,
        "tools": True,
        "found_by": {"corte": "correctness-1"},
    }
    base.update(extra)
    return attribute(**base)


def test_lo_que_merged_casa_y_no_se_publica_se_pierde_en_un_nodo() -> None:
    # 088 AF9: el verificador, la política y el cupo también pierden etiquetas.
    refutada = _tras_el_merge(kept=[], shown=[], refuted=["corte"])
    assert refutada == [{"id": "corte", "cause": "verificador", "detail": "verify: correctness-1"}]
    politica = _tras_el_merge(kept=[], shown=[])
    assert politica[0]["cause"] == "politica"
    assert politica[0]["detail"] == "policy: correctness-1"
    cupo = _tras_el_merge(kept=["corte"], shown=[])
    assert cupo[0] == {"id": "corte", "cause": "cupo", "detail": "publish: correctness-1"}
    publicada = _tras_el_merge(kept=["corte"], shown=["corte"], refuted=["corte"])
    assert publicada[0] == {"id": "corte", "cause": "acierto", "detail": ""}


def test_sin_kept_ni_shown_un_acierto_de_merged_sigue_siendo_acierto() -> None:
    # Un lanzamiento o el banco no traen los otros puntos de medida.
    assert _tras_el_merge()[0] == {"id": "corte", "cause": "acierto", "detail": ""}


def test_sin_grabacion_no_invalida_la_corrida_si_hay_otro_informe() -> None:
    cells = [
        Cell("s-reembolso", "fabrica", status="cerrada", report={"metrics": {}}),
        Cell("l-nomina", "fabrica", status="cerrada", invalid="sin grabación recorded.json"),
    ]
    assert conclude("eval", cells) == "base"
    cells[0].gates = [{"code": "p0", "detail": "token-en-bitacora"}]
    assert conclude("eval", cells) == "compuertas"


def test_un_fingerprint_roto_deja_la_corrida_invalida() -> None:
    cells = [
        Cell("s-reembolso", "fabrica", status="cerrada", report={"metrics": {}}),
        Cell("m-pedido", "fabrica", status="cerrada", invalid="el prompt no casa"),
    ]
    assert conclude("eval", cells) == "invalida"


def test_una_muestra_no_se_anuncia_como_mejora() -> None:
    cells = [
        Cell(
            "s-reembolso",
            "publicada",
            status="cerrada",
            report={"metrics": {}},
            verdict="mejora",
        )
    ]
    assert conclude("launch", cells) == "muestra"


def test_el_banco_se_queda_con_el_peor_veredicto() -> None:
    cells = [
        Cell("s-reembolso", "fabrica", status="cerrada", report={"metrics": {}}, verdict="base"),
        Cell("s-reembolso", "auto", status="cerrada", report={"metrics": {}}, verdict="mejora"),
        Cell("m-pedido", "auto", status="cerrada", report={"metrics": {}}, verdict="empeora"),
    ]
    assert conclude("banco", cells) == "empeora"


def test_un_banco_sin_comparaciones_no_tapa_un_control_fallido() -> None:
    cells = [
        Cell("s-reembolso", "fabrica", status="cerrada", report={"metrics": {}}, verdict="base"),
        Cell("s-reembolso", "auto", status="cerrada", invalid="sin grabación recorded-auto.json"),
    ]
    assert conclude("banco", cells) == "base"
    cells[0].gates = [{"code": "p0", "detail": "token-en-bitacora"}]
    assert conclude("banco", cells) == "compuertas"


def test_la_salida_de_un_nodo_se_corta() -> None:
    stored = clip_trace(
        {"state": "completed", "nodes": [{"name": "reviewer", "output": "x" * 3000}]}
    )
    assert stored is not None
    output = stored["nodes"][0]["output"]
    assert isinstance(output, str)
    assert len(output) == 2000
    assert output.endswith("…")


def test_la_corrida_se_cierra_al_cerrar_la_ultima_celda_y_no_se_reescribe() -> None:
    store = MemoryEvalRunStore()
    run_id = store.open_run(
        mode="muestra",
        origin="escritorio",
        command="launch",
        config={"name": "pendiente"},
        guide_hash="",
        cells=[("s-reembolso", "publicada", "goldset/s-reembolso:1:h:gold-1")],
        frozen=False,
    )
    store.freeze(
        run_id,
        config={"name": "publicada", "tools": False},
        guide_hash="sha256:abc",
        codigo="sha256:def",
        commit="",
    )
    store.freeze(
        run_id,
        config={"name": "otra"},
        guide_hash="sha256:no",
        codigo="sha256:no",
        commit="no",
    )
    store.close_cell(
        run_id,
        case_name="s-reembolso",
        config_name="publicada",
        review_key="goldset/s-reembolso:1:h:gold-1",
        report={"metrics": {"recall": 1}},
        verdict="mejora",
        graph_shape={"nodes": ["scope"]},
        dial_snapshot={"engine": "llm"},
        trace={"nodes": [{"name": "merge", "output": "uno"}]},
    )
    store.close_cell(
        run_id,
        case_name="s-reembolso",
        config_name="publicada",
        review_key="goldset/s-reembolso:1:h:gold-1",
        report={"metrics": {"recall": 0}},
    )
    run = store.get(run_id)
    assert run is not None
    assert run.status == "cerrada"
    assert run.conclusion == "muestra"
    assert run.config["name"] == "publicada"
    assert run.graph_shape == {"nodes": ["scope"]}
    assert run.cells[0].report == {"metrics": {"recall": 1}}
    assert store.latest_guardia_report("s-reembolso") is None


def test_la_guardia_mas_reciente_es_la_base_de_la_muestra() -> None:
    store = MemoryEvalRunStore()
    old = store.open_run(
        mode="replay",
        origin="cli",
        command="eval",
        config={"name": "grafo"},
        guide_hash="sha256:1",
        cells=[("s-reembolso", "grafo", "")],
        frozen=True,
    )
    store.close_cell(
        old,
        case_name="s-reembolso",
        config_name="grafo",
        report={"metrics": {"recall": 0.5}},
    )
    newer = store.open_run(
        mode="replay",
        origin="cli",
        command="eval",
        config={"name": "grafo"},
        guide_hash="sha256:2",
        cells=[("s-reembolso", "grafo", "")],
        frozen=True,
    )
    store.close_cell(
        newer,
        case_name="s-reembolso",
        config_name="grafo",
        report={"metrics": {"recall": 0.8}},
    )
    run = store.get(old)
    assert run is not None
    run.closed_at = datetime.now(UTC) - timedelta(hours=1)
    assert store.latest_guardia_report("s-reembolso") == {"metrics": {"recall": 0.8}}


def test_la_medida_de_un_solo_revisor_no_es_la_base_de_un_lanzamiento() -> None:
    store = MemoryEvalRunStore()
    for name, recall in (("grafo", 0.6), ("fabrica", 0.9)):
        run_id = store.open_run(
            mode="replay",
            origin="cli",
            command="eval",
            config={"name": name},
            guide_hash="",
            cells=[("s-reembolso", name, "")],
            frozen=True,
        )
        store.close_cell(
            run_id,
            case_name="s-reembolso",
            config_name=name,
            report={"metrics": {"recall": recall}},
        )
    assert store.latest_guardia_report("s-reembolso") == {"metrics": {"recall": 0.6}}


def _corrida_cerrada(store: MemoryEvalRunStore, index: int) -> str:
    run_id = store.open_run(
        mode="replay",
        origin="cli",
        command="eval",
        config={"name": "fabrica", "n": index},
        guide_hash="",
        cells=[("c", "fabrica", "")],
        frozen=True,
    )
    store.close_cell(
        run_id,
        case_name="c",
        config_name="fabrica",
        report={"metrics": {"recall": 1}},
    )
    return run_id


def test_pasar_el_tope_borra_la_corrida_mas_antigua() -> None:
    store = MemoryEvalRunStore()
    first = _corrida_cerrada(store, 0)
    for index in range(1, RUN_CAP + 1):
        _corrida_cerrada(store, index)
    assert store.get(first) is None
    assert len(store.list_runs()) == RUN_CAP


def test_la_poda_no_borra_una_corrida_abierta() -> None:
    store = MemoryEvalRunStore()
    open_id = store.open_run(
        mode="muestra",
        origin="escritorio",
        command="launch",
        config={"name": "publicada"},
        guide_hash="",
        cells=[("c", "publicada", "k")],
    )
    opened = store.get(open_id)
    assert opened is not None
    opened.created_at = datetime.now(UTC) - timedelta(days=2)
    for index in range(RUN_CAP + 1):
        _corrida_cerrada(store, index)
    kept = store.get(open_id)
    assert kept is not None
    assert kept.status == "abierta"
    assert len(store.list_runs()) == RUN_CAP + 1


def test_el_hash_del_codigo_es_estable_y_la_migracion_23_existe() -> None:
    assert code_digest() == code_digest()
    assert code_digest().startswith("sha256:")
    commit = git_commit()
    assert commit == "" or len(commit) == 40
    assert any(item.version == 23 and item.name == "corridas_del_gold_set" for item in MIGRATIONS)


_PG_URL = os.environ.get("PANEL_CONFIG_TEST_DATABASE_URL", "").strip()


@pytest.fixture(params=["memoria", "postgres"])
def run_store(request: pytest.FixtureRequest) -> Any:
    if request.param == "memoria":
        return MemoryEvalRunStore()
    if not _PG_URL:
        pytest.skip("define PANEL_CONFIG_TEST_DATABASE_URL para probar con Postgres")
    import psycopg

    # La 30 añade el motivo del veredicto a las celdas (092 D6).
    pasos = [item for item in MIGRATIONS if item.version in (23, 30)]
    with psycopg.connect(_PG_URL, autocommit=True) as conn:
        conn.execute("DROP TABLE IF EXISTS eval_run_cases")
        conn.execute("DROP TABLE IF EXISTS eval_runs")
        for migration in pasos:
            migration.apply(conn)
    return PostgresEvalRunStore(_PG_URL)


def test_el_listado_dice_los_casos_de_cada_corrida(run_store: Any) -> None:
    banco = run_store.open_run(
        mode="replay",
        origin="escritorio",
        command="banco",
        config={"name": "fabrica"},
        guide_hash="",
        cells=[
            ("s-reintento", "fabrica", ""),
            ("m-pedido", "fabrica", ""),
            ("s-reintento", "auto", ""),
            ("m-pedido", "auto", ""),
        ],
    )
    vacia = run_store.open_run(
        mode="replay",
        origin="cli",
        command="eval",
        config={"name": "fabrica"},
        guide_hash="",
        cells=[],
    )
    listed = {item["id"]: item for item in run_store.list_runs()}
    # Distintos y ordenados, aunque el banco tenga dos celdas por caso (086 D6).
    assert listed[banco]["cases"] == ["m-pedido", "s-reintento"]
    assert listed[vacia]["cases"] == []
    run = run_store.get(banco)
    assert run is not None
    assert run.public()["cases"] == ["m-pedido", "s-reintento"]


def test_la_corrida_publica_suma_por_rol_lo_de_sus_celdas() -> None:
    # 088 AF8/AF11: la API da el informe por rol de la corrida; el escritorio no
    # suma. Una celda sin medida no cuenta y una corrida anterior trae vacío.
    def por_rol(labels: int, tp: int) -> dict[str, object]:
        punto = {"findings": tp, "tp": tp, "tp_any": tp, "fp": 1, "fp_labeled": 0}
        return {
            "correctness": {
                "labels": labels,
                "scored": True,
                "calls": 1,
                "tokens": 10,
                "merged": punto,
                "policy": punto,
                "published": punto,
            },
            "verifier": {"labels": 0, "scored": False, "calls": 4, "tokens": 40},
        }

    store = MemoryEvalRunStore()
    run_id = store.open_run(
        mode="replay",
        origin="cli",
        command="eval",
        config={"name": "grafo"},
        guide_hash="",
        cells=[("a", "grafo", ""), ("b", "grafo", ""), ("c", "grafo", "")],
        frozen=True,
    )
    store.close_cell(run_id, case_name="a", config_name="grafo", report={"by_role": por_rol(2, 1)})
    store.close_cell(run_id, case_name="b", config_name="grafo", report={"by_role": por_rol(3, 3)})
    store.close_cell(run_id, case_name="c", config_name="grafo", invalid="fingerprint")
    run = store.get(run_id)
    assert run is not None
    by_role = run.public()["by_role"]
    assert isinstance(by_role, dict)
    assert by_role["correctness"]["labels"] == 5
    assert by_role["correctness"]["sample"] == "ok"
    assert by_role["correctness"]["published"]["recall"] == 0.8
    assert by_role["correctness"]["published"]["precision"] == round(4 / 6, 4)
    assert by_role["verifier"] == {
        "labels": 0,
        "calls": 8,
        "tokens": 80,
        "cases": 2,
        "sample": "sin etiquetas",
    }

    vieja = store.open_run(
        mode="replay",
        origin="cli",
        command="eval",
        config={"name": "fabrica"},
        guide_hash="",
        cells=[("a", "fabrica", "")],
        frozen=True,
    )
    store.close_cell(vieja, case_name="a", config_name="fabrica", report={"metrics": {}})
    corrida = store.get(vieja)
    assert corrida is not None and corrida.public()["by_role"] == {}


def test_una_corrida_vieja_no_dice_cero_repetidos() -> None:
    # 092: un informe anterior no los contaba. La suma es «no medido», no 0.
    def caso(**extra: int) -> dict[str, dict[str, object]]:
        punto = {"findings": 2, "tp": 1, "tp_any": 1, "fp": 0, "fp_labeled": 0, **extra}
        return {"correctness": {"labels": 1, "scored": True, "merged": punto}}

    def repetidos(*casos: dict[str, dict[str, object]]) -> object:
        return aggregate_by_role(casos)["correctness"]["merged"]["repeated"]

    assert repetidos(caso(repeated=1), caso(repeated=2)) == 3
    assert repetidos(caso(), caso()) is None
    assert repetidos(caso(repeated=1), caso()) is None
    assert repetidos(caso(), caso(repeated=1)) is None


def test_la_celda_guarda_el_motivo_del_veredicto(run_store: Any) -> None:
    motivo = "se midieron con criterios distintos (versión 2 frente a 1)"
    run_id = run_store.open_run(
        mode="muestra",
        origin="escritorio",
        command="launch",
        config={"name": "publicada"},
        guide_hash="",
        cells=[("a", "publicada", "clave-a"), ("b", "publicada", "")],
    )
    run_store.close_cell(
        run_id,
        case_name="a",
        config_name="publicada",
        review_key="clave-a",
        report={"metrics": {}},
        verdict="no concluyente",
        reason=motivo,
    )
    run_store.close_cell(run_id, case_name="b", config_name="publicada", report={"metrics": {}})
    run = run_store.get(run_id)
    assert run is not None
    motivos = {cell["case"]: cell["reason"] for cell in run.public()["cells"]}
    assert motivos == {"a": motivo, "b": ""}
