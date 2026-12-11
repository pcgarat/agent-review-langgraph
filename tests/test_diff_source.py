"""Fuentes del diff (060 D13, RG1–RG4)."""

from __future__ import annotations

import httpx
import pytest

from agent_review.adapters.github_vcs import GithubError, GithubVcsAdapter
from agent_review.diff_source import (
    DiffSource,
    DiffTooLarge,
    DiffUnreadable,
    PullFile,
    diff_is_truncated,
    diff_refused_for_size,
    patches_to_diff,
)
from agent_review.ports.vcs import PullRequestInfo

_HEAD = "a" * 40
_BASE = "b" * 40
_MERGE = "c" * 40

_API = (
    "diff --git a/src/a.py b/src/a.py\n"
    "--- a/src/a.py\n"
    "+++ b/src/a.py\n"
    "@@ -1 +1,2 @@\n"
    " keep\n"
    "+added\n"
)

_CLONE = (
    "diff --git a/src/a.py b/src/a.py\n"
    "--- a/src/a.py\n"
    "+++ b/src/a.py\n"
    "@@ -1 +1,2 @@\n"
    " keep\n"
    "+only-in-clone\n"
    "diff --git a/src/b.py b/src/b.py\n"
    "--- a/src/b.py\n"
    "+++ b/src/b.py\n"
    "@@ -1 +1,2 @@\n"
    " keep\n"
    "+from-clone\n"
)


class _Vcs:
    def __init__(self, diff: str | Exception, *, files: list[PullFile] | None = None) -> None:
        self._diff = diff
        self.files = files
        self.diff_calls = 0
        self.merge_calls = 0

    def get_pull_request(self, repo: str, pr_id: int) -> PullRequestInfo:
        return PullRequestInfo(
            repo=repo,
            pr_id=pr_id,
            title="t",
            source_branch="f",
            destination_branch="main",
            author="a",
            head_sha=_HEAD,
            base_sha=_BASE,
        )

    def get_diff(self, repo: str, pr_id: int) -> str:
        del repo, pr_id
        self.diff_calls += 1
        if isinstance(self._diff, Exception):
            raise self._diff
        return self._diff

    def merge_base(self, repo: str, *, head_sha: str, base_sha: str) -> str | None:
        del repo, head_sha, base_sha
        self.merge_calls += 1
        return _MERGE

    def list_pull_files(self, repo: str, pr_id: int) -> list[PullFile]:
        del repo, pr_id
        if self.files is None:
            raise RuntimeError("sin lista")
        return self.files

    def resolve_inline_anchor(self, repo: str, pr_id: int, *, path: str, text: str):
        del repo, pr_id, path, text
        return "api-anchor"


def test_un_406_de_tamano_se_reconoce_y_otro_no() -> None:
    body = "the diff exceeded the maximum number of lines (20000)"
    assert diff_refused_for_size(406, body)
    assert diff_refused_for_size(406, "Sorry, the diff exceeded the maximum number of files")
    assert not diff_refused_for_size(406, "Sorry, the media type is not acceptable")
    assert not diff_refused_for_size(422, body)


def test_github_solo_lanza_diff_too_large_si_el_cuerpo_lo_dice() -> None:
    def too_big(request: httpx.Request) -> httpx.Response:
        if request.headers.get("accept", "").endswith(".diff"):
            return httpx.Response(
                406,
                json={"message": "the diff exceeded the maximum number of lines (20000)"},
            )
        return httpx.Response(200, json={})

    def other(request: httpx.Request) -> httpx.Response:
        if request.headers.get("accept", "").endswith(".diff"):
            return httpx.Response(406, json={"message": "not acceptable"})
        return httpx.Response(200, json={})

    big = GithubVcsAdapter(
        owner="a",
        repo="b",
        token="t",
        client=httpx.Client(transport=httpx.MockTransport(too_big)),
    )
    with pytest.raises(DiffTooLarge):
        big.get_diff("", 1)
    plain = GithubVcsAdapter(
        owner="a",
        repo="b",
        token="t",
        client=httpx.Client(transport=httpx.MockTransport(other)),
    )
    with pytest.raises(GithubError):
        plain.get_diff("", 1)


def test_el_diff_mas_corto_que_la_lista_esta_cortado() -> None:
    files = [PullFile(path="src/a.py", patch="@@ -1 +1 @@\n+a\n"), PullFile(path="src/b.py")]
    assert diff_is_truncated(_API, files)
    assert not diff_is_truncated(_API, [PullFile(path="src/a.py", patch="x")])


def test_un_406_de_tamano_abre_el_clon_y_cachea_por_head() -> None:
    seen: list[tuple[str, str]] = []

    def git_diff(repo: str, head: str, base: str, merge_base: str) -> str:
        del repo, base
        seen.append((head, merge_base))
        return _CLONE

    inner = _Vcs(
        DiffTooLarge("no cabe"),
        files=[PullFile(path="src/a.py", patch="@@ -1 +1 @@\n+added\n")],
    )
    source = DiffSource(inner, git_diff=git_diff)
    assert source.get_diff("acme/app", 3) == _CLONE
    assert source.get_diff("acme/app", 3) == _CLONE
    assert inner.diff_calls == 1
    assert source.loads == 1
    assert seen == [(_HEAD, _MERGE)]
    assert source.source_of("acme/app", 3) == "runner"


def test_otro_406_no_abre_el_clon() -> None:
    inner = _Vcs(GithubError("GitHub rechazo diff (406): not acceptable"))

    def git_diff(*_args: str) -> str:
        raise AssertionError("no debía abrir el clon")

    source = DiffSource(inner, git_diff=git_diff)
    with pytest.raises(GithubError):
        source.get_diff("acme/app", 3)
    assert inner.merge_calls == 0


def test_sin_merge_base_el_clon_no_sirve_y_valen_los_parches() -> None:
    inner = _Vcs(
        DiffTooLarge("no cabe"),
        files=[PullFile(path="src/a.py", patch="@@ -1 +1,2 @@\n keep\n+added\n")],
    )
    inner.merge_base = lambda *args, **kwargs: None  # type: ignore[method-assign]

    def git_diff(*_args: str) -> str:
        raise AssertionError("sin merge-base no hay clon")

    source = DiffSource(inner, git_diff=git_diff)
    text = source.get_diff("acme/app", 3)
    assert "diff --git a/src/a.py b/src/a.py" in text
    assert "+added" in text
    assert source.source_of("acme/app", 3) == "files"


def test_sin_ninguna_fuente_no_hay_diff() -> None:
    inner = _Vcs(DiffTooLarge("no cabe"))
    source = DiffSource(inner, git_diff=None)
    with pytest.raises(DiffUnreadable):
        source.get_diff("acme/app", 3)


def test_una_linea_solo_del_clon_no_tiene_ancla() -> None:
    inner = _Vcs(
        DiffTooLarge("no cabe"),
        files=[
            PullFile(path="src/a.py", patch="@@ -1 +1,2 @@\n keep\n+added\n"),
            PullFile(path="src/b.py", patch=None),
            PullFile(path="src/c.py", patch=None),
        ],
    )
    source = DiffSource(inner, git_diff=lambda *_args: _CLONE)
    source.get_diff("acme/app", 3)
    anchor = source.resolve_inline_anchor("acme/app", 3, path="src/a.py", text="only-in-clone")
    assert anchor is None
    missed = source.resolve_inline_anchor("acme/app", 3, path="src/b.py", text="from-clone")
    assert missed is None
    anchor = source.resolve_inline_anchor("acme/app", 3, path="src/a.py", text="added")
    assert anchor is not None and anchor.line == 2
    assert source.omissions("acme/app", 3) == ("src/c.py",)


def test_la_api_que_cabe_no_pide_el_clon() -> None:
    inner = _Vcs(_API)

    def git_diff(*_args: str) -> str:
        raise AssertionError("el diff de la API cabe")

    source = DiffSource(inner, git_diff=git_diff)
    assert source.get_diff("acme/app", 3) == _API
    anchor = source.resolve_inline_anchor("acme/app", 3, path="src/a.py", text="added")
    assert anchor == "api-anchor"
    assert source.loads == 1
    source.get_diff("acme/app", 3)
    assert inner.diff_calls == 1


def test_un_clon_vacio_no_recupera_los_parches() -> None:
    inner = _Vcs(
        DiffTooLarge("no cabe"),
        files=[
            PullFile(path=".env", patch="@@ -1 +1 @@\n-SECRET=hunter2\n"),
            PullFile(path="src/a.py", patch="@@ -1 +1 @@\n+x\n"),
        ],
    )
    source = DiffSource(inner, git_diff=lambda *_args: "", denylist=(".env*",))
    assert source.get_diff("acme/app", 3) == ""
    assert source.source_of("acme/app", 3) == "runner"
    assert source.redacted("acme/app", 3) == (".env",)
    assert source.omissions("acme/app", 3) == ("src/a.py",)


def test_las_anclas_de_la_lista_no_vuelven_a_la_api() -> None:
    inner = _Vcs(
        DiffTooLarge("no cabe"),
        files=[PullFile(path="src/a.py", patch="@@ -1 +1,2 @@\n keep\n+added\n")],
    )
    inner.merge_base = lambda *_args, **_kwargs: None  # type: ignore[method-assign]
    source = DiffSource(inner, git_diff=lambda *_args: (_ for _ in ()).throw(AssertionError("no")))
    text = source.get_diff("acme/app", 3)
    assert source.source_of("acme/app", 3) == "files"
    assert "SECRET" not in text
    anchor = source.resolve_inline_anchor("acme/app", 3, path="src/a.py", text="added")
    assert anchor is not None and anchor.line == 2
    assert inner.diff_calls == 1


def test_los_parches_vetados_no_entran_en_el_texto() -> None:
    inner = _Vcs(
        DiffTooLarge("no cabe"),
        files=[
            PullFile(path=".env", patch="@@ -1 +1 @@\n-SECRET=hunter2\n"),
            PullFile(path="src/a.py", patch="@@ -1 +1 @@\n+visible\n"),
        ],
    )
    inner.merge_base = lambda *_args, **_kwargs: None  # type: ignore[method-assign]
    source = DiffSource(inner, git_diff=lambda *_args: None, denylist=(".env*",))
    text = source.get_diff("acme/app", 3)
    assert "SECRET" not in text
    assert "visible" in text
    assert source.redacted("acme/app", 3) == (".env",)


def test_los_parches_omiten_el_fichero_sin_cuerpo() -> None:
    text, missing = patches_to_diff(
        [PullFile(path="a.py", patch="@@ -0,0 +1 @@\n+x\n"), PullFile(path="b.py")]
    )
    assert "a.py" in text
    assert missing == ("b.py",)
