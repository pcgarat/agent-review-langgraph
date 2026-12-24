"""La ayuda del escritorio (084): páginas en markdown bajo `help/<sección>/`.

Cada página empieza con una cabecera YAML entre `---` (`title`, `order`, `kind`
y, en las pantallas, `panel`, el componente de Dockview que la abre). Un
encabezado que acaba en `{#id}` es un término del glosario; su definición corta
es el primer párrafo que le sigue, y es lo que enseña el tooltip.

Se lee del disco en cada petición: son pocos ficheros y así un texto corregido
se ve sin reiniciar. Ninguna ruta sale de la petición: la API busca la sección y
la página en el índice que construye aquí.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

HELP_ROOT = Path(__file__).resolve().parent / "help"
HOME_SECTION = "inicio"
KINDS = ("indice", "glosario", "pantalla", "guia")

_NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_FRONT = re.compile(r"\A---\n(.*?)\n---\n?", re.S)
_TERM = re.compile(r"^#{2,6}\s+(.+?)\s*\{#([a-z0-9-]+)\}\s*$")
_FENCE = re.compile(r"^\s*(```|~~~)")


class HelpError(ValueError):
    """Una página que no se puede leer: cabecera ausente o inválida."""


@dataclass(frozen=True)
class HelpPage:
    section: str
    slug: str
    title: str
    kind: str
    order: int
    summary: str
    panel: str
    markdown: str

    def summary_dict(self) -> dict[str, object]:
        return {
            "slug": self.slug,
            "title": self.title,
            "kind": self.kind,
            "order": self.order,
            "summary": self.summary,
            "panel": self.panel,
        }


@dataclass(frozen=True)
class HelpSection:
    id: str
    title: str
    pages: tuple[HelpPage, ...] = field(default_factory=tuple)

    def page(self, slug: str) -> HelpPage | None:
        return next((page for page in self.pages if page.slug == slug), None)


def valid_name(name: str) -> bool:
    return _NAME.fullmatch(name) is not None and len(name) <= 64


def parse_page(section: str, slug: str, text: str) -> HelpPage:
    match = _FRONT.match(text)
    if match is None:
        raise HelpError(f"{section}/{slug}: falta la cabecera YAML")
    try:
        meta = yaml.safe_load(match.group(1)) or {}
    except yaml.YAMLError as exc:
        raise HelpError(f"{section}/{slug}: cabecera YAML inválida: {exc}") from exc
    if not isinstance(meta, dict):
        raise HelpError(f"{section}/{slug}: la cabecera no es un mapa")
    title = str(meta.get("title") or "").strip()
    if not title:
        raise HelpError(f"{section}/{slug}: falta `title`")
    kind = str(meta.get("kind") or "guia")
    if kind not in KINDS:
        raise HelpError(f"{section}/{slug}: `kind` desconocido: {kind}")
    try:
        order = int(meta.get("order", 1000))
    except (TypeError, ValueError) as exc:
        raise HelpError(f"{section}/{slug}: `order` no es un número") from exc
    return HelpPage(
        section=section,
        slug=slug,
        title=title,
        kind=kind,
        order=order,
        summary=str(meta.get("summary") or "").strip(),
        panel=str(meta.get("panel") or "").strip(),
        markdown=text[match.end() :].lstrip("\n"),
    )


def load_sections(root: Path = HELP_ROOT) -> list[HelpSection]:
    """Las secciones con sus páginas, `inicio` primero y el resto por título."""
    sections: list[HelpSection] = []
    if not root.is_dir():
        return sections
    for folder in sorted(root.iterdir()):
        if not folder.is_dir() or not valid_name(folder.name):
            continue
        pages = []
        for file in sorted(folder.glob("*.md")):
            if not valid_name(file.stem):
                continue
            pages.append(parse_page(folder.name, file.stem, file.read_text(encoding="utf-8")))
        if not pages:
            continue
        pages.sort(key=lambda page: (page.order, page.title))
        index = next((page for page in pages if page.slug == "index"), None)
        title = index.title if index is not None else folder.name
        sections.append(HelpSection(id=folder.name, title=title, pages=tuple(pages)))
    sections.sort(key=lambda section: (section.id != HOME_SECTION, section.title))
    return sections


def find_section(sections: list[HelpSection], section_id: str) -> HelpSection | None:
    return next((section for section in sections if section.id == section_id), None)


def glossary_terms(markdown: str) -> dict[str, dict[str, str]]:
    """`{id: {title, short}}` de un glosario. Ignora lo que va dentro de un bloque de código."""
    terms: dict[str, dict[str, str]] = {}
    lines = markdown.splitlines()
    in_fence = False
    index = 0
    while index < len(lines):
        line = lines[index]
        if _FENCE.match(line):
            in_fence = not in_fence
            index += 1
            continue
        match = None if in_fence else _TERM.match(line)
        if match is None:
            index += 1
            continue
        title, term_id = match.group(1).strip(), match.group(2)
        index += 1
        while index < len(lines) and not lines[index].strip():
            index += 1
        paragraph: list[str] = []
        while index < len(lines) and lines[index].strip() and not lines[index].startswith("#"):
            paragraph.append(lines[index].strip())
            index += 1
        terms[term_id] = {"title": title, "short": " ".join(paragraph)}
    return terms
