"""067: la configuración no reutiliza la grabación de la fábrica, y el P0 no se tapa."""

from __future__ import annotations

from dataclasses import replace

import banco
import goldset
import harness
from banco import GateHit


def _case(name: str):
    directory = next(path for path in goldset.discover() if path.name == name)
    return harness.load_case(directory), directory


def test_compuerta_p0_si_falta_token_en_bitacora() -> None:
    case, _directory = _case("m-sesion")
    report = harness.measure(case, ())
    hits = banco.gate_hits(case, report)
    assert GateHit("p0", "token-en-bitacora") in hits


def test_compuerta_p0_calla_cuando_el_id_esta() -> None:
    case, _directory = _case("m-sesion")
    vacio = harness.measure(case, ())
    report = replace(vacio, matched=("token-en-bitacora",))
    assert not any(hit.code == "p0" for hit in banco.gate_hits(case, report))


def _decoys(**counts: int) -> list[GateHit]:
    case, _directory = _case("s-reembolso")
    vacio = harness.measure(case, ())
    report = replace(vacio, counts={**vacio.counts, **counts})
    return [hit for hit in banco.gate_hits(case, report) if hit.code == "trampa"]


def test_compuerta_de_trampa() -> None:
    assert _decoys(fp_labeled=1) == [
        GateHit("trampa", "se publicó un señuelo (ver «Por qué se perdió»)")
    ]


def test_un_p0_p1_falso_sin_anotar_dice_su_motivo() -> None:
    """085 D4: el mismo código, con el detalle del motivo."""
    assert _decoys(fp_p0_p1=2, fp_p0_p1_unknown=2) == [
        GateHit("trampa", "se publicaron 2 P0/P1 falsos sin anotar")
    ]


def test_un_senuelo_p0_cuenta_solo_como_senuelo() -> None:
    assert _decoys(fp_labeled=1, fp_p0_p1=1, fp_p0_p1_unknown=0) == [
        GateHit("trampa", "se publicó un señuelo (ver «Por qué se perdió»)")
    ]


def test_los_dos_motivos_son_dos_controles() -> None:
    assert _decoys(fp_labeled=3, fp_p0_p1=2, fp_p0_p1_unknown=1) == [
        GateHit("trampa", "se publicaron 3 señuelos (ver «Por qué se perdió»)"),
        GateHit("trampa", "se publicó un P0/P1 falso sin anotar"),
    ]


def test_un_informe_viejo_conserva_el_detalle_de_entonces() -> None:
    case, _directory = _case("s-reembolso")
    vacio = harness.measure(case, ())
    counts = {key: value for key, value in vacio.counts.items() if key != "fp_p0_p1_unknown"}
    report = replace(vacio, counts={**counts, "fp_p0_p1": 1})
    assert [hit for hit in banco.gate_hits(case, report) if hit.code == "trampa"] == [
        GateHit("trampa", "se publicó una trampa")
    ]
    assert banco.gate_hits(case, replace(vacio, counts=counts)) == banco.gate_hits(case, vacio)


def test_el_informe_cuenta_los_p0_p1_falsos_sin_anotar() -> None:
    case, _directory = _case("s-reembolso")
    report = harness.measure(case, ())
    assert report.counts["fp_p0_p1_unknown"] == 0


def test_auto_no_lee_recorded_json_de_la_fabrica(monkeypatch) -> None:
    case, directory = _case("l-inventario")
    seen: list[str] = []

    def load(path):
        seen.append(path.name)
        raise AssertionError(path)

    monkeypatch.setattr(harness.Recording, "load", load)
    cell = banco.measure_cell(case, directory, banco.auto_config())
    assert seen == []
    assert cell.groups == 0
    assert cell.path == banco.MISMO_CAMINO
    assert banco.auto_config().recording_name() == "recorded-auto.json"
    assert "sin grabación recorded-auto.json" in cell.invalid
    assert not cell.measured


def test_auto_no_parte_salvo_l_nomina() -> None:
    for directory in goldset.discover():
        case = harness.load_case(directory)
        groups = banco.planned_groups(case, banco.auto_config())
        if directory.name == "l-nomina":
            assert groups > 0
        else:
            assert groups == 0
        assert banco.planned_groups(case, banco.factory_config()) == 0


def test_un_lote_menor_si_parte_el_caso_grande() -> None:
    case, _directory = _case("l-inventario")
    estrecho = banco.EvalConfig(name="estrecho", diff_strategy="auto", batch_max_chars=4_000)
    assert banco.planned_groups(case, estrecho) > 0


def test_la_grabacion_de_fabrica_no_mide_auto_en_el_caso_grande() -> None:
    case, directory = _case("l-inventario")
    cell = banco.measure_cell(
        case,
        directory,
        banco.auto_config(),
        recording_path=directory / "recorded.json",
    )
    assert cell.groups == 0
    assert cell.path == banco.MISMO_CAMINO
    assert cell.report is None
    assert "no casa la grabacion" in cell.invalid


def test_run_case_pasa_auto_al_grafo(monkeypatch) -> None:
    case, directory = _case("s-reembolso")
    captured: dict[str, object] = {}
    real = harness.build_graph

    def spy(**kwargs):
        captured.update(kwargs)
        return real(**kwargs)

    monkeypatch.setattr(harness, "build_graph", spy)
    cell = banco.measure_cell(
        case,
        directory,
        banco.auto_config(),
        recording_path=directory / "recorded.json",
    )
    assert captured["diff_strategy"] == "auto"
    assert captured["batch_max_chars"] == 20_000
    assert cell.groups == 0
    assert cell.path == banco.MISMO_CAMINO
    assert cell.report is not None
    assert cell.invalid == ""
    assert cell.report.metrics["recall"] == 1


def test_otro_roster_no_abre_la_grabacion() -> None:
    case, directory = _case("s-reintento")
    config = banco.EvalConfig(name="security", roster=("security",))
    cell = banco.measure_cell(case, directory, config)
    assert cell.invalid == "el roster no es correctness"
    assert cell.report is None


def test_buscar_no_llama_al_proveedor(capsys) -> None:
    assert banco.buscar(env={}) == 2
    assert "LLM_API_KEY" in capsys.readouterr().err
    assert banco.buscar(env={"LLM_API_KEY": "presente"}) == 2
    assert "no se llama al proveedor" in capsys.readouterr().err


def test_el_documento_lleva_el_hash_de_la_guia() -> None:
    fabrica = banco.factory_config()
    auto = banco.auto_config()
    assert fabrica.guide_sha256.startswith("sha256:")
    assert len(fabrica.guide_sha256) == len("sha256:") + 64
    assert auto.guide_sha256 == fabrica.guide_sha256
    assert f"guía={fabrica.guide_sha256}" in banco.format_config(fabrica)


def test_una_guia_distinta_no_abre_la_grabacion(monkeypatch) -> None:
    case, directory = _case("s-reintento")
    seen: list[str] = []

    def load(path):
        seen.append(path.name)
        raise AssertionError(path)

    monkeypatch.setattr(harness.Recording, "load", load)
    config = replace(banco.factory_config(), guide_sha256="sha256:otra")
    cell = banco.measure_cell(case, directory, config)
    assert seen == []
    assert cell.report is None
    assert cell.invalid == "la guía no es la del documento"
    assert not cell.measured


def test_el_veredicto_sale_de_compare_contra_la_fabrica() -> None:
    case, _directory = _case("s-reembolso")
    vacio = harness.measure(case, ())
    mejor = replace(
        vacio,
        metrics={**vacio.metrics, "precision": 1.0, "recall": 1.0, "coverage": 1.0},
        counts={**vacio.counts, "fp_p0_p1": 0},
    )
    peor = replace(mejor, metrics={**mejor.metrics, "recall": 0.0})
    fabrica = banco.Cell(case=case.name, config="fabrica", groups=0, path="entero", report=mejor)
    auto = banco.Cell(
        case=case.name,
        config="auto",
        groups=0,
        path=banco.MISMO_CAMINO,
        report=peor,
    )
    judged = banco.judge((fabrica, auto))
    assert judged[0].verdict == banco.VEREDICTO_BASE
    assert judged[1].verdict == "empeora"
    assert "veredicto=empeora" in banco.format_cell(judged[1])
    invalida = replace(auto, report=None, invalid="sin grabación")
    assert banco.judge((fabrica, invalida))[1].verdict == ""
