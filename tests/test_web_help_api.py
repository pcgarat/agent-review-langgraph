"""La ayuda del escritorio: índice, páginas y términos (084 AY2–AY3)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from panel_accounts import sesion_id

from agent_review.help_pages import HelpError, glossary_terms, parse_page
from agent_review.web import main as web_main

PORTADA = """---
title: Ayuda
order: 0
kind: indice
---
Bienvenida.
"""

GLOSARIO = """---
title: Glosario
order: 5
kind: glosario
summary: Los términos.
---
Entrada.

## Medidas

### Recall {#recall}

Parte de los defectos esperados
que la review encontró.

Más detalle.

```
### No es un término {#falso}
```

### Trampa {#trampa}
Un hallazgo que `no` debe salir.
"""

PANTALLA = """---
title: "Pantalla: corrida"
order: 20
kind: pantalla
panel: eval
summary: La ficha de una corrida.
---
Texto de la pantalla.
"""


@pytest.fixture
def ayuda(tmp_path: Path) -> Iterator[Path]:
    (tmp_path / "inicio").mkdir()
    (tmp_path / "inicio" / "index.md").write_text(PORTADA, encoding="utf-8")
    seccion = tmp_path / "evaluaciones"
    seccion.mkdir()
    (seccion / "index.md").write_text(
        "---\ntitle: Evaluaciones\norder: 0\nkind: indice\n---\nHola.\n", encoding="utf-8"
    )
    (seccion / "glosario.md").write_text(GLOSARIO, encoding="utf-8")
    (seccion / "pantalla-corrida.md").write_text(PANTALLA, encoding="utf-8")
    (seccion / "NoValida.md").write_text(PANTALLA, encoding="utf-8")
    web_main.app.state.help_root = tmp_path
    try:
        yield tmp_path
    finally:
        web_main.app.state.help_root = None


def _headers(user: str = "ana") -> dict[str, str]:
    return {"X-Panel-Session": sesion_id(user)}


def test_el_indice_trae_las_secciones_con_inicio_primero(ayuda: Path) -> None:
    with TestClient(web_main.app) as client:
        response = client.get("/api/help", headers=_headers())
    assert response.status_code == 200
    sections = response.json()["sections"]
    assert [section["id"] for section in sections] == ["inicio", "evaluaciones"]
    evaluaciones = sections[1]
    assert evaluaciones["title"] == "Evaluaciones"
    assert [page["slug"] for page in evaluaciones["pages"]] == [
        "index",
        "glosario",
        "pantalla-corrida",
    ]
    pantalla = evaluaciones["pages"][2]
    assert pantalla == {
        "slug": "pantalla-corrida",
        "title": "Pantalla: corrida",
        "kind": "pantalla",
        "order": 20,
        "summary": "La ficha de una corrida.",
        "panel": "eval",
    }
    assert "markdown" not in pantalla


def test_una_pagina_trae_su_markdown_sin_la_cabecera(ayuda: Path) -> None:
    with TestClient(web_main.app) as client:
        response = client.get("/api/help/evaluaciones/pantalla-corrida", headers=_headers())
    assert response.status_code == 200
    body = response.json()
    assert body["section"] == "evaluaciones"
    assert body["markdown"] == "Texto de la pantalla.\n"


def test_los_terminos_salen_del_glosario(ayuda: Path) -> None:
    with TestClient(web_main.app) as client:
        response = client.get("/api/help/evaluaciones/terminos", headers=_headers())
    assert response.status_code == 200
    assert response.json()["terms"] == {
        "recall": {
            "title": "Recall",
            "short": "Parte de los defectos esperados que la review encontró.",
        },
        "trampa": {"title": "Trampa", "short": "Un hallazgo que `no` debe salir."},
    }


def test_una_seccion_sin_glosario_no_tiene_terminos(ayuda: Path) -> None:
    with TestClient(web_main.app) as client:
        response = client.get("/api/help/inicio/terminos", headers=_headers())
    assert response.json() == {"terms": {}}


@pytest.mark.parametrize(
    "path",
    [
        "/api/help/evaluaciones/no-existe",
        "/api/help/no-existe/index",
        "/api/help/evaluaciones/NoValida",
        "/api/help/evaluaciones/..%2F..%2Fsettings",
        "/api/help/no-existe/terminos",
    ],
)
def test_lo_que_no_esta_en_el_indice_es_404(ayuda: Path, path: str) -> None:
    with TestClient(web_main.app) as client:
        response = client.get(path, headers=_headers())
    assert response.status_code == 404


def test_sin_sesion_no_hay_ayuda(ayuda: Path) -> None:
    with TestClient(web_main.app) as client:
        assert client.get("/api/help").status_code == 401
        assert client.get("/api/help/evaluaciones/glosario").status_code == 401


def test_una_cabecera_sin_titulo_no_se_acepta() -> None:
    with pytest.raises(HelpError):
        parse_page("s", "p", "---\norder: 1\n---\ntexto\n")
    with pytest.raises(HelpError):
        parse_page("s", "p", "sin cabecera\n")
    with pytest.raises(HelpError):
        parse_page("s", "p", "---\ntitle: X\nkind: rara\n---\n")


def test_un_termino_al_final_del_fichero_tiene_definicion() -> None:
    assert glossary_terms("### Huella {#huella}\nUna marca.") == {
        "huella": {"title": "Huella", "short": "Una marca."}
    }
