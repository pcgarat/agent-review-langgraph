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
from agent_review.ranking import PUBLISH_QUOTA, Block, blocks, quota, rank_key, sorted_by_rank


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


def _apart(prefix: str, count: int, **kwargs: object) -> list[Finding]:
    """`count` hallazgos en ficheros distintos: cada uno es su propio bloque."""
    return [
        _finding(f"{prefix}{i}", line=10, file=f"src/{prefix}{i}.py", **kwargs)  # type: ignore[arg-type]
        for i in range(count)
    ]


def _heads(selected: list[Block]) -> list[str]:
    return [block.head.id for block in selected]


def test_la_cabeza_usa_la_severidad_efectiva_si_se_pasa() -> None:
    degraded = _finding("degraded", line=10, severity=Severity.P1)
    other = _finding("other", line=12, severity=Severity.P2)
    # Sin severidades manda la de la persona, como en la 073.
    assert blocks([degraded, other], {})[0].head.id == "degraded"
    # Con la del gate, el P1 degradado a P3 no encabeza al P2.
    effective = {"degraded": Severity.P3}
    assert blocks([degraded, other], {}, severities=effective)[0].head.id == "other"


def test_el_cupo_deja_fuera_lo_que_pasa_de_ocho() -> None:
    nine = _apart("p1_", 9, severity=Severity.P1)
    inside, outside = quota(nine, {}, severities={})
    assert PUBLISH_QUOTA == 8
    assert len(inside) == 8
    assert len(outside) == 1


def test_un_p0_entra_aunque_el_cupo_este_lleno() -> None:
    ten = _apart("p1_", 10, severity=Severity.P1)
    p0 = _finding("p0", line=10, file="src/z.py", severity=Severity.P0)
    inside, outside = quota([*ten, p0], {}, severities={})
    assert "p0" in _heads(inside)
    assert len(inside) == 9
    assert len(outside) == 2


def test_un_p0_degradado_por_el_gate_ocupa_sitio() -> None:
    ten = _apart("p1_", 10, severity=Severity.P1)
    p0 = _finding("p0", line=10, file="src/z.py", severity=Severity.P0)
    inside, _ = quota([*ten, p0], {}, severities={"p0": Severity.P1})
    assert len(inside) == 8


def test_lo_confirmado_leyendo_va_por_delante_de_un_p2() -> None:
    p2 = _apart("p2_", 8, severity=Severity.P2)
    confirmed = _finding(
        "confirmed",
        line=10,
        file="src/z.py",
        severity=Severity.P3,
        verification=Verification.VERIFIED_GROUNDED,
    )
    inside, outside = quota([*p2, confirmed], {}, severities={})
    assert _heads(inside)[0] == "confirmed"
    assert len(outside) == 1


def test_cinco_anclas_cercanas_ocupan_un_sitio() -> None:
    close = [
        _finding(f"c{i}", line=134 + i, severity=Severity.P2 if i else Severity.P1)
        for i in range(5)
    ]
    apart = _finding("apart", line=136, file="src/otro.py")
    inside, outside = quota([*close, apart], {}, severities={})
    assert outside == []
    assert len(inside) == 2
    joined = next(block for block in inside if len(block.findings) == 5)
    assert joined.head.id == "c0"
    assert all(block.head.file != joined.head.file for block in inside if block is not joined)


def test_dos_corridas_iguales_dan_los_mismos_bloques() -> None:
    findings = [
        *_apart("a", 6, severity=Severity.P2),
        *_apart("b", 6, severity=Severity.P3),
        _finding("x", line=10, severity=Severity.P1),
        _finding("y", line=12, severity=Severity.P2),
    ]
    first = quota(findings, {"x": "correctness"}, severities={})
    second = quota(list(reversed(findings)), {"x": "correctness"}, severities={})
    assert [_heads(part) for part in first] == [_heads(part) for part in second]


def test_lo_que_solo_va_al_resumen_no_encabeza_si_un_vecino_puede() -> None:
    refuted = _finding("refuted", line=10, severity=Severity.P1)
    sound = _finding("sound", line=12, severity=Severity.P2)
    grouped = blocks([refuted, sound], {}, muted=frozenset({"refuted"}))
    assert grouped[0].head.id == "sound"
    # Si todos van solo al resumen, manda la severidad.
    both = blocks([refuted, sound], {}, muted=frozenset({"refuted", "sound"}))
    assert both[0].head.id == "refuted"


def test_un_miembro_confirmado_sube_todo_el_bloque() -> None:
    p2 = _apart("p2_", 8, severity=Severity.P2)
    head = _finding("head", line=5, file="src/z.py", severity=Severity.P1)
    confirmed = _finding(
        "confirmed",
        line=7,
        file="src/z.py",
        severity=Severity.P2,
        verification=Verification.VERIFIED_GROUNDED,
    )
    inside, outside = quota([*p2, head, confirmed], {}, severities={})
    assert _heads(inside)[0] == "head"
    assert len(outside) == 1
    assert "head" not in _heads(outside)
