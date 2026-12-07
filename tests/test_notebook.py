"""Cuaderno de lotes ya cerrados (042 D2)."""

from agent_review.adapters.llm_reviewer import _notebook_block
from agent_review.domain.models import AutofixClass, Finding, Owner, Severity, SkipReason
from agent_review.notebook import render_notebook

_HEADER = "CUADERNO (lotes anteriores de esta persona):"


def _finding(severity: Severity, file: str, line: int, title: str) -> Finding:
    return Finding(
        id=f"{file}-{line}",
        title=title,
        severity=severity,
        file=file,
        line=line,
        why_it_matters="importa",
        autofix_class=AutofixClass.ADVISORY,
        owner=Owner.HUMAN,
        confidence=50,
        evidence=["cita"],
        failure_scenario="entrada -> fichero:1 -> fallo",
    )


def test_cero_o_sin_nada_no_anade_el_bloque() -> None:
    finding = _finding(Severity.P1, "src/a.py", 4, "titulo")
    assert render_notebook([finding], ["src/a.py"], 0) == ""
    assert render_notebook([], [], 4_000) == ""
    assert render_notebook([], [], len(_HEADER) - 1) == ""


def test_ordena_por_gravedad_y_conserva_el_anclaje() -> None:
    findings = [
        _finding(Severity.P2, "src/b.py", 2, "segundo"),
        _finding(Severity.P0, "src/a.py", 9, "primero"),
        _finding(Severity.P2, "src/c.py", 3, "tercero"),
    ]
    text = render_notebook(findings, ["src/b.py", "src/a.py", "src/c.py"], 4_000)
    lines = [line for line in text.splitlines() if line.startswith("- ")]
    assert lines == [
        "- [P0] src/a.py:9 primero",
        "- [P2] src/b.py:2 segundo",
        "- [P2] src/c.py:3 tercero",
    ]
    assert text.startswith(_HEADER)
    assert text.endswith("Ficheros ya revisados: src/b.py, src/a.py, src/c.py")


def test_lo_que_no_cabe_cae_por_el_final_y_los_ficheros_ceden_antes() -> None:
    findings = [
        _finding(Severity.P1, "src/a.py", 1, "cabe"),
        _finding(Severity.P3, "src/z.py", 8, "no-cabe"),
    ]
    kept = f"{_HEADER}\n- [P1] src/a.py:1 cabe\n… 1 hallazgos no caben"
    text = render_notebook(findings, ["src/a.py", "src/b.py"], len(kept))
    assert text == kept

    names = ["src/primero.py", "src/segundo.py", "src/tercero.py", "src/cuarto.py"]
    listed = f"{_HEADER}\nFicheros ya revisados: {', '.join(names)}"
    assert render_notebook([], names, len(listed)) == listed
    squeezed = f"{_HEADER}\nFicheros ya revisados: src/primero.py … y 3 más"
    assert len(squeezed) < len(listed)
    assert render_notebook([], names, len(squeezed)) == squeezed


def test_el_bloque_filtra_hallazgos_por_missing_y_ficheros_por_lo_que_sigue_en_juego() -> None:
    findings = [
        _finding(Severity.P1, "src/a.py", 1, "cerrado"),
        _finding(Severity.P2, "src/big.py", 10, "primer-trozo"),
        _finding(Severity.P0, "src/f.py", 3, "de-un-failed"),
    ]
    text = _notebook_block(
        findings,
        ["src/a.py", "src/big.py", "src/f.py"],
        missing={"src/f.py": SkipReason.FAILED, "src/enorme.py": SkipReason.TOO_LARGE},
        pending=[([("src/big.py", "trozo 2")], 0)],
        current=["src/c.py"],
        max_chars=4_000,
    )
    assert text == (
        f"{_HEADER}\n"
        "- [P1] src/a.py:1 cerrado\n"
        "- [P2] src/big.py:10 primer-trozo\n"
        "Ficheros ya revisados: src/a.py"
    )
