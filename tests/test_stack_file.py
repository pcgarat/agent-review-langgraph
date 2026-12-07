"""Fichero del perfil stack: no devuelve valores y no rota lo que ya está."""

from __future__ import annotations

import logging
from pathlib import Path

import pytest

from agent_review import stack_file
from agent_review.stack_file import (
    apply_updates,
    describe,
    ensure_file,
    ensure_owned,
    is_factory,
    parse_dotenv,
    read_file,
    write_file,
)
from agent_review.stack_launch import (
    StackLaunchError,
    compose_argv,
    compose_env,
    launch_profile,
    profile_services,
)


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


def test_un_valor_con_comillas_sobrevive_a_varios_guardados(tmp_path: Path) -> None:
    path = tmp_path / "stack.env"
    raro = 'ab"c\\d #e'
    apply_updates(path, {"LLM_API_KEY": raro})
    apply_updates(path, {"GITHUB_TOKEN": "ghp-1"})
    apply_updates(path, {"TWG_TOKEN": "t"})
    assert read_file(path)["LLM_API_KEY"] == raro
    assert parse_dotenv('A=\'x\\"y\'\nB="z"\n') == {"A": 'x\\"y', "B": "z"}


def test_web_crea_el_fichero_si_falta_y_queda_del_dueno_de_la_carpeta(tmp_path: Path) -> None:
    """051 D4: `docker compose up` sin `make up` deja un fichero, no una carpeta."""
    path = tmp_path / "stack.env"
    assert "creado" in ensure_owned(path)
    assert path.is_file()
    assert path.stat().st_mode & 0o777 == 0o600
    fichero, carpeta = path.stat(), tmp_path.stat()
    assert (fichero.st_uid, fichero.st_gid) == (carpeta.st_uid, carpeta.st_gid)
    values = read_file(path)
    assert values["VCS_PROVIDER"] == "twg"
    assert values["CLAUDE_RUNNER_TOKEN"]


def test_web_no_toca_un_fichero_que_ya_existe(tmp_path: Path) -> None:
    path = tmp_path / "stack.env"
    write_file(path, {"CLAUDE_RUNNER_TOKEN": "fijo"})
    assert ensure_owned(path) == "Stack: el fichero de entorno ya existe"
    assert read_file(path) == {"CLAUDE_RUNNER_TOKEN": "fijo"}


def _chown_apuntado(monkeypatch: pytest.MonkeyPatch) -> list[tuple[Path, int, int]]:
    llamadas: list[tuple[Path, int, int]] = []

    def chown(path: Path, uid: int, gid: int) -> None:
        llamadas.append((Path(path), uid, gid))

    monkeypatch.setattr(stack_file.os, "chown", chown)
    return llamadas


def test_guardar_desde_web_un_fichero_borrado_lo_da_al_dueno_de_la_carpeta(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Arranque recrea el fichero como root si alguien lo borró con `web` en marcha."""
    llamadas = _chown_apuntado(monkeypatch)
    path = tmp_path / "stack.env"
    apply_updates(path, {"GITHUB_TOKEN": "ghp-1"})
    carpeta = tmp_path.stat()
    assert llamadas == [(path, carpeta.st_uid, carpeta.st_gid)]
    # Reescribir el mismo inode conserva el dueño: no hace falta otro chown.
    apply_updates(path, {"GITHUB_TOKEN": "ghp-2"})
    assert len(llamadas) == 1


def test_si_no_puede_cambiar_el_dueno_lo_dice_y_el_fichero_queda(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def chown(*_: object) -> None:
        raise PermissionError(1, "Operation not permitted")

    monkeypatch.setattr(stack_file.os, "chown", chown)
    path = tmp_path / "stack.env"
    with caplog.at_level(logging.WARNING, logger="agent_review.stack_file"):
        assert "creado" in ensure_owned(path)
    assert read_file(path)["CLAUDE_RUNNER_TOKEN"]
    assert "no se pudo dar al dueño de la carpeta" in caplog.text


def test_make_up_importa_lo_cifrado_en_el_fichero_que_creo_web(tmp_path: Path) -> None:
    """`docker compose up` antes de `make up` no deja el perfil con valores de fábrica."""
    path = tmp_path / "stack.env"
    ensure_owned(path)
    assert is_factory(path)
    bearer = read_file(path)["CLAUDE_RUNNER_TOKEN"]
    frase = ensure_file(path, {"LLM_API_KEY": "sk-cifrada", "SANDBOX_RUNNER_TOKEN": "cifrado"})
    assert "creó web" in frase
    valores = read_file(path)
    assert valores["LLM_API_KEY"] == "sk-cifrada"
    assert valores["SANDBOX_RUNNER_TOKEN"] == "cifrado"
    # Lo que no venía cifrado se queda como lo dejó web.
    assert valores["CLAUDE_RUNNER_TOKEN"] == bearer
    assert not is_factory(path)
    # Ya no es de fábrica: un segundo `make up` no lo toca.
    assert ensure_file(path, {"LLM_API_KEY": "otra"}) == "Stack: el fichero de entorno ya existe"
    assert read_file(path)["LLM_API_KEY"] == "sk-cifrada"


def test_sin_nada_que_importar_la_marca_sigue(tmp_path: Path) -> None:
    path = tmp_path / "stack.env"
    ensure_owned(path)
    assert "nada que importar" in ensure_file(path, None)
    assert is_factory(path)


def test_guardar_desde_arranque_quita_la_marca(tmp_path: Path) -> None:
    """Quien guarda en Arranque ya eligió los valores: `make up` no los pisa."""
    path = tmp_path / "stack.env"
    ensure_owned(path)
    apply_updates(path, {"LLM_API_KEY": "elegida"})
    assert not is_factory(path)
    assert ensure_file(path, {"LLM_API_KEY": "cifrada"}) == "Stack: el fichero de entorno ya existe"
    assert read_file(path)["LLM_API_KEY"] == "elegida"


def test_make_up_no_marca_lo_que_crea(tmp_path: Path) -> None:
    path = tmp_path / "stack.env"
    ensure_file(path, None)
    assert not is_factory(path)


def test_compose_no_hereda_el_entorno_del_proceso() -> None:
    env = compose_env(
        {"PATH": "/bin", "ENVIRONMENT": "development", "DOCKER_HOST": "unix:///s", "X": "1"},
        "/repo",
    )
    assert env == {"PATH": "/bin", "DOCKER_HOST": "unix:///s", "PWD": "/repo"}


def test_solo_se_arrancan_los_servicios_del_perfil() -> None:
    config = {
        "services": {
            "worker": {"profiles": ["stack"]},
            "web": {},
            "stack-status": {},
            "api": {"profiles": ["stack"]},
            "otro": {"profiles": ["tools"]},
        }
    }
    assert profile_services(config) == ["api", "worker"]
    assert profile_services({}) == []


def test_el_argv_de_arranque_es_fijo() -> None:
    argv = compose_argv(
        compose="docker compose",
        directory="/repo",
        dotenv="/repo/.env",
        stack_file="/repo/data/stack.env",
        services=["api", "worker"],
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
        "api",
        "worker",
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


def test_arrancar_lee_el_perfil_y_lo_nombra_sin_heredar_el_entorno(monkeypatch) -> None:
    import json
    import subprocess

    monkeypatch.setenv("ENVIRONMENT", "development")
    llamadas: list[tuple[list[str], dict[str, str]]] = []

    def fake(argv, **kwargs):  # noqa: ANN001, ANN003, ANN202
        llamadas.append((argv, kwargs["env"]))
        out = ""
        if "config" in argv:
            out = json.dumps({"services": {"web": {}, "worker": {"profiles": ["stack"]}}})
        return subprocess.CompletedProcess(argv, 0, out, "")

    monkeypatch.setattr("agent_review.stack_launch.subprocess.run", fake)
    launch_profile(compose="docker compose", directory="/repo", dotenv="", stack_file="/repo/s.env")
    (config, env_config), (up, env_up) = llamadas
    assert config[-5:] == ["--profile", "stack", "config", "--format", "json"]
    assert up[-5:] == ["stack", "up", "-d", "--no-build", "worker"]
    for env in (env_config, env_up):
        assert env["PWD"] == "/repo"
        assert "ENVIRONMENT" not in env
