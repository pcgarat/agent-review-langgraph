"""Una medida pedida por la consola y por un trabajo guarda la misma corrida (083)."""

from __future__ import annotations

import copy
import importlib.util
import io
import json
from pathlib import Path
from typing import Any

import pytest

from agent_review import eval_jobs
from agent_review.eval_jobs import CONFIG_CORRECTNESS, EvalRefused, EvalRequest, run_eval
from agent_review.eval_recordings import MemoryRecordingStore
from agent_review.eval_runs import MemoryEvalRunStore

ROOT = Path(__file__).resolve().parents[1]
GOLD = ROOT / "tests" / "eval" / "gold"

# Casi todo este fichero es de la medida de siempre, `correctness` (088 AF3): la
# configuración va explícita porque por defecto se mide el grafo de producción.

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
            ["report", "--config", "correctness", "--case", str(GOLD / "s-reembolso")],
            EvalRequest(
                config=CONFIG_CORRECTNESS, mode="report", cases=(str(GOLD / "s-reembolso"),)
            ),
        ),
        (
            ["report", "--tools", "--recording", "recorded_tools.json", "--verifier", "on"],
            EvalRequest(
                config=CONFIG_CORRECTNESS,
                mode="report",
                tools=True,
                verifier=True,
                recording="recorded_tools.json",
            ),
        ),
        (["banco"], EvalRequest(config=CONFIG_CORRECTNESS, mode="banco")),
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
        EvalRequest(config=CONFIG_CORRECTNESS, mode=mode, cases=("s-reembolso",)),
        out=io.StringIO(),
        err=io.StringIO(),
        store=store,
    )
    assert _only_run(store)["mode"] == "replay"


def test_la_peticion_viaja_como_diccionario_sin_perder_nada() -> None:
    request = EvalRequest(
        config=CONFIG_CORRECTNESS,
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
        EvalRequest(config=CONFIG_CORRECTNESS, **fields)


def test_un_caso_por_nombre_se_busca_en_el_gold_set() -> None:
    assert eval_jobs.case_dirs(("s-reembolso",)) == [GOLD / "s-reembolso"]


def test_el_avance_dice_cada_caso_al_empezar_y_al_terminar() -> None:
    eventos: list[dict[str, object]] = []
    run_eval(
        EvalRequest(config=CONFIG_CORRECTNESS, cases=("s-reembolso",), origin="escritorio"),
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
        EvalRequest(config=CONFIG_CORRECTNESS, cases=cases),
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
    code_cli = _eval_cli().main(["report", "--config", "correctness"])
    capsys.readouterr()

    trabajo = MemoryEvalRunStore()
    outcome = run_eval(
        EvalRequest(config=CONFIG_CORRECTNESS, origin="escritorio"),
        out=io.StringIO(),
        err=io.StringIO(),
        store=trabajo,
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
        EvalRequest(
            config=CONFIG_CORRECTNESS,
            mode="record",
            cases=("s-reembolso",),
            sink="candidate",
            origin="escritorio",
        ),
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
        EvalRequest(config=CONFIG_CORRECTNESS, candidate=candidata, origin="escritorio"),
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
        EvalRequest(cases=("s-reembolso",)),
        out=io.StringIO(),
        err=io.StringIO(),
        store=runs,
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
    pedida = EvalRequest(**{"config": CONFIG_CORRECTNESS, "candidate": candidata, **fields})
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
            EvalRequest(
                config=CONFIG_CORRECTNESS, mode="record", cases=("s-reembolso",), sink="candidate"
            ),
            out=io.StringIO(),
            err=io.StringIO(),
        )


def test_una_candidata_solo_sirve_para_un_replay() -> None:
    with pytest.raises(EvalRefused, match="solo sirve para un replay"):
        EvalRequest(config=CONFIG_CORRECTNESS, mode="live", candidate="gr-1")


# --- Promover una candidata (GE4) -------------------------------------------


def _gold_copy(tmp_path: Path, case_name: str = "s-reembolso") -> Path:
    import shutil

    root = tmp_path / "gold"
    shutil.copytree(GOLD / case_name, root / case_name)
    return root


# Una respuesta distinta de la oficial pero que se puede medir: el parser la
# entiende y el lote cierra (093 D1).
_OTRA_RESPUESTA = json.dumps({"reviewer": "correctness", "findings": [], "nota": "otra respuesta"})


def _candidate_of(grabaciones: MemoryRecordingStore, case_dir: Path) -> str:
    contenido = json.loads((case_dir / "recorded.json").read_text(encoding="utf-8"))
    contenido["order"][0]["text"] = _OTRA_RESPUESTA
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


def _rota_de(grabaciones: MemoryRecordingStore, case_dir: Path) -> str:
    """Una candidata que no se puede medir: la huella de la respuesta no casa (093 D1)."""
    contenido = json.loads((case_dir / "recorded.json").read_text(encoding="utf-8"))
    contenido["order"][0]["fingerprint"] = "sha256:" + "0" * 64
    return grabaciones.add(
        case_name=case_dir.name,
        recording_name="recorded.json",
        case_fingerprint=str(contenido["case_fingerprint"]),
        config={},
        model="m",
        content=contenido,
    )


def test_promover_se_niega_si_la_grabacion_no_se_puede_medir(tmp_path: Path) -> None:
    root = _gold_copy(tmp_path)
    grabaciones = MemoryRecordingStore()
    candidata = _rota_de(grabaciones, root / "s-reembolso")
    antes = (root / "s-reembolso" / "recorded.json").read_bytes()
    with pytest.raises(EvalRefused, match="no se puede medir"):
        eval_jobs.promote(candidata, recordings=grabaciones, root=root)
    assert (root / "s-reembolso" / "recorded.json").read_bytes() == antes
    found = grabaciones.get(candidata)
    assert found is not None and found.promoted_at is None


def test_promover_desde_la_consola_una_rota_sale_2_y_no_escribe(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _gold_copy(tmp_path)
    grabaciones = MemoryRecordingStore()
    candidata = _rota_de(grabaciones, root / "s-reembolso")
    monkeypatch.setattr(eval_jobs, "try_recordings", lambda *_args, **_kwargs: grabaciones)
    antes = (root / "s-reembolso" / "recorded.json").read_bytes()
    assert _eval_cli().main(["promover", "--candidata", candidata, "--raiz", str(root)]) == 2
    assert "no se puede medir" in capsys.readouterr().err
    assert (root / "s-reembolso" / "recorded.json").read_bytes() == antes


def test_una_oficial_se_puede_medir() -> None:
    case_dir = GOLD / "s-reembolso"
    contenido = (case_dir / "recorded.json").read_text(encoding="utf-8")
    assert eval_jobs.measure_recording(contenido, "recorded.json", case_dir) is None


@pytest.mark.parametrize("name", ["recorded_grafo.json", "recorded_completa.json"])
def test_las_de_grafo_y_completa_se_pueden_medir(name: str) -> None:
    case_dir = GOLD / "s-reembolso"
    contenido = (case_dir / name).read_text(encoding="utf-8")
    assert eval_jobs.measure_recording(contenido, name, case_dir) is None


def test_una_grabacion_con_una_huella_cambiada_no_se_puede_medir() -> None:
    case_dir = GOLD / "s-reembolso"
    contenido = json.loads((case_dir / "recorded.json").read_text(encoding="utf-8"))
    contenido["order"][0]["fingerprint"] = "sha256:" + "0" * 64
    motivo = eval_jobs.measure_recording(contenido, "recorded.json", case_dir)
    assert motivo is not None
    assert "no casa la grabacion" in motivo or "no casa la grabación" in motivo


def test_una_grabacion_ilegible_no_se_puede_medir() -> None:
    case_dir = GOLD / "s-reembolso"
    motivo = eval_jobs.measure_recording("{no es json", "recorded.json", case_dir)
    assert motivo is not None and "no se puede leer" in motivo


def test_una_grabacion_que_no_es_un_objeto_no_se_puede_medir() -> None:
    case_dir = GOLD / "s-reembolso"
    motivo = eval_jobs.measure_recording("[]", "recorded.json", case_dir)
    assert motivo is not None and "no es una grabación" in motivo


def test_una_grabacion_que_solo_suspende_una_compuerta_se_puede_medir() -> None:
    """D2: una trampa publicada o un P0 perdido no impide hacerla oficial."""
    case_dir = GOLD / "s-reembolso"
    contenido = json.loads((case_dir / "recorded.json").read_text(encoding="utf-8"))
    respuesta = json.loads(contenido["order"][0]["text"])
    respuesta["findings"].append(
        {
            "title": "Ruta controlada",
            "severity": "P1",
            "file": "reembolso.py",
            "line": 35,
            "why_it_matters": "Parece un path con la nota cruda, pero slug la filtra antes.",
            "failure_scenario": "nota con ../ -> reembolso.py:35 -> slug la filtra",
            "autofix_class": "gated_auto",
            "owner": "downstream-resolver",
            "requires_verification": False,
            "suggested_fix": "Nada",
            "confidence": 90,
            "evidence": ['reembolso.py:35 -- return f"/{raiz}/{carpeta}/{nombre}.pdf"'],
            "pre_existing": False,
        }
    )
    contenido["order"][0]["text"] = json.dumps(respuesta, ensure_ascii=False)
    # La compuerta salta, pero la medida se hizo: se puede hacer oficial (D2).
    assert eval_jobs.measure_recording(contenido, "recorded.json", case_dir) is None


def _grabada_con_verificador(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Una candidata de `correctness` con las llamadas del verificador, como la del escritorio."""
    from agent_review.ports.llm import LlmReply

    class _Verificador:
        def complete(self, **_kwargs: Any) -> LlmReply:
            return LlmReply(text='{"status": "UNVERIFIED", "reason": "sin prueba"}')

    def _live(ctx: Any, *, recording: Any, role: str = "correctness", tracker: Any = None) -> Any:
        harness = ctx.harness
        case_dir = GOLD / "s-reembolso"
        oficial = harness.Recording.load(case_dir / "recorded.json")
        inner: Any = _Verificador()
        if role != "verifier":
            inner = harness.ReplayLlm(oficial, harness.load_case(case_dir), role=role)
        return harness.RecordingLlm(inner, recording, role=role, tracker=tracker)

    monkeypatch.setattr(eval_jobs, "_live_llm", _live)
    grabaciones = MemoryRecordingStore()
    run_eval(
        EvalRequest(
            config=CONFIG_CORRECTNESS,
            mode="record",
            cases=("s-reembolso",),
            verifier=True,
            sink="candidate",
        ),
        out=io.StringIO(),
        err=io.StringIO(),
        store=MemoryEvalRunStore(),
        recordings=grabaciones,
    )
    [candidata] = grabaciones.list("s-reembolso")
    return copy.deepcopy(dict(candidata.content))


def test_una_grabada_con_verificador_reproduce_tambien_sus_llamadas(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Si solo casa el revisor, no se puede medir: el verificador también cuenta."""
    case_dir = GOLD / "s-reembolso"
    contenido = _grabada_con_verificador(monkeypatch)
    suyas = [call for call in contenido["order"] if call["role"] == "verifier"]
    assert suyas
    assert eval_jobs.measure_recording(contenido, "recorded.json", case_dir) is None
    for call in suyas:
        call["fingerprint"] = "sha256:" + "0" * 64
    motivo = eval_jobs.measure_recording(contenido, "recorded.json", case_dir)
    assert motivo is not None and "verifier" in motivo


def test_la_medida_no_gasta_ni_guarda_corrida(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _no(*_args: object, **_kwargs: object) -> Any:
        raise AssertionError("no se guarda corrida ni se llama al modelo")

    monkeypatch.setattr(eval_jobs, "try_store", _no)
    case_dir = GOLD / "s-reembolso"
    contenido = (case_dir / "recorded.json").read_text(encoding="utf-8")
    assert eval_jobs.measure_recording(contenido, "recorded.json", case_dir) is None


# --- Estimación de gasto (GE5) ----------------------------------------------


def test_un_replay_no_gasta(monkeypatch: pytest.MonkeyPatch) -> None:
    def _no(*_args: object, **_kwargs: object) -> Any:
        raise AssertionError("no se llama al modelo")

    monkeypatch.setattr(eval_jobs, "_live_llm", _no)
    for pedida in (
        EvalRequest(
            config=CONFIG_CORRECTNESS,
        ),
        EvalRequest(config=CONFIG_CORRECTNESS, mode="banco"),
        EvalRequest(config=CONFIG_CORRECTNESS, candidate="gr-1"),
    ):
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
    estimada = eval_jobs.estimate(EvalRequest(config=CONFIG_CORRECTNESS, mode="record"))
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
    sin = eval_jobs.estimate(
        EvalRequest(config=CONFIG_CORRECTNESS, mode="live", cases=("s-reembolso",))
    )
    con = eval_jobs.estimate(
        EvalRequest(config=CONFIG_CORRECTNESS, mode="live", cases=("s-reembolso",), verifier=True)
    )
    assert con["verifier_calls_max"] == eval_jobs.VERIFIER_MAX_FINDINGS
    assert con["calls"] == int(str(sin["calls"])) + eval_jobs.VERIFIER_MAX_FINDINGS


# --- Configuración grafo (088 AF3, AF4) --------------------------------------


class _Silencio:
    """Modelo falso de cualquier rol: no encuentra nada y cuenta lo que gasta."""

    def complete(self, **_kwargs: Any) -> Any:
        from agent_review.ports.llm import LlmReply

        return LlmReply(text=json.dumps({"findings": []}), prompt_tokens=10, completion_tokens=5)


def _modelos_falsos(monkeypatch: pytest.MonkeyPatch, port: Any) -> None:
    from agent_review.models_registry import ModelRegistry

    def port_for(self: ModelRegistry, role: str) -> Any:
        return port if self.model_for(role) else None

    monkeypatch.setattr(ModelRegistry, "port_for", port_for)


def test_por_defecto_se_mide_el_grafo_y_graba_aparte() -> None:
    pedida = EvalRequest()
    assert pedida.config == "grafo"
    assert pedida.recording == "recorded_grafo.json"
    assert EvalRequest(config=CONFIG_CORRECTNESS).recording == "recorded.json"
    con = EvalRequest(config=CONFIG_CORRECTNESS, tools=True)
    assert con.recording == "recorded_tools.json"


@pytest.mark.parametrize("fields", [{"tools": True}, {"verifier": True}])
def test_tools_y_verifier_son_de_correctness(fields: dict[str, Any]) -> None:
    with pytest.raises(EvalRefused, match="son de la configuración correctness"):
        EvalRequest(**fields)


def test_un_trabajo_encolado_antes_de_la_088_es_de_correctness() -> None:
    antiguo = {
        "mode": "report",
        "cases": ["s-reembolso"],
        "tools": True,
        "verifier": True,
        "recording": "recorded_tools.json",
    }
    pedida = EvalRequest.from_dict(antiguo)
    assert pedida.config == CONFIG_CORRECTNESS
    assert pedida.recording == "recorded_tools.json"


def test_la_consola_con_herramientas_pide_correctness(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pedidas: list[EvalRequest] = []

    def _run(request: EvalRequest, **_kwargs: Any) -> Any:
        pedidas.append(request)
        return eval_jobs.EvalOutcome(0)

    module = _eval_cli()
    monkeypatch.setattr(module, "run_eval", _run)
    assert module.main(["report"]) == 0
    assert module.main(["report", "--tools"]) == 0
    assert [(item.config, item.recording) for item in pedidas] == [
        ("grafo", "recorded_grafo.json"),
        ("correctness", "recorded_tools.json"),
    ]


def test_sin_grabacion_del_grafo_no_hay_medida(tmp_path: Path) -> None:
    # Una copia del caso sin `recorded_grafo.json`: los siete del gold set ya lo tienen.
    import shutil

    caso = tmp_path / "s-reembolso"
    shutil.copytree(GOLD / "s-reembolso", caso)
    (caso / "recorded_grafo.json").unlink()
    store = MemoryEvalRunStore()
    out = io.StringIO()
    outcome = run_eval(EvalRequest(cases=(str(caso),)), out=out, err=io.StringIO(), store=store)
    assert outcome.code == 0
    assert "sin grabación: no hay medida" in out.getvalue()
    [cell] = _only_run(store)["cells"]
    assert cell["config"] == "grafo"
    assert cell["invalid"] == "sin grabación recorded_grafo.json"


def test_grabar_el_grafo_deja_una_candidata_que_se_reproduce(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _modelos_falsos(monkeypatch, _Silencio())
    runs = MemoryEvalRunStore()
    grabaciones = MemoryRecordingStore()
    err = io.StringIO()
    outcome = run_eval(
        EvalRequest(mode="record", cases=("s-reembolso",), sink="candidate", origin="escritorio"),
        out=io.StringIO(),
        err=err,
        store=runs,
        recordings=grabaciones,
    )
    assert outcome.code == 0
    # Antes de la primera llamada, la consola dice cuántas hará como poco (088 D14).
    assert "hará al menos" in err.getvalue()
    [candidata] = grabaciones.list("s-reembolso")
    assert candidata.recording_name == "recorded_grafo.json"
    assert candidata.config["name"] == "grafo"
    assert candidata.content["config"] == "grafo"
    roles = {str(call["role"]) for call in candidata.content["order"]}
    assert {"orchestrator", "correctness"} <= roles
    assert len(roles) > 3, "el grafo despacha varias personas, no un revisor"

    def _no(*_args: object, **_kwargs: object) -> Any:
        raise AssertionError("un replay no llama al modelo")

    monkeypatch.setattr("agent_review.models_registry.ModelRegistry.port_for", _no)
    replay = run_eval(
        EvalRequest(candidate=candidata.id, origin="escritorio"),
        out=io.StringIO(),
        err=io.StringIO(),
        store=runs,
        recordings=grabaciones,
    )
    assert replay.code == 0
    run = runs.get(str(replay.run_id))
    assert run is not None
    [cell] = run.cells
    assert cell.config_name == "grafo"
    assert cell.invalid == ""
    assert cell.report is not None


def test_una_grabacion_de_correctness_no_mide_el_grafo() -> None:
    contenido = json.loads((GOLD / "s-reembolso" / "recorded.json").read_text(encoding="utf-8"))
    grabaciones = MemoryRecordingStore()
    candidata = grabaciones.add(
        case_name="s-reembolso",
        recording_name="recorded_grafo.json",
        case_fingerprint=str(contenido["case_fingerprint"]),
        config={},
        model="m",
        content=contenido,
    )
    runs = MemoryEvalRunStore()
    outcome = run_eval(
        EvalRequest(candidate=candidata),
        out=io.StringIO(),
        err=io.StringIO(),
        store=runs,
        recordings=grabaciones,
    )
    assert outcome.code == 2
    [cell] = _only_run(runs)["cells"]
    assert "es de la configuración 'correctness'" in cell["invalid"]


def test_estimar_el_grafo_cuenta_el_orquestador_y_no_llama() -> None:
    estimada = eval_jobs.estimate(EvalRequest(mode="record", cases=("s-reembolso",)))
    assert estimada["spends"] is True
    assert estimada["orchestrator_calls"] == 3
    assert estimada["calls"] == int(str(estimada["reviewer_calls"])) + 3
    [detalle] = estimada["detail"]  # type: ignore[misc]
    assert int(str(detalle["personas_max"])) > 1


def _causas(scored: Any) -> dict[str, str]:
    return {row["id"]: row["cause"] for row in scored.attribution}


def test_la_celda_del_grafo_atribuye_con_su_roster_y_sus_herramientas() -> None:
    # El grafo de producción no siempre lee ficheros ni despacha a todas las
    # personas: la atribución lo toma de la corrida, no de un `tools=True` fijo.
    harness, _banco = eval_jobs.load_modules()
    case = harness.load_case(GOLD / "m-pedido")

    def corrida(**campos: Any) -> Any:
        return harness.Run(published=(), tokens=0, inlined=0, **campos)

    sin_lectura = eval_jobs._score(
        case, corrida(roster={"correctness": "m"}), tools=False, mode="replay"
    )
    assert _causas(sin_lectura) == {
        "iva-sin-escala": "revisor",
        "reserva-sin-libre": "invisible",
        "descuento-doble": "invisible",
    }
    fuera = eval_jobs._score(case, corrida(roster={"security": "m"}), tools=True, mode="replay")
    assert set(_causas(fuera).values()) == {"roster"}
    declinada = eval_jobs._score(
        case,
        corrida(roster={"security": "m"}, declined=("correctness",)),
        tools=True,
        mode="replay",
    )
    assert set(_causas(declinada).values()) == {"puerta"}


def test_los_diales_del_entorno_no_cambian_la_configuracion_grafo(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # La medida es de fábrica en cualquier máquina: un dial no se lee del entorno
    # ni del `.env` (039 D1), así que `grafo` no depende de quién la corre.
    fabrica = eval_jobs.graph_config()
    monkeypatch.setenv("LLM_DIFF_STRATEGY", "auto")
    monkeypatch.setenv("LLM_MODEL_SEAMS", "deepseek-v4-flash")
    monkeypatch.setenv("REVIEW_TOOLS_ROLES", "")
    monkeypatch.setenv("LLM_BUDGET_TOKENS_PER_PR", "1")
    assert eval_jobs.graph_config() == fabrica
    case = eval_jobs.load_modules()[0].load_case(GOLD / "s-reembolso")
    settings = eval_jobs.graph_settings(case)
    assert settings.llm_diff_strategy == "entero"
    assert settings.llm_model_seams == ""
    assert settings.llm_budget_tokens_per_pr != 1


class _Rechazo:
    """Modelo falso que el proveedor rechaza, como un 401: el lote queda sin revisar."""

    def complete(self, **_kwargs: Any) -> Any:
        from agent_review.ports.llm import LlmError

        raise LlmError("Fallo del proveedor LLM: 401 Unauthorized")


@pytest.mark.parametrize("config", ["grafo", CONFIG_CORRECTNESS])
def test_una_grabacion_con_lotes_sin_revisar_no_se_guarda(
    monkeypatch: pytest.MonkeyPatch, config: str
) -> None:
    _modelos_falsos(monkeypatch, _Rechazo())
    grabaciones = MemoryRecordingStore()
    with pytest.raises(eval_jobs.measure_errors(), match="lotes sin revisar"):
        run_eval(
            EvalRequest(
                mode="record",
                cases=("s-reembolso",),
                sink="candidate",
                origin="escritorio",
                config=config,
            ),
            out=io.StringIO(),
            err=io.StringIO(),
            store=MemoryEvalRunStore(),
            recordings=grabaciones,
        )
    assert grabaciones.list("s-reembolso") == []


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("recorded_grafo.json", ("grafo", False)),
        ("recorded_completa.json", ("completa", False)),
        ("recorded.json", ("correctness", False)),
        ("recorded_tools.json", ("correctness", True)),
    ],
)
def test_la_grabacion_dice_su_configuracion(name: str, expected: tuple[str, bool]) -> None:
    assert eval_jobs.config_of_recording(name) == expected


def test_sin_configuracion_manda_la_regla_de_la_consola() -> None:
    assert eval_jobs.default_config(tools=False, verifier=False) == "grafo"
    assert eval_jobs.default_config(tools=True, verifier=False) == "correctness"
    assert eval_jobs.default_config(tools=False, verifier=True) == "correctness"


def test_comparar_con_un_baseline_de_otro_criterio_dice_por_que(tmp_path: Path) -> None:
    # 092 HR4: el fichero guardado antes de la 092 no lleva versión del criterio.
    def corrida(baseline: Path | None = None) -> str:
        out = io.StringIO()
        run_eval(
            EvalRequest(
                config=CONFIG_CORRECTNESS,
                cases=("s-reembolso",),
                compare=str(baseline) if baseline else None,
            ),
            out=out,
            err=io.StringIO(),
            store=MemoryEvalRunStore(),
        )
        return out.getvalue()

    informe, _ = json.JSONDecoder().raw_decode(corrida().lstrip())
    assert informe["criterion"] == eval_jobs.load_modules()[0].CRITERION
    baseline = tmp_path / "baseline.json"
    baseline.write_text(json.dumps(informe), encoding="utf-8")
    mismo = corrida(baseline)
    assert "Veredicto frente a" in mismo and "criterios distintos" not in mismo
    informe.pop("criterion")
    baseline.write_text(json.dumps(informe), encoding="utf-8")
    assert "no concluyente: se midieron con criterios distintos" in corrida(baseline)


def test_comparar_corridas_de_distinto_criterio_da_el_motivo() -> None:
    store = MemoryEvalRunStore()
    outcome = run_eval(
        EvalRequest(config=CONFIG_CORRECTNESS, cases=("s-reembolso",)),
        out=io.StringIO(),
        err=io.StringIO(),
        store=store,
    )
    run = store.get(str(outcome.run_id))
    assert run is not None
    vieja = copy.deepcopy(run)
    for cell in vieja.cells:
        assert cell.report is not None
        # Como lo guardó el código de antes: sin los campos nuevos.
        cell.report = {k: v for k, v in cell.report.items() if k not in ("criterion", "repeated")}
    (igual,) = eval_jobs.compare_runs(run, run)
    (distinta,) = eval_jobs.compare_runs(run, vieja)
    assert (igual["verdict"], igual["reason"]) == ("no concluyente", "")
    assert distinta["verdict"] == "no concluyente"
    assert "criterios distintos" in str(distinta["reason"])
