"""URL de clonado por VCS (`agent_review.git_remote`)."""

from __future__ import annotations

from pathlib import Path

import pytest

from agent_review.git_remote import GitRefError, clone_url
from agent_review.sandbox_runner.read_workspace import (
    ReadWorkspaceManager,
    ReadWorkspaceUnavailable,
)
from agent_review.sandbox_runner.workspace import GitWorkspace, WorkspaceUnavailable


def test_github_con_y_sin_token() -> None:
    assert clone_url("acme/app", "", provider="github") == "https://github.com/acme/app.git"
    assert (
        clone_url("acme/app", "ghp", provider="github")
        == "https://x-access-token:ghp@github.com/acme/app.git"
    )


def test_bitbucket_es_el_defecto() -> None:
    assert clone_url("cqm/repo", "") == "https://bitbucket.org/cqm/repo.git"
    assert clone_url("cqm/repo", "tok") == "https://x-token-auth:tok@bitbucket.org/cqm/repo.git"


def test_sin_token_no_deja_un_usuario_vacio() -> None:
    """El fallo de origen: `x-token-auth:@bitbucket.org` con el token vacío."""
    for provider in ("github", "twg"):
        assert "@" not in clone_url("acme/app", "  ", provider=provider)


def test_el_token_va_codificado() -> None:
    assert "a%2Fb%40c" in clone_url("acme/app", "a/b@c", provider="github")


def _recording_git(tmp_path: Path) -> tuple[Path, Path]:
    """`git` falso: apunta cada URL `https://` que recibe y falla en el `fetch`.

    El workspace de lectura la pasa en `remote add`; el clon del fix, en el propio
    `fetch` (para no dejarla en `.git/config`).
    """
    log = tmp_path / "remote.log"
    git = tmp_path / "git"
    git.write_text(
        "#!/bin/sh\n"
        f'for a in "$@"; do case "$a" in https://*) echo "$a" >> "{log}";; esac; done\n'
        'if [ "$1" = fetch ]; then echo "fatal: no hay red en el test" >&2; exit 1; fi\n'
        "exit 0\n",
        encoding="utf-8",
    )
    git.chmod(0o755)
    return git, log


@pytest.mark.parametrize(("provider", "host"), [("github", "github.com"), ("twg", "bitbucket.org")])
def test_el_workspace_de_lectura_clona_del_vcs_configurado(
    tmp_path: Path, provider: str, host: str
) -> None:
    git, log = _recording_git(tmp_path)
    manager = ReadWorkspaceManager(git_bin=str(git), provider=provider, timeout_s=10.0)
    with pytest.raises(ReadWorkspaceUnavailable):
        manager.open(repo="acme/app", head_sha="a" * 40)
    assert log.read_text(encoding="utf-8").strip() == f"https://{host}/acme/app.git"


@pytest.mark.parametrize(
    ("provider", "user", "host"),
    [("github", "x-access-token", "github.com"), ("twg", "x-token-auth", "bitbucket.org")],
)
def test_el_token_no_entra_en_el_remoto_de_lectura(
    tmp_path: Path, provider: str, user: str, host: str
) -> None:
    """El secreto va en el entorno del `fetch`, no en la URL que queda en config."""
    log = tmp_path / "remote.log"
    git = tmp_path / "git"
    git.write_text(
        "#!/bin/sh\n"
        f'for a in "$@"; do case "$a" in https://*) echo "URL $a" >> "{log}";; esac; done\n'
        f'if [ -n "$REVIEWS_GIT_TOKEN" ]; then echo "ENV $REVIEWS_GIT_TOKEN" >> "{log}"; fi\n'
        'if [ "$1" = fetch ]; then echo "fatal: no hay red en el test" >&2; exit 1; fi\n'
        "exit 0\n",
        encoding="utf-8",
    )
    git.chmod(0o755)
    token = "sekreto-lectura"
    manager = ReadWorkspaceManager(
        git_bin=str(git), git_token=token, provider=provider, timeout_s=10.0
    )
    with pytest.raises(ReadWorkspaceUnavailable):
        manager.open(repo="acme/app", head_sha="a" * 40)
    lines = log.read_text(encoding="utf-8").splitlines()
    urls = [line.removeprefix("URL ") for line in lines if line.startswith("URL ")]
    assert urls == [f"https://{user}@{host}/acme/app.git"]
    assert token not in "\n".join(urls)
    assert f"ENV {token}" in lines


def test_el_checkout_rechaza_un_sha_que_es_una_opcion(tmp_path: Path) -> None:
    from agent_review.claude_runner.checkout import prepare_checkout

    dest = tmp_path / "checkout"
    with pytest.raises(GitRefError):
        prepare_checkout(
            dest,
            repo="acme/app",
            head_sha="--upload-pack=echo",
            base_sha="abcdef1",
            git_token="sekreto",
            timeout_s=5,
        )
    assert not dest.exists()


def test_un_sha_con_forma_de_opcion_no_llega_a_git(tmp_path: Path) -> None:
    git, log = _recording_git(tmp_path)
    manager = ReadWorkspaceManager(git_bin=str(git), provider="github", timeout_s=10.0)
    with pytest.raises(GitRefError):
        manager.open(repo="acme/app", head_sha="--upload-pack=echo")
    workspace = GitWorkspace(git_bin=str(git), provider="github")
    with pytest.raises(GitRefError):
        workspace.prepare(repo="acme/app\n[core]", head_sha="a" * 40, patch="")
    assert not log.exists()


@pytest.mark.parametrize(("provider", "host"), [("github", "github.com"), ("twg", "bitbucket.org")])
def test_el_clon_del_fix_clona_del_vcs_configurado(
    tmp_path: Path, provider: str, host: str
) -> None:
    git, log = _recording_git(tmp_path)
    workspace = GitWorkspace(git_bin=str(git), provider=provider)
    before = set(Path("/tmp").glob("sandbox-*"))
    try:
        with pytest.raises(WorkspaceUnavailable):
            workspace.prepare(repo="acme/app", head_sha="a" * 40, patch="")
    finally:
        for leftover in set(Path("/tmp").glob("sandbox-*")) - before:
            workspace.cleanup(str(leftover))
    assert log.read_text(encoding="utf-8").strip() == f"https://{host}/acme/app.git"
