"""Página de diff (042 D3): corte, cupos y resolución de ruta."""

from agent_review.adapters.diff_parser import number_diff, parse_unified_diff
from agent_review.diff_page import DiffPages, format_page, paginate_file, resolve_diff_path
from agent_review.ports.context import ReadingRegistry


def _block(path: str, added: list[str]) -> str:
    body = "".join(f"+{line}\n" for line in added)
    count = len(added)
    return (
        f"diff --git a/{path} b/{path}\n--- a/{path}\n+++ b/{path}\n@@ -0,0 +1,{count} @@\n{body}"
    )


def test_una_pagina_que_cabe_no_anuncia_corte() -> None:
    pages = paginate_file(_block("src/a.py", ["uno", "dos"]), 8_000)
    assert len(pages) == 1
    assert pages[0].cut is False
    assert pages[0].ranges == ((1, 2),)
    text = format_page(pages[0])
    assert text.startswith("página 1/1\nno queda más\n")
    assert "corte:" not in text
    assert "     1 +uno" in text


def test_un_hunk_que_no_cabe_se_corta_y_la_linea_incompleta_no_entra() -> None:
    added = [f"linea-{index:02d}" for index in range(1, 9)]
    block = _block("src/a.py", added)
    whole = paginate_file(block, 8_000)
    assert len(whole) == 1
    # Justo por debajo del diff numerado entero: sale más de una página.
    pages = paginate_file(block, len(whole[0].numbered) - 1)
    assert len(pages) > 1
    served = {line for page in pages for low, high in page.ranges for line in range(low, high + 1)}
    assert served
    assert served < set(range(1, 9)) or pages[-1].cut or any(page.cut for page in pages)
    numbered = "\n".join(page.numbered for page in pages)
    for page in pages:
        if page.cut:
            assert "corte: la linea que no entro entera no se sirve" in format_page(page)
        for low, high in page.ranges:
            for line in range(low, high + 1):
                assert f"+linea-{line:02d}" in page.numbered
    # Una línea que no está en ningún rango no aparece como añadida servida.
    for index in range(1, 9):
        if index not in served:
            assert f"+linea-{index:02d}" not in numbered


def test_la_linea_que_no_cabe_ni_sola_no_entra_en_el_rango() -> None:
    block = _block("src/a.py", ["corta", "x" * 400, "otra"])
    pages = paginate_file(block, 100)
    served = {line for page in pages for low, high in page.ranges for line in range(low, high + 1)}
    assert served == {1, 3}
    assert any(page.cut and not page.numbered for page in pages)
    assert "x" * 40 not in "\n".join(page.numbered for page in pages)


def _numbers(numbered: str) -> dict[str, int]:
    return {line[7:]: int(line[:6]) for line in numbered.splitlines() if line[:6].strip().isdigit()}


def test_un_hunk_partido_numera_como_number_diff_aunque_una_anadida_empiece_por_mas() -> None:
    added = [f"linea-{index:02d}" for index in range(1, 4)] + ["++x"]
    added += [f"linea-{index:02d}" for index in range(5, 31)]
    block = _block("src/a.py", added)
    numbers = _numbers(number_diff(block))
    anchored = parse_unified_diff(block)["src/a.py"].added

    pages = paginate_file(block, 300)
    assert len(pages) > 2
    assert "+++x" in pages[0].numbered
    second = pages[1]
    shown = _numbers(second.numbered)
    assert shown
    assert all(numbers[text] == number for text, number in shown.items())
    served = {line for low, high in second.ranges for line in range(low, high + 1)}
    assert served == set(shown.values())
    assert all(anchored[number] == text[1:] for text, number in shown.items())


def test_resolve_distingue_ambigua_de_ausente() -> None:
    paths = ["src/a.py", "lib/a.py", "src/b.py"]
    assert resolve_diff_path(paths, "src/b.py") == ("src/b.py", "")
    assert resolve_diff_path(paths, "b.py") == ("src/b.py", "")
    assert resolve_diff_path(paths, "a.py") == (None, "ruta ambigua")
    assert resolve_diff_path(paths, "src/no.py") == (None, "ruta fuera del diff")


def test_ya_servida_no_gasta_y_el_cupo_nombra_cual() -> None:
    diff = _block("src/a.py", ["uno", "dos"]) + _block("src/b.py", ["tres"])
    readings = ReadingRegistry()
    pages = DiffPages(diff, page_chars=8_000, per_batch=1, per_review=4, readings=readings)

    first = pages({"path": "src/a.py"})
    assert "página 1/1" in first
    assert "no queda más" in first
    assert readings.serves("src/a.py", line=1)
    again = pages({"path": "a.py", "page": 1})
    assert "ya servida: src/a.py página 1, 1-2" in again
    assert "cupo" not in again
    blocked = pages({"path": "src/b.py"})
    assert "ERROR: cupo del lote agotado (1 por lote)" in blocked
    assert not readings.serves("src/b.py", line=1)

    pages.reset_batch()
    assert "página 1/1" in pages({"path": "src/b.py"})
    assert readings.serves("src/b.py", line=1)

    review = DiffPages(
        diff, page_chars=8_000, per_batch=2, per_review=1, readings=ReadingRegistry()
    )
    assert "página 1/1" in review({"path": "src/a.py"})
    assert "ERROR: cupo de la review agotado (1 por review)" in review({"path": "src/b.py"})


def test_un_error_de_ruta_no_registra_lectura_ni_gasta() -> None:
    readings = ReadingRegistry()
    pages = DiffPages(
        _block("src/a.py", ["uno"]),
        page_chars=8_000,
        per_batch=1,
        per_review=1,
        readings=readings,
    )
    assert "ERROR: ruta ambigua" not in pages({"path": "no.py"})
    assert "ERROR: ruta fuera del diff: no.py" in pages({"path": "no.py"})
    assert "ERROR: page tiene que ser un entero desde 1" in pages({"path": "src/a.py", "page": 0})
    assert readings.files_read() == []
    served = pages({"path": "src/a.py", "page": "1"})
    assert "página 1/1" in served
    assert readings.files_read() == ["src/a.py"]


def test_resolve_no_confunde_dotfile_y_quita_el_prefijo_punto_barra() -> None:
    assert resolve_diff_path(["env"], ".env") == (None, "ruta fuera del diff")
    assert resolve_diff_path(["env", ".env"], ".env") == (".env", "")
    assert resolve_diff_path(["a.py"], "./a.py") == ("a.py", "")


def test_restaurar_el_checkpoint_devuelve_cupos_y_vuelve_a_servir_la_pagina() -> None:
    diff = _block("src/a.py", ["uno", "dos"]) + _block("src/b.py", ["tres"])
    readings = ReadingRegistry()
    pages = DiffPages(diff, page_chars=8_000, per_batch=1, per_review=1, readings=readings)

    snapshot = pages.checkpoint()
    assert "página 1/1" in pages({"path": "src/a.py"})
    assert "ya servida: src/a.py página 1" in pages({"path": "src/a.py"})
    assert "ERROR: cupo del lote agotado" in pages({"path": "src/b.py"})

    pages.restore(snapshot)
    assert pages.checkpoint() == snapshot
    again = pages({"path": "src/a.py"})
    assert "página 1/1" in again
    assert "ya servida" not in again
    assert readings.serves("src/a.py", line=1)

    pages.restore(snapshot)
    assert "página 1/1" in pages({"path": "src/b.py"})


def test_el_checkpoint_no_cambia_con_el_estado_posterior() -> None:
    pages = DiffPages(
        _block("src/a.py", ["uno"]),
        page_chars=8_000,
        per_batch=2,
        per_review=4,
        readings=ReadingRegistry(),
    )
    pages({"path": "src/a.py"})
    snapshot = pages.checkpoint()
    assert (snapshot.review_used, snapshot.batch_used) == (1, 1)
    assert snapshot.served == ((("src/a.py", 1), "1"),)

    pages.reset_batch()
    pages({"path": "src/a.py"})
    assert snapshot.served == ((("src/a.py", 1), "1"),)
    assert (snapshot.review_used, snapshot.batch_used) == (1, 1)
    assert pages.checkpoint().review_used == 2
