"""Orden y bloques de candidatos (073 D6, que la 071 reutiliza).

La función es pura: mismo fichero y anclas a cinco líneas forman un bloque; el
orden es severidad, personas distintas del bloque, confianza, fichero y línea. La
071 añade el escalón del veredicto; la 073 no. La 081 une en el cupo los bloques
del mismo fichero que dicen el mismo título.
"""

from __future__ import annotations

from agent_review.domain.models import (
    AutofixClass,
    Finding,
    Owner,
    Severity,
    Verification,
)
from agent_review.ranking import (
    PUBLISH_QUOTA,
    Block,
    blocks,
    quota,
    rank_key,
    sorted_by_rank,
    title_key,
)


def _finding(
    finding_id: str,
    *,
    line: int,
    severity: Severity = Severity.P2,
    confidence: int = 75,
    file: str = "src/foo.py",
    verification: Verification = Verification.UNVERIFIED,
    title: str | None = None,
) -> Finding:
    return Finding(
        id=finding_id,
        title=title if title is not None else f"titulo {finding_id}",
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


_MENU_SCROLL_O = "El menú contextual no se cierra al hacer scroll o redimensionar"
_MENU_SCROLL_NI = "El menú contextual no se cierra al hacer scroll ni al redimensionar"
_MENU_BORDE = "El menú contextual queda fuera de la ventana si el nodo está cerca del borde"
_ENCAJE_FICHA_3 = "El encaje no se repite al cambiar de ficha con los mismos nodos"
_ENCAJE_MIDE_3 = "El encaje inicial no se repite si el nodo se mide después"
_ENCAJE_AUTO_3 = "El encaje automático se dispara en cada cambio de nodos"
_ENCAJE_FICHA_4 = "El encaje no se repite al cambiar de ficha si los nodos coinciden"
_ENCAJE_BORRADO_4 = "El borrado deja el grafo sin nodos y el encaje no se repite"
_ENCAJE_MIDE_4 = "El encaje inicial se pierde si el nodo se mide antes que el lienzo"


def _ids(block: Block) -> set[str]:
    return {finding.id for finding in block.findings}


def test_la_clave_del_titulo_quita_tildes_y_palabras_vacias() -> None:
    assert title_key(_MENU_SCROLL_O) == title_key(_MENU_SCROLL_NI)
    assert title_key(_MENU_SCROLL_O) == (
        "menu",
        "contextual",
        "no",
        "cierra",
        "hacer",
        "scroll",
        "redimensionar",
    )
    assert "no" in title_key("El menú no se cierra nunca sin aviso")
    assert "sin" in title_key("Queda sin cerrar el panel inferior")
    assert "nunca" in title_key("Nunca se cierra el menú contextual")
    assert title_key("El año no cambia") == ("año", "no", "cambia")


def test_los_titulos_del_menu_de_medida_080_1_ocupan_un_bloque() -> None:
    fuera = _finding(
        "fuera",
        line=251,
        file="escritorio/src/panels/desk/ReviewCard.tsx",
        severity=Severity.P3,
        title=_MENU_BORDE,
    )
    cierra_251 = _finding(
        "cierra-251",
        line=251,
        file="escritorio/src/panels/desk/ReviewCard.tsx",
        severity=Severity.P3,
        title=_MENU_SCROLL_NI,
    )
    cierra_355 = _finding(
        "cierra-355",
        line=355,
        file="escritorio/src/panels/desk/ReviewCard.tsx",
        severity=Severity.P3,
        title=_MENU_SCROLL_O,
    )
    inside, outside = quota([fuera, cierra_251, cierra_355], {}, severities={})
    assert outside == []
    assert len(inside) == 1
    assert _ids(inside[0]) == {"fuera", "cierra-251", "cierra-355"}
    # `blocks()` sigue sin mirar el título: 251 y 355 quedan separados.
    assert len(blocks([fuera, cierra_251, cierra_355], {})) == 2


def test_los_titulos_del_encaje_siguen_en_bloques_distintos() -> None:
    file = "escritorio/src/graph/GraphCanvas.tsx"
    medida_3 = [
        _finding("auto", line=309, file=file, severity=Severity.P3, title=_ENCAJE_AUTO_3),
        _finding("ficha3", line=309, file=file, severity=Severity.P3, title=_ENCAJE_FICHA_3),
        _finding("mide3", line=333, file=file, severity=Severity.P3, title=_ENCAJE_MIDE_3),
    ]
    inside, outside = quota(medida_3, {}, severities={})
    assert outside == []
    assert len(inside) == 2
    juntos = next(block for block in inside if len(block.findings) == 2)
    assert _ids(juntos) == {"auto", "ficha3"}
    lejos = next(block for block in inside if len(block.findings) == 1)
    assert _ids(lejos) == {"mide3"}

    medida_4 = [
        _finding("ficha4", line=309, file=file, severity=Severity.P3, title=_ENCAJE_FICHA_4),
        _finding("borrado", line=320, file=file, severity=Severity.P3, title=_ENCAJE_BORRADO_4),
        _finding("mide4", line=333, file=file, severity=Severity.P3, title=_ENCAJE_MIDE_4),
    ]
    inside4, outside4 = quota(medida_4, {}, severities={})
    assert outside4 == []
    assert len(inside4) == 3


def test_titulos_distintos_lejanos_siguen_separados() -> None:
    left = _finding("left", line=10, title="El panel inferior no se reabre")
    right = _finding("right", line=40, title="El menú contextual queda abierto")
    inside, outside = quota([left, right], {}, severities={})
    assert outside == []
    assert len(inside) == 2


def test_el_mismo_titulo_en_dos_ficheros_no_se_junta() -> None:
    title = "El menú contextual no se cierra al hacer scroll"
    left = _finding("left", line=10, file="src/a.py", title=title)
    right = _finding("right", line=10, file="src/b.py", title=title)
    inside, outside = quota([left, right], {}, severities={})
    assert outside == []
    assert len(inside) == 2


def test_un_titulo_de_menos_de_tres_palabras_no_une_anclas_lejanas() -> None:
    left = _finding("left", line=10, title="Sin tests")
    right = _finding("right", line=40, title="Sin tests")
    assert len(title_key("Sin tests")) < 3
    inside, outside = quota([left, right], {}, severities={})
    assert outside == []
    assert len(inside) == 2


def test_la_cercania_sigue_juntando_titulos_distintos() -> None:
    left = _finding("left", line=10, title="El panel inferior no se reabre")
    right = _finding("right", line=14, title="El menú contextual queda abierto")
    inside, outside = quota([left, right], {}, severities={})
    assert outside == []
    assert len(inside) == 1
    assert _ids(inside[0]) == {"left", "right"}


def test_la_cabeza_del_bloque_unido_es_la_de_severidad_efectiva() -> None:
    title = "El menú contextual no se cierra al hacer scroll"
    mild = _finding("mild", line=10, severity=Severity.P3, title=title)
    severe = _finding("severe", line=40, severity=Severity.P1, title=title)
    inside, _ = quota([mild, severe], {}, severities={})
    assert len(inside) == 1
    assert inside[0].head.id == "severe"
    # El P1 degradado a P3 no encabeza al P2 lejano del mismo título.
    degraded = _finding("degraded", line=10, severity=Severity.P1, title=title)
    other = _finding("other", line=40, severity=Severity.P2, title=title)
    inside_gate, _ = quota(
        [degraded, other], {}, severities={"degraded": Severity.P3, "other": Severity.P2}
    )
    assert inside_gate[0].head.id == "other"


def test_el_bloque_unido_suma_las_personas() -> None:
    title = "El menú contextual no se cierra al hacer scroll"
    left = _finding("left", line=10, title=title)
    right = _finding("right", line=40, title=title)
    inside, _ = quota(
        [left, right],
        {"left": "correctness", "right": "security"},
        severities={},
    )
    assert inside[0].personas == frozenset({"correctness", "security"})


def test_dos_corridas_con_el_mismo_titulo_dan_el_mismo_orden() -> None:
    title = "El menú contextual no se cierra al hacer scroll"
    findings = [
        *_apart("a", 6, severity=Severity.P2),
        _finding("far", line=40, title=title, severity=Severity.P2),
        _finding("near", line=10, title=title, severity=Severity.P1),
        _finding("other", line=80, title="El panel inferior no se reabre"),
    ]
    first = quota(findings, {"near": "correctness"}, severities={})
    second = quota(list(reversed(findings)), {"near": "correctness"}, severities={})
    assert [_heads(part) for part in first] == [_heads(part) for part in second]
    joined = next(block for block in first[0] if "near" in _ids(block) or "far" in _ids(block))
    assert _ids(joined) == {"near", "far"}
    assert joined.head.id == "near"


# --- 088 AF7: lo que publish sacaría, sin VCS ----------------------------------


def _decision(finding: Finding, publication: str = "full") -> object:
    from agent_review.domain.models import Decision, FindingAction, PublicationMode

    return Decision(
        finding_id=finding.id,
        action=FindingAction.REPORT,
        reason="r",
        matched_rule="rule:0",
        policy_version="v",
        publication=PublicationMode(publication),
    )


def test_el_plan_de_publicacion_quita_lo_que_la_politica_tira_y_lo_que_no_cabe() -> None:
    from agent_review.graph.build import publication_plan

    nine = _apart("p1_", 9, severity=Severity.P1)
    tirado = _finding("tirado", line=10, file="src/otro.py", severity=Severity.P1)
    state = {
        "merged": [*nine, tirado],
        "decisions": [*(_decision(f) for f in nine), _decision(tirado, "drop")],
    }
    plan = publication_plan(state)  # type: ignore[arg-type]
    assert [f.id for f in plan.publishable] == [f.id for f in nine]
    assert len(plan.inside) == PUBLISH_QUOTA
    assert len(plan.outside) == 1
    assert len(plan.shown) == PUBLISH_QUOTA
    assert "tirado" not in {f.id for f in plan.shown}


def test_el_plan_de_publicacion_exige_una_decision_por_hallazgo() -> None:
    import pytest

    from agent_review.graph.build import ReviewIntegrityError, publication_plan

    with pytest.raises(ReviewIntegrityError):
        publication_plan({"merged": [_finding("solo", line=1)], "decisions": []})  # type: ignore[arg-type]


def test_seen_by_suma_las_personas_de_los_hallazgos_fundidos() -> None:
    # 096 D5: el que queda conserva la señal de cuántas personas lo vieron.
    solo, visto = _finding("solo", line=10), _finding("visto", line=90)
    sources = {"solo": "correctness", "visto": "security"}
    inside, _ = quota([solo, visto], sources, severities={})
    assert [block.head.id for block in inside] == ["solo", "visto"]
    seen_by = {"visto": frozenset({"security", "testing"})}
    inside, _ = quota([solo, visto], sources, severities={}, seen_by=seen_by)
    assert [block.head.id for block in inside] == ["visto", "solo"]
    assert inside[0].personas == {"security", "testing"}
