"""Una medida pedida por la consola y por un trabajo guarda la misma corrida (083)."""

from __future__ import annotations

import importlib.util
import io
import json
from pathlib import Path
from typing import Any

import pytest

from agent_review import eval_jobs
from agent_review.eval_jobs import EvalRefused, EvalRequest, run_eval
from agent_review.eval_recordings import MemoryRecordingStore
from agent_review.eval_runs import MemoryEvalRunStore

ROOT = Path(__file__).resolve().parents[1]
GOLD = ROOT / "tests" / "eval" / "gold"

# Lo que cambia de una corrida a otra aunque la medida sea la misma.
_VOLATILE = {"id", "created_at", "closed_at", "origin"}


def _eval_cli() -> Any:
    spec = importlib.util.spec_from_file_location("eval_cli_paridad", ROOT / "scripts" / "eval.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _only_run(store: MemoryEvalRunStore) -> dict[str, Any]:
    runs = store.list_runs()
    assert len(runs) == 1
    run = store.get(str(runs[0]["id"]))
    assert run is not None
    return run.public()


def _comparable(body: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in body.items() if key not in _VOLATILE}


@pytest.mark.parametrize(
    ("argv", "request_"),
    [
        (
            ["report", "--case", str(GOLD / "s-reembolso")],
            EvalRequest(mode="report", cases=(str(GOLD / "s-reembolso"),)),
        ),
        (
            ["report", "--tools", "--recording", "recorded_tools.json", "--verifier", "on"],
            EvalRequest(
                mode="report",
                tools=True,
                verifier=True,
                recording="recorded_tools.json",
            ),
        ),
        (["banco"], EvalRequest(mode="banco")),
    ],
    ids=["un-caso", "herramientas-y-verificador", "banco"],
)
def test_la_consola_y_un_trabajo_guardan_la_misma_corrida(
    argv: list[str],
    request_: EvalRequest,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    consola = MemoryEvalRunStore()
    monkeypatch.setattr(eval_jobs, "try_store", lambda *_args, **_kwargs: consola)
    code_cli = _eval_cli().main(argv)
    capsys.readouterr()

    # El trabajo llega por la cola: la petición viaja como diccionario.
    trabajo = MemoryEvalRunStore()
    pedida = EvalRequest.from_dict({**request_.to_dict(), "origin": "escritorio"})
    outcome = run_eval(pedida, out=io.StringIO(), err=io.StringIO(), store=trabajo)

    assert outcome.code == code_cli
    cli_run = _only_run(consola)
    job_run = _only_run(trabajo)
    assert cli_run["origin"] == "cli"
    assert job_run["origin"] == "escritorio"
    assert outcome.run_id == job_run["id"]
    assert _comparable(job_run) == _comparable(cli_run)


@pytest.mark.parametrize("mode", ["report", "banco"])
def test_lo_que_no_llama_al_modelo_se_guarda_como_replay(mode: str) -> None:
    """El banco solo reproduce grabaciones: guardarlo `live` diría que gastó."""
    store = MemoryEvalRunStore()
    run_eval(
        EvalRequest(mode=mode, cases=("s-reembolso",)),
        out=io.StringIO(),
        err=io.StringIO(),
        store=store,
    )
    assert _only_run(store)["mode"] == "replay"


def test_la_peticion_viaja_como_diccionario_sin_perder_nada() -> None:
    request = EvalRequest(
        mode="record",
        cases=("s-reembolso", "m-cupones"),
        tools=True,
        verifier=True,
        strict=True,
        recording="recorded_tools.json",
        sink="candidate",
        origin="escritorio",
    )
    assert EvalRequest.from_dict(request.to_dict()) == request


@pytest.mark.parametrize(
    ("fields", "motivo"),
    [
        ({"mode": "buscar"}, "modo desconocido"),
        ({"sink": "repo"}, "destino desconocido"),
        ({"compare": "/tmp/base.json"}, "--compare pide --case"),
    ],
)
def test_una_peticion_mal_hecha_se_rechaza_sin_correr(fields: dict[str, Any], motivo: str) -> None:
    with pytest.raises(EvalRefused, match=motivo):
        EvalRequest(**fields)


def test_un_caso_por_nombre_se_busca_en_el_gold_set() -> None:
    assert eval_jobs.case_dirs(("s-reembolso",)) == [GOLD / "s-reembolso"]


def test_el_avance_dice_cada_caso_al_empezar_y_al_terminar() -> None:
    eventos: list[dict[str, object]] = []
    run_eval(
        EvalRequest(cases=("s-reembolso",), origin="escritorio"),
        out=io.StringIO(),
        err=io.StringIO(),
        store=MemoryEvalRunStore(),
        progress=lambda event: eventos.append(dict(event)),
    )
    assert eventos == [
        {"case": "s-reembolso", "index": 0, "total": 1, "state": "empieza"},
        {"case": "s-reembolso", "index": 0, "total": 1, "state": "termina"},
    ]


def test_sin_casos_el_motivo_llega_como_excepcion(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """En el worker un `SystemExit` mataría el proceso: el motivo llega como excepción."""
    monkeypatch.setattr(eval_jobs, "goldset_root", lambda: tmp_path)
    with pytest.raises(EvalRefused, match="no hay casos"):
        eval_jobs.case_dirs(())


def _break_case(monkeypatch: pytest.MonkeyPatch, broken: str) -> None:
    """El caso `broken` sale con la huella rota; los demás se miden de verdad."""
    from agent_review.ports.llm import FingerprintMismatch

    real = eval_jobs._run_one

    def _run_one(ctx: Any, case_dir: Path, *args: Any, **kwargs: Any) -> int:
        if case_dir.name == broken:
            raise FingerprintMismatch(f"{broken}: el prompt ya no casa")
        return real(ctx, case_dir, *args, **kwargs)

    monkeypatch.setattr(eval_jobs, "_run_one", _run_one)


def test_un_replay_con_un_caso_roto_en_medio_mide_los_demas(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """085 D3: el caso inválido es una celda más y la medida sigue con el siguiente."""
    _break_case(monkeypatch, "m-pedido")
    store = MemoryEvalRunStore()
    err = io.StringIO()
    eventos: list[dict[str, object]] = []
    cases = ("s-reembolso", "m-pedido", "m-sesion")
    outcome = run_eval(
        EvalRequest(cases=cases),
        out=io.StringIO(),
        err=err,
        store=store,
        progress=lambda event: eventos.append(dict(event)),
    )
    assert outcome.code == 2
    run = _only_run(store)
    assert run["conclusion"] == "invalida"
    cells = {cell["case"]: cell for cell in run["cells"]}
    assert set(cells) == set(cases)
    assert "prompt ya no casa" in cells["m-pedido"]["invalid"]
    assert cells["s-reembolso"]["invalid"] == ""
    assert cells["m-sesion"]["invalid"] == ""
    assert cells["m-sesion"]["report"] is not None
    assert err.getvalue().count("medida invalida") == 1
    assert [e["state"] for e in eventos if e["case"] == "m-pedido"] == ["empieza", "termina"]


def test_con_un_caso_roto_la_consola_y_un_trabajo_guardan_la_misma_corrida(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _break_case(monkeypatch, "m-pedido")
    consola = MemoryEvalRunStore()
    monkeypatch.setattr(eval_jobs, "try_store", lambda *_args, **_kwargs: consola)
    code_cli = _eval_cli().main(["report"])
    capsys.readouterr()

    trabajo = MemoryEvalRunStore()
    outcome = run_eval(
        EvalRequest(origin="escritorio"), out=io.StringIO(), err=io.StringIO(), store=trabajo
    )
    assert code_cli == outcome.code == 2
    cli_run = _only_run(consola)
    assert len(cli_run["cells"]) == len(eval_jobs.case_dirs(()))
    assert _comparable(_only_run(trabajo)) == _comparable(cli_run)


# --- Grabaciones candidatas (GE3) -------------------------------------------


def _fake_live(monkeypatch: pytest.MonkeyPatch, case_name: str) -> None:
    """El «modelo» responde con la grabación versionada: grabar sin red."""
    harness, _banco = eval_jobs.load_modules()
    case = harness.load_case(GOLD / case_name)
    versioned = harness.Recording.load(GOLD / case_name / "recorded.json")

    def _live(_ctx: Any, *, recording: Any, role: str = "correctness", tracker: Any = None) -> Any:
        port = harness.ReplayLlm(versioned, case, role=role)
        if recording is None:
            return port
        return harness.RecordingLlm(port, recording, role=role, tracker=tracker)

    monkeypatch.setattr(eval_jobs, "_live_llm", _live)


def test_grabar_desde_un_trabajo_deja_una_candidata_y_no_toca_el_caso(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _fake_live(monkeypatch, "s-reembolso")
    fichero = GOLD / "s-reembolso" / "recorded.json"
    antes = fichero.read_bytes()
    runs = MemoryEvalRunStore()
    grabaciones = MemoryRecordingStore()
    out = io.StringIO()
    outcome = run_eval(
        EvalRequest(mode="record", cases=("s-reembolso",), sink="candidate", origin="escritorio"),
        out=out,
        err=io.StringIO(),
        store=runs,
        recordings=grabaciones,
    )
    assert outcome.code == 0
    assert fichero.read_bytes() == antes
    [candidata] = grabaciones.list("s-reembolso")
    assert candidata.recording_name == "recorded.json"
    assert candidata.run_id == outcome.run_id
    assert candidata.config["recorded_to"] == "candidata"
    assert f"la candidata {candidata.id}" in out.getvalue()
    # Mismas respuestas que la versionada: los mismos bytes al promoverla.
    assert candidata.dump() == antes.decode("utf-8")
    run = runs.get(str(outcome.run_id))
    assert run is not None
    assert run.mode == "live"


def test_un_replay_con_una_candidata_lo_dice_y_no_es_la_base_de_la_guardia() -> None:
    harness, _banco = eval_jobs.load_modules()
    contenido = json.loads((GOLD / "s-reembolso" / "recorded.json").read_text(encoding="utf-8"))
    grabaciones = MemoryRecordingStore()
    candidata = grabaciones.add(
        case_name="s-reembolso",
        recording_name="recorded.json",
        case_fingerprint=str(contenido["case_fingerprint"]),
        config={},
        model="m",
        content=contenido,
    )
    runs = MemoryEvalRunStore()
    outcome = run_eval(
        EvalRequest(candidate=candidata, origin="escritorio"),
        out=io.StringIO(),
        err=io.StringIO(),
        store=runs,
        recordings=grabaciones,
    )
    assert outcome.code == 0
    run = runs.get(str(outcome.run_id))
    assert run is not None
    assert run.config["recording"] == f"candidata:{candidata}"
    assert [cell.case_name for cell in run.cells] == ["s-reembolso"]
    assert run.cells[0].report is not None
    assert runs.latest_guardia_report("s-reembolso") is None

    versionada = run_eval(
        EvalRequest(cases=("s-reembolso",)), out=io.StringIO(), err=io.StringIO(), store=runs
    )
    base = runs.get(str(versionada.run_id))
    assert base is not None
    assert base.config["recording"] == "versionada"
    assert runs.latest_guardia_report("s-reembolso") == base.cells[0].report
    assert harness.Recording.from_dict(contenido).case_fingerprint == contenido["case_fingerprint"]


@pytest.mark.parametrize(
    ("fields", "motivo"),
    [
        ({"candidate": "gr-nada"}, "no existe la candidata"),
        ({"cases": ("m-cupones",)}, "es del caso s-reembolso"),
        ({"tools": True, "recording": "recorded_tools.json"}, "la medida pide recorded_tools"),
    ],
)
def test_una_candidata_que_no_casa_con_la_peticion_se_rechaza(
    fields: dict[str, Any], motivo: str
) -> None:
    grabaciones = MemoryRecordingStore()
    candidata = grabaciones.add(
        case_name="s-reembolso",
        recording_name="recorded.json",
        case_fingerprint="x",
        config={},
        model="m",
        content={"case": "s-reembolso", "case_fingerprint": "x", "calls": {}, "order": []},
    )
    pedida = EvalRequest(**{"candidate": candidata, **fields})
    with pytest.raises(EvalRefused, match=motivo):
        run_eval(pedida, out=io.StringIO(), err=io.StringIO(), recordings=grabaciones)


def test_sin_base_no_se_graba_una_candidata_ni_se_llama_al_modelo(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _no(*_args: object, **_kwargs: object) -> Any:
        raise AssertionError("no se llama al modelo")

    monkeypatch.setattr(eval_jobs, "_live_llm", _no)
    monkeypatch.setattr(eval_jobs, "try_recordings", lambda *_args, **_kwargs: None)
    with pytest.raises(EvalRefused, match="la base no responde"):
        run_eval(
            EvalRequest(mode="record", cases=("s-reembolso",), sink="candidate"),
            out=io.StringIO(),
            err=io.StringIO(),
        )


def test_una_candidata_solo_sirve_para_un_replay() -> None:
    with pytest.raises(EvalRefused, match="solo sirve para un replay"):
        EvalRequest(mode="live", candidate="gr-1")


# --- Promover una candidata (GE4) -------------------------------------------


def _gold_copy(tmp_path: Path, case_name: str = "s-reembolso") -> Path:
    import shutil

    root = tmp_path / "gold"
    shutil.copytree(GOLD / case_name, root / case_name)
    return root


def _candidate_of(grabaciones: MemoryRecordingStore, case_dir: Path) -> str:
    contenido = json.loads((case_dir / "recorded.json").read_text(encoding="utf-8"))
    contenido["order"][0]["text"] = "otra respuesta"
    return grabaciones.add(
        case_name=case_dir.name,
        recording_name="recorded.json",
        case_fingerprint=str(contenido["case_fingerprint"]),
        config={},
        model="m",
        content=contenido,
    )


def test_promover_escribe_la_candidata_en_su_caso_y_la_marca(tmp_path: Path) -> None:
    root = _gold_copy(tmp_path)
    grabaciones = MemoryRecordingStore()
    candidata = _candidate_of(grabaciones, root / "s-reembolso")
    destino = eval_jobs.promote(candidata, recordings=grabaciones, root=root)
    assert destino == root / "s-reembolso" / "recorded.json"
    found = grabaciones.get(candidata)
    assert found is not None
    assert destino.read_text(encoding="utf-8") == found.dump()
    assert "otra respuesta" in destino.read_text(encoding="utf-8")
    assert found.promoted_at is not None
    with pytest.raises(EvalRefused, match="ya se promovió"):
        eval_jobs.promote(candidata, recordings=grabaciones, root=root)


def test_promover_desde_la_consola_escribe_en_la_raiz_que_se_le_da(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """`make eval-promover` corre en un contenedor que monta el gold set en otra ruta."""
    root = _gold_copy(tmp_path)
    grabaciones = MemoryRecordingStore()
    candidata = _candidate_of(grabaciones, root / "s-reembolso")
    monkeypatch.setattr(eval_jobs, "try_recordings", lambda *_args, **_kwargs: grabaciones)
    antes = (GOLD / "s-reembolso" / "recorded.json").read_bytes()
    module = _eval_cli()
    assert module.main(["promover", "--candidata", candidata, "--raiz", str(root)]) == 0
    assert "otra respuesta" in (root / "s-reembolso" / "recorded.json").read_text(encoding="utf-8")
    assert (GOLD / "s-reembolso" / "recorded.json").read_bytes() == antes
    assert "tests/eval/gold/s-reembolso/recorded.json" in capsys.readouterr().out


def test_promover_se_niega_si_el_caso_cambio_desde_la_grabacion(tmp_path: Path) -> None:
    root = _gold_copy(tmp_path)
    grabaciones = MemoryRecordingStore()
    candidata = _candidate_of(grabaciones, root / "s-reembolso")
    parche = root / "s-reembolso" / "diff.patch"
    parche.write_text(parche.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    antes = (root / "s-reembolso" / "recorded.json").read_bytes()
    with pytest.raises(EvalRefused, match="cambió desde que se grabó"):
        eval_jobs.promote(candidata, recordings=grabaciones, root=root)
    assert (root / "s-reembolso" / "recorded.json").read_bytes() == antes
    found = grabaciones.get(candidata)
    assert found is not None and found.promoted_at is None


def test_promover_sin_candidata_o_sin_base_sale_2(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    module = _eval_cli()
    assert module.main(["promover"]) == 2
    assert "pide --candidata" in capsys.readouterr().err
    monkeypatch.setattr(eval_jobs, "try_recordings", lambda *_args, **_kwargs: None)
    assert module.main(["promover", "--candidata", "gr-1"]) == 2
    assert "la base no responde" in capsys.readouterr().err


# --- Estimación de gasto (GE5) ----------------------------------------------


def test_un_replay_no_gasta(monkeypatch: pytest.MonkeyPatch) -> None:
    def _no(*_args: object, **_kwargs: object) -> Any:
        raise AssertionError("no se llama al modelo")

    monkeypatch.setattr(eval_jobs, "_live_llm", _no)
    for pedida in (EvalRequest(), EvalRequest(mode="banco"), EvalRequest(candidate="gr-1")):
        estimada = eval_jobs.estimate(pedida)
        assert estimada["spends"] is False
        assert estimada["calls"] == 0


def test_grabar_cuesta_al_menos_un_lote_por_llamada_del_revisor(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _no(*_args: object, **_kwargs: object) -> Any:
        raise AssertionError("la estimación no llama al modelo")

    monkeypatch.setattr(eval_jobs, "_live_llm", _no)
    harness, _banco = eval_jobs.load_modules()
    estimada = eval_jobs.estimate(EvalRequest(mode="record"))
    assert estimada["spends"] is True
    assert estimada["at_least"] is True
    assert estimada["cases"] == len(eval_jobs.case_dirs())
    detalle = {str(item["case"]): int(str(item["batches"])) for item in estimada["detail"]}  # type: ignore[attr-defined]
    assert all(batches >= 1 for batches in detalle.values())
    # Cota por abajo: ninguna grabación versionada hizo menos llamadas del revisor.
    for nombre, batches in detalle.items():
        fichero = GOLD / nombre / "recorded.json"
        if not fichero.is_file():
            continue
        grabadas = harness.Recording.load(fichero).order or []
        assert len([call for call in grabadas if call.role == "correctness"]) >= batches, nombre
    assert estimada["calls"] == estimada["reviewer_calls"] == sum(detalle.values())


def test_el_verificador_suma_como_mucho_cinco_llamadas_por_caso() -> None:
    sin = eval_jobs.estimate(EvalRequest(mode="live", cases=("s-reembolso",)))
    con = eval_jobs.estimate(EvalRequest(mode="live", cases=("s-reembolso",), verifier=True))
    assert con["verifier_calls_max"] == eval_jobs.VERIFIER_MAX_FINDINGS
    assert con["calls"] == int(str(sin["calls"])) + eval_jobs.VERIFIER_MAX_FINDINGS
