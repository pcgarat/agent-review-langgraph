"""Barrido sin coste (088 AF17, AF18). Fakes y, si está, replay de s-reembolso."""

from __future__ import annotations

import json
from pathlib import Path

import barrido
import harness
import pytest
from harness import Recording, case_fingerprint, load_case

from agent_review.domain.models import AutofixClass, Finding, Owner, Severity
from agent_review.models_registry import ModelRegistry
from agent_review.ports.llm import LlmReply
from agent_review.settings import Settings

ROOT = Path(__file__).resolve().parents[2]
GOLD = ROOT / "tests" / "eval" / "gold"
REEMBOLSO = GOLD / "s-reembolso"


class _PorRol:
    def __init__(self, role: str) -> None:
        self.role = role

    def complete(self, **kwargs: object) -> LlmReply:
        if self.role == "orchestrator":
            text = f"{kwargs.get('system', '')}\n{kwargs.get('prompt', '')}"
            if '"depth"' in text and "lite" in text:
                body = json.dumps({"depth": "focused", "reason": "poco"})
            elif '{"intent"' in text:
                body = json.dumps({"intent": "revisar el corte"})
            elif '{"reviewers"' in text:
                body = json.dumps(
                    {
                        "reviewers": [
                            {"role": "correctness", "reason": "logica"},
                            {"role": "security", "reason": "rutas"},
                        ]
                    }
                )
            else:
                body = "{}"
        elif self.role == "verifier":
            body = json.dumps({"verdict": "unproven", "reason": "no se pudo probar"})
        else:
            body = json.dumps(
                {
                    "findings": [
                        {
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
                    ]
                }
            )
        return LlmReply(text=body, prompt_tokens=10, completion_tokens=5)


def _settings() -> Settings:
    return Settings(database_url="", redis_url="", review_tools_roles="")


def _grabar_completa(case_dir: Path, settings: Settings) -> Recording:
    case = load_case(case_dir)
    roles = ModelRegistry.from_settings(settings, gated=False).roles
    recording = Recording(
        case=case.name,
        case_fingerprint=case_fingerprint(case),
        calls={},
        config=harness.CONFIG_COMPLETA,
    )
    models = harness.CaseModels.recording(roles, recording, lambda role: _PorRol(role))
    harness.run_graph_case(case, settings=settings, models=models, completa=True)
    return recording


def test_un_caso_sin_completa_sale_invalido_sin_romper(tmp_path: Path) -> None:
    origen = GOLD / "s-reintento"
    destino = tmp_path / "s-reintento"
    destino.mkdir()
    for name in ("labels.yaml", "diff.patch"):
        (destino / name).write_text((origen / name).read_text(encoding="utf-8"), encoding="utf-8")
    rows = barrido.sweep_case(destino, settings=_settings())
    assert len(rows) == 1
    assert rows[0].invalid == "sin completa"


def test_la_rejilla_es_uno_a_uno_y_no_cartesiana() -> None:
    settings = _settings()
    variants = barrido.grid(
        factory=("correctness", "security"),
        door=("correctness", "security", "testing"),
        settings=settings,
    )
    names = [item.name for item in variants]
    assert names[0] == "fabrica" and names[1] == "puerta"
    assert "sin:security" in names
    assert "con:testing" in names
    assert "sin:correctness" not in names
    assert "sin:arch" not in names
    ejes = {item.axis for item in variants}
    assert ejes == {
        "roster",
        "verifier_max_findings",
        "umbral",
        "severity_gate",
        "publish_quota",
        "max_inline",
    }
    # Uno a uno: ninguna variante mueve dos ejes a la vez.
    for item in variants:
        moved = [
            item.roster is not None and item.axis == "roster",
            item.verifier_max_findings is not None,
            item.umbral is not None,
            item.severity_gate is not None,
            item.publish_quota is not None,
            item.max_inline is not None,
        ]
        if item.name in {"fabrica", "puerta"}:
            continue
        assert sum(bool(flag) for flag in moved) == 1


def test_el_barrido_con_fakes_adjunta_veredicto_y_da_recall_unico(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _settings()
    recording = _grabar_completa(REEMBOLSO, settings)
    destino = tmp_path / "s-reembolso"
    _copiar_caso(REEMBOLSO, destino)
    recording_path = destino / "recorded_completa.json"
    recording_path.write_text(recording.dump(), encoding="utf-8")
    rows = barrido.sweep_case(destino, settings=settings)
    valid = [row for row in rows if not row.invalid]
    assert valid, [row.invalid for row in rows]
    factory = next(row for row in valid if row.variant == "fabrica")
    assert factory.report["merged"]["recall"] is not None
    assert factory.unique
    assert any(data["calls"] >= 1 for data in factory.unique.values())
    table = barrido.format_table(rows)
    assert "fabrica" in table and "unico" in table
    assert "recall/precision/trampas/repetidos" in table
    # Varias personas dicen lo mismo con el mismo título: el merge las funde y no repiten.
    assert factory.report["merged"]["repeated"] == 0
    assert barrido._cell(  # noqa: SLF001
        {"recall": 1.0, "precision": 0.5, "fp_labeled": 2, "repeated": 7}
    ) == ("1.00/0.50/2/7")


def test_una_llamada_que_falta_invalida_la_variante(tmp_path: Path) -> None:
    settings = _settings()
    recording = _grabar_completa(REEMBOLSO, settings)
    order = [call for call in (recording.order or ()) if call.role != "security"]
    mutilada = Recording(
        case=recording.case,
        case_fingerprint=recording.case_fingerprint,
        calls=recording.calls,
        order=order,
        config=recording.config,
    )
    destino = tmp_path / "s-reembolso"
    _copiar_caso(REEMBOLSO, destino)
    (destino / "recorded_completa.json").write_text(mutilada.dump(), encoding="utf-8")
    rows = barrido.sweep_case(destino, settings=settings)
    assert rows and all(row.invalid for row in rows)
    motivo = rows[0].invalid
    assert "security" in motivo or "prompt" in motivo or "grabacion" in motivo


def test_depth_lite_sale_invalida() -> None:
    row = barrido._run_variant(  # noqa: SLF001
        load_case(REEMBOLSO),
        _settings(),
        {},
        Recording(case="s-reembolso", case_fingerprint="x", calls={}, config="completa"),
        barrido._GroupIndex(groups=[], sources={}, verdicts=[], spend=[], files={}),
        barrido.Variant(name="lite", axis="roster", depth="lite"),
        {},
    )
    assert "full" in row.invalid


def test_depth_focused_sale_invalida() -> None:
    row = barrido._run_variant(  # noqa: SLF001
        load_case(REEMBOLSO),
        _settings(),
        {},
        Recording(case="s-reembolso", case_fingerprint="x", calls={}, config="completa"),
        barrido._GroupIndex(groups=[], sources={}, verdicts=[], spend=[], files={}),
        barrido.Variant(name="focused", axis="roster", depth="focused"),
        {},
    )
    assert "full" in row.invalid


@pytest.mark.skipif(
    not (REEMBOLSO / "recorded_completa.json").is_file(),
    reason="s-reembolso aún no tiene recorded_completa.json",
)
def test_el_replay_de_s_reembolso_barre_sin_red() -> None:
    rows = barrido.sweep_case(REEMBOLSO)
    factory = next(row for row in rows if row.variant == "fabrica")
    assert factory.invalid == "", factory.invalid
    assert factory.unique
    merged = factory.report["merged"]
    assert merged["recall"] == 1.0
    # Los que repiten el defecto no son falsos (092 D1). En `merged` queda además uno que el
    # verificador no confirmó: no llega a publicarse.
    assert factory.report["published"]["precision"] == 1.0
    assert merged["fp_labeled"] == 0
    # Tres personas casan la única etiqueta: recall 1 y único 0 no se contradicen.
    assert factory.unique["correctness"]["unique"] == 0
    assert factory.unique["api_contract"]["recall"] == 1.0
    cero = next(row for row in rows if row.variant == "max_inline:0")
    assert cero.inlined == 0
    # En la fábrica el defecto queda en P3: sale en el resumen y no en línea.
    assert factory.report["published"]["recall"] == 1.0
    # Donde sí sale en línea, `max_inline:0` lo quita.
    pedido = {row.variant: row.inlined for row in barrido.sweep_case(GOLD / "m-pedido")}
    assert pedido["fabrica"] >= 1
    assert pedido["max_inline:0"] == 0
    for case_dir in sorted(path for path in GOLD.iterdir() if path.is_dir()):
        if (case_dir / "recorded_completa.json").is_file():
            continue
        skipped = barrido.sweep_case(case_dir)
        assert skipped[0].invalid == "sin completa", case_dir.name


@pytest.mark.skipif(
    not (REEMBOLSO / "recorded_completa.json").is_file(),
    reason="s-reembolso aún no tiene recorded_completa.json",
)
def test_un_grupo_de_merge_ambiguo_invalida_la_variante() -> None:
    from agent_review.eval_jobs import graph_settings
    from agent_review.models_registry import ModelRegistry

    case = load_case(REEMBOLSO)
    settings = graph_settings(case)
    models = dict(ModelRegistry.from_settings(settings, gated=False).roles)
    recording = Recording.load(REEMBOLSO / "recorded_completa.json")
    index, _run, factory, _door = barrido._completa_index(  # noqa: SLF001
        case, settings, models, recording
    )
    ambiguo = barrido._GroupIndex(  # noqa: SLF001
        groups=index.groups + index.groups,
        sources=index.sources,
        verdicts=index.verdicts + index.verdicts,
        spend=index.spend + index.spend,
        files=index.files,
    )
    row = barrido._run_variant(  # noqa: SLF001
        case,
        settings,
        models,
        recording,
        ambiguo,
        barrido.Variant(name="fabrica", axis="roster", roster=factory),
        {},
    )
    assert "ambiguo" in row.invalid


def test_el_coste_de_cada_veredicto_suma_el_del_verificador() -> None:
    # Un veredicto son varios turnos: repartir una llamada a cada uno perdía el resto.
    from agent_review.eval_jobs import graph_settings

    case_dir = GOLD / "m-sesion"
    case = load_case(case_dir)
    settings = graph_settings(case)
    models = dict(ModelRegistry.from_settings(settings, gated=False).roles)
    recording = Recording.load(case_dir / "recorded_completa.json")
    index, run, _factory, _door = barrido._completa_index(  # noqa: SLF001
        case, settings, models, recording
    )
    grabadas = [call for call in recording.order or () if call.role == "verifier"]
    # Los hallazgos de un sitio comparten llamada (096 D3): se suma una vez.
    por_llamada = dict(zip(index.calls, index.spend, strict=True))
    assert sum(item.calls for item in por_llamada.values()) == len(grabadas)
    assert sum(item.total for item in por_llamada.values()) == sum(
        call.prompt_tokens + call.completion_tokens for call in grabadas
    )
    assert len(grabadas) > len(por_llamada)
    assert len(por_llamada) < len(run.verifications)


def _copiar_caso(origen: Path, destino: Path) -> None:
    import shutil

    shutil.copytree(origen, destino, ignore=shutil.ignore_patterns("recorded*.json"))


def test_el_barrido_reproduce_los_defectos_grabados_y_cobra_la_llamada_una_vez() -> None:
    # 096 D3: los `defect_ids` de la grabación se traducen a los hallazgos de la variante.
    from agent_review.domain.models import (
        AutofixClass,
        Finding,
        Owner,
        Severity,
        Verdict,
        VerificationResult,
    )

    def hallazgo(name: str, line: int) -> Finding:
        return Finding(
            id=name,
            title=f"titulo {name}",
            severity=Severity.P1,
            file="a.py",
            line=line,
            why_it_matters="falla",
            autofix_class=AutofixClass.ADVISORY,
            owner=Owner.HUMAN,
            confidence=75,
            evidence=[f"a.py:{line} x"],
            failure_scenario=f"entrada -> a.py:{line} -> malo",
        )

    def veredicto(name: str, *defect: str) -> VerificationResult:
        return VerificationResult(
            finding_id=name, verdict=Verdict.REFUTED, reason="ok", defect_ids=list(defect)
        )

    a, b, c = hallazgo("a", 1), hallazgo("b", 2), hallazgo("c", 3)
    index = barrido._GroupIndex(  # noqa: SLF001
        groups=[[a], [b], [c]],
        sources={"a": "correctness", "b": "security", "c": "testing"},
        verdicts=[veredicto("a", "a", "b"), veredicto("b", "a", "b"), veredicto("c")],
        spend=[harness.Usage(prompt=10, calls=2)] * 3,
        files={},
        calls=["a", "a", "a"],
    )
    verifier = barrido.SweepVerifier(index)
    results = verifier.verify_site([a, b, c], repo="r", head_sha="h")
    assert [item.defect_ids for item in results] == [["a", "b"], ["a", "b"], []]
    assert (verifier.usage.calls, verifier.usage.prompt) == (2, 10)
    # Sin la persona de `a`, el defecto se queda con uno solo: no hay nada que fundir.
    sin_a = barrido.SweepVerifier(index).verify_site([b, c], repo="r", head_sha="h")
    assert [item.defect_ids for item in sin_a] == [[], []]


def test_el_barrido_repite_los_grupos_del_agrupador_grabado() -> None:
    # 096 D10: dos pasadas con el mismo prompt se graban y se sirven en su orden.
    from agent_review.adapters.llm_grouper import LlmGrouper

    case = load_case(REEMBOLSO)
    recording = Recording(
        case=case.name, case_fingerprint=case_fingerprint(case), calls={}, config="completa"
    )
    replies = ['{"groups": [[0, 1]]}', '{"groups": [[1, 2]]}']

    class Vivo:
        def complete(self, **kwargs: object) -> LlmReply:
            return LlmReply(text=replies.pop(0), prompt_tokens=10, completion_tokens=5)

    a, b, c, nuevo = (_en_otra_linea(name, n * 50) for n, name in enumerate(("a", "b", "c", "z")))
    LlmGrouper(harness.RecordingLlm(Vivo(), recording, role="grouper")).group([a, b, c])
    port = harness.ReplayLlm(recording, case, role="grouper")
    recorder = barrido.GroupRecorder(LlmGrouper(port))
    assert recorder.group([a, b, c]).groups == ((0, 1, 2),)

    index = barrido._GroupIndex(  # noqa: SLF001
        groups=[[a], [b], [c]],
        sources={},
        verdicts=[None] * 3,
        spend=[harness.Usage()] * 3,
        files={},
        joined=recorder.joined,
        joined_spend=port.usage,
    )
    # Con otros candidatos no hay llamada que case: los grupos se traducen.
    grouper = barrido.SweepGrouper(index)
    assert grouper.group([nuevo, c, a]).groups == ((1, 2),)
    assert (grouper.usage.calls, grouper.usage.total) == (2, 30)
    assert barrido.SweepGrouper(index).group([nuevo, c]).groups == ()


def _en_otra_linea(name: str, line: int) -> Finding:
    return Finding(
        id=name,
        title=f"titulo {name}",
        severity=Severity.P1,
        file="a.py",
        line=line + 1,
        why_it_matters="falla",
        autofix_class=AutofixClass.ADVISORY,
        owner=Owner.HUMAN,
        confidence=75,
        evidence=[f"a.py:{line + 1} x"],
        failure_scenario="entrada -> malo",
    )
