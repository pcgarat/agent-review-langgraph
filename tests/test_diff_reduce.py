"""Reducción del diff (060 D2, RG5)."""

from __future__ import annotations

from agent_review.diff_reduce import reduce_diff


def _hunk(path: str, body: str, *, extra: str = "") -> str:
    return f"diff --git a/{path} b/{path}\n{extra}--- a/{path}\n+++ b/{path}\n{body}"


def _lines(prefix: str, start: int, count: int, *, change: int | None = None) -> str:
    rows = []
    for offset in range(count):
        text = f"linea {start + offset}"
        if change == offset:
            text = f"cambiada {start + offset}"
        rows.append(f"{prefix}{text}")
    return "\n".join(rows) + "\n"


def test_un_renombrado_sin_hunks_sale_y_se_anota() -> None:
    diff = (
        "diff --git a/viejo.py b/nuevo.py\n"
        "similarity index 100%\n"
        "rename from viejo.py\n"
        "rename to nuevo.py\n"
    )
    effective, notes = reduce_diff(diff)
    assert effective == ""
    assert notes == ["renombrado de viejo.py a nuevo.py"]


def test_un_bloque_movido_intacto_deja_el_cuerpo_en_el_destino() -> None:
    body = _lines("-", 1, 8)
    added = _lines("+", 1, 8)
    diff = _hunk("a.py", f"@@ -1,8 +0,0 @@\n{body}") + _hunk("b.py", f"@@ -0,0 +1,8 @@\n{added}")
    effective, notes = reduce_diff(diff, min_lines=8)
    assert "linea 1" in effective
    assert "b.py" in effective
    assert effective.count("-linea") == 0
    assert any(note.startswith("movido de a.py:1 a b.py:1") for note in notes)
    assert "-movido de a.py:1 a b.py:1" in effective


def test_un_dedentado_permanece() -> None:
    diff = _hunk(
        "a.py",
        "@@ -1,2 +1,2 @@\n-    return 1\n-    return 2\n+return 1\n+return 2\n",
    )
    effective, notes = reduce_diff(diff, min_lines=8)
    assert "-    return 1" in effective
    assert "+return 1" in effective
    assert notes == []


def test_un_bloque_movido_con_una_linea_cambiada_la_conserva() -> None:
    removed = _lines("-", 1, 10)
    added = _lines("+", 1, 10, change=4)
    # El cambio parte el bloque en 4 y 5 líneas: ninguna llega a 8.
    diff = _hunk("a.py", f"@@ -1,10 +0,0 @@\n{removed}") + _hunk(
        "b.py", f"@@ -0,0 +1,10 @@\n{added}"
    )
    effective, notes = reduce_diff(diff, min_lines=8)
    assert "cambiada 5" in effective
    assert "-linea 5" in effective
    assert not any(note.startswith("movido") for note in notes)

    removed = _lines("-", 1, 10)
    added = _lines("+", 1, 10, change=9)
    diff = _hunk("a.py", f"@@ -1,10 +0,0 @@\n{removed}") + _hunk(
        "b.py", f"@@ -0,0 +1,10 @@\n{added}"
    )
    effective, notes = reduce_diff(diff, min_lines=8)
    assert any(note.startswith("movido de a.py:1 a b.py:1") for note in notes)
    assert "cambiada 10" in effective
    assert "+cambiada 10" in effective


def test_un_hunk_de_solo_espacios_interiores_desaparece() -> None:
    diff = _hunk(
        "a.py",
        "@@ -1,2 +1,2 @@\n-foo  bar\n-baz   qux\n+foo bar\n+baz qux\n",
    )
    effective, notes = reduce_diff(diff)
    assert effective == ""
    assert notes == ["espacios interiores en a.py"]


def test_el_mismo_diff_da_el_mismo_efectivo() -> None:
    diff = _hunk("a.py", "@@ -1 +1,2 @@\n keep\n+nueva\n")
    assert reduce_diff(diff) == reduce_diff(diff)
