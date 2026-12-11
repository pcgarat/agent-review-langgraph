"""Mapa del cambio (060 D3, RG7)."""

from __future__ import annotations

from agent_review.change_map import build_change_map
from agent_review.domain.models import FileClass


def test_una_arista_exige_nombre_largo_y_la_definicion_cambiada() -> None:
    contents = {
        "a.py": "def helper():\n    return 1\n",
        "b.py": "from a import helper\nhelper()\n",
        "c.py": "x = 1\n",
    }
    text, edges = build_change_map(
        paths=["a.py", "b.py", "c.py"],
        classes={"a.py": FileClass.CODE, "b.py": FileClass.CODE, "c.py": FileClass.CODE},
        churn={"a.py": 2, "b.py": 1, "c.py": 1},
        added={"a.py": {1}, "b.py": {1}, "c.py": {1}},
        contents=contents,
        max_chars=8000,
    )
    assert len(edges) == 1
    assert edges[0].symbol == "helper"
    assert edges[0].source == "a.py"
    assert edges[0].targets == ("b.py",)
    assert "helper" in text


def test_un_nombre_corto_o_demasiados_aciertos_no_unen() -> None:
    contents = {"a.py": "def ab():\n    return 1\n", "b.py": "ab()\n"}
    _text, edges = build_change_map(
        paths=["a.py", "b.py"],
        classes={"a.py": FileClass.CODE, "b.py": FileClass.CODE},
        churn={"a.py": 1, "b.py": 1},
        added={"a.py": {1}, "b.py": {1}},
        contents=contents,
        max_chars=8000,
    )
    assert edges == []

    many = {f"f{i}.py": "helper()\n" for i in range(31)}
    many["a.py"] = "def helper():\n    return 1\n"
    paths = list(many)
    _text, edges = build_change_map(
        paths=paths,
        classes=dict.fromkeys(paths, FileClass.CODE),
        churn=dict.fromkeys(paths, 1),
        added={path: {1} for path in paths},
        contents=many,
        max_chars=8000,
    )
    assert edges == []


def test_lo_que_no_cabe_se_cede_y_se_dice() -> None:
    contents = {"docs/a.md": "# titulo\n", "src/a.py": "def helper():\n    return 1\n"}
    text, _edges = build_change_map(
        paths=["docs/a.md", "src/a.py"],
        classes={"docs/a.md": FileClass.DOCS, "src/a.py": FileClass.CODE},
        churn={"docs/a.md": 1, "src/a.py": 2},
        added={"docs/a.md": {1}, "src/a.py": {1}},
        contents=contents,
        max_chars=40,
    )
    assert "cedido" in text
    assert len(text) <= 80
