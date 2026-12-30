"""Commit acotado de una grabación y vista previa del push (089)."""

from __future__ import annotations

import os
import socket
import subprocess
import time
from pathlib import Path

import pytest

from agent_review import gold_git
from agent_review.gold_git import (
    GoldGitError,
    commit_ready,
    commit_recording,
    push_branch,
    push_preview,
    recording_relpath,
    repo_code_digest,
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


def _con_codigo(root: Path) -> tuple[Path, Path]:
    source = root / "src" / "agent_review"
    references = root / "image" / "claude" / "skills" / "ce-code-review" / "references"
    (source / "personas").mkdir(parents=True)
    (references / "personas").mkdir(parents=True)
    (source / "a.py").write_text("x = 1\n", encoding="utf-8")
    (source / "personas" / "select.md").write_text("elige\n", encoding="utf-8")
    (references / "subagent-template.md").write_text("plantilla\n", encoding="utf-8")
    (references / "personas" / "testing-reviewer.md").write_text("prueba\n", encoding="utf-8")
    (references / "findings-schema.json").write_text("{}\n", encoding="utf-8")
    return source, references


@pytest.mark.parametrize(
    "fichero",
    [
        "src/agent_review/a.py",
        "src/agent_review/personas/select.md",
        "image/claude/skills/ce-code-review/references/subagent-template.md",
        "image/claude/skills/ce-code-review/references/personas/testing-reviewer.md",
        "image/claude/skills/ce-code-review/references/findings-schema.json",
    ],
)
def test_la_huella_de_la_rama_cambia_con_el_codigo_y_con_los_prompts(
    tmp_path: Path, fichero: str
) -> None:
    from agent_review.eval_runs import measure_digest

    root = _repo(tmp_path)
    source, references = _con_codigo(root)
    antes = repo_code_digest(root)
    assert antes == measure_digest(source, references)
    (root / fichero).write_text("otra cosa\n", encoding="utf-8")
    assert repo_code_digest(root) != antes


def test_la_huella_no_necesita_que_se_pueda_commitear(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    _con_codigo(root)
    antes = repo_code_digest(root)
    _git(root, "config", "--unset", "user.email")
    assert commit_ready(root)["ready"] is False
    assert repo_code_digest(root) == antes != ""


def test_sin_codigo_en_la_rama_la_huella_es_vacia(tmp_path: Path) -> None:
    assert repo_code_digest(_repo(tmp_path)) == ""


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
        hecho = push_branch(str(preview["branch"]), str(preview["head"]), root=root)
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


# --- Correcciones de la review del PR 137 --------------------------------------

GRABACION = "tests/eval/gold/s-reembolso/recorded.json"


def _salida(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(root), *args], check=True, capture_output=True, text=True
    ).stdout.strip()


def _commit(root: Path, name: str, text: str, message: str) -> str:
    (root / name).write_text(text, encoding="utf-8")
    _git(root, "add", name)
    _git(root, "commit", "-q", "-m", message)
    return _salida(root, "rev-parse", "HEAD")


@pytest.mark.parametrize("politica", ["simple", "upstream", "matching"])
def test_el_push_va_a_la_rama_del_mismo_nombre_y_no_al_upstream(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, politica: str
) -> None:
    """`checkout -b x origin/main` sigue a main: con `push.default=upstream` iría ahí."""
    root = _con_remoto(tmp_path)
    principal = _salida(root, "rev-parse", "--abbrev-ref", "HEAD")
    _git(root, "push", "-q", "-u", "origin", "HEAD")
    antes = _salida(root, "rev-parse", "HEAD")
    _git(root, "checkout", "-q", "-b", "feat", "--track", f"origin/{principal}")
    _git(root, "config", "push.default", politica)
    nuevo = _commit(root, "README.md", "otro\n", "segundo")
    with _agente(tmp_path, monkeypatch):
        preview = push_preview(root)
        push_branch("feat", nuevo, root=root)
    assert preview["set_upstream"] is True
    assert preview["ahead"] == 1
    remoto = tmp_path / "remoto.git"
    assert _salida(remoto, "rev-parse", "refs/heads/feat") == nuevo
    assert _salida(remoto, "rev-parse", f"refs/heads/{principal}") == antes
    # Quien ya seguía a otra rama la sigue siguiendo.
    assert _salida(root, "rev-parse", "--abbrev-ref", "@{upstream}") == f"origin/{principal}"


def test_una_rama_nueva_queda_siguiendo_a_la_de_origin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _con_remoto(tmp_path)
    with _agente(tmp_path, monkeypatch):
        preview = push_preview(root)
        push_branch(str(preview["branch"]), str(preview["head"]), root=root)
    assert (
        _salida(root, "rev-parse", "--abbrev-ref", "@{upstream}") == f"origin/{preview['branch']}"
    )


def test_el_push_se_niega_si_la_rama_o_el_commit_no_son_los_del_resumen(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _con_remoto(tmp_path)
    with _agente(tmp_path, monkeypatch):
        visto = push_preview(root)
        rama, head = str(visto["branch"]), str(visto["head"])
        _commit(root, "README.md", "nadie lo vio\n", "segundo")
        with pytest.raises(GoldGitError, match="ha cambiado desde el resumen"):
            push_branch(rama, head, root=root)
        _git(root, "checkout", "-q", "-b", "otra", head)
        with pytest.raises(GoldGitError, match="ahora es otra"):
            push_branch(rama, head, root=root)
    assert _salida(tmp_path / "remoto.git", "for-each-ref") == ""


@pytest.mark.parametrize(
    ("url", "limpia"),
    [
        ("https://ana:ghp_secreto@example.com/o/r.git", "https://example.com/o/r.git"),
        ("https://ghp_secreto@example.com/o/r.git", "https://example.com/o/r.git"),
        ("git@example.com:o/r.git", "git@example.com:o/r.git"),
        ("ssh://git@example.com/o/r.git", "ssh://git@example.com/o/r.git"),
    ],
)
def test_la_vista_previa_no_ensena_credenciales(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, url: str, limpia: str
) -> None:
    root = _repo(tmp_path)
    _git(root, "remote", "add", "origin", url)
    monkeypatch.delenv("SSH_AUTH_SOCK", raising=False)
    assert push_preview(root)["remote"] == limpia


def test_un_error_de_git_no_ensena_credenciales(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    with pytest.raises(GoldGitError) as error:
        gold_git._git(root, "rev-parse", "--verify", "https://ana:ghp_secreto@example.com/x")
    assert "ghp_secreto" not in str(error.value)


def _a_medias(root: Path, orden: str) -> None:
    principal = _salida(root, "rev-parse", "--abbrev-ref", "HEAD")
    if orden == "revert":
        viejo = _commit(root, "README.md", "dos\n", "dos")
        _commit(root, "README.md", "tres\n", "tres")
    else:
        _git(root, "checkout", "-q", "-b", "lado")
        viejo = _commit(root, "README.md", "lado\n", "lado")
        _git(root, "checkout", "-q", principal)
        _commit(root, "README.md", "principal\n", "principal")
    extra = ["--no-edit"] if orden == "revert" else []
    hecho = subprocess.run(["git", "-C", str(root), orden, *extra, viejo], capture_output=True)
    assert hecho.returncode != 0, "tenía que haber conflicto"


@pytest.mark.parametrize("orden", ["cherry-pick", "revert"])
def test_commit_ready_se_niega_con_algo_a_medias(tmp_path: Path, orden: str) -> None:
    root = _repo(tmp_path)
    _a_medias(root, orden)
    ready = commit_ready(root)
    assert ready["ready"] is False
    assert f"{orden} a medias" in str(ready["reason"])


def test_commit_ready_se_niega_con_el_indice_bloqueado(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    (root / ".git" / "index.lock").touch()
    ready = commit_ready(root)
    assert ready["ready"] is False
    assert "index.lock" in str(ready["reason"])


def test_commit_ready_prueba_la_firma_si_el_repo_firma(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    _git(root, "config", "commit.gpgsign", "true")
    _git(root, "config", "gpg.program", str(tmp_path / "no-hay-gpg"))
    ready = commit_ready(root)
    assert ready["ready"] is False
    assert "commit.gpgsign" in str(ready["reason"])
    _git(root, "config", "commit.gpgsign", "false")
    assert commit_ready(root)["ready"] is True


def test_un_commit_que_tarda_no_deja_bloqueado_el_repo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _repo(tmp_path)
    hook = root / ".git" / "hooks" / "pre-commit"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text("#!/bin/sh\nsleep 30\n", encoding="utf-8")
    hook.chmod(0o755)
    monkeypatch.setattr(gold_git, "_COMMIT_TIMEOUT_S", 1)
    (root / GRABACION).write_text('{"ok": true}\n', encoding="utf-8")
    empieza = time.monotonic()
    with pytest.raises(GoldGitError, match="tardó más de 1 s") as error:
        commit_recording(GRABACION, "chore(eval): tarda", "", root=root)
    assert error.value.status_code == 504
    assert time.monotonic() - empieza < 10, "el hook siguió vivo"
    assert list((root / ".git").glob("*.lock")) == []
    hook.unlink()
    assert commit_recording(GRABACION, "chore(eval): va", "", root=root)["created"] == "true"


def test_root_ejecuta_git_como_el_dueno_del_repo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Como root dejaría objetos ajenos en `.git`, y ssh pide un usuario con ese UID."""
    propio = tmp_path.stat()
    assert gold_git._owner(tmp_path) is None or os.geteuid() == 0
    monkeypatch.setattr(os, "geteuid", lambda: 0)
    if propio.st_uid != 0:
        assert gold_git._owner(tmp_path) == (propio.st_uid, propio.st_gid)
    monkeypatch.setattr(gold_git.tempfile, "gettempdir", lambda: str(tmp_path))
    env = gold_git._owner_env(1234, 5678)
    assert (
        Path(env["NSS_WRAPPER_PASSWD"]).read_text(encoding="utf-8").startswith("git:x:1234:5678:")
    )
    assert Path(env["NSS_WRAPPER_GROUP"]).read_text(encoding="utf-8") == "git:x:5678:\n"
