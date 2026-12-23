"""Una medida pedida por la consola y por un trabajo guarda la misma corrida (083)."""

from __future__ import annotations

import importlib.util
import io
from pathlib import Path
from typing import Any

import pytest

from agent_review import eval_jobs
from agent_review.eval_jobs import EvalRefused, EvalRequest, run_eval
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
