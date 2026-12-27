"""Commit acotado de una grabación y vista previa del push (089)."""

from __future__ import annotations

import socket
import subprocess
from pathlib import Path

import pytest

from agent_review.gold_git import (
    GoldGitError,
    commit_ready,
    commit_recording,
    push_branch,
    push_preview,
    recording_relpath,
)


def _git(root: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(root), *args],
        check=True,
        capture_output=True,
        text=True,
    )


@pytest.fixture(autouse=True)
def _git_aislado(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("GIT_CONFIG_SYSTEM", "/dev/null")
    monkeypatch.setenv("GIT_AUTHOR_NAME", "Ana")
    monkeypatch.setenv("GIT_AUTHOR_EMAIL", "ana@example.com")
    monkeypatch.setenv("GIT_COMMITTER_NAME", "Ana")
    monkeypatch.setenv("GIT_COMMITTER_EMAIL", "ana@example.com")


def _repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    gold = root / "tests" / "eval" / "gold" / "s-reembolso"
    gold.mkdir(parents=True)
    (gold / "recorded.json").write_text("{}\n", encoding="utf-8")
    (root / "README.md").write_text("hola\n", encoding="utf-8")
    _git(root, "init", "-q")
    _git(root, "config", "user.name", "Ana")
    _git(root, "config", "user.email", "ana@example.com")
    _git(root, "add", "README.md", "tests/eval/gold/s-reembolso/recorded.json")
    _git(root, "commit", "-q", "-m", "inicio")
    return root


def test_recording_relpath_solo_acepta_una_grabacion() -> None:
    assert (
        recording_relpath("s-reembolso", "recorded.json")
        == "tests/eval/gold/s-reembolso/recorded.json"
    )
    with pytest.raises(GoldGitError, match="no es una grabación"):
        recording_relpath("s-reembolso", "labels.yaml")
    with pytest.raises(GoldGitError, match="no es una grabación"):
        recording_relpath("../x", "recorded.json")


def test_el_commit_solo_incluye_la_grabacion(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    grabacion = root / "tests" / "eval" / "gold" / "s-reembolso" / "recorded.json"
    grabacion.write_text('{"ok": true}\n', encoding="utf-8")
    (root / "README.md").write_text("cambio ajeno\n", encoding="utf-8")
    _git(root, "add", "README.md")
    hecho = commit_recording(
        "tests/eval/gold/s-reembolso/recorded.json",
        "chore(eval): hacer oficial la grabación de s-reembolso (gr-1)",
        "Hecha oficial desde el escritorio por ana.",
        root=root,
    )
    assert hecho["created"] == "true"
    names = subprocess.run(
        ["git", "-C", str(root), "show", "--name-only", "--pretty=format:", "HEAD"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.split()
    assert names == ["tests/eval/gold/s-reembolso/recorded.json"]
    sucio = subprocess.run(
        ["git", "-C", str(root), "status", "--porcelain"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    assert "README.md" in sucio


def test_una_grabacion_igual_no_crea_commit(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    antes = (root / ".git" / "logs" / "HEAD").read_text(encoding="utf-8")
    hecho = commit_recording(
        "tests/eval/gold/s-reembolso/recorded.json", "chore(eval): igual", "", root=root
    )
    assert hecho["created"] == "false"
    assert (root / ".git" / "logs" / "HEAD").read_text(encoding="utf-8") == antes


def test_commit_ready_se_niega_sin_identidad(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    _git(root, "config", "--unset", "user.email")
    ready = commit_ready(root)
    assert ready["ready"] is False
    assert "user.email" in str(ready["reason"])


def test_commit_ready_se_niega_en_head_separado(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    sha = subprocess.run(
        ["git", "-C", str(root), "rev-parse", "HEAD"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    _git(root, "checkout", "-q", sha)
    ready = commit_ready(root)
    assert ready["ready"] is False
    assert "separado" in str(ready["reason"])


def test_push_preview_sin_agente_no_puede_subir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _repo(tmp_path)
    monkeypatch.delenv("SSH_AUTH_SOCK", raising=False)
    preview = push_preview(root)
    assert preview["can_push"] is False
    assert preview["agent"] is False
    assert "agente SSH" in str(preview["reason"])


def test_push_preview_lista_los_commits_por_delante(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _repo(tmp_path)
    remoto = tmp_path / "remoto.git"
    subprocess.run(["git", "init", "-q", "--bare", str(remoto)], check=True, capture_output=True)
    _git(root, "remote", "add", "origin", str(remoto))
    _git(root, "push", "-q", "-u", "origin", "HEAD")
    (root / "README.md").write_text("otro\n", encoding="utf-8")
    _git(root, "add", "README.md")
    _git(root, "commit", "-q", "-m", "segundo")
    sock = tmp_path / "agent.sock"
    servidor = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    servidor.bind(str(sock))
    monkeypatch.setenv("SSH_AUTH_SOCK", str(sock))
    try:
        preview = push_preview(root)
    finally:
        servidor.close()
    assert preview["agent"] is True
    assert preview["ahead"] == 1
    assert preview["can_push"] is True
    commits = preview["commits"]
    assert isinstance(commits, list) and commits[0]["subject"] == "segundo"


def _agente(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> socket.socket:
    sock = tmp_path / "agent.sock"
    servidor = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    servidor.bind(str(sock))
    monkeypatch.setenv("SSH_AUTH_SOCK", str(sock))
    return servidor


def _con_remoto(tmp_path: Path) -> Path:
    root = _repo(tmp_path)
    remoto = tmp_path / "remoto.git"
    subprocess.run(["git", "init", "-q", "--bare", str(remoto)], check=True, capture_output=True)
    _git(root, "remote", "add", "origin", str(remoto))
    return root


def test_push_preview_de_una_rama_nueva_solo_lista_lo_que_falta_en_origin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _con_remoto(tmp_path)
    _git(root, "push", "-q", "-u", "origin", "HEAD")
    _git(root, "checkout", "-q", "-b", "nueva")
    grabacion = "tests/eval/gold/s-reembolso/recorded.json"
    (root / grabacion).write_text('{"ok": true}\n', encoding="utf-8")
    _git(root, "add", grabacion)
    _git(root, "commit", "-q", "-m", "grabación")
    (root / "README.md").write_text("sin commit\n", encoding="utf-8")
    with _agente(tmp_path, monkeypatch):
        preview = push_preview(root)
        hecho = push_branch(root)
    assert preview["set_upstream"] is True
    assert preview["can_push"] is True
    commits = preview["commits"]
    assert isinstance(commits, list)
    assert [item["subject"] for item in commits] == ["grabación"]
    assert preview["ahead"] == 1
    assert preview["files"] == [grabacion]
    assert preview["dirty"] is True
    assert hecho["pushed"] == 1
    _git(root, "rev-parse", "--verify", "origin/nueva")


def test_push_preview_con_el_remoto_vacio_lista_toda_la_historia(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _con_remoto(tmp_path)
    with _agente(tmp_path, monkeypatch):
        preview = push_preview(root)
    assert preview["ahead"] == 1
    assert preview["files"] == ["README.md", "tests/eval/gold/s-reembolso/recorded.json"]


def test_push_preview_se_niega_si_va_por_detras(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _repo(tmp_path)
    remoto = tmp_path / "remoto.git"
    subprocess.run(["git", "init", "-q", "--bare", str(remoto)], check=True, capture_output=True)
    _git(root, "remote", "add", "origin", str(remoto))
    _git(root, "push", "-q", "-u", "origin", "HEAD")
    otro = tmp_path / "otro"
    subprocess.run(["git", "clone", "-q", str(remoto), str(otro)], check=True, capture_output=True)
    _git(otro, "config", "user.name", "Ana")
    _git(otro, "config", "user.email", "ana@example.com")
    (otro / "README.md").write_text("remoto\n", encoding="utf-8")
    _git(otro, "add", "README.md")
    _git(otro, "commit", "-q", "-m", "en el remoto")
    _git(otro, "push", "-q")
    _git(root, "fetch", "-q")
    sock = tmp_path / "agent.sock"
    servidor = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    servidor.bind(str(sock))
    monkeypatch.setenv("SSH_AUTH_SOCK", str(sock))
    try:
        preview = push_preview(root)
    finally:
        servidor.close()
    assert preview["behind"] == 1
    assert preview["can_push"] is False
    assert "por detrás" in str(preview["reason"])
