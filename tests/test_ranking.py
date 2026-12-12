"""Orden y bloques de candidatos (073 D6, que la 071 reutiliza).

La función es pura: mismo fichero y anclas a cinco líneas forman un bloque; el
orden es severidad, personas distintas del bloque, confianza, fichero y línea. La
071 añade el escalón del veredicto; la 073 no.
"""

from __future__ import annotations

from agent_review.domain.models import (
    AutofixClass,
    Finding,
    Owner,
    Severity,
    Verification,
)
from agent_review.ranking import Block, blocks, rank_key, sorted_by_rank


def _finding(
    finding_id: str,
    *,
    line: int,
    severity: Severity = Severity.P2,
    confidence: int = 75,
    file: str = "src/foo.py",
    verification: Verification = Verification.UNVERIFIED,
) -> Finding:
    return Finding(
        id=finding_id,
        title=f"titulo {finding_id}",
        severity=severity,
        file=file,
        line=line,
        why_it_matters="rompe",
        autofix_class=AutofixClass.MANUAL,
        owner=Owner.HUMAN,
        confidence=confidence,
        failure_scenario=f"estado -> {file}:{line} -> falla",
        verification=verification,
        verification_evidence=(
            [f"{file}:{line} foo"] if verification is not Verification.UNVERIFIED else []
        ),
        evidence=[f"{file}:{line} foo"],
    )


def test_anclas_cercanas_en_el_mismo_fichero_son_un_bloque() -> None:
    a = _finding("a", line=10)
    b = _finding("b", line=14)
    c = _finding("c", line=40)
    other = _finding("d", line=11, file="src/bar.py")
    grouped = blocks([a, b, c, other], {})
    sizes = sorted(len(block.findings) for block in grouped)
    assert sizes == [1, 1, 2]
    joined = next(block for block in grouped if len(block.findings) == 2)
    assert {f.id for f in joined.findings} == {"a", "b"}


def test_una_cadena_de_anclas_forma_un_solo_bloque() -> None:
    # 10, 14 y 18: cada uno a cinco del anterior, aunque 10 y 18 disten ocho.
    group = blocks([_finding("a", line=10), _finding("b", line=14), _finding("c", line=18)], {})
    assert len(group) == 1
    assert {f.id for f in group[0].findings} == {"a", "b", "c"}


def test_el_bloque_cuenta_las_personas_distintas() -> None:
    a = _finding("a", line=10)
    b = _finding("b", line=12)
    with_personas = blocks([a, b], {"a": "correctness", "b": "security"})
    assert len(with_personas) == 1
    assert with_personas[0].personas == frozenset({"correctness", "security"})
    # La misma persona repetida no suma: es una señal de corroboración.
    same = blocks([a, b], {"a": "correctness", "b": "correctness"})
    assert same[0].personas == frozenset({"correctness"})


def test_la_cabeza_del_bloque_es_la_mas_grave() -> None:
    mild = _finding("mild", line=10, severity=Severity.P3)
    severe = _finding("severe", line=12, severity=Severity.P0)
    block: Block = blocks([mild, severe], {})[0]
    assert block.head.id == "severe"


def test_orden_sin_veredicto_es_estable_y_por_severidad() -> None:
    p1 = _finding("p1", line=10, severity=Severity.P1)
    p0 = _finding("p0", line=20, severity=Severity.P0)
    first = sorted_by_rank([p1, p0], {})
    second = sorted_by_rank([p0, p1], {})
    assert [f.id for f in first] == ["p0", "p1"]
    assert [f.id for f in first] == [f.id for f in second]


def test_el_desempate_sigue_personas_del_bloque_y_confianza() -> None:
    alone = _finding("alone", line=50, confidence=75)
    shared = _finding("shared", line=10, confidence=75)
    sources = {"shared": "correctness"}
    # `shared` está en un bloque con otra persona: gana a `alone` a igual severidad.
    assert [f.id for f in sorted_by_rank([alone, shared], sources)] == ["shared", "alone"]
    sure = _finding("sure", line=10, confidence=100)
    unsure = _finding("unsure", line=20, confidence=50)
    assert [f.id for f in sorted_by_rank([unsure, sure], {})] == ["sure", "unsure"]


def test_con_veredicto_lo_confirmado_leyendo_va_primero() -> None:
    confirmed = _finding(
        "confirmed", line=10, severity=Severity.P2, verification=Verification.VERIFIED_GROUNDED
    )
    critical = _finding("critical", line=20, severity=Severity.P0)
    ordered = sorted_by_rank([critical, confirmed], {}, with_verdict=True)
    assert [f.id for f in ordered] == ["confirmed", "critical"]
    # Sin el escalón (073) manda la severidad.
    without = sorted_by_rank([critical, confirmed], {}, with_verdict=False)
    assert [f.id for f in without] == ["critical", "confirmed"]


def test_rank_key_usa_la_severidad_efectiva_del_gate() -> None:
    finding = _finding("f", line=10, severity=Severity.P0)
    degraded = rank_key(finding, frozenset(), with_verdict=False, severity=Severity.P3)
    native = rank_key(finding, frozenset(), with_verdict=False)
    assert degraded[0] > native[0]
