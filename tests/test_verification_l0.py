from __future__ import annotations

import pytest

from agent_review.adapters.diff_parser import FileDiff, parse_unified_diff
from agent_review.verification.l0 import (
    CITE_MISSING,
    NOT_IN_DIFF,
    UNPLACED,
    L0Disposition,
    anchor_finding,
    context_scope_for,
    evaluate_l0,
    is_pre_existing,
)

# Caso F: el modelo afirma una regresion sobre codigo que ya estaba (contexto).
_DIFF_F = (
    "diff --git a/src/agent_review/graph/build.py b/src/agent_review/graph/build.py\n"
    "--- a/src/agent_review/graph/build.py\n"
    "+++ b/src/agent_review/graph/build.py\n"
    "@@ -100,6 +100,7 @@\n"
    " def build_fix_wait():\n"
    "     targets = []\n"
    "     return targets\n"
    "+    # nuevo comentario\n"
    " def other():\n"
    "     pass\n"
)


def _foo_diff() -> FileDiff:
    return parse_unified_diff(
        "diff --git a/src/Foo.php b/src/Foo.php\n"
        "--- a/src/Foo.php\n"
        "+++ b/src/Foo.php\n"
        "@@ -10,4 +10,5 @@\n"
        " unchanged();\n"
        "-old_call();\n"
        " keep();\n"
        "+new_call();\n"
        " trailer();\n"
    )["src/Foo.php"]


def test_cita_en_anadida_se_conserva() -> None:
    result = evaluate_l0(_foo_diff(), hint=99, cite="new_call();")
    assert result.disposition is L0Disposition.KEEP
    assert result.line == 12
    assert result.pre_existing is False


def test_cita_en_contexto_va_al_resumen_y_es_preexistente() -> None:
    # Criterio 1 / caso F: no recolocar a una anadida cercana.
    result = evaluate_l0(_foo_diff(), hint=12, cite="keep();")
    assert result.disposition is L0Disposition.SUMMARY
    assert result.line == 11
    assert result.pre_existing is True


def test_cita_inexistente_queda_sin_ancla() -> None:
    result = evaluate_l0(_foo_diff(), hint=12, cite="invented_function();")
    assert result.disposition is L0Disposition.UNANCHORED
    assert result.line is None


def test_hint_en_contexto_sin_cita_no_recoloca() -> None:
    result = evaluate_l0(_foo_diff(), hint=11, cite=None)
    assert result.disposition is L0Disposition.SUMMARY
    assert result.line == 11
    assert result.pre_existing is True


def test_hint_huérfano_queda_sin_ancla_y_no_se_recoloca() -> None:
    result = evaluate_l0(_foo_diff(), hint=999, cite=None)
    assert result.disposition is L0Disposition.UNANCHORED


def test_pre_existing_por_base_content_cuando_no_esta_en_el_diff() -> None:
    # Paso (b): la cita no esta en contexto/borrada del diff, pero si en la base.
    file_diff = FileDiff(path="a.py", added={1: "brand_new();"}, context={}, removed={})
    assert is_pre_existing("legacy();", file_diff) is False
    assert (
        is_pre_existing(
            "legacy();",
            file_diff,
            base_content="def x():\n    legacy();\n",
        )
        is True
    )


def test_caso_f_targets_vacios_en_contexto() -> None:
    files = parse_unified_diff(_DIFF_F)
    build = files["src/agent_review/graph/build.py"]
    result = evaluate_l0(build, hint=101, cite="targets = []")
    assert result.disposition is L0Disposition.SUMMARY
    assert result.pre_existing is True


# --- 070: el alcance de contexto lo calcula el merge, no el modelo ---

_TWO_FILES = (
    "diff --git a/src/a.py b/src/a.py\n"
    "--- a/src/a.py\n"
    "+++ b/src/a.py\n"
    "@@ -1,3 +1,4 @@\n"
    " uno();\n"
    "-viejo();\n"
    " dos();\n"
    "+nuevo();\n"
    " tres();\n"
    "diff --git a/src/b.py b/src/b.py\n"
    "--- a/src/b.py\n"
    "+++ b/src/b.py\n"
    "@@ -0,0 +1,1 @@\n"
    "+otro();\n"
)


def test_context_scope_de_una_linea_anadida_es_in_diff() -> None:
    from agent_review.domain.models import ContextScope

    files = parse_unified_diff(_TWO_FILES)
    assert context_scope_for(files, "src/a.py", 3) is ContextScope.IN_DIFF
    # Un fichero de otro lote sigue in_diff si su línea está en el diff del PR.
    assert context_scope_for(files, "src/b.py", 1) is ContextScope.IN_DIFF


def test_context_scope_de_contexto_o_ruta_ausente_es_outside() -> None:
    from agent_review.domain.models import ContextScope

    files = parse_unified_diff(_TWO_FILES)
    assert context_scope_for(files, "src/a.py", 1) is ContextScope.OUTSIDE_DIFF  # contexto
    assert context_scope_for(files, "src/a.py", 4) is ContextScope.OUTSIDE_DIFF  # sin linea
    assert context_scope_for(files, "src/otro.py", 1) is ContextScope.OUTSIDE_DIFF


# --- 098: el ancla es la línea que se cita, no la primera que se le parezca ---

_MAIN = "stack_status/main.py"
_OTRO = "stack_status/repo.py"


def _nuevo(path: str, *lines: str) -> str:
    body = "".join(f"+{line}\n" for line in lines)
    return (
        f"diff --git a/{path} b/{path}\n--- /dev/null\n+++ b/{path}\n"
        f"@@ -0,0 +1,{len(lines)} @@\n{body}"
    )


# Como en el PR 137: un `)` suelto arriba y la línea citada mucho más abajo.
_FILES = parse_unified_diff(
    _nuevo(
        _MAIN,
        "from stack_status.repo import (",
        "    leer,",
        ")",
        "def estado(rama):",
        "    return leer(rama)",
        "def otra(rama):",
        "    return leer(rama)",
        "    created = guardar(rama, estado(rama))",
    )
    + _nuevo(_OTRO, "def leer(rama):", "    return CACHE[rama]")
)


def test_un_parentesis_suelto_no_es_ancla() -> None:
    cita = f"{_MAIN}:8 created = guardar(rama, estado(rama))"
    anchor = anchor_finding(_FILES, file=_MAIN, hint=8, evidence=[cita])
    assert (anchor.file, anchor.line, anchor.disposition) == (_MAIN, 8, L0Disposition.KEEP)
    assert anchor.pre_existing is False


def test_una_linea_corta_dentro_de_una_palabra_no_es_ancla() -> None:
    files = parse_unified_diff(_nuevo(_MAIN, "else", "leer", "x = 1"))
    cita = f"{_MAIN}:3 releerlo_todo()"
    assert anchor_finding(files, file=_MAIN, hint=3, evidence=[cita]).unanchored


@pytest.mark.parametrize("line", [5, 7])
def test_entre_lineas_iguales_gana_la_mas_cercana_a_la_citada(line: int) -> None:
    cita = f"{_MAIN}:{line} return leer(rama)"
    # La línea de la evidencia pesa más que la del hallazgo, que aquí apunta a otra.
    assert anchor_finding(_FILES, file=_MAIN, hint=1, evidence=[cita]).line == line


def test_se_prueban_todas_las_citas() -> None:
    evidencias = [
        "infra/no_tocado.py:40 -- codigo que el PR no toca",
        f"{_MAIN}:4 -- `def estado(rama):` se llama dos veces",
    ]
    anchor = anchor_finding(_FILES, file=_MAIN, hint=99, evidence=evidencias)
    assert (anchor.line, anchor.disposition) == (4, L0Disposition.KEEP)


def test_solo_cambia_de_fichero_si_el_suyo_no_esta_en_el_diff() -> None:
    cita = f"{_OTRO}:2 return CACHE[rama]"
    fuera = anchor_finding(_FILES, file="infra/no_tocado.py", hint=40, evidence=[cita])
    assert (fuera.file, fuera.line, fuera.unanchored) == (_OTRO, 2, False)
    dentro = anchor_finding(_FILES, file=_MAIN, hint=4, evidence=[cita])
    assert (dentro.file, dentro.line, dentro.reason) == (_MAIN, 4, CITE_MISSING)


def test_sin_ancla_conserva_la_linea_del_modelo_y_dice_por_que() -> None:
    inventada = anchor_finding(_FILES, file=_MAIN, hint=6, evidence=[f"{_MAIN}:6 no_existe()"])
    assert (inventada.line, inventada.reason) == (6, CITE_MISSING)
    ruta = anchor_finding(_FILES, file="a/b.py", hint=None, evidence=["a/b.py no_existe()"])
    assert (ruta.line, ruta.reason) == (None, NOT_IN_DIFF)
    sin_cita = anchor_finding(_FILES, file=_MAIN, hint=99, evidence=[])
    assert (sin_cita.line, sin_cita.reason) == (99, UNPLACED)


def test_un_parentesis_no_hace_preexistente_a_nada() -> None:
    file_diff = FileDiff(path="a.py", added={1: "x"}, context={2: ")"}, removed={3: "fin();"})
    assert is_pre_existing(")", file_diff) is False
    assert is_pre_existing("llamada(uno)", file_diff) is False
    assert is_pre_existing("fin();", file_diff, base_content=None) is False  # 3 letras
