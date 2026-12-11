"""Grupos de ficheros que se revisan juntos (060 D4).

Las componentes conexas del mapa, con cada test unido al código que prueba.
El id es el sha256 de las rutas ordenadas, 12 hex. Una componente que pasa
de `max_batches` lotes se parte por directorio y el test se queda con su
fichero. Si aun así no cabe, los tests que sobran se listan y no forman un
grupo propio. Las pequeñas del mismo directorio se juntan hasta un lote.
"""

from __future__ import annotations

import hashlib
import math
import re
from dataclasses import dataclass, field
from pathlib import PurePosixPath

from agent_review.domain.models import FileClass
from agent_review.scope import churn

_CLASS_RANK = {FileClass.CONFIG: 0, FileClass.CODE: 1, FileClass.TEST: 2, FileClass.DOCS: 3}


@dataclass
class Group:
    id: str
    paths: list[str]
    file_class: FileClass
    churn: int
    chars: int
    batches: int
    listed_tests: list[str] = field(default_factory=list)

    @property
    def diff_paths(self) -> list[str]:
        """Rutas cuyo diff entra en el grupo. Los tests listados no."""
        listed = set(self.listed_tests)
        return [path for path in self.paths if path not in listed]


def build_groups(
    blocks: list[tuple[str, str]],
    classes: dict[str, FileClass],
    edges: list[tuple[str, str]],
    *,
    batch_chars: int,
    max_batches: int,
    contents: dict[str, str] | None = None,
) -> list[Group]:
    """El mismo diff da siempre los mismos grupos, con el mismo id."""
    contents = contents or {}
    batch_chars = max(1, batch_chars)
    ceiling = batch_chars * max(1, max_batches)
    sizes = {path: len(block) for path, block in blocks}
    churns = {path: churn(block) for path, block in blocks}
    links = _test_links(classes, contents)
    parent = {path: path for path, _block in blocks}

    def find(path: str) -> str:
        while parent[path] != path:
            parent[path] = parent[parent[path]]
            path = parent[path]
        return path

    def unite(left: str, right: str) -> None:
        if left not in parent or right not in parent:
            return
        a, b = find(left), find(right)
        if a != b:
            parent[b] = a

    for source, target in edges:
        unite(source, target)
    for test, code in links:
        unite(test, code)

    components: dict[str, list[str]] = {}
    for path, _block in blocks:
        components.setdefault(find(path), []).append(path)
    attached: list[tuple[list[str], list[str]]] = []
    for members in components.values():
        if _chars(members, sizes) <= ceiling:
            attached.append((sorted(members), []))
            continue
        attached.extend(_split_directory(members, classes, links, sizes, ceiling))
    joined = _join_small(attached, classes, sizes, batch_chars)
    groups = [_group(paths, extra, classes, sizes, churns, batch_chars) for paths, extra in joined]
    groups.sort(key=lambda item: (_CLASS_RANK[item.file_class], -item.churn, item.paths[0]))
    return groups


def group_diff(blocks: list[tuple[str, str]], paths: list[str]) -> str:
    wanted = set(paths)
    return "".join(block for path, block in blocks if path in wanted)


def _chars(paths: list[str], sizes: dict[str, int]) -> int:
    return sum(sizes.get(path, 0) for path in paths)


def _test_links(classes: dict[str, FileClass], contents: dict[str, str]) -> list[tuple[str, str]]:
    code = [path for path, kind in classes.items() if kind in {FileClass.CODE, FileClass.CONFIG}]
    links: list[tuple[str, str]] = []
    for path, kind in classes.items():
        if kind is not FileClass.TEST:
            continue
        named = _by_name(path, code)
        if named is not None:
            links.append((path, named))
            continue
        text = contents.get(path, "")
        for candidate in code:
            stem = PurePosixPath(candidate).stem
            if len(stem) < 3:
                continue
            if candidate in text or re.search(rf"\b{re.escape(stem)}\b", text):
                links.append((path, candidate))
    return links


def _by_name(test_path: str, code_paths: list[str]) -> str | None:
    name = PurePosixPath(test_path).name
    stem = name
    for suffix in (".py", ".ts", ".tsx", ".js", ".jsx", ".php", ".go", ".rb"):
        if stem.endswith(suffix):
            stem = stem[: -len(suffix)]
            break
    bases: list[str] = []
    if stem.startswith("test_"):
        bases.append(stem[len("test_") :])
    if stem.endswith("_test"):
        bases.append(stem[: -len("_test")])
    if stem.endswith(".test"):
        bases.append(stem[: -len(".test")])
    for base in bases:
        if not base:
            continue
        for code in sorted(code_paths):
            if PurePosixPath(code).stem == base:
                return code
    return None


def _split_directory(
    members: list[str],
    classes: dict[str, FileClass],
    links: list[tuple[str, str]],
    sizes: dict[str, int],
    ceiling: int,
) -> list[tuple[list[str], list[str]]]:
    """Parte código de código por directorio. El test sigue a su fichero."""
    home = {test: code for test, code in links}
    buckets: dict[str, list[str]] = {}
    for path in members:
        if classes.get(path) is FileClass.TEST and path in home and home[path] in members:
            directory = str(PurePosixPath(home[path]).parent)
        else:
            directory = str(PurePosixPath(path).parent)
        buckets.setdefault(directory, []).append(path)
    pieces: list[tuple[list[str], list[str]]] = []
    for directory in sorted(buckets):
        paths = sorted(buckets[directory])
        code = [path for path in paths if classes.get(path) is not FileClass.TEST]
        tests = [path for path in paths if classes.get(path) is FileClass.TEST]
        body = code or paths
        listed: list[str] = []
        if code and _chars(code + tests, sizes) > ceiling:
            tests = sorted(tests, key=lambda path: sizes.get(path, 0), reverse=True)
            kept: list[str] = []
            for test in tests:
                if _chars(code + kept + [test], sizes) <= ceiling:
                    kept.append(test)
                else:
                    listed.append(test)
            body = sorted(code + kept)
        pieces.append((sorted(body), sorted(listed)))
    return pieces


def _join_small(
    pieces: list[tuple[list[str], list[str]]],
    classes: dict[str, FileClass],
    sizes: dict[str, int],
    batch_chars: int,
) -> list[tuple[list[str], list[str]]]:
    small: dict[str, list[tuple[list[str], list[str]]]] = {}
    large: list[tuple[list[str], list[str]]] = []
    for paths, extra in pieces:
        if _chars(paths, sizes) <= batch_chars:
            small.setdefault(_directory(paths, classes), []).append((paths, extra))
        else:
            large.append((paths, extra))
    joined: list[tuple[list[str], list[str]]] = list(large)
    for directory in sorted(small):
        current: list[str] = []
        extras: list[str] = []
        for paths, extra in sorted(small[directory], key=lambda item: item[0]):
            if current and _chars(current + paths, sizes) > batch_chars:
                joined.append((sorted(current), sorted(extras)))
                current, extras = [], []
            current.extend(paths)
            extras.extend(extra)
        if current:
            joined.append((sorted(current), sorted(extras)))
    return joined


def _directory(paths: list[str], classes: dict[str, FileClass]) -> str:
    code = [path for path in paths if classes.get(path) in {FileClass.CODE, FileClass.CONFIG}]
    chosen = sorted(code or paths)[0]
    return str(PurePosixPath(chosen).parent)


def _group(
    paths: list[str],
    listed: list[str],
    classes: dict[str, FileClass],
    sizes: dict[str, int],
    churns: dict[str, int],
    batch_chars: int,
) -> Group:
    present = [classes.get(path, FileClass.CODE) for path in paths]
    kind = min(present, key=lambda item: _CLASS_RANK[item]) if present else FileClass.CODE
    chars = _chars(paths, sizes)
    digest = hashlib.sha256("\n".join(sorted(paths)).encode()).hexdigest()[:12]
    return Group(
        id=digest,
        paths=list(paths),
        file_class=kind,
        churn=sum(churns.get(path, 0) for path in paths),
        chars=chars,
        batches=max(1, math.ceil(chars / batch_chars)),
        listed_tests=list(listed),
    )
