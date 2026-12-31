"""E1: el harness carga un caso versionado y conserva su procedencia.

El caso de estos tests es un *fixture de juguete*: valida la forma del harness, no
el gold set (ese vive en `gold/`). Sin red, sin grafo.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import replace
from pathlib import Path

import banco
import harness
import pytest
import yaml
from harness import (
    Case,
    CaseVcs,
    FingerprintMismatch,
    IncompleteMeasurement,
    Label,
    Recording,
    RecordingLlm,
    ReplayLlm,
    Report,
    Verdict,
    case_fingerprint,
    compare,
    coverage_of,
    evaluate,
    load_case,
    match,
    measure,
    normalize,
    prompt_fingerprint,
    record_call,
    run_case,
    to_json,
)

from agent_review.domain.models import (
    AutofixClass,
    Finding,
    Owner,
    Severity,
    SkipReason,
    VerificationResult,
)
from agent_review.domain.models import Verdict as Veredicto
from agent_review.policy.engine import PolicyEngine
from agent_review.ports.llm import (
    LlmContextWindowError,
    LlmError,
    LlmReply,
    LlmTruncatedError,
)


def _write_case(root: Path, labels: dict) -> Path:
    (root / "labels.yaml").write_text(yaml.safe_dump(labels), encoding="utf-8")
    (root / "diff.patch").write_text(_TOY_DIFF, encoding="utf-8")
    return root


_TOY_DIFF = "diff --git a/x.py b/x.py\n--- a/x.py\n+++ b/x.py\n@@ -0,0 +1 @@\n+amor\n"


def _case(
    *,
    expected: Iterable[Label] = (),
    must_not_report: Iterable[Label] = (),
    acceptable: Iterable[Label] = (),
) -> Case:
    return Case(
        name="c",
        repo="r",
        pr_id=1,
        base_sha="b",
        head_sha="h",
        captured_at="2026-10-16",
        source="s",
        scope={},
        diff="",
        expected=tuple(expected),
        must_not_report=tuple(must_not_report),
        acceptable=tuple(acceptable),
    )


def _finding(
    *,
    title: str,
    why: str = "",
    fid: str = "f",
    severity: Severity = Severity.P2,
    file: str = "src/x.py",
    line: int = 1,
) -> Finding:
    return Finding(
        id=fid,
        title=title,
        severity=severity,
        file=file,
        line=line,
        why_it_matters=why or title,
        autofix_class=AutofixClass.ADVISORY,
        owner=Owner.HUMAN,
        failure_scenario="escenario de prueba",
        confidence=50,
        evidence=[f"{file}:{line} algo"],
    )


def test_normaliza_espacios_y_mayusculas() -> None:
    assert normalize("  El  Merge   Dedupe ") == "el merge dedupe"


def test_no_quita_tildes_para_no_ensanchar_el_matcher() -> None:
    # Quitar tildes casaria "validacion" con "validación": ensancharia el matcher
    # sin querer y decidiria el numero por accidente (riesgo de la spec §6).
    assert normalize("validación") == "validación"
    assert normalize("validación") != normalize("validacion")


def test_carga_caso_con_procedencia_y_etiquetas(tmp_path: Path) -> None:
    _write_case(
        tmp_path,
        {
            "case": "pr-3-agent-review",
            "repo": "pcgarat/agent-review-langgraph",
            "pr_id": 3,
            "base_sha": "a8ead73",
            "head_sha": "008da57",
            "captured_at": "2026-10-16",
            "source": "auditoria manual",
            "scope": {"max_files_per_pr": 10, "scope_ignore": ""},
            "expected": [
                {
                    "id": "A",
                    "severity": "P1",
                    "subset": "correctness",
                    "match": ["mark_done", "enqueue"],
                    "must_mention": ["antes"],
                },
                {
                    "id": "integracion-1",
                    "severity": "P1",
                    "subset": "integracion",
                    "match": ["secretos", "entorno"],
                },
            ],
            "must_not_report": [
                {"id": "B", "match": ["requeue_or_drop"], "why": "semantica inventada"},
            ],
            "acceptable": [
                {"id": "H", "match": ["env_for", "Settings"], "why": "decision documentada"},
            ],
        },
    )

    case = load_case(tmp_path)

    assert isinstance(case, Case)
    assert case.name == "pr-3-agent-review"
    assert case.head_sha == "008da57"
    assert case.scope["max_files_per_pr"] == 10
    assert [label.id for label in case.expected] == ["A", "integracion-1"]
    assert [label.id for label in case.must_not_report] == ["B"]
    assert [label.id for label in case.acceptable] == ["H"]
    assert case.expected[0].must_mention == ("antes",)
    assert case.expected[1].subset == "integracion"
    assert case.must_not_report[0].why == "semantica inventada"


def test_labels_agrupa_las_tres_listas(tmp_path: Path) -> None:
    _write_case(
        tmp_path,
        {
            "case": "c",
            "repo": "r",
            "pr_id": 1,
            "base_sha": "b",
            "head_sha": "h",
            "captured_at": "2026-10-16",
            "source": "s",
            "scope": {},
            "expected": [{"id": "A", "match": ["a"]}],
            "must_not_report": [{"id": "B", "match": ["b"], "why": "w"}],
            "acceptable": [{"id": "H", "match": ["h"], "why": "w"}],
        },
    )

    case = load_case(tmp_path)

    assert [label.id for label in case.labels()] == ["A", "B", "H"]


def test_diff_ausente_falla(tmp_path: Path) -> None:
    (tmp_path / "labels.yaml").write_text("case: c\n", encoding="utf-8")
    with pytest.raises(FileNotFoundError):
        load_case(tmp_path)


# --- E2: matcher 1:1 determinista ---


def test_match_conjuntivo_sobre_titulo_y_why() -> None:
    case = _case(expected=[Label(id="A", match=("mark_done", "enqueue"))])
    finding = _finding(title="mark_done se ordena mal", why="enqueue corre antes de tiempo")

    result = match(case, [finding])

    assert result.expected["A"] is finding
    assert result.missing == ()


def test_exige_todas_las_frases() -> None:
    case = _case(expected=[Label(id="A", match=("mark_done", "enqueue"))])
    finding = _finding(title="mark_done se ordena mal", why="nada mas")

    result = match(case, [finding])

    assert result.expected == {}
    assert result.missing == ("A",)
    assert result.unmatched == (finding,)


def test_dos_etiquetas_no_consumen_el_mismo_hallazgo() -> None:
    # Dos etiquetas que casarian el mismo hallazgo se reparten: la segunda busca
    # el siguiente no consumido, no lo cuenta dos veces.
    case = _case(expected=[Label(id="A", match=("enqueue",)), Label(id="B", match=("enqueue",))])
    first = _finding(fid="uno", title="enqueue falla", line=1)
    second = _finding(fid="dos", title="enqueue otra vez", line=2)

    result = match(case, [first, second])

    assert result.expected == {"A": first, "B": second}
    assert result.unmatched == ()


def test_hallazgo_sin_etiqueta_queda_unmatched() -> None:
    case = _case(expected=[Label(id="A", match=("mark_done",))])
    matched = _finding(fid="a", title="mark_done mal", line=1)
    stray = _finding(fid="z", title="ruido irrelevante", line=2)

    result = match(case, [matched, stray])

    assert result.expected == {"A": matched}
    assert result.unmatched == (stray,)


def test_file_y_line_con_tolerancia_de_cinco() -> None:
    case = _case(expected=[Label(id="A", match=("bug",), file="src/x.py", line=10)])
    assert match(case, [_finding(title="bug aqui", line=15)]).expected != {}
    assert match(case, [_finding(title="bug aqui", line=16)]).expected == {}
    assert match(case, [_finding(title="bug aqui", file="src/otro.py", line=10)]).expected == {}


def test_no_depende_del_orden_de_entrada() -> None:
    case = _case(expected=[Label(id="A", match=("alta",)), Label(id="B", match=("baja",))])
    alta = _finding(fid="alta", title="alta", severity=Severity.P0, line=9)
    baja = _finding(fid="baja", title="baja", severity=Severity.P3, line=1)

    directo = match(case, [alta, baja])
    invertido = match(case, [baja, alta])

    assert directo.expected == invertido.expected == {"A": alta, "B": baja}
    assert directo.unmatched == invertido.unmatched == ()


def test_must_not_report_y_acceptable_tambien_se_atribuyen() -> None:
    case = _case(
        must_not_report=[Label(id="B", match=("inventado",))],
        acceptable=[Label(id="H", match=("documentada",))],
    )
    b = _finding(fid="b", title="dato inventado")
    h = _finding(fid="h", title="decision documentada", line=2)

    result = match(case, [b, h])

    assert result.must_not["B"] is b
    assert result.acceptable["H"] is h
    assert result.unmatched == ()


def test_expected_sin_match_falla() -> None:
    case = _case(expected=[Label(id="A", match=())])
    with pytest.raises(ValueError, match="no declara 'match'"):
        match(case, [])


# --- ADR-0025: el matcher mide el defecto, no la redaccion ---


def test_dos_redacciones_del_mismo_defecto_casan_la_misma_etiqueta() -> None:
    # Ancla por fichero + linea + un fragmento discriminante: la redaccion puede
    # cambiar sin que el defecto se mueva (E0d de 023).
    case = _case(
        expected=[Label(id="A", match=("mark_done",), file="src/x.py", line=95)],
    )
    literal = _finding(fid="uno", title="mark_done corre antes del enqueue", line=95)
    parafraseado = _finding(
        fid="dos",
        title="La reanudacion se pierde",
        why="Se llama a mark_done antes de encolar la reanudacion",
        line=97,
    )

    primero = match(case, [literal])
    segundo = match(case, [parafraseado])

    assert primero.expected["A"] is literal
    assert segundo.expected["A"] is parafraseado


def test_dos_defectos_en_la_misma_linea_no_casan_la_misma_etiqueta() -> None:
    # Sin fragmento discriminante, file+line (±5) casaria los dos. Con el, cada
    # defecto tiene su etiqueta y no hay recall por la puerta de atras (R1b).
    case = _case(
        expected=[
            Label(id="fuga", match=("github_token",), file="docker-compose.yml", line=76),
            Label(id="arranque", match=("arranca",), file="docker-compose.yml", line=76),
        ],
    )
    fuga = _finding(
        fid="fuga",
        file="docker-compose.yml",
        title="env_file filtra github_token",
        line=76,
    )
    arranque = _finding(
        fid="arranque", file="docker-compose.yml", title="el fix-worker no arranca", line=78
    )

    result = match(case, [fuga, arranque])

    assert result.expected == {"fuga": fuga, "arranque": arranque}
    assert result.unmatched == ()


def test_el_defecto_equivocado_en_la_misma_linea_queda_sin_casar() -> None:
    case = _case(
        expected=[Label(id="fuga", match=("github_token",), file="docker-compose.yml", line=76)],
    )
    otro = _finding(
        fid="otro", file="docker-compose.yml", title="el healthcheck no cubre /tmp", line=76
    )

    result = match(case, [otro])

    assert result.expected == {}
    assert result.missing == ("fuga",)
    assert result.unmatched == (otro,)


def test_sin_linea_los_fragmentos_siguen_siendo_conjuntivos() -> None:
    # El fichero solo no ancla: `settings.py:230` casaba integracion-2,
    # integracion-3 y R6 a la vez con fragmentos disyuntivos (ADR-0025).
    case = _case(
        expected=[Label(id="A", match=("MODELS_CONFIG", "LLM_"), file="src/settings.py")],
    )
    parcial = _finding(
        fid="parcial", file="src/settings.py", title="MODELS_CONFIG cambia el default", line=230
    )
    completo = _finding(
        fid="completo",
        file="src/settings.py",
        title="MODELS_CONFIG cambia el default",
        why="la via LLM_ deja de usarse",
        line=230,
    )

    assert match(case, [parcial]).expected == {}
    assert match(case, [completo]).expected == {"A": completo}


def test_una_etiqueta_por_linea_basta_con_un_fragmento() -> None:
    case = _case(
        expected=[
            Label(id="A", match=("mark_done", "enqueue"), file="src/x.py", line=95),
        ],
    )
    finding = _finding(title="mark_done se adelanta", why="", line=95)

    assert match(case, [finding]).expected == {"A": finding}


def test_un_hallazgo_que_casa_expected_y_must_not_es_error() -> None:
    # Sin prioridad silenciosa: el mismo hallazgo no puede ser acierto y FP.
    case = _case(
        expected=[Label(id="A", match=("tope de intentos",), file="src/x.py", line=10)],
        must_not_report=[Label(id="R3", match=("distinto",), file="src/x.py", line=10)],
    )
    finding = _finding(title="tope de intentos distinto", line=10)

    with pytest.raises(ValueError, match="A.*R3|R3.*A"):
        match(case, [finding])


def test_cargar_etiquetas_indistinguibles_falla(tmp_path: Path) -> None:
    _write_case(
        tmp_path,
        {
            "case": "c",
            "repo": "r",
            "pr_id": 1,
            "base_sha": "b",
            "head_sha": "h",
            "captured_at": "2026-10-16",
            "source": "s",
            "scope": {},
            "expected": [{"id": "A", "file": "src/x.py", "line": 10, "match": ["boom"]}],
            "must_not_report": [
                {"id": "B", "file": "src/x.py", "line": 12, "match": ["boom"], "why": "inventado"}
            ],
        },
    )

    with pytest.raises(ValueError, match="indistinguibles"):
        load_case(tmp_path)


def test_cargar_linea_sin_fichero_falla(tmp_path: Path) -> None:
    _write_case(
        tmp_path,
        {
            "case": "c",
            "repo": "r",
            "pr_id": 1,
            "base_sha": "b",
            "head_sha": "h",
            "captured_at": "2026-10-16",
            "source": "s",
            "scope": {},
            "expected": [{"id": "A", "line": 10, "match": ["boom"]}],
        },
    )

    with pytest.raises(ValueError, match="'line' sin 'file'"):
        load_case(tmp_path)


def test_cargar_id_repetido_falla(tmp_path: Path) -> None:
    _write_case(
        tmp_path,
        {
            "case": "c",
            "repo": "r",
            "pr_id": 1,
            "base_sha": "b",
            "head_sha": "h",
            "captured_at": "2026-10-16",
            "source": "s",
            "scope": {},
            "expected": [{"id": "A", "match": ["uno"]}],
            "must_not_report": [{"id": "A", "match": ["dos"], "why": "w"}],
        },
    )

    with pytest.raises(ValueError, match="repetido"):
        load_case(tmp_path)


# --- E3: metricas y JSON determinista ---


def _audit_case() -> Case:
    """El caso de la auditoria: 7 reales (`expected`), H `acceptable`, 6 falsos (B–G).

    A, I e integracion-1..3 mas no-detectado-1..3 son los siete hallazgos reales
    que fijo la revision del codigo; B–G son los falsos publicados.
    """
    return _case(
        expected=[
            Label(id="A", match=("mark_done",), severity="P2", subset="correctness"),
            Label(id="I", match=("heartbeat",), severity="P3", subset="correctness"),
            Label(id="integracion-1", match=("secretos",), severity="P1", subset="integracion"),
            Label(id="integracion-2", match=("arranca",), severity="P1", subset="integracion"),
            Label(id="integracion-3", match=("pisa",), severity="P1", subset="integracion"),
            Label(id="no-detectado-1", match=("probe",), severity="P2", subset="no_detectado"),
            Label(id="no-detectado-2", match=("json_mode",), severity="P2", subset="no_detectado"),
            Label(id="no-detectado-3", match=("TTL",), severity="P2", subset="no_detectado"),
        ],
        must_not_report=[
            Label(id=fid, match=(f"falso {fid.lower()}",)) for fid in ("B", "C", "D", "E", "F", "G")
        ],
        acceptable=[Label(id="H", match=("documentada",))],
    )


def _audit_published() -> list[Finding]:
    findings = [
        _finding(fid="a", title="mark_done", severity=Severity.P1, line=1),
        _finding(fid="i", title="heartbeat", severity=Severity.P1, line=2),
        _finding(fid="h", title="documentada", severity=Severity.P3, line=3),
    ]
    for index, fid in enumerate(("B", "C", "D", "E", "F", "G")):
        findings.append(
            _finding(fid=fid, title=f"falso {fid.lower()}", severity=Severity.P2, line=10 + index)
        )
    return findings


def test_precision_y_recall_de_la_auditoria() -> None:
    report = measure(_audit_case(), _audit_published())

    assert report.counts["published"] == 9
    assert report.counts["tp"] == 2
    assert report.counts["fp"] == 6
    assert report.counts["acceptable"] == 1
    assert report.counts["fp_unknown"] == 0
    assert report.counts["fn"] == 6
    assert report.metrics["precision"] == 0.25
    assert report.metrics["recall"] == 0.25
    assert report.metrics["recall_by_subset"] == {
        "correctness": 1.0,
        "integracion": 0.0,
        "no_detectado": 0.0,
    }
    # A se publico como P1 pero es P2: casan 2 de severidad exacta (I tambien
    # discrepa, P1 vs P3) -> 0/2. La accuracy mide casados con la severidad del
    # `expected`, asi que con ambos mal da 0.0.
    assert report.metrics["severity_accuracy"] == 0.0


def test_hallazgo_sin_etiqueta_es_falso_positivo() -> None:
    case = _case(expected=[Label(id="A", match=("mark_done",))])
    stray = _finding(fid="z", title="ruido", line=3)

    report = measure(case, [_finding(fid="a", title="mark_done", line=1), stray])

    assert report.counts["fp"] == 1
    assert report.counts["fp_unknown"] == 1
    assert report.counts["fp_labeled"] == 0


def test_tooling_queda_fuera_de_precision_y_recall_globales() -> None:
    case = _case(
        expected=[
            Label(id="A", match=("mark_done",), subset="correctness"),
            Label(id="T", match=("phpstan",), subset="tooling"),
        ]
    )
    published = [
        _finding(fid="a", title="mark_done", line=1),
        _finding(fid="t", title="phpstan", line=2),
        _finding(fid="z", title="ruido", line=3),
    ]

    report = measure(case, published)

    # 1 tp de correctness de 1 esperado, 1 fp: el tp de tooling no infla el numero.
    assert report.metrics["precision"] == 0.5
    assert report.metrics["recall"] == 1.0
    assert report.metrics["recall_by_subset"]["tooling"] == 1.0


def test_un_p0_falso_sin_anotar_cuenta_aparte() -> None:
    case = _case(expected=[Label(id="A", match=("mark_done",), severity="P1")])
    published = [_finding(fid="x", title="algo que no es", severity=Severity.P0, line=2)]

    report = measure(case, published)

    assert report.counts["fp_p0_p1"] == 1
    assert report.counts["fp_p0_p1_unknown"] == 1


def test_falsos_p0_p1_y_tp_inverted() -> None:
    case = _case(
        expected=[
            Label(id="A", match=("mark_done",), severity="P1", must_mention=("antes",)),
        ],
        must_not_report=[Label(id="B", match=("inventado",))],
    )
    published = [
        _finding(
            fid="a",
            title="mark_done se ordena mal",
            why="corre despues",
            severity=Severity.P1,
        ),
        _finding(fid="B", title="dato inventado", severity=Severity.P0, line=2),
    ]

    report = measure(case, published)

    assert report.counts["fp_p0_p1"] == 1
    # El P0 falso es el señuelo anotado `B`: no cuenta como «sin anotar» (085 D4).
    assert report.counts["fp_p0_p1_unknown"] == 0
    assert report.inverted == ("A",)
    assert report.counts["tp_inverted"] == 1
    # El invertido sigue siendo tp: no mueve precision ni recall (E16).
    assert report.counts["tp"] == 1
    assert report.metrics["precision"] == 0.5
    assert report.metrics["recall"] == 1.0


def test_coste_y_cobertura() -> None:
    case = _case(expected=[Label(id="A", match=("mark_done",))])
    published = [_finding(fid="a", title="mark_done", line=1)]

    report = measure(case, published, tokens=1000, coverage=0.1)

    assert report.metrics["cost_per_tp_tokens"] == 1000.0
    assert report.metrics["coverage"] == 0.1


def test_coste_none_sin_tp_y_cobertura_none_no_medida() -> None:
    case = _case(expected=[Label(id="A", match=("mark_done",))])

    report = measure(case, [], tokens=1000)

    assert report.metrics["cost_per_tp_tokens"] is None
    assert report.metrics["coverage"] is None


def test_json_estable_entre_serializaciones() -> None:
    report = measure(_audit_case(), _audit_published())

    first = to_json(report)
    second = to_json(measure(_audit_case(), _audit_published()))

    assert first == second
    # Claves ordenadas: `case` antes que `counts` antes que `metrics`.
    assert first.index('"case"') < first.index('"counts"') < first.index('"metrics"')


def test_el_informe_desglosa_el_gasto_y_las_operaciones() -> None:
    # 023 M1: el total de tokens no dice donde se paga ni si el modelo usa las
    # palancas; el informe lleva los tres conceptos y el conteo por herramienta.
    case = _case(expected=[Label(id="A", match=("mark_done",))])
    published = [_finding(fid="a", title="mark_done", line=1)]

    report = measure(
        case,
        published,
        tokens=1000,
        usage={"prompt": 700, "completion": 300, "reasoning": 120},
        operations={"read_file:outline": 2, "grep:regex": 1},
    )

    assert report.usage == {"prompt": 700, "completion": 300, "reasoning": 120}
    assert report.operations == {"grep:regex": 1, "read_file:outline": 2}
    # El desglose explica el total, no lo sustituye: `cost_per_tp` sigue saliendo
    # de `tokens`, que es la suma que ya usaba el presupuesto.
    assert report.metrics["cost_per_tp_tokens"] == 1000.0


def test_las_omisiones_se_cuentan_por_motivo() -> None:
    # Criterio 12: una omision por presupuesto cuesta recall y no puede quedar
    # escondida en un numero global de cobertura.
    case = _case(expected=[Label(id="A", match=("mark_done",))])

    report = measure(
        case,
        [],
        skipped={
            "a.py": SkipReason.BUDGET,
            "b.py": SkipReason.BUDGET,
            "c.py": SkipReason.TOO_LARGE,
            "d.py": SkipReason.IGNORED,
        },
    )

    assert report.skipped == {"budget": 2, "ignored": 1, "too_large": 1}


def test_sin_instrumentacion_la_medida_es_vacia_no_cero() -> None:
    # Un informe sin `usage` no declara coste 0: no declara nada.
    case = _case(expected=[Label(id="A", match=("mark_done",))])

    report = measure(case, [])

    assert report.usage == {}
    assert report.operations == {}
    assert report.skipped == {}
    assert report.cache == {"cached": None, "ratio": None}


def test_el_informe_declara_el_uso_del_cache() -> None:
    # 024 S4: una sola columna, `cached_tokens / prompt_tokens`, por review.
    case = _case(expected=[Label(id="A", match=("mark_done",))])

    report = measure(
        case,
        [],
        usage={"prompt": 100, "completion": 50, "reasoning": 10, "cached": 25},
    )

    assert report.usage["cached"] == 25
    assert report.cache == {"cached": 25, "ratio": 0.25}


def test_cache_no_reportado_es_no_medido_y_no_cero() -> None:
    # 024 E3: el proveedor puede no reportarlo; un 0 falso cerraria la pregunta.
    case = _case(expected=[Label(id="A", match=("mark_done",))])

    report = measure(case, [], usage={"prompt": 100, "completion": 50, "cached": None})

    assert report.cache == {"cached": None, "ratio": None}


def test_el_cache_se_desglosa_por_lote_y_un_turno_mudo_lo_deja_no_medido() -> None:
    # Criterio 7 de 024: por lote. Un turno sin el campo en un lote lo invalida:
    # parcial no es medido, y el lote sin `batch_index` no se agrupa.
    case = _case()
    recording = Recording(case=case.name, case_fingerprint=case_fingerprint(case), calls={})
    for prompt, cached, batch in (
        ("a", 5, 0),
        ("b", 5, 0),
        ("c", 2, 1),
        ("d", None, 1),
        ("e", 9, None),
    ):
        record_call(
            recording,
            role="correctness",
            system="S",
            prompt=prompt,
            max_tokens=4096,
            reply=LlmReply(text="{}", prompt_tokens=10, completion_tokens=1, cached_tokens=cached),
            batch_index=batch,
        )

    assert harness.cache_by_batch(recording) == {
        "0": {"cached": 10, "ratio": 0.5},
        "1": {"cached": None, "ratio": None},
    }


def test_una_grabacion_sin_orden_no_inventa_lotes() -> None:
    # Una grabacion heredada no dice a que lote pertenece cada llamada (023 E0e).
    case = _case()
    recording = Recording(
        case=case.name,
        case_fingerprint=case_fingerprint(case),
        calls={},
        order=None,
    )

    assert harness.cache_by_batch(recording) == {}
    assert harness.cache_by_batch(None) == {}


# --- 092: un hallazgo repetido no es una falsa alarma ---


def _caso_con_todo() -> Case:
    return _case(
        expected=[Label(id="A", match=("mark_done",))],
        must_not_report=[Label(id="T", match=("inventado",))],
        acceptable=[Label(id="H", match=("documentada",))],
    )


@pytest.mark.parametrize(
    ("titulos", "esperado"),
    [
        pytest.param(["mark_done"], {"tp": 1}, id="atribuido-a-expected"),
        pytest.param(["inventado"], {"fp": 1, "fp_labeled": 1}, id="atribuido-a-trampa"),
        pytest.param(["documentada"], {"acceptable": 1}, id="atribuido-a-acceptable"),
        pytest.param(["mark_done", "mark_done"], {"tp": 1, "repeated": 1}, id="repite-expected"),
        pytest.param(
            ["inventado", "inventado"],
            {"fp": 2, "fp_labeled": 1, "fp_labeled_repeated": 1},
            id="repite-trampa",
        ),
        pytest.param(["documentada", "documentada"], {"acceptable": 2}, id="repite-acceptable"),
        pytest.param(["ruido"], {"fp": 1, "fp_unknown": 1}, id="no-casa-nada"),
    ],
)
def test_cada_hallazgo_cuenta_en_un_solo_sitio(
    titulos: list[str], esperado: dict[str, int]
) -> None:
    # Una fila de la tabla de «Diseño» por caso; lo que no se nombra vale 0.
    published = [
        _finding(fid=f"f{index}", title=titulo, line=index + 1, severity=Severity.P2)
        for index, titulo in enumerate(titulos)
    ]
    counts = measure(_caso_con_todo(), published).counts
    claves = ("tp", "fp", "fp_labeled", "fp_labeled_repeated", "fp_unknown", "repeated")
    assert {key: counts[key] for key in (*claves, "acceptable")} == {
        **dict.fromkeys((*claves, "acceptable"), 0),
        **esperado,
    }
    # Todo lo publicado está en un contador, y en uno solo.
    assert counts["tp"] + counts["fp"] + counts["repeated"] + counts["acceptable"] == len(titulos)


def test_los_repetidos_no_dependen_del_orden_de_entrada() -> None:
    case = _caso_con_todo()
    published = [
        _finding(fid=f"f{index}", title=titulo, line=index + 1)
        for index, titulo in enumerate(
            ["mark_done", "inventado", "ruido", "documentada"] * 2 + ["mark_done"]
        )
    ]
    directo = match(case, published)
    assert match(case, list(reversed(published))) == directo
    assert [finding.id for finding in directo.repeated] == ["f4", "f8"]
    assert [(label, finding.id) for label, finding in directo.must_not_repeated] == [("T", "f5")]
    assert [finding.id for finding in directo.acceptable_repeated] == ["f7"]
    assert [finding.id for finding in directo.unmatched] == ["f2", "f6"]
    assert [finding.id for finding in directo.unattributed] == ["f2", "f4", "f5", "f6", "f7", "f8"]


def test_cinco_hallazgos_del_mismo_p1_no_hacen_saltar_la_trampa() -> None:
    case = _case(expected=[Label(id="A", match=("mark_done",), severity="P1")])
    published = [
        _finding(fid=f"f{index}", title="mark_done", severity=Severity.P1, line=index + 1)
        for index in range(5)
    ]
    report = measure(case, published)
    assert report.counts["repeated"] == 4
    assert report.repeated == ("f1", "f2", "f3", "f4")
    assert report.unmatched == ()
    assert report.counts["fp_p0_p1"] == report.counts["fp_p0_p1_unknown"] == 0
    # Ni suben el recall ni bajan la precisión (D1, D3).
    assert report.metrics["recall"] == report.metrics["precision"] == 1.0
    assert banco.gate_hits(case, report) == ()


def test_un_p1_que_repite_una_trampa_es_falso_pero_no_sin_anotar() -> None:
    case = _case(must_not_report=[Label(id="T", match=("inventado",))])
    published = [
        _finding(fid=f"f{index}", title="inventado", severity=Severity.P1, line=index + 1)
        for index in range(3)
    ]
    report = measure(case, published)
    assert report.counts["fp_p0_p1"] == 3
    assert report.counts["fp_p0_p1_unknown"] == 0
    # El control cuenta trampas distintas (D2).
    assert [hit.detail for hit in banco.gate_hits(case, report)] == [
        "cayó en 1 trampa (mira «Qué falló y por qué»)"
    ]


def test_repetir_una_trampa_de_tooling_no_entra_en_la_precision_global() -> None:
    case = _case(
        expected=[Label(id="A", match=("mark_done",))],
        must_not_report=[Label(id="T", match=("phpstan",), subset="tooling")],
    )
    published = [
        _finding(fid="a", title="mark_done", line=1),
        _finding(fid="t1", title="phpstan", line=2),
        _finding(fid="t2", title="phpstan", line=3),
    ]
    report = measure(case, published)
    assert report.counts["fp"] == 2
    assert report.metrics["precision"] == 1.0


def test_los_tres_puntos_y_el_reparto_por_persona_usan_la_misma_regla() -> None:
    # Dos personas ven el mismo defecto: en la review es un repetido; en el reparto
    # cada una lo encontró una vez, y solo repite quien lo dice dos veces (D4).
    case = _case(expected=[Label(id="A", match=("mark_done",))])
    published = [
        _finding(fid="correctness-1", title="mark_done", line=1),
        _finding(fid="correctness-2", title="mark_done", line=2),
        _finding(fid="security-1", title="mark_done", line=3),
    ]
    report = measure(
        case, published, moments={"merged": published, "policy": published[:1], "published": []}
    )
    assert report.counts["repeated"] == report.moments["merged"]["repeated"] == 2
    assert report.moments["merged"]["fp"] == 0
    assert report.moments["merged"]["precision"] == 1.0
    assert report.moments["policy"]["repeated"] == 0
    assert report.by_role["correctness"]["merged"]["repeated"] == 1
    assert report.by_role["correctness"]["merged"]["precision"] == 1.0
    assert report.by_role["security"]["merged"]["repeated"] == 0
    assert report.by_role["security"]["merged"]["tp_any"] == 1


def test_dos_criterios_distintos_no_se_comparan() -> None:
    antes = _report(metrics={"precision": 0.2, "recall": 0.4, "coverage": 0.1}, fp_p0_p1=6)
    ahora = replace(
        _report(metrics={"precision": 0.9, "recall": 0.9, "coverage": 0.1}, fp_p0_p1=0),
        criterion=harness.CRITERION,
    )
    assert antes.criterion == 1, "un informe sin el campo es de la versión 1"
    assert compare(ahora, antes) is Verdict.NO_CONCLUYENTE
    assert "criterios distintos" in harness.criterion_mismatch(ahora, antes)
    assert harness.criterion_mismatch(ahora, ahora) == ""
    assert compare(ahora, replace(antes, criterion=harness.CRITERION)) is Verdict.MEJORA


def test_repetir_mas_no_impide_mejora() -> None:
    # D7: el aumento se enseña, no decide.
    antes = _report(metrics={"precision": 0.2, "recall": 0.4, "coverage": None})
    ahora = _report(metrics={"precision": 0.2, "recall": 0.6, "coverage": None})
    ahora = replace(ahora, counts={**ahora.counts, "repeated": 9})
    assert compare(ahora, antes) is Verdict.MEJORA


# --- E4: harness.compare (dominancia, tres veredictos) ---


def _report(*, metrics: dict, fp_p0_p1: int = 0) -> Report:
    return Report(case="c", mode="replay", counts={"fp_p0_p1": fp_p0_p1}, metrics=metrics)


def test_compare_mejora_si_nada_baja_y_algo_sube() -> None:
    baseline = _report(metrics={"precision": 0.25, "recall": 0.4, "coverage": 0.1}, fp_p0_p1=6)
    current = _report(metrics={"precision": 0.25, "recall": 0.6, "coverage": 0.1}, fp_p0_p1=6)

    assert compare(current, baseline) is Verdict.MEJORA


def test_compare_mejora_bajando_los_p0_p1() -> None:
    baseline = _report(metrics={"precision": 0.25, "recall": 0.4, "coverage": 0.1}, fp_p0_p1=6)
    current = _report(metrics={"precision": 0.25, "recall": 0.4, "coverage": 0.1}, fp_p0_p1=2)

    assert compare(current, baseline) is Verdict.MEJORA


def test_compare_empeora_si_nada_mejora_y_algo_baja() -> None:
    baseline = _report(metrics={"precision": 0.25, "recall": 0.4, "coverage": 0.1}, fp_p0_p1=6)
    current = _report(metrics={"precision": 0.2, "recall": 0.4, "coverage": 0.1}, fp_p0_p1=6)

    assert compare(current, baseline) is Verdict.EMPEORA


def test_compare_empeora_si_suben_los_p0_p1() -> None:
    baseline = _report(metrics={"precision": 0.25, "recall": 0.4, "coverage": 0.1}, fp_p0_p1=6)
    current = _report(metrics={"precision": 0.25, "recall": 0.4, "coverage": 0.1}, fp_p0_p1=8)

    assert compare(current, baseline) is Verdict.EMPEORA


def test_compare_no_concluyente_si_sube_recall_bajan_p0_p1_y_cae_precision() -> None:
    baseline = _report(metrics={"precision": 0.25, "recall": 0.4, "coverage": 0.1}, fp_p0_p1=6)
    current = _report(metrics={"precision": 0.2, "recall": 0.6, "coverage": 0.1}, fp_p0_p1=2)

    assert compare(current, baseline) is Verdict.NO_CONCLUYENTE


def test_compare_iguales_es_no_concluyente() -> None:
    baseline = _report(metrics={"precision": 0.25, "recall": 0.4, "coverage": 0.1}, fp_p0_p1=6)
    current = _report(metrics={"precision": 0.25, "recall": 0.4, "coverage": 0.1}, fp_p0_p1=6)

    assert compare(current, baseline) is Verdict.NO_CONCLUYENTE


def test_compare_coverage_none_no_cuenta_como_caida() -> None:
    baseline = _report(metrics={"precision": 0.25, "recall": 0.4, "coverage": None}, fp_p0_p1=6)
    current = _report(metrics={"precision": 0.25, "recall": 0.5, "coverage": None}, fp_p0_p1=6)

    assert compare(current, baseline) is Verdict.MEJORA


# --- E6: LlmPort de replay con fingerprint ---


def _recording(case: Case, *, role: str, prompt: str = "DIFF:\nx", max_tokens: int = 4096):
    recording = Recording(case=case.name, case_fingerprint=case_fingerprint(case), calls={})
    record_call(
        recording,
        role=role,
        system="S",
        prompt=prompt,
        max_tokens=max_tokens,
        reply=LlmReply(text='{"findings": []}', prompt_tokens=10, completion_tokens=20),
    )
    return recording


def test_replay_devuelve_la_respuesta_grabada() -> None:
    case = _case()
    llm = ReplayLlm(_recording(case, role="correctness"), case, role="correctness")

    reply = llm.complete(system="S", prompt="DIFF:\nx", max_tokens=4096)

    assert reply.text == '{"findings": []}'
    assert reply.prompt_tokens == 10
    assert reply.completion_tokens == 20


def test_replay_aborta_si_cambia_el_prompt() -> None:
    case = _case()
    llm = ReplayLlm(_recording(case, role="correctness"), case, role="correctness")

    with pytest.raises(FingerprintMismatch, match="fingerprint"):
        llm.complete(system="S", prompt="DIFF:\nOTRO", max_tokens=4096)


def test_fingerprint_mismatch_es_la_excepcion_de_produccion() -> None:
    # 023 T0: el harness la importa de `ports.llm`; no queda una copia en tests.
    from agent_review.ports.llm import FingerprintMismatch as ProductionFingerprintMismatch

    assert FingerprintMismatch is ProductionFingerprintMismatch


def test_replay_aborta_si_cambia_el_max_findings() -> None:
    case = _case()
    llm = ReplayLlm(_recording(case, role="correctness", max_tokens=4096), case, role="correctness")

    with pytest.raises(FingerprintMismatch):
        llm.complete(system="S", prompt="DIFF:\nx", max_tokens=2048)


def test_replay_aborta_si_cambia_el_esquema_de_salida() -> None:
    """E4: otro `response_schema` cambia lo que el modelo devolveria; no se reutiliza."""
    case = _case()
    recording = Recording(case=case.name, case_fingerprint=case_fingerprint(case), calls={})
    record_call(
        recording,
        role="correctness",
        system="S",
        prompt="DIFF:\nx",
        max_tokens=4096,
        reply=LlmReply(text='{"findings": []}'),
        json_mode="json_schema",
        response_schema={"type": "object", "properties": {"findings": {}}},
    )
    llm = ReplayLlm(recording, case, role="correctness")

    with pytest.raises(FingerprintMismatch):
        llm.complete(
            system="S",
            prompt="DIFF:\nx",
            max_tokens=4096,
            json_mode="json_schema",
            response_schema={"type": "object", "properties": {"hallazgos": {}}},
        )


def test_replay_aborta_si_cambia_el_modo_json() -> None:
    case = _case()
    llm = ReplayLlm(_recording(case, role="correctness"), case, role="correctness")

    with pytest.raises(FingerprintMismatch):
        llm.complete(system="S", prompt="DIFF:\nx", max_tokens=4096, json_mode="json_object")


def test_replay_aborta_si_el_caso_es_distinto() -> None:
    case = _case()
    other = Case(
        name="otro",
        repo="r",
        pr_id=1,
        base_sha="b",
        head_sha="h",
        captured_at="2026-10-16",
        source="s",
        scope={},
        diff="otro diff",
    )

    with pytest.raises(FingerprintMismatch, match="caso"):
        ReplayLlm(_recording(case, role="correctness"), other, role="correctness")


def test_replay_el_rol_forma_parte_del_fingerprint() -> None:
    case = _case()
    recording = _recording(case, role="correctness")
    llm = ReplayLlm(recording, case, role="verifier")

    with pytest.raises(FingerprintMismatch):
        llm.complete(system="S", prompt="DIFF:\nx", max_tokens=4096)


def test_replay_aborta_si_se_consume_dos_veces_el_mismo_fingerprint() -> None:
    case = _case()
    llm = ReplayLlm(_recording(case, role="correctness"), case, role="correctness")

    llm.complete(system="S", prompt="DIFF:\nx", max_tokens=4096)
    with pytest.raises(FingerprintMismatch, match="ya se consumio"):
        llm.complete(system="S", prompt="DIFF:\nx", max_tokens=4096)


def test_recording_round_trip(tmp_path: Path) -> None:
    case = _case()
    recording = _recording(case, role="correctness")
    path = tmp_path / "recorded.json"
    path.write_text(recording.dump(), encoding="utf-8")

    reloaded = Recording.load(path)
    llm = ReplayLlm(reloaded, case, role="correctness")

    assert reloaded.case_fingerprint == recording.case_fingerprint
    assert llm.complete(system="S", prompt="DIFF:\nx", max_tokens=4096).text == '{"findings": []}'


def test_la_grabacion_guarda_el_cache_y_lo_devuelve(tmp_path: Path) -> None:
    # 024 S3: escribir sin leer dejaria el informe en «no medido» para siempre.
    case = _case()
    recording = Recording(case=case.name, case_fingerprint=case_fingerprint(case), calls={})
    record_call(
        recording,
        role="correctness",
        system="S",
        prompt="DIFF:\nx",
        max_tokens=4096,
        reply=LlmReply(
            text='{"findings": []}', prompt_tokens=10, completion_tokens=20, cached_tokens=7
        ),
        batch_index=0,
    )
    path = tmp_path / "recorded.json"
    path.write_text(recording.dump(), encoding="utf-8")

    reply = ReplayLlm(Recording.load(path), case, role="correctness").complete(
        system="S", prompt="DIFF:\nx", max_tokens=4096
    )

    assert reply.cached_tokens == 7


def test_una_grabacion_sin_el_campo_es_no_medido_y_sigue_casando(tmp_path: Path) -> None:
    # 024 S3/S5: las grabaciones anteriores no cambian de fingerprint y no se les
    # inventa un 0 en el cache.
    case = _case()
    payload = json.loads(_recording(case, role="correctness").dump())
    for call in payload["order"]:
        call.pop("cached_tokens", None)
    path = tmp_path / "recorded.json"
    path.write_text(json.dumps(payload), encoding="utf-8")

    llm = ReplayLlm(Recording.load(path), case, role="correctness")
    reply = llm.complete(system="S", prompt="DIFF:\nx", max_tokens=4096)

    assert reply.cached_tokens is None


def test_replay_devuelve_el_recorte_grabado(tmp_path: Path) -> None:
    case = _case()
    recording = Recording(case=case.name, case_fingerprint=case_fingerprint(case), calls={})
    record_call(
        recording,
        role="correctness",
        system="S",
        prompt="DIFF:\nx",
        max_tokens=4096,
        reply=LlmReply(
            text='{"findings": []}', prompt_tokens=10, completion_tokens=20, capped_from=4096
        ),
    )
    path = tmp_path / "recorded.json"
    path.write_text(recording.dump(), encoding="utf-8")

    loaded = Recording.load(path)
    reply = ReplayLlm(loaded, case, role="correctness").complete(
        system="S", prompt="DIFF:\nx", max_tokens=4096
    )

    assert loaded.order is not None
    assert loaded.order[0].capped_from == 4096
    assert reply.capped_from == 4096


def test_replay_sin_recorte_devuelve_none_y_no_escribe_la_clave() -> None:
    case = _case()
    recording = Recording(case=case.name, case_fingerprint=case_fingerprint(case), calls={})
    record_call(
        recording,
        role="correctness",
        system="S",
        prompt="DIFF:\nx",
        max_tokens=4096,
        reply=LlmReply(text='{"findings": []}', prompt_tokens=10, completion_tokens=20),
    )

    reply = ReplayLlm(recording, case, role="correctness").complete(
        system="S", prompt="DIFF:\nx", max_tokens=4096
    )

    assert reply.capped_from is None
    assert recording.order is not None
    assert "capped_from" not in recording.order[0].to_json()
    assert "capped_from" not in recording.dump()


def test_capped_from_no_cambia_la_huella_del_prompt() -> None:
    case = _case()
    recording = Recording(case=case.name, case_fingerprint=case_fingerprint(case), calls={})
    pedido = prompt_fingerprint(role="correctness", system="S", prompt="DIFF:\nx", max_tokens=4096)
    con_recorte = record_call(
        recording,
        role="correctness",
        system="S",
        prompt="DIFF:\nx",
        max_tokens=4096,
        reply=LlmReply(text='{"findings": []}', capped_from=4096),
    )
    sin_recorte = record_call(
        recording,
        role="correctness",
        system="S",
        prompt="DIFF:\nx",
        max_tokens=4096,
        reply=LlmReply(text='{"findings": []}'),
    )

    assert con_recorte == sin_recorte == pedido


def test_una_entrada_vieja_sin_capped_from_se_carga_como_none(tmp_path: Path) -> None:
    case = _case()
    fingerprint = prompt_fingerprint(
        role="correctness", system="S", prompt="DIFF:\nx", max_tokens=4096
    )
    path = tmp_path / "vieja.json"
    path.write_text(
        json.dumps(
            {
                "case": case.name,
                "case_fingerprint": case_fingerprint(case),
                "calls": {fingerprint: 0},
                "order": [
                    {
                        "seq": 1,
                        "call_id": 0,
                        "fingerprint": fingerprint,
                        "batch_index": None,
                        "turn": None,
                        "role": "correctness",
                        "text": '{"findings": []}',
                        "prompt_tokens": 10,
                        "completion_tokens": 20,
                        "reasoning_tokens": 0,
                        "cached_tokens": None,
                        "finish_reason": "",
                        "error": "",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    loaded = Recording.load(path)
    reply = ReplayLlm(loaded, case, role="correctness").complete(
        system="S", prompt="DIFF:\nx", max_tokens=4096
    )

    assert loaded.order is not None
    assert loaded.order[0].capped_from is None
    assert reply.capped_from is None


def test_un_fallo_de_ventana_grabado_se_reproduce_con_la_misma_clase() -> None:
    case = _case()
    recording = Recording(case=case.name, case_fingerprint=case_fingerprint(case), calls={})
    record_call(
        recording,
        role="correctness",
        system="S",
        prompt="DIFF:\nx",
        max_tokens=4096,
        reply=None,
        error=LlmContextWindowError("el prompt no cabe"),
    )

    with pytest.raises(LlmContextWindowError, match="no cabe"):
        ReplayLlm(recording, case, role="correctness").complete(
            system="S", prompt="DIFF:\nx", max_tokens=4096
        )


def test_s_no_cambia_el_fingerprint_de_un_prompt_conocido() -> None:
    # 024 S5: S no toca `system`, `prompt`, `max_tokens` ni el contrato. Si este
    # sha cambia, una grabacion del gold set deja de casar: es un bug de S.
    assert (
        prompt_fingerprint(role="correctness", system="S", prompt="DIFF:\nx", max_tokens=4096)
        == "sha256:8809aac4b2fbc0dc5378db67de91c6d4e92917fa8abd57daf46454597fe4b3f8"
    )


# --- Runner: graba el modelo real y reproduce en replay por el grafo real ---


class _FakePort:
    """Modelo falso: devuelve un hallazgo valido anclado al diff de juguete."""

    def __init__(self, payload: str) -> None:
        self._payload = payload
        self.calls = 0

    def complete(self, *, system, prompt, max_tokens, json_mode=None, response_schema=None):
        del system, prompt, max_tokens, json_mode, response_schema
        self.calls += 1
        return LlmReply(text=self._payload, prompt_tokens=100, completion_tokens=50)


def _toy_case(tmp_path: Path) -> Case:
    _write_case(
        tmp_path,
        {
            "case": "toy",
            "repo": "r",
            "pr_id": 1,
            "base_sha": "b",
            "head_sha": "h",
            "captured_at": "2026-10-16",
            "source": "s",
            "scope": {"max_files_per_pr": 10},
        },
    )
    return load_case(tmp_path)


def _pipeline_policy() -> PolicyEngine:
    return PolicyEngine({"version": 1, "guards": {}})


def _finding_payload() -> str:
    return json.dumps(
        {
            "findings": [
                {
                    "title": "Amor no validado",
                    "severity": "P2",
                    "file": "x.py",
                    "line": 1,
                    "why_it_matters": "Se escribe sin comprobar",
                    "autofix_class": "advisory",
                    "owner": "human",
                    "failure_scenario": "escenario de prueba",
                    "confidence": 50,
                    "evidence": ["x.py:1 amor"],
                }
            ]
        }
    )


def test_runner_graba_y_reproduce_el_mismo_conjunto(tmp_path: Path) -> None:
    case = _toy_case(tmp_path)
    recording = Recording(case=case.name, case_fingerprint=case_fingerprint(case), calls={})

    vivo = RecordingLlm(_FakePort(_finding_payload()), recording, role="correctness")
    primera = run_case(case, llm=vivo, policy=_pipeline_policy(), vcs=CaseVcs(case))

    assert len(recording.calls) == 1, "la corrida con modelo real debe grabar su llamada"
    assert [finding.id for finding in primera.published] == ["correctness-x-py-1-amor-no-validado"]
    assert primera.tokens == 150

    replay = ReplayLlm(recording, case, role="correctness")
    segunda = run_case(case, llm=replay, policy=_pipeline_policy(), vcs=CaseVcs(case))

    assert [finding.id for finding in segunda.published] == [
        finding.id for finding in primera.published
    ]


# --- E0e (023): orden, unicidad y lote de cada llamada ---------------------------


def _recorded(case: Case, calls: int, *, texts: tuple[str, ...] = ()) -> Recording:
    recording = Recording(case=case.name, case_fingerprint=case_fingerprint(case), calls={})
    for index in range(calls):
        record_call(
            recording,
            role="correctness",
            system="S",
            prompt="DIFF:\nx",
            max_tokens=4096,
            reply=LlmReply(
                text=texts[index] if index < len(texts) else '{"findings": []}',
                prompt_tokens=10,
                completion_tokens=20,
            ),
            batch_index=0,
            turn=index,
        )
    return recording


def test_la_grabacion_conserva_el_orden_y_no_colapsa_prompts_iguales(tmp_path: Path) -> None:
    # Dos turnos con el mismo prompt antes se pisaban en el `dict` y el replay
    # fallaba con «ya se consumio» (E0e).
    case = _case()
    recording = _recorded(case, 2, texts=('{"turno": 1}', '{"turno": 2}'))
    path = tmp_path / "recorded.json"
    path.write_text(recording.dump(), encoding="utf-8")

    loaded = Recording.load(path)
    assert loaded.measurable_by_batch
    assert [call.seq for call in loaded.order or ()] == [1, 2]
    assert [call.turn for call in loaded.order or ()] == [0, 1]
    assert len({call.fingerprint for call in loaded.order or ()}) == 1, "mismo prompt"
    assert len({call.call_id for call in loaded.order or ()}) == 2, "dos llamadas"

    llm = ReplayLlm(loaded, case, role="correctness")
    primera = llm.complete(system="S", prompt="DIFF:\nx", max_tokens=4096)
    segunda = llm.complete(system="S", prompt="DIFF:\nx", max_tokens=4096)

    assert (primera.text, segunda.text) == ('{"turno": 1}', '{"turno": 2}')
    with pytest.raises(FingerprintMismatch, match="ya se consumio"):
        llm.complete(system="S", prompt="DIFF:\nx", max_tokens=4096)


def test_un_truncado_recortado_se_graba_y_el_replay_lo_levanta(tmp_path: Path) -> None:
    case = _case()
    recording = Recording(case=case.name, case_fingerprint=case_fingerprint(case), calls={})
    record_call(
        recording,
        role="correctness",
        system="S",
        prompt="DIFF:\nx",
        max_tokens=4096,
        reply=None,
        error=LlmTruncatedError("agoto max_tokens sin contenido", capped_from=4096),
        batch_index=0,
        turn=0,
    )
    path = tmp_path / "recorded.json"
    path.write_text(recording.dump(), encoding="utf-8")

    loaded = Recording.load(path)
    assert loaded.order is not None
    assert loaded.order[0].capped_from == 4096
    llm = ReplayLlm(loaded, case, role="correctness")
    with pytest.raises(LlmTruncatedError, match="max_tokens") as caught:
        llm.complete(system="S", prompt="DIFF:\nx", max_tokens=4096)
    assert caught.value.capped_from == 4096


def test_un_intento_que_fallo_se_graba_y_el_replay_lo_vuelve_a_levantar(
    tmp_path: Path,
) -> None:
    # Un razonador que agota `max_tokens` lanza `LlmTruncatedError` dentro del
    # puerto: sin su entrada, el replay se salta la llamada y aborta por
    # fingerprint, y la corrida entera se vuelve irreproducible (T0c).
    case = _case()
    recording = Recording(case=case.name, case_fingerprint=case_fingerprint(case), calls={})
    record_call(
        recording,
        role="correctness",
        system="S",
        prompt="DIFF:\nx",
        max_tokens=4096,
        reply=None,
        error=LlmTruncatedError("agoto max_tokens sin contenido"),
        batch_index=0,
        turn=0,
    )
    record_call(
        recording,
        role="correctness",
        system="S",
        prompt="DIFF:\nx",
        max_tokens=4096,
        reply=LlmReply(text='{"findings": []}', prompt_tokens=10, completion_tokens=20),
        batch_index=0,
        turn=1,
    )
    path = tmp_path / "recorded.json"
    path.write_text(recording.dump(), encoding="utf-8")

    llm = ReplayLlm(Recording.load(path), case, role="correctness")
    with pytest.raises(LlmTruncatedError, match="max_tokens"):
        llm.complete(system="S", prompt="DIFF:\nx", max_tokens=4096)
    assert llm.complete(system="S", prompt="DIFF:\nx", max_tokens=4096).text == '{"findings": []}'


def test_una_grabacion_sin_orden_se_reproduce_pero_no_se_mide_por_lote(
    tmp_path: Path,
) -> None:
    # Grabaciones anteriores a E0e: se reproducen por fingerprint, pero nadie les
    # inventa lote ni turno (Q de la spec).
    case = _case()
    fingerprint = prompt_fingerprint(
        role="correctness", system="S", prompt="DIFF:\nx", max_tokens=4096
    )
    path = tmp_path / "vieja.json"
    path.write_text(
        json.dumps(
            {
                "case": case.name,
                "case_fingerprint": case_fingerprint(case),
                "calls": {
                    fingerprint: {
                        "role": "correctness",
                        "text": '{"findings": []}',
                        "prompt_tokens": 10,
                        "completion_tokens": 20,
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    loaded = Recording.load(path)

    assert not loaded.measurable_by_batch
    assert loaded.order is None
    llm = ReplayLlm(loaded, case, role="correctness")
    assert llm.complete(system="S", prompt="DIFF:\nx", max_tokens=4096).text == '{"findings": []}'
    with pytest.raises(FingerprintMismatch, match="ya se consumio"):
        llm.complete(system="S", prompt="DIFF:\nx", max_tokens=4096)


def test_el_tracker_cuenta_lotes_y_turnos_y_reinicia_en_el_reintento() -> None:
    from agent_review.ports.reasoning import ReasoningEvent

    tracker = harness.BatchTracker()
    start = ReasoningEvent(kind="start", role="correctness", batch=1, total=2)

    tracker.emit("r:1", start)
    assert [tracker.take() for _ in range(3)] == [(0, 0), (0, 1), (0, 2)]

    # Un reintento del mismo lote vuelve a empezar en el turno 0.
    tracker.emit("r:1", start)
    assert tracker.take() == (0, 0)

    tracker.emit("r:1", ReasoningEvent(kind="start", role="correctness", batch=2, total=2))
    assert tracker.take() == (1, 0)
    # Fuera del `start` no se etiqueta nada (p. ej. el verificador).
    assert harness.BatchTracker().take() == (None, None)


def test_el_bucle_con_herramientas_graba_su_turno(tmp_path: Path) -> None:
    # El turno no se deduce del prompt: lo cuenta el `start` que emite el revisor.
    from agent_review.ports.context import ContextLimits

    case = _case_con_fixtures(tmp_path)
    tools = json.dumps({"tools": [{"tool": "read_file", "path": "src/x.py"}]})
    recording = Recording(case=case.name, case_fingerprint=case_fingerprint(case), calls={})
    tracker = harness.BatchTracker()
    llm = RecordingLlm(
        _ScriptedPort(tools, _finding_payload()), recording, role="correctness", tracker=tracker
    )

    run_case(
        case,
        llm=llm,
        policy=_pipeline_policy(),
        vcs=CaseVcs(case),
        reader_factory=harness.fixture_reader_factory(case),
        tool_limits=ContextLimits(),
    )

    assert [(call.batch_index, call.turn) for call in recording.order or ()] == [(0, 0), (0, 1)]


# --- E10/E11: cobertura instrumentada ---


def _case_con_clases() -> Case:
    """Caso con un fichero de cada clase: code, config, test y docs."""
    diff = (
        "diff --git a/src/app.py b/src/app.py\n--- a/src/app.py\n+++ b/src/app.py\n"
        "@@ -0,0 +1 @@\n+x = 1\n"
        "diff --git a/docker-compose.yml b/docker-compose.yml\n--- a/docker-compose.yml\n"
        "+++ b/docker-compose.yml\n@@ -0,0 +1 @@\n+services: {}\n"
        "diff --git a/tests/test_app.py b/tests/test_app.py\n--- a/tests/test_app.py\n"
        "+++ b/tests/test_app.py\n@@ -0,0 +1 @@\n+def test(): ...\n"
        "diff --git a/README.md b/README.md\n--- a/README.md\n"
        "+++ b/README.md\n@@ -0,0 +1 @@\n+# hola\n"
    )
    return Case(
        name="clases",
        repo="r",
        pr_id=1,
        base_sha="b",
        head_sha="h",
        captured_at="2026-10-16",
        source="s",
        scope={},
        diff=diff,
    )


def test_la_cobertura_clasifica_igual_que_la_review() -> None:
    # Una sola clasificacion (012): la metrica usa `scope.classify`, la misma con la
    # que la review prioriza y decide si es parcial.
    from agent_review.domain.models import FileClass
    from agent_review.scope import classify

    assert classify("src/app.py") is FileClass.CODE
    assert classify("docker-compose.yml") is FileClass.CONFIG
    assert classify("config/models.yaml") is FileClass.CONFIG
    assert classify(".env.example") is FileClass.CONFIG
    assert classify("tests/test_app.py") is FileClass.TEST
    assert classify("docs/adr/0001-x.md") is FileClass.DOCS


def test_cobertura_cuenta_solo_codigo_y_configuracion() -> None:
    case = _case_con_clases()

    # Vistos code + config de 2 relevantes; test y docs no cuentan en el denominador.
    assert coverage_of(case, ["src/app.py", "docker-compose.yml"]) == 1.0
    assert coverage_of(case, ["src/app.py"]) == 0.5
    # Los ficheros de test/docs vistos no inflan la cobertura.
    assert coverage_of(case, ["tests/test_app.py", "README.md"]) == 0.0


def test_cobertura_none_si_no_hay_codigo_ni_configuracion() -> None:
    diff = (
        "diff --git a/README.md b/README.md\n--- a/README.md\n+++ b/README.md\n@@ -0,0 +1 @@\n+x\n"
    )
    case = _case_con_clases()
    solo_docs = Case(**{**case.__dict__, "diff": diff})

    assert coverage_of(solo_docs, []) is None


def test_el_runner_expoe_los_ficheros_revisados(tmp_path: Path) -> None:
    case = _toy_case(tmp_path)
    port = _FakePort(_finding_payload())
    run = run_case(case, llm=port, policy=_pipeline_policy(), vcs=CaseVcs(case))

    # El diff de juguete solo trae x.py; sale de la `ReviewCoverage` del grafo (012).
    assert run.reviewed == ("x.py",)


class _RotoPort:
    """Modelo que falla siempre con un error permanente (no se reintenta)."""

    def __init__(self) -> None:
        self.calls = 0

    def complete(self, *, system, prompt, max_tokens, json_mode=None, response_schema=None):
        del system, prompt, max_tokens, json_mode, response_schema
        self.calls += 1
        raise LlmError("respuesta irreparable")


def test_replay_con_un_lote_fallido_aborta_en_vez_de_medir(tmp_path: Path) -> None:
    # R2c (023 T0c): «no se reviso» no es «no hay hallazgos». En replay, publicar
    # el informe convertiria un fallo de la grabacion en un recall bajo y verde.
    case = _toy_case(tmp_path)

    with pytest.raises(IncompleteMeasurement, match="x.py"):
        evaluate(case, llm=_RotoPort(), policy=_pipeline_policy(), mode="replay")


def test_en_vivo_un_lote_fallido_sigue_dando_informe(tmp_path: Path) -> None:
    # La misma corrida en vivo es exploratoria: un lote caido no invalida el
    # experimento, solo lo deja parcial (y la cobertura lo declara).
    case = _toy_case(tmp_path)

    report = evaluate(case, llm=_RotoPort(), policy=_pipeline_policy(), mode="live")

    assert report.mode == "live"
    assert report.counts["tp"] == 0


# --- 014 RH10: fixtures del caso y camino con herramientas ------------------------


def _case_con_fixtures(tmp_path: Path) -> Case:
    """Caso con `fixtures/head` y `fixtures/base`: el arbol que sirve el lector."""
    _write_case(
        tmp_path,
        {
            "case": "c",
            "repo": "r",
            "pr_id": 1,
            "base_sha": "B",
            "head_sha": "H",
            "captured_at": "2026-10-16",
            "source": "s",
        },
    )
    (tmp_path / "fixtures" / "head" / "src").mkdir(parents=True)
    (tmp_path / "fixtures" / "base" / "src").mkdir(parents=True)
    (tmp_path / "fixtures" / "head" / "src" / "x.py").write_text("amor = 2\n", encoding="utf-8")
    (tmp_path / "fixtures" / "base" / "src" / "x.py").write_text("amor = 1\n", encoding="utf-8")
    return load_case(tmp_path)


def test_el_caso_carga_sus_fixtures(tmp_path: Path) -> None:
    case = _case_con_fixtures(tmp_path)
    assert case.fixtures is not None and case.fixtures.name == "head"
    assert case.base_fixtures is not None

    otro = tmp_path / "otro"
    otro.mkdir()
    sin_fixtures = _toy_case(otro)
    assert sin_fixtures.fixtures is None


def test_case_vcs_sirve_los_ficheros_del_caso(tmp_path: Path) -> None:
    # L1 (008) y el lector de herramientas ven el mismo arbol: el VCS del caso
    # responde con el fichero versionado, no con "".
    case = _case_con_fixtures(tmp_path)
    vcs = CaseVcs(case)

    assert vcs.get_file("r", "src/x.py", ref="H") == "amor = 2\n"
    assert vcs.get_file("r", "src/x.py", ref="B") == "amor = 1\n"
    assert vcs.get_file("r", "src/no-existe.py", ref="H") == ""
    assert vcs.get_file("r", ".env", ref="H") == ""


def test_la_fabrica_de_fixtures_sirve_el_arbol(tmp_path: Path) -> None:
    case = _case_con_fixtures(tmp_path)
    factory = harness.fixture_reader_factory(case)
    assert factory is not None
    reader = factory(case.repo, case.head_sha, case.base_sha, case.diff)

    head_read = reader.read_file("src/x.py")
    base_read = reader.read_file("src/x.py", ref="base")
    assert head_read is not None and head_read.content == "amor = 2\n"
    assert base_read is not None and base_read.content == "amor = 1\n"


def test_sin_fixtures_no_hay_fabrica() -> None:
    assert harness.fixture_reader_factory(_case_vacia()) is None


def _case_vacia() -> Case:
    return Case(
        name="c",
        repo="r",
        pr_id=1,
        base_sha="b",
        head_sha="h",
        captured_at="2026-10-16",
        source="s",
        scope={},
        diff="",
    )


class _ScriptedPort:
    """Modelo falso con respuestas en orden (guion de herramientas → findings)."""

    def __init__(self, *payloads: str) -> None:
        self._payloads = list(payloads)
        self.calls = 0

    def complete(
        self, *, system, prompt, max_tokens, json_mode=None, response_schema=None, on_reasoning=None
    ):
        del system, prompt, max_tokens, json_mode, response_schema, on_reasoning
        index = min(self.calls, len(self._payloads) - 1)
        self.calls += 1
        return LlmReply(text=self._payloads[index], prompt_tokens=100, completion_tokens=50)


def test_el_runner_con_herramientas_publica_por_el_grafo(tmp_path: Path) -> None:
    # 014 RH4/RH10: con fabrica, el grafo corre el bucle; el hallazgo sigue anclado.
    from agent_review.ports.context import ContextLimits

    case = _case_con_fixtures(tmp_path)
    tools = json.dumps({"tools": [{"tool": "read_file", "path": "src/x.py"}]})
    port = _ScriptedPort(tools, _finding_payload())
    factory = harness.fixture_reader_factory(case)
    run = run_case(
        case,
        llm=port,
        policy=_pipeline_policy(),
        vcs=CaseVcs(case),
        reader_factory=factory,
        tool_limits=ContextLimits(),
    )

    assert port.calls == 2, "un turno de herramientas y el final"
    assert [finding.id for finding in run.published] == ["correctness-x-py-1-amor-no-validado"]


def test_con_guia_el_sistema_es_la_hoja(tmp_path: Path) -> None:
    case = _toy_case(tmp_path)
    seen: list[str] = []
    prompts: list[str] = []

    class _Port:
        def complete(self, *, system, prompt, max_tokens, json_mode=None, response_schema=None):
            del max_tokens, json_mode, response_schema
            seen.append(system)
            prompts.append(prompt)
            return LlmReply(text=_finding_payload(), prompt_tokens=100, completion_tokens=50)

    run_case(
        case,
        llm=_Port(),
        policy=_pipeline_policy(),
        vcs=CaseVcs(case),
        guide="Caza el fallo de la cuenta.",
    )
    assert seen
    assert "<calibration>" in seen[0]
    # 080 D1: la guía cierra el mensaje de usuario, no abre el sistema.
    assert "\n<persona>\n" not in seen[0]
    assert "Caza el fallo de la cuenta." not in seen[0]
    assert "Caza el fallo de la cuenta." in prompts[0]


def test_un_byte_de_la_skill_cambia_la_huella(tmp_path: Path) -> None:
    import shutil

    from agent_review.prompt_assembly import PromptCall, assemble_prompt, references_root, render

    root = references_root()
    call = PromptCall(guide="Caza el fallo.")
    first = render(assemble_prompt("correctness", call, root=root), "system")
    copy = tmp_path / "references"
    shutil.copytree(root, copy)
    scope = copy / "diff-scope.md"
    scope.write_text(scope.read_text(encoding="utf-8") + "\nmarca", encoding="utf-8")
    second = render(assemble_prompt("correctness", call, root=copy), "system")
    same = dict(role="correctness", prompt="lote", max_tokens=10, json_mode="json_object")
    assert prompt_fingerprint(system=first, **same) != prompt_fingerprint(system=second, **same)


# --- 088 AF3/AF4: el grafo de producción y la configuración de la grabación ----


def test_la_grabacion_declara_su_configuracion_solo_si_no_es_la_de_siempre(
    tmp_path: Path,
) -> None:
    case = _toy_case(tmp_path)
    vieja = Recording(case=case.name, case_fingerprint=case_fingerprint(case), calls={})
    assert "config" not in json.loads(vieja.dump()), "una de correctness no cambia de bytes"
    assert Recording.from_dict(json.loads(vieja.dump())).config == harness.CONFIG_CORRECTNESS
    grafo = Recording(
        case=case.name,
        case_fingerprint=case_fingerprint(case),
        calls={},
        config=harness.CONFIG_GRAFO,
    )
    assert json.loads(grafo.dump())["config"] == "grafo"
    assert Recording.from_dict(json.loads(grafo.dump())).config == "grafo"


def test_una_grabacion_del_grafo_no_mide_correctness(tmp_path: Path) -> None:
    case = _toy_case(tmp_path)
    recording = Recording(
        case=case.name,
        case_fingerprint=case_fingerprint(case),
        calls={},
        config=harness.CONFIG_GRAFO,
    )
    with pytest.raises(FingerprintMismatch, match="es de la configuración 'grafo'"):
        evaluate(
            case,
            llm=ReplayLlm(recording, case, role="correctness"),
            policy=_pipeline_policy(),
            recording=recording,
        )


def test_case_models_da_a_cada_rol_su_puerto_y_suma_el_gasto(tmp_path: Path) -> None:
    case = _toy_case(tmp_path)
    recording = Recording(case=case.name, case_fingerprint=case_fingerprint(case), calls={})
    models = harness.CaseModels.recording(
        {"correctness": "m", "security": "m", "fixer": "", "verifier": None},
        recording,
        lambda role: _FakePort(_finding_payload()),
    )
    assert dict(models.roles) == {"correctness": "m", "security": "m"}
    assert models.port_for("fixer") is None
    correctness = models.port_for("correctness")
    assert correctness is models.port_for("correctness"), "un puerto por rol"
    security = models.port_for("security")
    assert security is not correctness
    for port in (correctness, security, security):
        assert port is not None
        port.complete(system="S", prompt="P", max_tokens=10)
    assert [call.role for call in recording.order or ()] == ["correctness", "security", "security"]
    assert models.usage().total == 450
    assert models.usage_by_role() == {
        "correctness": {
            "prompt": 100,
            "completion": 50,
            "reasoning": 0,
            "cached": None,
            "calls": 1,
        },
        "security": {"prompt": 200, "completion": 100, "reasoning": 0, "cached": None, "calls": 2},
    }


def test_grabar_a_la_vez_no_repite_ni_pierde_ids(tmp_path: Path) -> None:
    import threading

    case = _toy_case(tmp_path)
    recording = Recording(case=case.name, case_fingerprint=case_fingerprint(case), calls={})

    def graba(index: int) -> None:
        for turn in range(50):
            record_call(
                recording,
                role=f"r{index}",
                system="S",
                prompt=f"{index}-{turn}",
                max_tokens=10,
                reply=LlmReply(text="{}"),
            )

    hilos = [threading.Thread(target=graba, args=(index,)) for index in range(8)]
    for hilo in hilos:
        hilo.start()
    for hilo in hilos:
        hilo.join()
    order = recording.order or []
    assert sorted(call.call_id for call in order) == list(range(400))
    assert [call.call_id for call in order] == list(range(400))


def test_la_cache_por_lote_separa_las_personas(tmp_path: Path) -> None:
    case = _toy_case(tmp_path)
    recording = Recording(case=case.name, case_fingerprint=case_fingerprint(case), calls={})
    for role in ("correctness", "security"):
        record_call(
            recording,
            role=role,
            system="S",
            prompt=role,
            max_tokens=10,
            reply=LlmReply(text="{}", prompt_tokens=100, cached_tokens=40),
            batch_index=0,
            turn=0,
        )
    assert harness.cache_by_batch(recording) == {
        "correctness/0": {"cached": 40, "ratio": 0.4},
        "security/0": {"cached": 40, "ratio": 0.4},
    }


def test_el_grafo_de_produccion_pide_los_fixtures_del_caso(tmp_path: Path) -> None:
    from agent_review.settings import Settings

    case = _toy_case(tmp_path)
    recording = Recording(
        case=case.name,
        case_fingerprint=case_fingerprint(case),
        calls={},
        config=harness.CONFIG_GRAFO,
    )
    models = harness.CaseModels.replay({"correctness": "m"}, recording, case)
    with pytest.raises(IncompleteMeasurement, match="no trae fixtures/head"):
        harness.run_graph_case(case, settings=Settings(), models=models)


def test_el_grafo_de_produccion_graba_y_reproduce_lo_mismo(tmp_path: Path) -> None:
    # Todas las personas de fábrica, el orquestador y el verificador sobre el caso
    # de juguete con fixtures: la grabación reproduce el mismo conjunto y gasto.
    from agent_review.models_registry import ModelRegistry
    from agent_review.settings import Settings

    case = _case_con_fixtures(tmp_path)
    settings = Settings(database_url="", redis_url="")
    roles = ModelRegistry.from_settings(settings, gated=False).roles
    recording = Recording(
        case=case.name,
        case_fingerprint=case_fingerprint(case),
        calls={},
        config=harness.CONFIG_GRAFO,
    )
    vivo = harness.CaseModels.recording(
        roles, recording, lambda role: _ScriptedPort(json.dumps({"findings": []}))
    )
    report, primera = harness.evaluate_graph_detail(
        case, settings=settings, models=vivo, mode="live", recording=recording
    )
    grabados = {call.role for call in recording.order or ()}
    assert "orchestrator" in grabados
    assert len(grabados) > 2
    assert set(primera.usage_by_role) == grabados

    replay = harness.CaseModels.replay(roles, recording, case)
    _report, segunda = harness.evaluate_graph_detail(
        case, settings=settings, models=replay, mode="replay", recording=recording
    )
    assert segunda.tokens == primera.tokens
    assert segunda.usage_by_role == primera.usage_by_role
    assert [f.id for f in segunda.published] == [f.id for f in primera.published]
    assert report.mode == "live"


def test_una_huella_del_verificador_que_no_casa_invalida_el_replay(tmp_path: Path) -> None:
    # El nodo `verify` traga un fallo permanente del modelo y deja el hallazgo
    # unverified. Una grabación caducada no es eso: el *replay* tiene que abortar.
    from dataclasses import replace

    from agent_review.models_registry import ModelRegistry
    from agent_review.settings import Settings

    case = _case_con_fixtures(tmp_path)
    settings = Settings(database_url="", redis_url="")
    roles = ModelRegistry.from_settings(settings, gated=False).roles
    recording = Recording(
        case=case.name,
        case_fingerprint=case_fingerprint(case),
        calls={},
        config=harness.CONFIG_GRAFO,
    )

    def _port(role: str) -> _ScriptedPort:
        if role == "verifier":
            return _ScriptedPort(json.dumps({"verdict": "unproven", "reason": "guion"}))
        if role == "orchestrator":
            return _ScriptedPort(
                json.dumps({"depth": "full", "reason": "toca código"}),
                json.dumps({"intent": "subir amor"}),
                json.dumps({"reviewers": [{"role": "correctness", "reason": "lógica"}]}),
            )
        payload = json.loads(_finding_payload())
        payload["findings"][0]["severity"] = "P1"
        return _ScriptedPort(json.dumps(payload))

    vivo = harness.CaseModels.recording(roles, recording, _port)
    harness.evaluate_graph_detail(
        case, settings=settings, models=vivo, mode="live", recording=recording
    )
    assert recording.order is not None
    mutated = [
        replace(call, fingerprint="sha256:" + "0" * 64) if call.role == "verifier" else call
        for call in recording.order
    ]
    assert any(call.role == "verifier" for call in recording.order), (
        "el verificador tenía que llamar"
    )
    stale = Recording(
        case=recording.case,
        case_fingerprint=recording.case_fingerprint,
        calls={},
        order=mutated,
        config=harness.CONFIG_GRAFO,
    )
    replay = harness.CaseModels.replay(roles, stale, case)
    with pytest.raises(FingerprintMismatch, match="verifier"):
        harness.evaluate_graph_detail(
            case, settings=settings, models=replay, mode="replay", recording=stale
        )


def _grabar_grafo(
    case: Case, settings: object, port_for_role: object
) -> tuple[Recording, harness.Run]:
    from agent_review.models_registry import ModelRegistry

    roles = ModelRegistry.from_settings(settings, gated=False).roles  # type: ignore[arg-type]
    recording = Recording(
        case=case.name,
        case_fingerprint=case_fingerprint(case),
        calls={},
        config=harness.CONFIG_GRAFO,
    )
    vivo = harness.CaseModels.recording(roles, recording, port_for_role)  # type: ignore[arg-type]
    run = harness.run_graph_case(case, settings=settings, models=vivo)  # type: ignore[arg-type]
    return recording, run


def test_el_grafo_de_produccion_lee_con_el_denylist_del_perfil(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Lo que el perfil veta, el lector del caso tampoco lo sirve: como el worker.
    from agent_review.settings import Settings

    case = _case_con_fixtures(tmp_path)
    settings = Settings(
        database_url="",
        redis_url="",
        repo_profile={"context_denylist": ["config/secrets/**"]},
    )
    pedidos: list[tuple[str, ...]] = []
    original = harness.fixture_reader_factory

    def espia(caso: Case, *, denylist: tuple[str, ...] = ()) -> object:
        pedidos.append(denylist)
        return original(caso, denylist=denylist)

    monkeypatch.setattr(harness, "fixture_reader_factory", espia)
    _grabar_grafo(case, settings, lambda role: _ScriptedPort(json.dumps({"findings": []})))
    assert pedidos == [("config/secrets/**",)]
    secreto = tmp_path / "fixtures" / "head" / "config" / "secrets"
    secreto.mkdir(parents=True)
    (secreto / "k.txt").write_text("clave\n", encoding="utf-8")
    lector = original(case, denylist=("config/secrets/**",))
    assert lector is not None
    abierto = lector("r", "H", "B", "")
    assert abierto.read_file("config/secrets/k.txt") is None
    assert abierto.read_file("src/x.py") is not None


def test_el_grafo_de_produccion_corre_en_serie(tmp_path: Path) -> None:
    # Las personas comparten presupuesto, y reserva la primera que llega: en
    # paralelo, quién se queda sin él dependería de los hilos y el replay no
    # reproduciría la grabación. Ninguna llamada se solapa con otra.
    import threading
    import time

    from agent_review.settings import Settings

    case = _case_con_fixtures(tmp_path)
    settings = Settings(database_url="", redis_url="")
    cerrojo = threading.Lock()
    estado = {"activas": 0, "maximo": 0}

    class _Lenta(_ScriptedPort):
        def complete(self, **kwargs: object) -> LlmReply:  # type: ignore[override]
            with cerrojo:
                estado["activas"] += 1
                estado["maximo"] = max(estado["maximo"], estado["activas"])
            time.sleep(0.005)
            try:
                return super().complete(**kwargs)  # type: ignore[arg-type]
            finally:
                with cerrojo:
                    estado["activas"] -= 1

    recording, _run = _grabar_grafo(
        case, settings, lambda role: _Lenta(json.dumps({"findings": []}))
    )
    roles = {call.role for call in recording.order or ()}
    assert len(roles) > 2, "el grafo despacha varias personas"
    assert estado["maximo"] == 1
    otra, _segunda = _grabar_grafo(
        case, settings, lambda role: _Lenta(json.dumps({"findings": []}))
    )
    assert [c.role for c in otra.order or ()] == [c.role for c in recording.order or ()]


def test_la_corrida_del_grafo_dice_su_roster_y_si_alguna_persona_lee(tmp_path: Path) -> None:
    # La atribución necesita las personas que entraron y si alguna leía ficheros:
    # sin un rol con herramientas, lo que pide otro fichero es `invisible`.
    from agent_review.settings import Settings

    case = _case_con_fixtures(tmp_path)
    sin_lectura = Settings(database_url="", redis_url="", review_tools_roles="")
    _rec, run = _grabar_grafo(
        case, sin_lectura, lambda role: _ScriptedPort(json.dumps({"findings": []}))
    )
    assert run.tools is False
    assert run.roster, "el orquestador o la puerta dicen quién entra"

    con_lectura = Settings(database_url="", redis_url="", review_tools_roles="correctness")
    _rec, run = _grabar_grafo(
        case, con_lectura, lambda role: _ScriptedPort(json.dumps({"findings": []}))
    )
    assert run.tools is True


def test_el_informe_puntua_tres_momentos() -> None:
    # 088 AF7: lo que encontró el grafo, lo que deja pasar la política y lo
    # publicado. La cabecera sigue siendo la de `merged`.
    case = _case(expected=[Label(id="A", match=("mark_done",))])
    hallazgo = _finding(fid="a", title="mark_done", line=1)
    ruido = _finding(fid="z", title="ruido", line=3)
    report = measure(
        case,
        [hallazgo, ruido],
        moments={"merged": [hallazgo, ruido], "policy": [hallazgo], "published": []},
    )
    assert set(report.moments) == {"merged", "policy", "published"}
    assert report.moments["merged"]["tp"] == report.counts["tp"]
    assert report.moments["merged"]["recall"] == report.metrics["recall"]
    assert report.moments["merged"]["precision"] == 0.5
    assert report.moments["policy"]["precision"] == 1.0
    assert report.moments["published"]["published"] == 0
    assert report.moments["published"]["recall"] == 0.0


def test_la_corrida_del_grafo_trae_lo_que_pasa_la_politica_y_lo_publicado(
    tmp_path: Path,
) -> None:
    from agent_review.settings import Settings

    case = _case_con_fixtures(tmp_path)
    _rec, run = _grabar_grafo(
        case,
        Settings(database_url="", redis_url=""),
        lambda role: _ScriptedPort(json.dumps({"findings": []})),
    )
    merged = {f.id for f in run.published}
    kept = {f.id for f in run.kept}
    shown = {f.id for f in run.shown}
    assert shown <= kept <= merged


def test_el_informe_por_rol_puntua_solo_a_quien_tiene_etiquetas() -> None:
    # 088 AF8: cada rol con sus etiquetas, sus trampas y su coste. Un rol sin
    # etiquetas no recibe recall ni precision, pero sí cuenta trampas y llamadas.
    case = _case(
        expected=[Label(id="A", match=("mark_done",))],
        must_not_report=[Label(id="T", match=("trampa",))],
    )
    suyo = _finding(fid="correctness-1", title="mark_done", line=1)
    ajeno = _finding(fid="x", title="trampa", line=9)
    report = measure(
        case,
        [suyo, ajeno],
        moments={"merged": [suyo, ajeno], "policy": [suyo], "published": [suyo]},
        sources={"x": "security"},
        usage_by_role={
            "correctness": {"prompt": 10, "completion": 5, "calls": 1},
            "verifier": {"prompt": 7, "completion": 3, "calls": 2},
        },
    )
    assert set(report.by_role) == {"correctness", "security", "verifier"}
    correctness = report.by_role["correctness"]
    assert correctness["labels"] == 1 and correctness["scored"] is True
    assert correctness["calls"] == 1 and correctness["tokens"] == 15
    assert correctness["merged"]["recall"] == 1.0
    assert correctness["merged"]["precision"] == 1.0
    security = report.by_role["security"]
    assert security["scored"] is False
    assert security["merged"]["fp_labeled"] == 1
    assert security["merged"]["recall"] is None and security["merged"]["precision"] is None
    assert security["policy"]["findings"] == 0
    assert report.by_role["verifier"]["calls"] == 2


def test_persona_of_lee_finding_sources_y_si_falta_el_prefijo_del_id() -> None:
    hallazgo = _finding(fid="security-3", title="t")
    assert harness.persona_of(hallazgo, {}) == "security"
    assert harness.persona_of(hallazgo, {"security-3": "arch"}) == "arch"
    assert harness.persona_of(_finding(fid="f", title="t"), {}) == ""


def test_la_corrida_por_rol_suma_casos_y_avisa_de_la_muestra_corta() -> None:
    def informe(n_labels: int) -> harness.Report:
        case = _case(expected=[Label(id=f"L{i}", match=(f"cosa{i}",)) for i in range(n_labels)])
        hallazgo = _finding(fid="correctness-0", title="cosa0", line=1)
        return measure(
            case,
            [hallazgo],
            moments={"merged": [hallazgo], "policy": [hallazgo], "published": [hallazgo]},
            usage_by_role={"correctness": {"prompt": 1, "completion": 1, "calls": 1}},
        )

    corta = harness.aggregate_by_role([informe(2)])
    assert corta["correctness"]["sample"] == "insuficiente"
    total = harness.aggregate_by_role([informe(2), informe(3)])
    correctness = total["correctness"]
    assert correctness["labels"] == 5 and correctness["sample"] == "ok"
    assert correctness["cases"] == 2 and correctness["calls"] == 2
    assert correctness["merged"]["tp"] == 2
    assert correctness["merged"]["recall"] == 0.4
    lines = harness.format_by_role(total)
    assert lines[1].startswith("correctness") and "0.40/1.00/0" in lines[1]
    assert lines[-1].startswith("total")


def test_run_graph_case_pasa_publish_quota_a_publication_plan(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # AF16 dejó el cupo en `build_graph`; el harness tiene que pasarlo también a
    # `publication_plan`, si no el informe recorta con el de fábrica.
    from agent_review.ranking import PUBLISH_QUOTA
    from agent_review.settings import Settings

    case = _case_con_fixtures(tmp_path)
    settings = Settings(database_url="", redis_url="")
    vistos: list[int] = []
    original = harness.publication_plan

    def espia(state: object, *, publish_quota: int = PUBLISH_QUOTA) -> object:
        vistos.append(publish_quota)
        return original(state, publish_quota=publish_quota)  # type: ignore[arg-type]

    monkeypatch.setattr(harness, "publication_plan", espia)
    de_fabrica: list[int] = []
    original_build = harness.build_graph

    def build_espia(**kwargs: object) -> object:
        de_fabrica.append(int(kwargs["publish_quota"]))  # type: ignore[arg-type]
        return original_build(**kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(harness, "build_graph", build_espia)
    _grabar_grafo(case, settings, lambda role: _ScriptedPort(json.dumps({"findings": []})))
    assert vistos == [PUBLISH_QUOTA]
    assert de_fabrica == [PUBLISH_QUOTA]

    vistos.clear()
    de_fabrica.clear()
    recording = Recording(
        case=case.name,
        case_fingerprint=case_fingerprint(case),
        calls={},
        config=harness.CONFIG_GRAFO,
    )
    from agent_review.models_registry import ModelRegistry

    roles = ModelRegistry.from_settings(settings, gated=False).roles
    models = harness.CaseModels.recording(
        roles,
        recording,
        lambda role: _ScriptedPort(json.dumps({"findings": []})),
    )
    harness.run_graph_case(case, settings=settings, models=models, publish_quota=2)
    assert vistos == [2]
    assert de_fabrica == [2]


def test_run_graph_case_acepta_settings_overlayados(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # El overlay del YAML es AF19; aquí basta con inyectar Settings ya cambiados.
    from agent_review.settings import Settings

    case = _case_con_fixtures(tmp_path)
    factory = Settings(database_url="", redis_url="")
    prompts = {role: dict(body) for role, body in factory.node_prompts.items()}
    prompts["select"] = {"guide": prompts["select"]["guide"] + "\n# candidata"}
    overlay = factory.model_copy(update={"verifier_max_findings": 3, "node_prompts": prompts})
    capturado: dict[str, object] = {}
    original = harness.graph_arguments

    def espia(*args: object, **kwargs: object) -> dict[str, object]:
        result = original(*args, **kwargs)  # type: ignore[arg-type]
        capturado.update(result)
        return result

    monkeypatch.setattr(harness, "graph_arguments", espia)
    _grabar_grafo(case, overlay, lambda role: _ScriptedPort(json.dumps({"findings": []})))
    assert capturado["verifier_max_findings"] == 3
    guias = capturado["orchestrator_guides"]
    assert isinstance(guias, dict)
    assert str(guias["select"]).endswith("# candidata")


def test_case_models_mixto_pone_un_rol_en_vivo_y_el_resto_en_replay(tmp_path: Path) -> None:
    # Gancho del examen (AF20): no corre el grafo ni las *k* pasadas.
    case = _toy_case(tmp_path)
    recording = Recording(
        case=case.name,
        case_fingerprint=case_fingerprint(case),
        calls={},
        order=[],
        config=harness.CONFIG_GRAFO,
    )
    vivo = _ScriptedPort("{}")
    models = harness.CaseModels.mixed(
        {"verifier": "m", "correctness": "m"},
        recording,
        case,
        lambda role: vivo,
        live_roles={"verifier"},
    )
    assert models.port_for("verifier") is vivo
    replay = models.port_for("correctness")
    assert isinstance(replay, ReplayLlm)
    assert replay is models.port_for("correctness")


def test_las_etiquetas_casan_con_lo_que_escribio_el_revisor() -> None:
    # 099: el verificador puede corregir el título; la etiqueta se escribió sobre el del revisor.
    suyo = _finding(title="Resta dos veces", why="cobra de menos", fid="a")
    otro = _finding(title="Sin tocar", fid="b")
    corregido = suyo.model_copy(update={"title": "a_cobrar ya es neto", "why_it_matters": "leido"})
    veredicto = VerificationResult(finding_id="a", verdict=Veredicto.CONFIRMED, title="a_cobrar")
    worded = harness.reviewer_words([suyo, otro], {"a": veredicto})
    publicados = worded([corregido, otro])
    assert publicados == (suyo, otro)
    assert worded([corregido])[0] is publicados[0], "`published` y `shown` se comparan por objeto"
