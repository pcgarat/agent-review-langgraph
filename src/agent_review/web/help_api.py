"""La ayuda del escritorio (084): índice, páginas y términos del glosario.

La sirve en markdown; el escritorio la pinta. La sección y la página se buscan
en el índice que `help_pages` construye: el nombre de la petición nunca se usa
como ruta.
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status

from agent_review.help_pages import (
    HELP_ROOT,
    HelpError,
    HelpSection,
    find_section,
    glossary_terms,
    load_sections,
)
from agent_review.web.auth import Session, require_session

router = APIRouter()


def _sections(request: Request) -> list[HelpSection]:
    root = getattr(request.app.state, "help_root", None)
    try:
        return load_sections(root if isinstance(root, Path) else HELP_ROOT)
    except HelpError as exc:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, str(exc)) from exc


def _section(request: Request, section_id: str) -> HelpSection:
    section = find_section(_sections(request), section_id)
    if section is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"No hay ayuda de la sección {section_id}")
    return section


@router.get("/api/help")
def help_index(
    request: Request,
    session: Annotated[Session, Depends(require_session)],
) -> dict[str, object]:
    """Secciones con sus páginas, sin el markdown."""
    del session
    return {
        "sections": [
            {
                "id": section.id,
                "title": section.title,
                "pages": [page.summary_dict() for page in section.pages],
            }
            for section in _sections(request)
        ]
    }


@router.get("/api/help/{section_id}/terminos")
def help_terms(
    section_id: str,
    request: Request,
    session: Annotated[Session, Depends(require_session)],
) -> dict[str, object]:
    """`{id: {title, short}}` del glosario de la sección, para los tooltips."""
    del session
    glossary = _section(request, section_id).page("glosario")
    return {"terms": glossary_terms(glossary.markdown) if glossary is not None else {}}


@router.get("/api/help/{section_id}/{slug}")
def help_page(
    section_id: str,
    slug: str,
    request: Request,
    session: Annotated[Session, Depends(require_session)],
) -> dict[str, object]:
    """Una página: su cabecera y su markdown."""
    del session
    page = _section(request, section_id).page(slug)
    if page is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"No hay página {section_id}/{slug}")
    return {"section": page.section, **page.summary_dict(), "markdown": page.markdown}
