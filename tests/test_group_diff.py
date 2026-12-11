"""Grupos (060 D4, RG8)."""

from __future__ import annotations

from agent_review.domain.models import FileClass
from agent_review.group_diff import build_groups, group_diff


def _block(path: str, lines: int = 1) -> tuple[str, str]:
    body = "".join(f"+linea {index}\n" for index in range(lines))
    header = f"diff --git a/{path} b/{path}\n--- a/{path}\n+++ b/{path}\n"
    return path, f"{header}@@ -0,0 +1,{lines} @@\n{body}"


def test_el_test_se_une_por_nombre_y_el_id_es_estable() -> None:
    blocks = [_block("pkg/foo.py"), _block("pkg/test_foo.py"), _block("other/bar.py")]
    classes = {
        "pkg/foo.py": FileClass.CODE,
        "pkg/test_foo.py": FileClass.TEST,
        "other/bar.py": FileClass.CODE,
    }
    groups = build_groups(blocks, classes, [], batch_chars=1000, max_batches=4)
    again = build_groups(blocks, classes, [], batch_chars=1000, max_batches=4)
    assert [group.id for group in groups] == [group.id for group in again]
    joined = next(group for group in groups if "pkg/foo.py" in group.paths)
    assert joined.paths == ["pkg/foo.py", "pkg/test_foo.py"]
    assert len(joined.id) == 12


def test_una_arista_une_ficheros_y_el_test_sigue_al_partir() -> None:
    blocks = [
        _block("src/a/a.py", 30),
        _block("src/b/b.py", 30),
        _block("tests/test_a.py", 5),
        _block("lib/c.py", 5),
    ]
    classes = {
        "src/a/a.py": FileClass.CODE,
        "src/b/b.py": FileClass.CODE,
        "tests/test_a.py": FileClass.TEST,
        "lib/c.py": FileClass.CODE,
    }
    # 30 líneas de diff caben holgadas; forzamos el corte con un lote diminuto.
    groups = build_groups(
        blocks,
        classes,
        [("src/a/a.py", "src/b/b.py")],
        batch_chars=80,
        max_batches=1,
        contents={"tests/test_a.py": "import a\n"},
    )
    home = next(group for group in groups if "src/a/a.py" in group.paths)
    assert "src/b/b.py" not in home.paths
    assert "tests/test_a.py" in home.paths or "tests/test_a.py" in home.listed_tests


def test_los_tests_que_no_caben_no_forman_grupo() -> None:
    blocks = [_block("src/a.py", 20), _block("tests/test_a.py", 40)]
    classes = {"src/a.py": FileClass.CODE, "tests/test_a.py": FileClass.TEST}
    groups = build_groups(
        blocks,
        classes,
        [],
        batch_chars=200,
        max_batches=1,
    )
    assert len(groups) == 1
    assert groups[0].paths == ["src/a.py"]
    assert groups[0].listed_tests == ["tests/test_a.py"]
    text = group_diff(blocks, groups[0].diff_paths)
    assert "src/a.py" in text
    assert "test_a.py" not in text


def test_las_pequenas_del_mismo_directorio_se_juntan() -> None:
    blocks = [_block("src/a.py"), _block("src/b.py"), _block("lib/c.py")]
    classes = {
        "src/a.py": FileClass.CODE,
        "src/b.py": FileClass.CODE,
        "lib/c.py": FileClass.CODE,
    }
    groups = build_groups(blocks, classes, [], batch_chars=5000, max_batches=4)
    src = next(group for group in groups if "src/a.py" in group.paths)
    assert src.paths == ["src/a.py", "src/b.py"]
    assert all("lib/c.py" not in group.paths or group.paths == ["lib/c.py"] for group in groups)
