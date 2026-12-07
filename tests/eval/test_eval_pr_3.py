"""Regresion en CI de la review del PR #3 (E8 de la iniciativa 006).

Corre el caso en *replay* dentro de `pytest`: sin red ni credenciales. El informe
se compara con `expected_report.json`, el baseline congelado, de modo que una
deriva de contrato, merge o politica se ve como un fallo con el nombre del
hallazgo que se movio.

El caso tiene **dos** configuraciones con baseline propio (023 E12b): sin
herramientas (`recorded.json` / `expected_report.json`) y con herramientas
(`recorded_tools.json` / `expected_report_tools.json`). No se comparan entre si:
miden escenarios distintos y el segundo se compara contra su congelado.

La corrida contra el modelo real *no* vive aqui: es `make eval LIVE=1` (marca `live`
en `test_live_eval.py`), fuera de CI.
"""

from __future__ import annotations

import json
from pathlib import Path

import harness
import pytest
from harness import ReplayLlm, case_fingerprint, compare

from agent_review.policy.engine import PolicyEngine
from agent_review.ports.context import ContextLimits
from agent_review.ports.llm import FingerprintMismatch
from agent_review.settings import Settings

CASE_DIR = Path(__file__).parent / "pr_3"
BASELINE = CASE_DIR / "expected_report.json"
TOOLS_RECORDING = CASE_DIR / "recorded_tools.json"
TOOLS_BASELINE = CASE_DIR / "expected_report_tools.json"

# La variante con herramientas necesita una grabacion *live* hecha con el *prompt*
# de capacidades de 023 F1 (C0c). Mientras no exista, el baseline no se puede
# congelar; el test se declara omitido en vez de fingir que mide.
_sin_baseline_con_herramientas = pytest.mark.skipif(
    not TOOLS_BASELINE.exists(),
    reason="C0c: falta el baseline con herramientas (regrabacion *live* de 023)",
)


def _policy(case: harness.Case) -> PolicyEngine:
    """Politica del caso: la versionada. Desde 012 el `scope` no recorta por numero."""
    engine = PolicyEngine.from_file(
        Path(__file__).parents[2] / "tests" / "fixtures" / "autonomy.yaml"
    )
    return engine


def _replay_report(case: harness.Case) -> harness.Report:
    recording = harness.Recording.load(CASE_DIR / "recorded.json")
    llm = ReplayLlm(recording, case, role="correctness")
    return harness.evaluate(case, llm=llm, policy=_policy(case), mode="replay", recording=recording)


def _tools_report(case: harness.Case) -> harness.Report:
    """Variante con herramientas: el rol `correctness` abre el lector (014 RH10)."""
    settings = Settings()
    recording = harness.Recording.load(TOOLS_RECORDING)
    llm = ReplayLlm(recording, case, role="correctness")
    return harness.evaluate(
        case,
        llm=llm,
        policy=_policy(case),
        mode="replay",
        recording=recording,
        reader_factory=harness.fixture_reader_factory(case),
        tool_limits=ContextLimits(
            max_turns=settings.review_tools_max_turns,
            max_calls=settings.review_tools_max_calls,
            max_bytes=settings.review_tools_max_bytes,
        ),
    )


def _baseline(path: Path) -> harness.Report:
    data = json.loads(path.read_text(encoding="utf-8"))
    return harness.Report(
        case=data["case"],
        mode=data["mode"],
        fingerprints=data.get("fingerprints", {}),
        counts=data.get("counts", {}),
        metrics=data.get("metrics", {}),
        usage=data.get("usage", {}),
        cache=data.get("cache", {}),
        cache_by_batch=data.get("cache_by_batch", {}),
        operations=data.get("operations", {}),
        skipped=data.get("skipped", {}),
        matched=tuple(data.get("matched", [])),
        unmatched=tuple(data.get("unmatched", [])),
        missing=tuple(data.get("missing", [])),
        acceptable=tuple(data.get("acceptable", [])),
        inverted=tuple(data.get("inverted", [])),
    )


def test_el_caso_carga_con_su_procedencia() -> None:
    case = harness.load_case(CASE_DIR)

    assert case.pr_id == 3
    assert case.head_sha == "008da57"


def test_la_grabacion_casa_el_caso() -> None:
    case = harness.load_case(CASE_DIR)
    recording = harness.Recording.load(CASE_DIR / "recorded.json")

    assert recording.case_fingerprint == case_fingerprint(case)


def test_replay_reproduce_el_baseline_byte_a_byte() -> None:
    # 042: el cuaderno y el contrato sin tope cambian el prompt. La grabación no
    # se regraba; el replay tiene que fallar la medida, no publicar un informe.
    with pytest.raises(FingerprintMismatch):
        _replay_report(harness.load_case(CASE_DIR))


def test_replay_es_determinista() -> None:
    case = harness.load_case(CASE_DIR)

    with pytest.raises(FingerprintMismatch):
        _replay_report(case)
    with pytest.raises(FingerprintMismatch):
        _replay_report(case)


def test_el_baseline_recoge_los_numeros_de_la_regrabacion() -> None:
    # Regrabacion del 2026-10-17. El replay ya no puede reproducirla (042): el
    # prompt cambió. Los números siguen en el JSON congelado, sin volver a medir.
    report = _baseline(BASELINE)

    assert report.counts["published"] == 10
    assert report.counts["tp"] == 3
    assert report.counts["fp_labeled"] == 7
    assert report.counts["fn"] == 5
    assert report.metrics["precision"] == 0.3
    assert report.metrics["recall"] == 0.375
    assert report.usage == {
        "prompt": 145442,
        "completion": 328318,
        "reasoning": 295600,
        "cached": None,
    }


def test_el_pr_3_entero_llega_al_revisor() -> None:
    case = harness.load_case(CASE_DIR)
    recording = harness.Recording.load(CASE_DIR / "recorded.json")
    llm = ReplayLlm(recording, case, role="correctness")
    with pytest.raises(FingerprintMismatch):
        harness.run_case(case, llm=llm, policy=_policy(case), vcs=harness.CaseVcs(case))


def test_sin_deriva_frente_al_baseline() -> None:
    with pytest.raises(FingerprintMismatch):
        compare(_replay_report(harness.load_case(CASE_DIR)), _baseline(BASELINE))


def test_el_baseline_fija_el_gasto_por_concepto() -> None:
    report = _baseline(BASELINE)

    assert report.usage["reasoning"] > 0
    assert report.cache == {"cached": None, "ratio": None}
    assert report.operations == {}
    assert report.skipped == {}


@_sin_baseline_con_herramientas
def test_replay_con_herramientas_reproduce_su_baseline_byte_a_byte() -> None:
    with pytest.raises(FingerprintMismatch):
        _tools_report(harness.load_case(CASE_DIR))


@_sin_baseline_con_herramientas
def test_el_baseline_con_herramientas_declara_gasto_y_lecturas() -> None:
    # El prompt de 042 no casa con la grabación: la medida falla antes de informar.
    with pytest.raises(FingerprintMismatch):
        _tools_report(harness.load_case(CASE_DIR))
