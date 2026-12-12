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


def test_compuerta_de_trampa() -> None:
    case, _directory = _case("s-reembolso")
    vacio = harness.measure(case, ())
    report = replace(vacio, counts={**vacio.counts, "fp_labeled": 1})
    assert any(hit.code == "trampa" for hit in banco.gate_hits(case, report))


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
    assert cell.report.metrics["recall"] == 1.0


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
