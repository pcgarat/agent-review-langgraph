"""El contenido de la ayuda del escritorio dice la verdad sobre sí mismo (084 AY8, AY16).

Cada enlace interno lleva a una página y a un ancla que existen, cada pantalla
declara un panel que el escritorio registra, y cada `HelpTip` del escritorio usa
un término que está en el glosario.
"""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path

import pytest

from agent_review.help_pages import HELP_ROOT, HelpPage, glossary_terms, load_sections

ROOT = Path(__file__).resolve().parents[1]
ESCRITORIO = ROOT / "escritorio" / "src"

_LINK = re.compile(r"(?<!!)\[[^\]]*\]\(([^)\s]+)\)")
_HEADING = re.compile(r"^#{1,6}\s+(.+?)\s*$")
_TERM_SUFFIX = re.compile(r"\s*\{#([a-z0-9-]+)\}\s*$")
_FENCE = re.compile(r"^\s*(```|~~~)")


def _without_fences(markdown: str) -> list[str]:
    lines: list[str] = []
    fence = False
    for line in markdown.splitlines():
        if _FENCE.match(line):
            fence = not fence
            continue
        if not fence:
            lines.append(line)
    return lines


def slugify(text: str) -> str:
    """El mismo algoritmo que `escritorio/src/help/links.ts`."""
    text = _TERM_SUFFIX.sub("", text)
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"[`*_]", "", text)
    text = unicodedata.normalize("NFD", text)
    text = "".join(char for char in text if unicodedata.category(char) != "Mn")
    text = re.sub(r"[^a-z0-9\s-]", "", text.lower()).strip()
    return re.sub(r"[\s-]+", "-", text)


def anchors(page: HelpPage) -> set[str]:
    out: set[str] = set()
    for line in _without_fences(page.markdown):
        match = _HEADING.match(line)
        if match is None:
            continue
        term = _TERM_SUFFIX.search(match.group(1))
        out.add(term.group(1) if term else slugify(match.group(1)))
    return out


PAGES = {(page.section, page.slug): page for section in load_sections() for page in section.pages}


def test_hay_portada_y_seccion_de_evaluaciones_completa() -> None:
    assert ("inicio", "index") in PAGES
    evaluaciones = {
        slug: page for (section, slug), page in PAGES.items() if section == "evaluaciones"
    }
    assert evaluaciones["index"].kind == "indice"
    assert evaluaciones["glosario"].kind == "glosario"
    pantallas = {page.panel for page in evaluaciones.values() if page.kind == "pantalla"}
    assert pantallas == {"evalNav", "eval", "goldset", "candidate", "analyst"}
    # El manual: capítulos que se leen en orden, del 1 al último, sin saltos.
    capitulos = sorted(
        (page.order, page.title) for page in evaluaciones.values() if page.kind == "guia"
    )
    numeros = [int(title.split(".", 1)[0]) for _, title in capitulos]
    assert numeros == list(range(1, len(capitulos) + 1))
    assert len(capitulos) >= 6


def test_ninguna_pagina_repite_su_titulo_como_h1() -> None:
    for page in PAGES.values():
        assert not page.markdown.lstrip().startswith("# "), f"{page.section}/{page.slug}"


@pytest.mark.parametrize("key", sorted(PAGES), ids=lambda key: "/".join(key))
def test_cada_enlace_interno_lleva_a_una_pagina_y_ancla_que_existen(key: tuple[str, str]) -> None:
    page = PAGES[key]
    broken: list[str] = []
    for line in _without_fences(page.markdown):
        for href in _LINK.findall(line):
            if re.match(r"^[a-z][a-z0-9+.-]*:", href, re.I):
                continue
            path, _, anchor = href.partition("#")
            parts = [part for part in path.removesuffix(".md").split("/") if part not in ("", ".")]
            if not parts:
                target = page
            elif len(parts) == 1:
                target = PAGES.get((page.section, parts[0]))
            elif len(parts) == 3 and parts[0] == "..":
                target = PAGES.get((parts[1], parts[2]))
            else:
                target = None
            if target is None:
                broken.append(f"{href}: no hay esa página")
            elif anchor and anchor not in anchors(target):
                broken.append(f"{href}: no hay esa ancla")
    assert broken == []


def _registered_panels() -> set[str]:
    text = (ESCRITORIO / "workspace" / "registry.tsx").read_text(encoding="utf-8")
    return set(re.findall(r"^\s+(\w+): \w+ as FC<", text, re.M))


def test_cada_pantalla_declara_un_panel_registrado() -> None:
    panels = _registered_panels()
    assert "help" in panels
    for page in PAGES.values():
        if page.kind == "pantalla":
            assert page.panel in panels, f"{page.section}/{page.slug}: {page.panel}"


def _terms_used() -> set[str]:
    used: set[str] = set()
    for file in ESCRITORIO.rglob("*.tsx"):
        if file.name.endswith(".test.tsx"):
            continue
        text = file.read_text(encoding="utf-8")
        used.update(re.findall(r'\bterm="([a-z0-9-]+)"', text))
        used.update(re.findall(r"\bterm=\{'([a-z0-9-]+)'", text))
        used.update(re.findall(r"\bterm=\{[^}]*\? '([a-z0-9-]+)' :", text))
    mapping = (ESCRITORIO / "help" / "evalTerms.ts").read_text(encoding="utf-8")
    used.update(re.findall(r"\bterm: '([a-z0-9-]+)'", mapping))
    used.update(re.findall(r"\? '([a-z0-9]+(?:-[a-z0-9]+)+)' : '", mapping))
    return used


def test_cada_tooltip_usa_un_termino_del_glosario() -> None:
    glossary = glossary_terms(PAGES[("evaluaciones", "glosario")].markdown)
    used = _terms_used()
    assert len(used) > 40
    assert sorted(used - set(glossary)) == []


def test_cada_termino_tiene_definicion_corta_sin_enlaces() -> None:
    glossary = glossary_terms(PAGES[("evaluaciones", "glosario")].markdown)
    for term_id, entry in glossary.items():
        assert entry["short"], term_id
        assert "](" not in entry["short"], term_id
        assert not entry["short"].startswith(">"), term_id


def test_cada_mencion_a_un_capitulo_lleva_su_numero() -> None:
    """Al insertar un capítulo se renumeran los demás: sus menciones, también."""
    for (section, slug), page in PAGES.items():
        for number, target in re.findall(r"\[[Cc]apítulo (\d+)\]\(([\w-]+)", page.markdown):
            title = PAGES[(section, target)].title
            assert title.startswith(f"{number}. "), f"{slug}: capítulo {number} → {title}"


def test_cada_tooltip_explica_algo_y_no_repite_a_otro() -> None:
    """Un tooltip que copia a otro, o que solo repite su etiqueta, no explica nada."""
    glossary = glossary_terms(PAGES[("evaluaciones", "glosario")].markdown)
    vistos: dict[str, str] = {}
    for term_id, entry in glossary.items():
        short = entry["short"]
        assert len(short) <= 200, f"{term_id}: {len(short)} caracteres"
        assert short not in vistos, f"{term_id} repite a {vistos.get(short)}"
        vistos[short] = term_id
        titulo = entry["title"].casefold()
        assert not short.casefold().startswith((f"{titulo}:", f"{titulo} es ")), term_id


def test_la_ayuda_vive_donde_la_busca_la_api() -> None:
    assert HELP_ROOT == ROOT / "src" / "agent_review" / "help"
