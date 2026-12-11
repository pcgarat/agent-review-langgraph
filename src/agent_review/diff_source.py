"""De dónde sale el diff de una review (060 D13).

`DiffSource` envuelve `VcsPort.get_diff` sin cambiar el puerto. Orden: el diff
de la API; si no cabe, `git diff` en el clon de lectura; si no hay runner, los
parches de la lista de ficheros. La caché es por repo, PR y `head`: `scope`,
el anclaje y el fix leen el mismo texto.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol

from agent_review.adapters.diff_parser import parse_unified_diff, resolve_added_line
from agent_review.errors import PermanentError, is_transient
from agent_review.ports.context import diff_block_denied, is_denied
from agent_review.ports.vcs import InlineAnchor, VcsPort
from agent_review.scope import split_diff

logger = logging.getLogger(__name__)

# Un 406 abre el clon solo si el cuerpo dice que el diff no cabe.
_SIZE_MARKERS = (
    "exceeded the maximum number of lines",
    "exceeded the maximum number of files",
    "maximum number of lines",
    "maximum number of files",
    "diff is too large",
    "diff too large",
    "too many files",
)


class DiffTooLarge(PermanentError):
    """El diff unificado no cabe: líneas o ficheros, no otro 406."""


class DiffUnreadable(PermanentError):
    """Ninguna fuente pudo leer el diff. La review lo dice y no reintenta."""


@dataclass(frozen=True)
class PullFile:
    """Un fichero del PR. `patch` vacío: la lista lo nombra y no trae el parche."""

    path: str
    previous_path: str = ""
    status: str = ""
    patch: str | None = None


@dataclass(frozen=True)
class _Entry:
    text: str
    source: str
    commentable: str | None
    omissions: tuple[str, ...]
    redacted: tuple[str, ...] = ()


class PullFileList(Protocol):
    def list_pull_files(self, repo: str, pr_id: int) -> list[PullFile]: ...


# (repo, head, base_tip, merge_base) -> diff unificado. None si esa fuente no sirve.
GitDiff = Callable[[str, str, str, str], str | None]


def diff_refused_for_size(status: int, body: str) -> bool:
    """¿Este 406 dice que el diff no cabe? Otro 406 no abre el clon."""
    if status != 406:
        return False
    text = body.lower()
    return any(marker in text for marker in _SIZE_MARKERS)


def patches_to_diff(files: list[PullFile]) -> tuple[str, tuple[str, ...]]:
    """Diff unificado a partir de los parches de la lista. Lo que no trae parche, falta."""
    parts: list[str] = []
    missing: list[str] = []
    for item in files:
        patch = item.patch
        if not patch or not patch.strip():
            missing.append(item.path)
            continue
        old = item.previous_path or item.path
        body = patch if patch.endswith("\n") else f"{patch}\n"
        parts.append(f"diff --git a/{old} b/{item.path}\n--- a/{old}\n+++ b/{item.path}\n{body}")
    return "".join(parts), tuple(missing)


def diff_is_truncated(diff: str, files: list[PullFile]) -> bool:
    """Las rutas del diff son un subconjunto propio de la lista del PR."""
    listed = {item.path for item in files if item.path}
    if not listed:
        return False
    present = {path for path, _block in split_diff(diff)}
    return bool(present) and present < listed


class DiffSource:
    """`VcsPort` que elige una fuente y la reutiliza para el mismo `head`."""

    def __init__(
        self,
        inner: VcsPort,
        *,
        git_diff: GitDiff | None = None,
        list_files: PullFileList | None = None,
        denylist: tuple[str, ...] = (),
    ) -> None:
        self._inner = inner
        self._git_diff = git_diff
        self._list_files = list_files
        self._denylist = denylist
        self._cache: dict[tuple[str, int, str], _Entry] = {}
        self._loads = 0

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)

    @property
    def loads(self) -> int:
        """Veces que se eligió una fuente. La caché no cuenta."""
        return self._loads

    def get_diff(self, repo: str, pr_id: int) -> str:
        return self._entry(repo, pr_id).text

    def omissions(self, repo: str, pr_id: int) -> tuple[str, ...]:
        """Rutas de la lista que el diff elegido no trae. Vacío si aún no se pidió."""
        head = self._head(repo, pr_id)
        entry = self._cache.get((repo, pr_id, head))
        return () if entry is None else entry.omissions

    def redacted(self, repo: str, pr_id: int) -> tuple[str, ...]:
        """Rutas vetadas que se quitaron del texto. Vacío si el diff aún no se pidió."""
        head = self._head(repo, pr_id)
        entry = self._cache.get((repo, pr_id, head))
        return () if entry is None else entry.redacted

    def source_of(self, repo: str, pr_id: int) -> str | None:
        head = self._head(repo, pr_id)
        entry = self._cache.get((repo, pr_id, head))
        return None if entry is None else entry.source

    def resolve_inline_anchor(
        self, repo: str, pr_id: int, *, path: str, text: str
    ) -> InlineAnchor | None:
        entry = self._entry(repo, pr_id)
        # El diff del clon puede traer líneas que el host no comenta. Esas van
        # al resumen: el ancla solo sale de los parches de la lista.
        if entry.source == "runner":
            return _anchor_in(entry.commentable or "", path, text)
        if entry.source == "files":
            return _anchor_in(entry.text, path, text)
        return self._inner.resolve_inline_anchor(repo, pr_id, path=path, text=text)

    def _entry(self, repo: str, pr_id: int) -> _Entry:
        head = self._head(repo, pr_id)
        key = (repo, pr_id, head)
        cached = self._cache.get(key)
        if cached is not None:
            return cached
        entry = self._load(repo, pr_id, head)
        self._cache[key] = entry
        self._loads += 1
        return entry

    def _head(self, repo: str, pr_id: int) -> str:
        info = self._inner.get_pull_request(repo, pr_id)
        return info.head_sha or ""

    def _load(self, repo: str, pr_id: int, head: str) -> _Entry:
        api, refused = self._api_diff(repo, pr_id)
        files = self._files(repo, pr_id)
        if api is not None and not (files is not None and diff_is_truncated(api, files)):
            return _Entry(text=api, source="api", commentable=None, omissions=())
        if refused or (api is not None and files is not None and diff_is_truncated(api, files)):
            logger.info(
                "PR %s#%s: el diff de la API no cabe; pruebo la fuente siguiente", repo, pr_id
            )
        commentable = ""
        patch_missing: tuple[str, ...] = ()
        if files is not None:
            commentable, patch_missing = patches_to_diff(files)
        commentable, denied_patches = _strip_denied(commentable, self._denylist)
        runner = self._from_runner(repo, pr_id, head)
        if runner is not None:
            runner, denied_runner = _strip_denied(runner, self._denylist)
            present = {path for path, _block in split_diff(runner)}
            listed = [item.path for item in files or () if item.path]
            missing: list[str] = []
            redacted = list(denied_runner)
            for path in listed:
                if path in present:
                    continue
                if is_denied(path, self._denylist):
                    redacted.append(path)
                else:
                    missing.append(path)
            return _Entry(
                text=runner,
                source="runner",
                commentable=commentable,
                omissions=tuple(dict.fromkeys(missing)),
                redacted=tuple(dict.fromkeys([*redacted, *denied_patches])),
            )
        if commentable:
            return _Entry(
                text=commentable,
                source="files",
                commentable=None,
                omissions=patch_missing,
                redacted=denied_patches,
            )
        if api is not None:
            # Cortado, y ni el clon ni los parches dieron más. Se usa lo que hay.
            named = {item.path for item in files or ()}
            shown = {path for path, _block in split_diff(api)}
            return _Entry(
                text=api,
                source="api",
                commentable=None,
                omissions=tuple(sorted(named - shown)),
            )
        raise DiffUnreadable(
            "No se pudo leer el diff del PR: la API no lo sirve, "
            "el clon de lectura no está disponible y la lista de ficheros no trae parches."
        )

    def _api_diff(self, repo: str, pr_id: int) -> tuple[str | None, bool]:
        try:
            return self._inner.get_diff(repo, pr_id), False
        except DiffTooLarge:
            return None, True

    def _files(self, repo: str, pr_id: int) -> list[PullFile] | None:
        if self._list_files is not None:
            caller = self._list_files.list_pull_files
        else:
            listed = getattr(self._inner, "list_pull_files", None)
            if not callable(listed):
                return None
            caller = listed
        try:
            return list(caller(repo, pr_id))
        except Exception as exc:
            if is_transient(exc):
                raise
            logger.info("PR %s#%s: no hay lista de ficheros (%s)", repo, pr_id, exc)
            return None

    def _from_runner(self, repo: str, pr_id: int, head: str) -> str | None:
        if self._git_diff is None or not head:
            return None
        info = self._inner.get_pull_request(repo, pr_id)
        base = info.base_sha or ""
        if not base:
            return None
        try:
            merge_base = self._inner.merge_base(repo, head_sha=head, base_sha=base)
        except Exception as exc:
            if is_transient(exc):
                raise
            return None
        if not merge_base:
            return None
        try:
            return self._git_diff(repo, head, base, merge_base)
        except Exception as exc:
            if is_transient(exc):
                raise
            logger.info("PR %s#%s: el runner no dio el diff (%s)", repo, pr_id, exc)
            return None


def _strip_denied(diff: str, denylist: tuple[str, ...]) -> tuple[str, tuple[str, ...]]:
    if not denylist or not diff:
        return diff, ()
    kept: list[str] = []
    dropped: list[str] = []
    for path, block in split_diff(diff):
        if diff_block_denied(path, block, denylist):
            dropped.append(path)
        else:
            kept.append(block)
    return "".join(kept), tuple(dict.fromkeys(dropped))


def _anchor_in(diff: str, path: str, text: str) -> InlineAnchor | None:
    if not path or not text.strip() or not diff:
        return None
    file = parse_unified_diff(diff).get(path)
    if file is None:
        return None
    line = resolve_added_line(file.added, text)
    if line is None:
        return None
    return InlineAnchor(path=path, line=line)
