"""Examen por nodo y veredicto con ruido (088 AF20–AF23). Fakes, sin red."""

from __future__ import annotations

import contextlib
import dataclasses
import json
from pathlib import Path

import examen
import harness
import pytest
import yaml
from harness import load_case

from agent_review.domain.models import Verdict, VerificationResult
from agent_review.eval_jobs import graph_settings
from agent_review.graph.build import _finding_id
from agent_review.models_registry import ModelRegistry
from agent_review.node_prompts import VERIFIER_INSTRUCTIONS
from agent_review.ports.llm import LlmError, LlmReply, LlmTransientError, LlmTruncatedError
from agent_review.settings import Settings

ROOT = Path(__file__).resolve().parents[2]
GOLD = ROOT / "tests" / "eval" / "gold"
REEMBOLSO = GOLD / "s-reembolso"
# El caso con más trampas verificadas (088 AF40): los tests que las cuentan van aquí.
SESION = GOLD / "m-sesion"


_VERIFICADOR = yaml.safe_dump(
    {
        "guias": {
            "verifier": {
                "instructions": "juzga el hallazgo con la cita.\n" + VERIFIER_INSTRUCTIONS,
            }
        }
    }
)
_CORRECTNESS = "guias:\n  correctness:\n    guide: revisa la logica del diff.\n"
_SELECT = "guias:\n  select:\n    guide: elige las personas de esta review de prueba.\n"


class _Live:
    def __init__(
        self,
        role: str,
        roster: tuple[str, ...] = ("correctness", "security"),
        intent: str | None = None,
    ) -> None:
        self.role = role
        self.roster = roster
        self.intent = intent
        self.usage = harness.Usage()

    def complete(self, **kwargs: object) -> LlmReply:
        self.usage.calls += 1
        self.usage.prompt += 10
        self.usage.completion += 5
        if self.role == "orchestrator":
            text = f"{kwargs.get('system', '')}\n{kwargs.get('prompt', '')}"
            if '"depth"' in text and "lite" in text:
                body = json.dumps({"depth": "full", "reason": "completo"})
            elif '{"intent"' in text:
                body = json.dumps({"intent": self.intent or "revisar el corte"})
            elif '{"reviewers"' in text:
                body = json.dumps(
                    {"reviewers": [{"role": role, "reason": "examen"} for role in self.roster]}
                )
            else:
                body = "{}"
        elif self.role == "verifier":
            body = json.dumps({"verdict": "unproven", "reason": "fake"})
        else:
            body = json.dumps({"findings": []})
        return LlmReply(text=body, prompt_tokens=10, completion_tokens=5)


class _Verifier:
    name = "fake"

    def __init__(self, verdict: Verdict) -> None:
        self.verdict = verdict
        self.usage = harness.Usage()
        self.last_cached = None
        self.last_tool_usage = None

    def verify(self, finding: object, **kwargs: object) -> VerificationResult:
        del kwargs
        self.usage.calls += 1
        item = finding  # tipado laxo: el puerto pide Finding
        # Una cita servida: la evidencia del hallazgo puede traer notas, y la
        # adjudicación no refuta con ellas.
        evidence = [f"{getattr(item, 'file', 'f')}:{getattr(item, 'line', 1)} código leído"]
        scenario = getattr(item, "failure_scenario", None) or (
            f"entrada -> {getattr(item, 'file', 'f')}:{getattr(item, 'line', 1)} -> fallo"
        )
        return VerificationResult(
            finding_id=_finding_id(item),  # type: ignore[arg-type]
            verdict=self.verdict,
            reason="fake",
            evidence=evidence,
            files_read=[str(getattr(item, "file", ""))],
            failure_scenario=scenario,
        )


class _OnlyTraps(_Verifier):
    """Confirma lo que casa un defecto esperado o tolerable y refuta el resto.

    `_verifier_counts` cuenta como falso también lo que no casa ninguna etiqueta.
    """

    def __init__(self, case: harness.Case) -> None:
        super().__init__(Verdict.CONFIRMED)
        self.case = case

    def verify(self, finding: object, **kwargs: object) -> VerificationResult:
        kind = harness.label_kind(self.case, finding)  # type: ignore[arg-type]
        trap = kind not in (harness.LBL_EXPECTED, harness.LBL_ACCEPTABLE)
        self.verdict = Verdict.REFUTED if trap else Verdict.CONFIRMED
        return super().verify(finding, **kwargs)


def _candidata(tmp_path: Path, cuerpo: str) -> Path:
    path = tmp_path / "prueba.yaml"
    path.write_text(cuerpo, encoding="utf-8")
    return path


def test_el_ruido_de_la_fabrica_deja_el_veredicto_no_concluyente() -> None:
    verdict, noise = examen.verdict_with_noise(
        [0.2, 0.8, 0.5],
        [0.55, 0.6, 0.5],
        higher_better=True,
    )
    assert noise == pytest.approx(0.6)
    assert verdict == "no concluyente"
    mejora, _ = examen.verdict_with_noise([0.4, 0.4, 0.4], [0.9, 0.9, 0.9], higher_better=True)
    assert mejora == "mejora"
    igual, _ = examen.verdict_with_noise([0.4, 0.5], [0.4, 0.5], higher_better=True)
    assert igual == "no concluyente"


def test_un_caso_sin_completa_sale_invalido(tmp_path: Path) -> None:
    origen = GOLD / "s-reintento"
    destino = tmp_path / "s-reintento"
    destino.mkdir()
    for name in ("labels.yaml", "diff.patch"):
        (destino / name).write_text((origen / name).read_text(encoding="utf-8"), encoding="utf-8")
    report = examen.exam_case(
        destino,
        node="verifier",
        candidata=_candidata(tmp_path, "diales:\n  verifier_max_findings: 10\n"),
        k=1,
        live=lambda role, settings: _Live(role),
        live_verifier=lambda settings: _Verifier(Verdict.UNPROVEN),
    )
    assert report.invalid == "sin completa"
    assert report.verdict == "invalida"


@pytest.mark.skipif(
    not (SESION / "recorded_completa.json").is_file(),
    reason="m-sesion aún no tiene recorded_completa.json",
)
def test_el_examen_del_verificador_cuenta_trampas_y_verdaderos(tmp_path: Path) -> None:
    report = examen.exam_case(
        SESION,
        node="verifier",
        candidata=_candidata(
            tmp_path,
            _VERIFICADOR,
        ),
        k=2,
        live=lambda role, settings: _Live(role),
        live_verifier=lambda settings: _Verifier(Verdict.REFUTED),
    )
    assert report.invalid == "", report.invalid
    assert report.factory["traps"] is not None
    assert report.factory["truths"] is not None
    assert report.factory["traps"] and report.factory["traps"] >= 1
    assert report.factory["traps_refuted"] == 1.0
    assert report.verdict == "no concluyente"
    text = examen.format_report(report)
    assert "nodo=verifier" in text and "traps_refuted" in text


@pytest.mark.skipif(
    not (SESION / "recorded_completa.json").is_file(),
    reason="m-sesion aún no tiene recorded_completa.json",
)
def test_el_examen_del_verificador_distingue_candidata_que_no_refuta(tmp_path: Path) -> None:
    case = harness.load_case(SESION)

    def pick(settings: Settings) -> _Verifier:
        changed = "juzga el hallazgo" in (
            (settings.node_prompts.get("verifier") or {}).get("instructions") or ""
        )
        return _OnlyTraps(case) if changed else _Verifier(Verdict.CONFIRMED)

    report = examen.exam_case(
        SESION,
        node="verifier",
        candidata=_candidata(
            tmp_path,
            _VERIFICADOR,
        ),
        k=1,
        live=lambda role, settings: _Live(role),
        live_verifier=pick,
    )
    assert report.invalid == "", report.invalid
    assert report.factory["traps_refuted"] == 0.0
    assert report.candidate["traps_refuted"] == 1.0
    # Refuta las trampas y respeta los defectos reales: eso es mejorar.
    assert report.candidate["true_refuted"] == 0.0
    assert report.verdict == "mejora"


@pytest.mark.skipif(
    not (REEMBOLSO / "recorded_completa.json").is_file(),
    reason="s-reembolso aún no tiene recorded_completa.json",
)
def test_el_examen_del_orquestador_mide_roster_util_y_despachadas(tmp_path: Path) -> None:
    report = examen.exam_case(
        REEMBOLSO,
        node="orchestrator",
        candidata=_candidata(
            tmp_path,
            "guias:\n  select:\n    guide: elige las personas de esta review de prueba.\n",
        ),
        k=1,
        live=lambda role, settings: _Live(
            role, roster=("correctness", "arch"), intent="una intención que no está grabada"
        ),
    )
    assert report.invalid == "", report.invalid
    assert report.factory["roster_recall"] is not None
    assert report.factory["dispatched"] == 2.0
    case = load_case(REEMBOLSO)
    recording = harness.Recording.load(REEMBOLSO / "recorded_completa.json")
    settings = graph_settings(case)
    models = dict(ModelRegistry.from_settings(settings, gated=False).roles)
    replay = harness.CaseModels.replay(models, recording, case)
    completa = harness.run_graph_case(case, settings=settings, models=replay, completa=True)
    useful = examen.useful_roster(case, completa)
    assert useful
    assert useful & {"correctness", "api_contract", "arch"}


@pytest.mark.skipif(
    not (REEMBOLSO / "recorded_completa.json").is_file(),
    reason="s-reembolso aún no tiene recorded_completa.json",
)
def test_el_examen_de_una_persona_corre_con_el_resto_en_replay(tmp_path: Path) -> None:
    report = examen.exam_case(
        REEMBOLSO,
        node="correctness",
        candidata=_candidata(
            tmp_path,
            "guias:\n  correctness:\n    guide: revisa la logica del diff.\n",
        ),
        k=1,
        live=lambda role, settings: _Live(role),
    )
    assert report.invalid == "", report.invalid
    assert report.sample == "insuficiente"
    assert report.verdict == "muestra insuficiente"
    assert report.factory_passes[0].calls >= 1


class _Caido(_Live):
    """El proveedor rechaza la credencial en cada llamada."""

    def complete(self, **kwargs: object) -> LlmReply:
        raise LlmError("401 credencial rechazada")


@pytest.mark.parametrize(
    ("node", "cuerpo"),
    [
        ("security", "guias:\n  security:\n    guide: revisa los permisos del diff.\n"),
        ("verifier", _VERIFICADOR),
        ("orchestrator", _SELECT),
    ],
)
@pytest.mark.parametrize("cae", ["fabrica", "candidata"])
def test_un_fallo_del_proveedor_invalida_y_no_puntua(
    tmp_path: Path, node: str, cuerpo: str, cae: str
) -> None:
    base = graph_settings(load_case(GOLD / "m-sesion")).node_prompts
    vivos: list[str] = []

    def live(role: str, settings: Settings) -> _Live:
        lado = "fabrica" if settings.node_prompts == base else "candidata"
        vivos.append(lado)
        return _Caido(role) if lado == cae else _Live(role)

    report = examen.exam_case(
        GOLD / "m-sesion", node=node, candidata=_candidata(tmp_path, cuerpo), k=2, live=live
    )
    assert report.verdict == "invalida"
    assert report.invalid
    # Se para en la primera pasada caída: no se pagan las demás.
    assert vivos == (["fabrica"] if cae == "fabrica" else ["fabrica"] * 2 + ["candidata"])


def test_el_coste_en_vivo_del_nodo_sale_aparte(tmp_path: Path) -> None:
    class SinUsage:
        def __init__(self, role: str) -> None:
            self._inner = _Live(role)

        def complete(self, **kwargs: object) -> LlmReply:
            return self._inner.complete(**kwargs)

    report = examen.exam_case(
        REEMBOLSO,
        node="correctness",
        candidata=_candidata(tmp_path, _CORRECTNESS),
        k=1,
        live=lambda role, settings: SinUsage(role),
    )
    [pasada] = report.factory_passes
    assert pasada.live_calls >= 1
    assert pasada.live_tokens == 15 * pasada.live_calls
    assert pasada.calls > pasada.live_calls
    assert f"en vivo: fábrica llamadas={pasada.live_calls}" in examen.format_report(report)


def test_el_minimo_de_etiquetas_se_cuenta_sumando_los_casos(tmp_path: Path) -> None:
    sin_completa = tmp_path / "l-despensa"
    sin_completa.mkdir()
    for name in ("labels.yaml", "diff.patch"):
        texto = (GOLD / "l-despensa" / name).read_text(encoding="utf-8")
        (sin_completa / name).write_text(texto, encoding="utf-8")
    reports = examen.exam(
        node="correctness",
        candidata=_candidata(tmp_path, _CORRECTNESS),
        cases=[GOLD / "m-pedido", GOLD / "m-sesion", GOLD / "s-reembolso", sin_completa],
        k=1,
        live=lambda role, settings: _Live(role),
    )
    medidos = [item for item in reports if not item.invalid]
    assert all(item.sample == "insuficiente" for item in medidos)
    joint = examen.aggregate(reports)
    assert joint.labels == sum(item.labels for item in medidos) >= harness.MIN_ROLE_LABELS
    assert joint.sample == "ok"
    assert joint.verdict == "no concluyente"
    assert joint.measured == ("m-pedido", "m-sesion", "s-reembolso")
    assert joint.excluded == ("l-despensa (sin completa)",)


def test_el_conjunto_suma_recuentos_y_no_promedia_casos() -> None:
    def report(case: str, labels: int, tp_factory: int, tp_candidata: int) -> examen.ExamReport:
        def pasada(tp: int) -> examen.PassScore:
            counts = {"labels": labels, "tp": tp, "fp": 0, "fp_labeled": 0, "repeated": 0}
            return examen.PassScore(
                metrics=examen._ratios("correctness", counts),  # noqa: SLF001
                counts=counts,
            )

        return examen.ExamReport(
            case=case,
            node="correctness",
            candidata="x",
            k=1,
            verdict="",
            labels=labels,
            factory_passes=[pasada(tp_factory)],
            candidate_passes=[pasada(tp_candidata)],
        )

    joint = examen.aggregate([report("a", 9, 3, 6), report("b", 1, 1, 1)])
    assert joint.factory["recall"] == 0.4
    assert joint.candidate["recall"] == 0.7
    assert joint.verdict == "mejora"
    with pytest.raises(ValueError, match="no hay informes"):
        examen.aggregate([])


def test_el_examen_ensena_los_repetidos_y_no_deciden() -> None:
    # 092 D7: la candidata encuentra más y repite más. Sigue siendo `mejora`, a la vista.
    def pasada(tp: int, repeated: int) -> examen.PassScore:
        counts = {"labels": 10, "tp": tp, "fp": 0, "fp_labeled": 0, "repeated": repeated}
        return examen.PassScore(
            metrics=examen._ratios("correctness", counts),  # noqa: SLF001
            counts=counts,
        )

    def caso(name: str) -> examen.ExamReport:
        return examen.ExamReport(
            case=name,
            node="correctness",
            candidata="x",
            k=1,
            verdict="",
            labels=10,
            factory_passes=[pasada(5, 1)],
            candidate_passes=[pasada(6, 15)],
        )

    joint = examen.aggregate([caso("a"), caso("b")])
    assert joint.verdict == "mejora"
    assert (joint.factory["repeated"], joint.candidate["repeated"]) == (2.0, 30.0)
    assert "repeated: fábrica=2.0000 candidata=30.0000" in examen.format_report(joint)


def test_refutar_un_duplicado_de_un_defecto_real_es_un_error(tmp_path: Path) -> None:
    case = load_case(GOLD / "m-sesion")
    report = examen.exam_case(
        GOLD / "m-sesion",
        node="verifier",
        candidata=_candidata(tmp_path, _VERIFICADOR),
        k=1,
        live=lambda role, settings: _Live(role),
        live_verifier=lambda settings: _Verifier(Verdict.REFUTED),
    )
    assert report.invalid == "", report.invalid
    # Más verdaderos que etiquetas: los hallazgos repetidos de un defecto cuentan.
    assert report.factory["truths"] is not None
    assert report.factory["truths"] > len(case.expected)
    # No llega a 1: el grafo no deja refutar un asunto protegido.
    assert report.factory["true_refuted"]


def test_un_hallazgo_ambiguo_invalida_la_pasada_sin_reventar(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def ambiguo(*_args: object) -> dict[str, int]:
        raise ValueError("el caso es ambiguo (ADR-0025)")

    monkeypatch.setattr(examen, "_counts", ambiguo)
    report = examen.exam_case(
        REEMBOLSO,
        node="correctness",
        candidata=_candidata(tmp_path, _CORRECTNESS),
        k=1,
        live=lambda role, settings: _Live(role),
    )
    assert report.verdict == "invalida"
    assert "ambiguo" in report.invalid
    # Lo pagado se dice aunque la pasada no valga.
    assert report.factory_passes[0].live_calls >= 1


def test_la_consola_no_empieza_con_una_candidata_mala(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def pagar(*_args: object) -> None:
        raise AssertionError("no se llama al modelo")

    monkeypatch.setattr(examen, "_one_pass", pagar)
    mala = _candidata(tmp_path, "diales:\n  verifier_max_findings: veinte\n")
    assert examen.main(["--nodo", "verifier", "--candidata", str(mala)]) == 2
    assert "se espera un entero" in capsys.readouterr().err
    modelo = _candidata(tmp_path, "modelos:\n  security: no-existe\n")
    assert examen.main(["--nodo", "security", "--candidata", str(modelo)]) == 2
    assert "no esta declarado" in capsys.readouterr().err


def test_un_fallo_que_se_recupera_no_invalida() -> None:
    class Intermitente:
        def __init__(self) -> None:
            self.errores: list[Exception | None] = [
                LlmTransientError("503"),
                None,
                LlmError("400"),
                None,
                LlmTruncatedError("sin contenido"),
            ]

        def complete(self, **_kwargs: object) -> LlmReply:
            error = self.errores.pop(0)
            if error is not None:
                raise error
            return LlmReply(text="{}", prompt_tokens=1, completion_tokens=1)

    port = examen.LivePort(Intermitente())  # type: ignore[arg-type]
    vistos: list[str] = []
    for prompt in ("a", "otro", "b", "b", "c"):
        with contextlib.suppress(LlmError):
            port.complete(system="s", prompt=prompt)
        vistos.append(port.failure)
    # El transitorio se borra al responder algo después; el permanente, solo si
    # responde ese prompt; una salida truncada no es un fallo del proveedor.
    assert vistos == ["503", "", "400", "", ""]
    assert port.usage.calls == 2


def test_el_examen_no_cuenta_como_falso_lo_que_el_nodo_repite() -> None:
    # 092 HR3: la misma regla que el informe. Repetir una trampa sí es falso.
    case = load_case(SESION)
    rec = harness.Recording.load(SESION / "recorded_completa.json")
    settings = graph_settings(case)
    models = dict(ModelRegistry.from_settings(settings, gated=False).roles)
    _report, run = harness.evaluate_graph_detail(
        case,
        settings=settings,
        models=harness.CaseModels.replay(models, rec, case),
        recording=rec,
        config=harness.CONFIG_COMPLETA,
    )
    own = [item for item in run.findings if harness.persona_of(item, run.sources) == "correctness"]
    unique = examen._counts(case, run, "correctness", frozenset())  # noqa: SLF001
    doubled = dataclasses.replace(
        run,
        findings=[
            *run.findings,
            *(item.model_copy(update={"id": f"{item.id}-bis"}) for item in own),
        ],
    )
    twice = examen._counts(case, doubled, "correctness", frozenset())  # noqa: SLF001
    falsos = [item for item in own if harness.label_kind(case, item) in (None, "must_not_report")]
    assert twice["tp"] == unique["tp"] > 0
    assert twice["fp"] == unique["fp"] + len(falsos)
    assert twice["repeated"] > unique["repeated"]
    assert len(falsos) < len(own), "el caso ya no tiene aciertos que repetir"
