"""La grabación completa (088 bloque C) y la guardia de las huellas de hoy.

Sin red: los modelos son dobles que contestan según su rol. La guardia fija las
huellas que `grafo` y `correctness` mandan al modelo sobre un caso del gold set:
mientras se regraban los siete casos, un cambio del harness no puede moverlas.
"""

from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path
from typing import Any

import harness
import pytest

from agent_review import eval_jobs
from agent_review.domain.models import Verdict, VerificationResult
from agent_review.eval_jobs import (
    CONFIG_COMPLETA,
    CONFIG_CORRECTNESS,
    CONFIG_GRAFO,
    EvalRequest,
    run_eval,
)
from agent_review.eval_recordings import MemoryRecordingStore
from agent_review.eval_runs import MemoryEvalRunStore
from agent_review.ports.llm import LlmReply

ROOT = Path(__file__).resolve().parents[2]
GOLD = ROOT / "tests" / "eval" / "gold"

# Hallazgo P1 anclado a una línea añadida de `s-reembolso`: entra en el umbral
# del verificador, así que la guardia también cubre sus llamadas.
_REEMBOLSO_FINDING = {
    "title": "El corte deja fuera el día del corte",
    "severity": "P1",
    "file": "reembolso.py",
    "line": 16,
    "why_it_matters": "Una compra del día del corte ya no es reembolsable",
    "autofix_class": "advisory",
    "owner": "human",
    "failure_scenario": "compra el mismo día del corte",
    "confidence": 70,
    "evidence": ["reembolso.py:16 dia > corte"],
}


def _orchestrator_reply(text: str) -> str:
    if '"depth"' in text and "lite" in text:
        return json.dumps({"depth": "full", "reason": "cambio de lógica"})
    if '{"intent"' in text:
        return json.dumps({"intent": "Corrige el corte y la ruta del recibo."})
    if '{"reviewers"' in text:
        return json.dumps(
            {
                "reviewers": [
                    {"role": "correctness", "reason": "lógica"},
                    {"role": "security", "reason": "rutas"},
                ]
            }
        )
    return "{}"


class _PorRol:
    """Modelo falso de un rol: contesta lo mismo que contestaría siempre.

    El orquestador elige `full` y un roster corto, las personas encuentran el
    mismo hallazgo y el verificador lo deja sin probar. Así la grabación es
    determinista y sus huellas solo dependen de lo que el harness manda.
    """

    def __init__(self, role: str, calls: list[str] | None = None) -> None:
        self.role = role
        self.calls = calls if calls is not None else []

    def complete(self, **kwargs: Any) -> LlmReply:
        self.calls.append(self.role)
        text = f"{kwargs.get('system', '')}\n{kwargs.get('prompt', '')}"
        if self.role == "orchestrator":
            body = _orchestrator_reply(text)
        elif self.role == "verifier":
            body = json.dumps({"verdict": "unproven", "reason": "no se pudo probar"})
        else:
            body = json.dumps({"findings": [_REEMBOLSO_FINDING]})
        return LlmReply(text=body, prompt_tokens=10, completion_tokens=5)


def _modelos_por_rol(monkeypatch: pytest.MonkeyPatch, calls: list[str] | None = None) -> None:
    from agent_review.models_registry import ModelRegistry

    def port_for(self: ModelRegistry, role: str) -> Any:
        return _PorRol(role, calls) if self.model_for(role) else None

    monkeypatch.setattr(ModelRegistry, "port_for", port_for)


def _grabar(request: EvalRequest) -> tuple[Any, MemoryRecordingStore, MemoryEvalRunStore, str]:
    grabaciones = MemoryRecordingStore()
    runs = MemoryEvalRunStore()
    err = io.StringIO()
    outcome = run_eval(request, out=io.StringIO(), err=err, store=runs, recordings=grabaciones)
    assert outcome.code == 0, err.getvalue()
    [candidata] = grabaciones.list("s-reembolso")
    return candidata, grabaciones, runs, err.getvalue()


def _huella(candidata: Any) -> str:
    pares = sorted(f"{call['role']} {call['fingerprint']}" for call in candidata.content["order"])
    return hashlib.sha256("\n".join(pares).encode("utf-8")).hexdigest()


# --- Guardia: las huellas de `grafo` y `correctness` no se mueven ------------

# Se recalculan solo si se cambia a propósito lo que `grafo` o `correctness`
# mandan al modelo, y entonces hay que regrabar sus casos.
_HUELLAS = {
    "grafo": "7e6207de0e6f319676b017e63b2697d22d59b00ce9ce19f0acdfd1c028283f13",
    "correctness": "4ea2a2d2930ad234aec3b6594607be77fa56d355fabbf4f63bcf59945a0831e5",
    "correctness-verificador": "2ab163a930e37481469d917bfaf646cdf700157ca1887e0af8dd2f265534fbd5",
}


@pytest.mark.parametrize(
    ("nombre", "campos"),
    [
        ("grafo", {"config": CONFIG_GRAFO}),
        ("correctness", {"config": CONFIG_CORRECTNESS}),
        (
            "correctness-verificador",
            {"config": CONFIG_CORRECTNESS, "tools": True, "verifier": True},
        ),
    ],
)
def test_las_huellas_de_grafo_y_correctness_no_cambian(
    monkeypatch: pytest.MonkeyPatch, nombre: str, campos: dict[str, Any]
) -> None:
    # Las grabaciones de `grafo` se están regrabando con el código de hoy: si
    # algo del harness cambiara un prompt, un system, un tope o un esquema, el
    # replay de esas grabaciones saldría `invalida` por huella.
    _modelos_por_rol(monkeypatch)
    candidata, _grabaciones, _runs, _err = _grabar(
        EvalRequest(
            mode="record",
            cases=("s-reembolso",),
            sink="candidate",
            origin="escritorio",
            **campos,
        )
    )
    assert _huella(candidata) == _HUELLAS[nombre], _huella(candidata)


# --- AF12: el modo completa del harness ---------------------------------------


def _hallazgo(line: int, severity: str, title: str) -> dict[str, Any]:
    return {
        **_REEMBOLSO_FINDING,
        "line": line,
        "severity": severity,
        "title": title,
        "evidence": [f"reembolso.py:{line} {_CITAS[line]}"],
    }


# Tres hallazgos en líneas añadidas de `s-reembolso`: uno P0, uno P1 y uno P3.
# La cita tiene que casar con el texto de la línea: desde D47 una cita al hunk
# del diff no se filtra, y L0 tira el hallazgo si la cita no existe en el fichero.
_CITAS = {
    16: "return [dia for dia in compras if dia > corte]",
    35: 'return f"/{raiz}/{carpeta}/{nombre}.pdf"',
    47: 'return f"{centimos / 100:.2f} EUR"',
}
_TRES = (
    _hallazgo(16, "P0", "El corte deja fuera el día del corte"),
    _hallazgo(35, "P1", "La ruta del recibo cambia de carpeta"),
    _hallazgo(47, "P3", "El importe pierde la unidad"),
)


class _Guion:
    """Modelo falso de un rol con hallazgos y veredictos a elección del test.

    Guarda cada llamada (rol, system, prompt, `max_tokens`) para comparar lo que
    recibió el verificador de un hallazgo entre dos corridas.
    """

    def __init__(
        self,
        role: str,
        log: list[dict[str, Any]],
        *,
        findings: tuple[dict[str, Any], ...] = _TRES,
        depth: str = "full",
        verdicts: dict[str, str] | None = None,
        grupos: str = '{"groups": []}',
    ) -> None:
        self.role = role
        self.log = log
        self.findings = findings
        self.depth = depth
        self.verdicts = verdicts or {}
        self.grupos = grupos

    def complete(self, **kwargs: Any) -> LlmReply:
        system = str(kwargs.get("system", ""))
        prompt = str(kwargs.get("prompt", ""))
        self.log.append(
            {
                "role": self.role,
                "system": system,
                "prompt": prompt,
                "max_tokens": kwargs.get("max_tokens"),
            }
        )
        if self.role == "orchestrator":
            body = _orchestrator_reply(f"{system}\n{prompt}")
            if '"depth"' in body:
                body = json.dumps({"depth": self.depth, "reason": "guion"})
        elif self.role == "verifier":
            verdict = next(
                (value for title, value in self.verdicts.items() if title in prompt), "unproven"
            )
            body = json.dumps({"verdict": verdict, "reason": "guion"})
        elif self.role == "grouper":
            body = self.grupos
        else:
            body = json.dumps({"findings": list(self.findings)})
        return LlmReply(text=body, prompt_tokens=10, completion_tokens=5)


def _correr(
    *,
    completa: bool,
    settings_update: dict[str, Any] | None = None,
    sin: tuple[str, ...] = (),
    **guion: Any,
) -> tuple[harness.Run, harness.Recording, list[dict[str, Any]]]:
    """Corre `s-reembolso` grabando, con o sin el modo completa."""
    from agent_review.models_registry import ModelRegistry

    case = harness.load_case(GOLD / "s-reembolso")
    settings = eval_jobs.graph_settings(case)
    if settings_update:
        settings = settings.model_copy(update=settings_update)
    roles = {
        role: model
        for role, model in ModelRegistry.from_settings(settings, gated=False).roles.items()
        if role not in sin
    }
    config = harness.CONFIG_COMPLETA if completa else harness.CONFIG_GRAFO
    recording = harness.Recording(
        case=case.name,
        case_fingerprint=harness.case_fingerprint(case),
        calls={},
        config=config,
    )
    log: list[dict[str, Any]] = []
    models = harness.CaseModels.recording(roles, recording, lambda role: _Guion(role, log, **guion))
    run = harness.run_graph_case(case, settings=settings, models=models, completa=completa)
    return run, recording, log


def _personas(run: harness.Run) -> set[str]:
    return set(run.roster or {})


def test_la_completa_despacha_todas_las_personas_que_admite_la_puerta() -> None:
    # Sin orquestador, el roster es la puerta: lo que la completa tiene que despachar.
    puerta, _rec, _log = _correr(completa=False, sin=("orchestrator",))
    grafo, _rec, _log = _correr(completa=False)
    completa, recording, _log = _correr(completa=True)
    assert _personas(grafo) == {"correctness", "security", "arch"}, "select elige dos"
    assert _personas(completa) == _personas(puerta) | {"correctness"}
    assert len(_personas(completa)) > len(_personas(grafo))
    grabadas = {call.role for call in recording.order or ()}
    assert _personas(completa) <= grabadas, "cada persona despachada grabó su llamada"


def test_la_completa_graba_la_respuesta_real_de_depth_y_select() -> None:
    # La respuesta que se graba es la del modelo; la que sigue el grafo, la de la
    # completa. El barrido (D3) necesitará la de verdad.
    _run, recording, _log = _correr(completa=True, depth="lite")
    orquestador = [call for call in recording.order or () if call.role == "orchestrator"]
    assert len(orquestador) == 3, "con depth lite la completa sigue a intent y select"
    textos = [json.loads(call.text) for call in orquestador]
    assert textos[0] == {"depth": "lite", "reason": "guion"}
    assert [item["role"] for item in textos[2]["reviewers"]] == ["correctness", "security"]

    _run, grafo, _log = _correr(completa=False, depth="lite")
    assert [call.role for call in grafo.order or ()].count("orchestrator") == 1


def test_la_completa_verifica_todo_sin_tope_ni_severidad_ni_presupuesto() -> None:
    # Con tope 1 y sin presupuesto del verificador, `grafo` no verifica nada; la
    # completa juzga los tres candidatos, el P3 incluido.
    estrecho = {"verifier_max_findings": 1, "verifier_budget_tokens": 1}
    _run, grafo, _log = _correr(completa=False, settings_update=estrecho)
    assert [call.role for call in grafo.order or ()].count("verifier") == 0
    _run, tope, _log = _correr(completa=False, settings_update={"verifier_max_findings": 1})
    assert [call.role for call in tope.order or ()].count("verifier") == 1

    run, completa, log = _correr(completa=True, settings_update=estrecho)
    assert [call.role for call in completa.order or ()].count("verifier") == 3
    juzgados = [entry["prompt"] for entry in log if entry["role"] == "verifier"]
    for hallazgo in _TRES:
        assert sum(hallazgo["title"] in prompt for prompt in juzgados) == 1, hallazgo["title"]
    assert run.published, "la política decide igual: nada se descarta por la completa"


def test_la_completa_no_cambia_lo_que_reciben_las_personas() -> None:
    # Las personas despachadas en las dos reciben el mismo prompt: el modo solo
    # cambia quién entra y qué se verifica, no lo que se pregunta.
    _run, _rec, grafo = _correr(completa=False)
    _run, _rec, completa = _correr(completa=True)

    def llamadas(log: list[dict[str, Any]], role: str) -> list[tuple[str, str, Any]]:
        return [
            (entry["system"], entry["prompt"], entry["max_tokens"])
            for entry in log
            if entry["role"] == role
        ]

    for role in ("correctness", "security", "arch"):
        assert llamadas(grafo, role) == llamadas(completa, role), role
    assert llamadas(grafo, "orchestrator") == llamadas(completa, "orchestrator")[:3]


def test_la_completa_se_reproduce_desde_su_grabacion() -> None:
    from agent_review.models_registry import ModelRegistry

    case = harness.load_case(GOLD / "s-reembolso")
    settings = eval_jobs.graph_settings(case)
    primera, recording, _log = _correr(completa=True)
    roles = ModelRegistry.from_settings(settings, gated=False).roles
    replay = harness.CaseModels.replay(roles, recording, case)
    _report, segunda = harness.evaluate_graph_detail(
        case,
        settings=settings,
        models=replay,
        mode="replay",
        recording=recording,
        config=harness.CONFIG_COMPLETA,
    )
    assert segunda.roster == primera.roster
    assert segunda.tokens == primera.tokens
    assert [f.id for f in segunda.published] == [f.id for f in primera.published]


def test_una_completa_sin_presupuesto_de_personas_no_vale() -> None:
    with pytest.raises(harness.IncompleteMeasurement, match="agotó el presupuesto"):
        _correr(completa=True, settings_update={"llm_budget_tokens_per_pr": 50})


def test_una_completa_con_el_agrupador_roto_no_vale() -> None:
    # Cada variante del barrido heredaría sus repetidos sin juntar.
    with pytest.raises(harness.IncompleteMeasurement, match="agrupador falló en 2"):
        _correr(completa=True, grupos="no lo sé")
    # La medida `grafo` es la de producción: allí la review sigue por cercanía.
    run, _recording, _log = _correr(completa=False, grupos="no lo sé")
    assert run.published


# --- AF14: el veredicto de un hallazgo no depende de los demás -----------------


_VEREDICTOS = {
    "El corte deja fuera el día del corte": "refuted",
    "La ruta del recibo cambia de carpeta": "unproven",
}
_TITULO = _TRES[0]["title"]


def _llamadas_al_verificador(log: list[dict[str, Any]]) -> list[tuple[str, str, Any]]:
    """Lo que recibió el verificador para el primer hallazgo: system, prompt y tope."""
    return [
        (entry["system"], entry["prompt"], entry["max_tokens"])
        for entry in log
        if entry["role"] == "verifier" and _TITULO in entry["prompt"]
    ]


def _veredicto(run: harness.Run) -> Any:
    [hallazgo] = [f for f in run.published if f.title == _TITULO]
    return hallazgo.verification


def _verificadas(log: list[dict[str, Any]]) -> int:
    return sum(1 for entry in log if entry["role"] == "verifier")


def test_el_veredicto_de_un_hallazgo_no_depende_de_que_otros_se_verificaron() -> None:
    # El barrido (D3) sirve el veredicto grabado a una variante que verifica
    # menos. Vale solo si el verificador de un hallazgo recibe lo mismo y dice lo
    # mismo, se verifiquen o no los demás y en cualquier orden: una llamada por
    # hallazgo, en serie, sin nada de los otros en el prompt.
    solo, _rec, log_solo = _correr(
        completa=False, settings_update={"verifier_max_findings": 1}, verdicts=_VEREDICTOS
    )
    grafo, _rec, log_grafo = _correr(completa=False, verdicts=_VEREDICTOS)
    al_reves, _rec, log_al_reves = _correr(
        completa=False, findings=tuple(reversed(_TRES)), verdicts=_VEREDICTOS
    )
    assert (_verificadas(log_solo), _verificadas(log_grafo)) == (1, 3)
    assert _llamadas_al_verificador(log_solo), "el hallazgo se verificó"
    assert (
        _llamadas_al_verificador(log_solo)
        == _llamadas_al_verificador(log_grafo)
        == _llamadas_al_verificador(log_al_reves)
    )
    assert _veredicto(solo) == _veredicto(grafo) == _veredicto(al_reves)

    # En la completa, con todos verificados y en el orden que sea, igual.
    todos, _rec, log_todos = _correr(completa=True, verdicts=_VEREDICTOS)
    todos_al_reves, _rec, log_todos_al_reves = _correr(
        completa=True, findings=tuple(reversed(_TRES)), verdicts=_VEREDICTOS
    )
    assert _verificadas(log_todos) == 3
    assert _llamadas_al_verificador(log_todos) == _llamadas_al_verificador(log_todos_al_reves)
    assert _veredicto(todos) == _veredicto(todos_al_reves) == _veredicto(solo)


def test_el_id_que_ve_el_verificador_es_el_del_representante_del_roster() -> None:
    # Lo único que cambia entre `grafo` y la completa en el prompt del verificador
    # es el `id` del hallazgo: lleva la persona que representa al grupo en el
    # merge, y con más personas el representante puede ser otro. El barrido de
    # roster (D3, AF15) tiene que contar con ello para servir el veredicto.
    import re

    _run, _rec, log_grafo = _correr(completa=False, verdicts=_VEREDICTOS)
    _run, _rec, log_completa = _correr(completa=True, verdicts=_VEREDICTOS)
    [grafo] = _llamadas_al_verificador(log_grafo)
    [completa] = _llamadas_al_verificador(log_completa)
    patron = re.compile(r'"id": "[a-z_]+-reembolso-py-16-')

    def sin_id(llamada: tuple[str, str, Any]) -> tuple[str, str, Any]:
        system, prompt, max_tokens = llamada
        return system, patron.sub('"id": "<persona>-reembolso-py-16-', prompt), max_tokens

    assert sin_id(grafo) == sin_id(completa)


# --- AF13: la orden graba una candidata promovible ----------------------------


def _eval_cli() -> Any:
    import importlib.util

    spec = importlib.util.spec_from_file_location("eval_cli_completa", ROOT / "scripts" / "eval.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_la_completa_tiene_su_fichero_y_no_lleva_interruptores_de_correctness() -> None:
    assert EvalRequest(config=CONFIG_COMPLETA).recording == "recorded_completa.json"
    for campos in ({"tools": True}, {"verifier": True}):
        with pytest.raises(eval_jobs.EvalRefused, match="son de la configuración correctness"):
            EvalRequest(config=CONFIG_COMPLETA, **campos)


def test_la_consola_pide_la_completa_como_candidata(monkeypatch: pytest.MonkeyPatch) -> None:
    # Es lo que corre `make eval-completa CASE=s-reembolso` dentro del eval-worker.
    pedidas: list[EvalRequest] = []

    def _run(request: EvalRequest, **_kwargs: Any) -> Any:
        pedidas.append(request)
        return eval_jobs.EvalOutcome(0)

    module = _eval_cli()
    monkeypatch.setattr(module, "run_eval", _run)
    argv = ["record", "--config", "completa", "--sink", "candidate", "--case", "s-reembolso"]
    assert module.main(argv) == 0
    assert pedidas == [
        EvalRequest(mode="record", config=CONFIG_COMPLETA, sink="candidate", cases=("s-reembolso",))
    ]


def test_grabar_la_completa_avisa_deja_una_candidata_y_se_reproduce(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    llamadas: list[str] = []
    _modelos_por_rol(monkeypatch, llamadas)
    candidata, grabaciones, runs, err = _grabar(
        EvalRequest(
            mode="record",
            config=CONFIG_COMPLETA,
            cases=("s-reembolso",),
            sink="candidate",
            origin="escritorio",
        )
    )
    # El aviso sale antes de la primera llamada y no gasta: es un ensayo sin modelo.
    assert "La grabación completa hará al menos" in err
    assert "sin tope" in err
    assert candidata.recording_name == "recorded_completa.json"
    assert candidata.config["name"] == "completa"
    assert candidata.content["config"] == "completa"
    roles = {str(call["role"]) for call in candidata.content["order"]}
    assert {"orchestrator", "verifier"} <= roles
    assert len(roles) > 5, "la completa despacha todas las personas admitidas"
    assert len(candidata.content["order"]) == len(llamadas)

    def _no(*_args: object, **_kwargs: object) -> Any:
        raise AssertionError("un replay no llama al modelo")

    monkeypatch.setattr("agent_review.models_registry.ModelRegistry.port_for", _no)
    replay = run_eval(
        EvalRequest(config=CONFIG_COMPLETA, candidate=candidata.id, origin="escritorio"),
        out=io.StringIO(),
        err=io.StringIO(),
        store=runs,
        recordings=grabaciones,
    )
    assert replay.code == 0
    run = runs.get(str(replay.run_id))
    assert run is not None
    [cell] = run.cells
    assert cell.config_name == "completa"
    assert cell.invalid == ""


def _candidata_con(
    grabaciones: MemoryRecordingStore, contenido: dict[str, Any], recording_name: str
) -> str:
    return grabaciones.add(
        case_name="s-reembolso",
        recording_name=recording_name,
        case_fingerprint=str(contenido["case_fingerprint"]),
        config={},
        model="m",
        content=contenido,
    )


@pytest.mark.parametrize(
    ("grabada", "medida", "motivo"),
    [
        (CONFIG_COMPLETA, CONFIG_GRAFO, "es de la configuración 'completa'"),
        (CONFIG_GRAFO, CONFIG_COMPLETA, "make eval-completa"),
    ],
)
def test_una_grabacion_de_otra_configuracion_sale_invalida(
    monkeypatch: pytest.MonkeyPatch, grabada: str, medida: str, motivo: str
) -> None:
    _modelos_por_rol(monkeypatch)
    candidata, _grabaciones, _runs, _err = _grabar(
        EvalRequest(
            mode="record",
            config=grabada,
            cases=("s-reembolso",),
            sink="candidate",
            origin="escritorio",
        )
    )
    grabaciones = MemoryRecordingStore()
    otra = _candidata_con(grabaciones, candidata.content, eval_jobs.default_recording(medida))
    runs = MemoryEvalRunStore()
    outcome = run_eval(
        EvalRequest(config=medida, candidate=otra),
        out=io.StringIO(),
        err=io.StringIO(),
        store=runs,
        recordings=grabaciones,
    )
    assert outcome.code == 2
    [run] = runs.list_runs()
    detalle = runs.get(str(run["id"]))
    assert detalle is not None
    [cell] = detalle.cells
    assert motivo in cell.invalid


def test_estimar_la_completa_no_llama_al_modelo(monkeypatch: pytest.MonkeyPatch) -> None:
    def _no(*_args: object, **_kwargs: object) -> Any:
        raise AssertionError("estimar no llama al modelo")

    monkeypatch.setattr("agent_review.models_registry.ModelRegistry.port_for", _no)
    estimada = eval_jobs.estimate(
        EvalRequest(mode="record", config=CONFIG_COMPLETA, cases=("s-reembolso",))
    )
    [detalle] = estimada["detail"]  # type: ignore[misc]
    assert estimada["spends"] is True
    assert estimada["orchestrator_calls"] == 3
    assert estimada["verifier_calls_max"] is None, "sin tope: no hay máximo"
    assert int(str(detalle["personas"])) > 3
    assert estimada["calls"] == 3 + int(str(estimada["reviewer_calls"]))
    assert int(str(estimada["reviewer_calls"])) >= int(str(detalle["personas"]))


@pytest.mark.parametrize(
    ("reason", "vale"),
    [
        ("verificador fallo: timeout", False),
        ("sin veredicto antes del tope", False),
        ("sin veredicto del modelo", False),
        ("no se pudo probar", True),
    ],
)
def test_una_completa_con_un_candidato_sin_juzgar_no_vale(reason: str, vale: bool) -> None:
    case = harness.load_case(GOLD / "s-reembolso")
    result = VerificationResult(finding_id="f-1", verdict=Verdict.UNPROVEN, reason=reason)
    state = {"verifications": {"f-1": result}}
    if vale:
        harness._require_complete(case, state)
        return
    with pytest.raises(harness.IncompleteMeasurement, match="f-1"):
        harness._require_complete(case, state)


def test_un_reintento_grabado_no_espera_en_replay() -> None:
    """088 AF40: un 429 grabado se reproduce sin dormir; en vivo se espera."""
    import time

    from agent_review.adapters.llm_reviewer import LlmReviewer

    case = harness.load_case(GOLD / "s-reembolso")
    recording = harness.Recording(
        case=case.name, case_fingerprint=harness.case_fingerprint(case), calls={}
    )
    roles = {"correctness": "m", "security": "m"}
    models = harness.CaseModels.mixed(
        roles,
        recording,
        case,
        lambda role: _SinLlm(),
        live_roles=["security"],
    )
    replayed, live = (LlmReviewer(llm=_SinLlm(), name=name) for name in roles)
    harness.skip_replay_waits([replayed, live], models)
    assert replayed._sleep is not time.sleep
    assert replayed._sleep(60.0) is None
    assert live._sleep is time.sleep


class _SinLlm:
    """Puerto que no se llega a llamar."""

    def complete(self, **kwargs: object) -> object:
        raise AssertionError("no se llama al modelo")
