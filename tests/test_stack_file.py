"""Fichero del perfil stack: no devuelve valores y no rota lo que ya está."""

from __future__ import annotations

from pathlib import Path

from agent_review.stack_file import (
    apply_updates,
    describe,
    ensure_file,
    parse_dotenv,
    write_file,
)
from agent_review.stack_launch import StackLaunchError, compose_argv, launch_profile


def test_el_resumen_no_lleva_el_valor(tmp_path: Path) -> None:
    path = tmp_path / "stack.env"
    write_file(path, {"TWG_BBC_TOKEN": "secreto-real", "VCS_PROVIDER": "twg"})
    view = describe(path)
    fields = {item["name"]: item for item in view["fields"]}  # type: ignore[index]
    assert fields["TWG_BBC_TOKEN"]["set"] is True
    assert fields["GITHUB_TOKEN"]["set"] is False
    assert "secreto-real" not in str(view)
    assert path.stat().st_mode & 0o777 == 0o600


def test_una_segunda_creacion_no_rota_el_bearer(tmp_path: Path) -> None:
    path = tmp_path / "stack.env"
    ensure_file(path, {"LLM_API_KEY": "sk-test"})
    first = parse_dotenv(path.read_text(encoding="utf-8"))["CLAUDE_RUNNER_TOKEN"]
    assert parse_dotenv(path.read_text(encoding="utf-8"))["LLM_API_KEY"] == "sk-test"
    assert ensure_file(path, {"LLM_API_KEY": "otro"}) == "Stack: el fichero de entorno ya existe"
    assert parse_dotenv(path.read_text(encoding="utf-8"))["CLAUDE_RUNNER_TOKEN"] == first
    assert parse_dotenv(path.read_text(encoding="utf-8"))["LLM_API_KEY"] == "sk-test"


def test_guardar_sustituye_y_genera_lo_que_falta(tmp_path: Path) -> None:
    path = tmp_path / "stack.env"
    apply_updates(path, {"GITHUB_TOKEN": "ghp-1"})
    text = parse_dotenv(path.read_text(encoding="utf-8"))
    assert text["GITHUB_TOKEN"] == "ghp-1"
    assert text["CLAUDE_CHECK_TOKEN"]
    assert text["SANDBOX_RUNNER_URL"] == "http://sandbox-runner:8099"
    apply_updates(path, {"GITHUB_TOKEN": ""})
    assert parse_dotenv(path.read_text(encoding="utf-8"))["GITHUB_TOKEN"] == ""


def test_el_argv_de_arranque_es_fijo() -> None:
    argv = compose_argv(
        compose="docker compose",
        directory="/repo",
        dotenv="/repo/.env",
        stack_file="/repo/data/stack.env",
    )
    assert argv == [
        "docker",
        "compose",
        "--project-directory",
        "/repo",
        "--env-file",
        "/repo/.env",
        "--env-file",
        "/repo/data/stack.env",
        "--profile",
        "stack",
        "up",
        "-d",
        "--no-build",
    ]


def test_sin_directorio_no_llama_a_compose(monkeypatch) -> None:
    monkeypatch.delenv("STACK_COMPOSE_DIR", raising=False)
    monkeypatch.delenv("STACK_ENV_FILE", raising=False)

    def boom(*_args, **_kwargs):  # noqa: ANN002, ANN003
        raise AssertionError("no debía ejecutarse")

    monkeypatch.setattr("agent_review.stack_launch.subprocess.run", boom)
    try:
        launch_profile(directory="", stack_file="")
    except StackLaunchError as exc:
        assert "secreto" not in str(exc)
    else:
        raise AssertionError("tenía que fallar")
