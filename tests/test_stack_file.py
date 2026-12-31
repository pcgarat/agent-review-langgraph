"""Fichero del perfil stack: no devuelve valores y no rota lo que ya está."""

from __future__ import annotations

import logging
from pathlib import Path

import pytest

from agent_review import stack_file
from agent_review.stack_file import (
    StackFileError,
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
    LaunchLog,
    StackLaunchError,
    compose_argv,
    compose_env,
    is_secret_key,
    launch_profile,
    profile_services,
)


def test_todo_secreto_de_tercero_tiene_su_campo() -> None:
    """Un secreto de tercero que no es campo no llega al perfil `stack`.

    `make up` solo importa de lo cifrado las claves de `FIELDS`, y Arranque solo
    pinta esas. Le pasó a `LANGSMITH_API_KEY` (079): cifrada, pero el worker sin
    ella.
    """
    from agent_review.settings import secret_declarations

    third_party = {
        name for name, secret in secret_declarations().items() if secret.origin == "tercero"
    }
    assert third_party <= stack_file.NAMES, sorted(third_party - stack_file.NAMES)


def test_make_up_importa_la_clave_de_langsmith(tmp_path: Path) -> None:
    path = tmp_path / "stack.env"
    ensure_file(path, {"LANGSMITH_API_KEY": "lsv2_pt_" + "a" * 32})
    assert read_file(path)["LANGSMITH_API_KEY"] == "lsv2_pt_" + "a" * 32


def test_el_resumen_no_lleva_el_valor(tmp_path: Path) -> None:
    path = tmp_path / "stack.env"
    write_file(path, {"TWG_BBC_TOKEN": "secreto-real", "VCS_PROVIDER": "twg"})
    view = describe(path)
    fields = {item["name"]: item for item in view["fields"]}  # type: ignore[index]
    assert fields["TWG_BBC_TOKEN"]["set"] is True
    assert fields["GITHUB_TOKEN"]["set"] is False
    assert "secreto-real" not in str(view)
    assert path.stat().st_mode & 0o777 == 0o600
    # 053 D6: lo que no es secreto sí viaja, con su sección y sus opciones.
    assert fields["VCS_PROVIDER"]["value"] == "twg"
    assert fields["VCS_PROVIDER"]["section"] == "repositorio"
    assert fields["VCS_PROVIDER"]["choices"] == ["twg", "github"]
    assert "value" not in fields["TWG_BBC_TOKEN"]
    assert all("value" not in item for item in view["fields"] if item["secret"])  # type: ignore[index]


def test_un_lector_solo_ve_el_valor_de_lo_que_tiene_opciones(tmp_path: Path) -> None:
    path = tmp_path / "stack.env"
    write_file(path, {"VCS_PROVIDER": "github", "CLAUDE_RUNNER_URL": "http://interno:8098"})
    view = describe(path, reveal=False)
    fields = {item["name"]: item for item in view["fields"]}  # type: ignore[index]
    assert fields["VCS_PROVIDER"]["value"] == "github"
    assert "value" not in fields["CLAUDE_RUNNER_URL"]
    assert fields["CLAUDE_RUNNER_URL"]["set"] is True
    assert "interno" not in str(view)


def test_de_cada_secreto_solo_sale_el_final(tmp_path: Path) -> None:
    """Todos, también los que genera el sistema."""
    path = tmp_path / "stack.env"
    names = [field.name for field in stack_file.FIELDS if field.secret]
    write_file(path, {name: f"{name}-{'a' * 20}x7Qf" for name in names})
    view = describe(path)
    fields = {item["name"]: item for item in view["fields"]}  # type: ignore[attr-defined]
    assert {name: fields[name].get("tail") for name in names} == dict.fromkeys(names, "x7Qf")
    assert "aaaa" not in str(view)
    # Quien no puede cambiarlos no ve ni eso.
    assert "x7Qf" not in str(describe(path, reveal=False))


@pytest.mark.parametrize("corto", [None, "", "corto-x7Qf", "change-me"])
def test_de_un_secreto_corto_o_de_ejemplo_no_sale_nada(corto: str | None) -> None:
    assert stack_file.secret_tail(corto) == ""


def test_un_bearer_se_puede_poner_a_mano_si_no_es_adivinable(tmp_path: Path) -> None:
    path = tmp_path / "stack.env"
    propio = "un-bearer-puesto-a-mano"
    apply_updates(path, {"REVIEWS_DECISION_TOKEN": propio})
    assert read_file(path)["REVIEWS_DECISION_TOKEN"] == propio
    with pytest.raises(StackFileError, match="al menos 16") as caught:
        apply_updates(path, {"REVIEWS_DECISION_TOKEN": "1234"})
    assert "1234" not in str(caught.value)
    assert read_file(path)["REVIEWS_DECISION_TOKEN"] == propio
    # Vacío: se genera otro.
    apply_updates(path, {"REVIEWS_DECISION_TOKEN": ""})
    assert len(read_file(path)["REVIEWS_DECISION_TOKEN"]) > 40


@pytest.mark.parametrize(
    "raro", ["$Kx9vPq2mZt7LrW4b", "contraseña-larga-de-más", "con espacio en medio"]
)
def test_un_bearer_con_signos_raros_se_rechaza_sin_repetirlo(tmp_path: Path, raro: str) -> None:
    """Compose lo cambiaría o la comparación fallaría: nadie podría autenticarse, o todos."""
    path = tmp_path / "stack.env"
    apply_updates(path, {})
    before = path.read_text(encoding="utf-8")
    with pytest.raises(StackFileError, match="solo admite") as caught:
        apply_updates(path, {"REVIEWS_DECISION_TOKEN": raro})
    assert raro not in str(caught.value)
    assert path.read_text(encoding="utf-8") == before


def test_un_dolar_se_escapa_para_que_compose_no_lo_sustituya(tmp_path: Path) -> None:
    path = tmp_path / "stack.env"
    raros = {"LLM_API_KEY": "sk-$abc", "GITHUB_TOKEN": "a\\$b'c", "TWG_TOKEN": "$$x\\"}
    apply_updates(path, raros)
    assert 'LLM_API_KEY="sk-\\$abc"' in path.read_text(encoding="utf-8")
    # Varios guardados no lo vuelven a escapar.
    apply_updates(path, {"TEAMS_BOT_ID": "x"})
    assert {name: read_file(path)[name] for name in raros} == raros


def test_un_proveedor_desconocido_no_se_guarda(tmp_path: Path) -> None:
    path = tmp_path / "stack.env"
    write_file(path, {"VCS_PROVIDER": "twg"})
    with pytest.raises(StackFileError, match="VCS_PROVIDER"):
        apply_updates(path, {"VCS_PROVIDER": "bitbucket"})
    assert read_file(path)["VCS_PROVIDER"] == "twg"
    apply_updates(path, {"VCS_PROVIDER": "github"})
    assert read_file(path)["VCS_PROVIDER"] == "github"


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


def test_un_comentario_al_final_no_forma_parte_del_valor() -> None:
    """Como Compose: sin comillas, ` #` abre un comentario; con comillas, lo de fuera no cuenta."""
    texto = "A=abc123  # nota\nB=\"x # y\" # otra\nC='q' # z\nD=a#b\n"
    assert parse_dotenv(texto) == {"A": "abc123", "B": "x # y", "C": "q", "D": "a#b"}


def test_web_crea_el_fichero_si_falta_y_queda_del_dueno_de_la_carpeta(tmp_path: Path) -> None:
    """051 D4: `docker compose up` sin `make up` deja un fichero, no una carpeta."""
    path = tmp_path / "stack.env"
    assert "creado" in ensure_owned(path)
    assert path.is_file()
    assert path.stat().st_mode & 0o777 == 0o600
    fichero, carpeta = path.stat(), tmp_path.stat()
    assert (fichero.st_uid, fichero.st_gid) == (carpeta.st_uid, carpeta.st_gid)
    values = read_file(path)
    assert values["VCS_PROVIDER"] == "github"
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


class _FakePopen:
    """`Popen` de `compose up`: devuelve las líneas dadas y el código."""

    calls: list[tuple[list[str], dict[str, str]]] = []
    lines: list[str] = []
    code = 0

    pid = 0

    def __init__(self, argv, **kwargs) -> None:  # noqa: ANN001, ANN003
        assert kwargs["start_new_session"], "el plazo mata el grupo entero"
        type(self).calls.append((argv, kwargs["env"]))
        index = len(type(self).calls) - 1
        outputs = type(self).outputs
        self.stdout = iter(outputs[index] if index < len(outputs) else type(self).lines)
        codes = type(self).codes
        self._code = codes[index] if index < len(codes) else type(self).code

    outputs: list[list[str]] = []
    codes: list[int] = []

    def wait(self) -> int:
        return self._code

    def poll(self) -> int | None:
        return None


def _fake_compose(monkeypatch, *, config_out: str, config_err: str = "", up_lines=(), up_code=0):  # noqa: ANN001, ANN202
    import subprocess

    llamadas: list[tuple[list[str], dict[str, str]]] = []

    def fake_run(argv, **kwargs):  # noqa: ANN001, ANN003, ANN202
        llamadas.append((argv, kwargs["env"]))
        if "config" in argv:
            return subprocess.CompletedProcess(argv, 0 if config_out else 1, config_out, config_err)
        return subprocess.CompletedProcess(argv, 0, "Docker Compose version v2.32.4\n", "")

    _FakePopen.calls = []
    _FakePopen.lines = list(up_lines)
    _FakePopen.code = up_code
    _FakePopen.outputs = []
    _FakePopen.codes = []
    monkeypatch.setattr("agent_review.stack_launch.subprocess.run", fake_run)
    monkeypatch.setattr("agent_review.stack_launch.subprocess.Popen", _FakePopen)
    return llamadas


def _texts(log: LaunchLog) -> list[str]:
    return [line["text"] for line in log.snapshot()["lines"]]  # type: ignore[index]


def test_arrancar_lee_el_perfil_y_lo_nombra_sin_heredar_el_entorno(monkeypatch) -> None:
    import json

    monkeypatch.setenv("ENVIRONMENT", "development")
    config = json.dumps({"services": {"web": {}, "worker": {"profiles": ["stack"]}}})
    llamadas = _fake_compose(monkeypatch, config_out=config)
    launch_profile(compose="docker compose", directory="/repo", dotenv="", stack_file="/repo/s.env")
    (version, env_version), (config_argv, env_config) = llamadas
    assert version == ["docker", "compose", "version"]
    assert config_argv[-5:] == ["--profile", "stack", "config", "--format", "json"]
    [(up, env_up)] = _FakePopen.calls
    assert up[-5:] == ["stack", "up", "-d", "--no-build", "worker"], "sin red caducada no se borra"
    for env in (env_version, env_config, env_up):
        assert env["PWD"] == "/repo"
        assert "ENVIRONMENT" not in env


def test_si_la_red_ya_no_existe_quita_los_parados_y_repite(monkeypatch) -> None:
    import json

    config = json.dumps({"services": {"worker": {"profiles": ["stack"]}}})
    _fake_compose(monkeypatch, config_out=config)
    _FakePopen.outputs = [
        ["Error response from daemon: network 0f3c not found\n"],
        [" Container reviews-worker-1  Removed\n"],
        [" Container reviews-worker-1  Started\n"],
    ]
    _FakePopen.codes = [1, 0, 0]
    log = LaunchLog()
    launch_profile(
        compose="docker compose", directory="/repo", dotenv="", stack_file="/repo/s.env", log=log
    )
    (up, _), (rm, _), (again, _) = _FakePopen.calls
    assert up[-5:] == ["stack", "up", "-d", "--no-build", "worker"]
    assert rm[-4:] == ["stack", "rm", "-f", "worker"]
    assert "-s" not in rm, "solo los parados: uno en marcha no se toca"
    assert again == up
    assert any(text.startswith("Perfil arrancado") for text in _texts(log))


def test_un_fallo_que_no_es_de_red_no_borra_nada(monkeypatch) -> None:
    import json

    config = json.dumps({"services": {"worker": {"profiles": ["stack"]}}})
    _fake_compose(
        monkeypatch, config_out=config, up_lines=["Error: pull access denied\n"], up_code=1
    )
    with pytest.raises(StackLaunchError):
        launch_profile(
            compose="docker compose", directory="/repo", dotenv="", stack_file="/repo/s.env"
        )
    assert len(_FakePopen.calls) == 1, "un contenedor caído conserva su salida"


def test_el_log_cuenta_cada_paso_y_cada_linea_de_compose(monkeypatch, tmp_path: Path) -> None:
    import json

    stack = tmp_path / "stack.env"
    stack.write_text(
        "TWG_BBC_TOKEN=token-muy-secreto\nTWG_TOKEN=\nVCS_PROVIDER=github\n", encoding="utf-8"
    )
    dotenv = tmp_path / ".env"
    dotenv.write_text(
        "COMPOSE_PROJECT_NAME=reviews\nPOSTGRES_PASSWORD=clave-de-postgres\n", encoding="utf-8"
    )
    config = json.dumps(
        {"services": {"api": {"profiles": ["stack"], "environment": {"T": "token-muy-secreto"}}}}
    )
    _fake_compose(
        monkeypatch,
        config_out=config,
        up_lines=[
            " Container reviews-api-1  Creating\n",
            "Error: auth token-muy-secreto rechazado\n",
            "postgres://u:clave-de-postgres@db github\n",
        ],
        up_code=1,
    )
    log = LaunchLog()
    assert log.begin()
    with pytest.raises(StackLaunchError):
        launch_profile(
            compose="docker compose",
            directory=str(tmp_path),
            dotenv=str(dotenv),
            stack_file=str(stack),
            log=log,
        )
    texts = _texts(log)
    joined = "\n".join(texts)
    assert "token-muy-secreto" not in joined
    assert "Error: auth ••• rechazado" in texts
    assert "postgres://u:•••@db github" in texts, "VCS_PROVIDER no es secreto"
    assert "clave-de-postgres" not in joined
    assert " Container reviews-api-1  Creating" in texts
    assert "  con valor: TWG_BBC_TOKEN, VCS_PROVIDER" in texts
    assert "  vacías: TWG_TOKEN" in texts
    assert "Servicios del perfil (1): api" in texts
    assert any(text.startswith("Ejecuto: docker compose") and " up -d " in text for text in texts)
    assert any("código 1" in text for text in texts)
    kinds = {line["text"]: line["kind"] for line in log.snapshot()["lines"]}  # type: ignore[index]
    assert kinds[" Container reviews-api-1  Creating"] == "salida"
    assert kinds[texts[-1]] == "error"


def test_el_log_dice_que_falta_el_ejecutable(monkeypatch, tmp_path: Path) -> None:
    def missing(argv, **kwargs):  # noqa: ANN001, ANN003, ANN202
        del kwargs
        raise FileNotFoundError(2, "No such file or directory", argv[0])

    monkeypatch.setattr("agent_review.stack_launch.subprocess.run", missing)
    log = LaunchLog()
    with pytest.raises(StackLaunchError):
        launch_profile(
            compose="docker compose",
            directory=str(tmp_path),
            dotenv=str(tmp_path / ".env"),
            stack_file=str(tmp_path / "stack.env"),
            log=log,
        )
    joined = "\n".join(_texts(log))
    assert f"{tmp_path / '.env'} no existe" in joined
    assert "FileNotFoundError" in joined
    assert "'docker'" in joined


def test_solo_se_redactan_las_claves_secretas() -> None:
    assert is_secret_key("TWG_BBC_TOKEN")
    assert is_secret_key("POSTGRES_PASSWORD")
    assert is_secret_key("LLM_API_KEY")
    assert not is_secret_key("VCS_PROVIDER")
    assert not is_secret_key("COMPOSE_PROJECT_NAME")
    assert not is_secret_key("PANEL_PORT")


def test_el_log_redacta_y_se_vacia_en_cada_arranque() -> None:
    log = LaunchLog(max_lines=3)
    assert log.begin()
    log.redact(["corto", "valor-largo", "valor-largo-y-mas"])
    log.add("salida", "a corto valor-largo-y-mas valor-largo")
    assert _texts(log) == ["a corto ••• •••"]
    for index in range(5):
        log.step(f"paso {index}")
    assert [line["seq"] for line in log.snapshot()["lines"]] == [4, 5, 6]  # type: ignore[index]
    assert not log.begin()
    log.end()
    assert log.begin()
    snapshot = log.snapshot()
    assert {key: snapshot[key] for key in ("run", "running", "next", "lines")} == {
        "run": 2,
        "running": True,
        "next": 0,
        "lines": [],
    }


def test_cada_proceso_tiene_su_boot_y_el_snapshot_lleva_su_hora() -> None:
    """Tras reiniciar `stack-status`, `run` vuelve a 1: solo `boot` lo distingue."""
    uno, otro = LaunchLog(), LaunchLog()
    assert uno.snapshot()["boot"] != otro.snapshot()["boot"]
    assert uno.snapshot()["boot"] == uno.snapshot()["boot"]
    assert str(uno.snapshot()["now"]).endswith("Z")


def test_un_secreto_que_sale_en_la_ruta_no_se_tapa_y_se_avisa(monkeypatch, tmp_path: Path) -> None:
    import json

    project = tmp_path / "reviews"
    project.mkdir()
    dotenv = project / ".env"
    dotenv.write_text(
        "POSTGRES_PASSWORD=reviews\n"
        "DATABASE_URL=postgresql://app:pw%2Fsecreta-url@db/x\n"
        "GITHUB_TOKEN=ghp_abcdef # personal\n",
        encoding="utf-8",
    )
    config = json.dumps({"services": {"api": {"profiles": ["stack"]}}})
    _fake_compose(
        monkeypatch,
        config_out=config,
        up_lines=[
            " Container reviews-api-1  Started\n",
            "url postgresql://app:pw%2Fsecreta-url@db y pw/secreta-url\n",
            "token ghp_abcdef\n",
        ],
    )
    log = LaunchLog()
    launch_profile(
        compose="docker compose",
        directory=str(project),
        dotenv=str(dotenv),
        stack_file=str(project / "s.env"),
        log=log,
    )
    texts = _texts(log)
    joined = "\n".join(texts)
    assert " Container reviews-api-1  Started" in texts, "el nombre del proyecto se lee"
    assert any(text.startswith("Ejecuto:") and str(project) in text for text in texts)
    assert any("Aviso: el valor de POSTGRES_PASSWORD" in text for text in texts)
    assert "url postgresql://app:•••@db y •••" in texts
    assert "token •••" in texts, "el comentario no forma parte del token"
    assert "secreta-url" not in joined
    assert "ghp_abcdef" not in joined


def test_el_plazo_mata_el_grupo_entero_y_no_se_queda_leyendo(monkeypatch) -> None:
    """Un hijo que hereda la tubería (el plugin de Compose) no alarga el plazo."""
    import os
    import time

    from agent_review import stack_launch

    monkeypatch.setattr(stack_launch, "_TIMEOUT_S", 0.5)
    log = LaunchLog()
    started = time.monotonic()
    with pytest.raises(StackLaunchError):
        stack_launch._stream(
            ["sh", "-c", "sleep 30 & echo hola; sleep 30"],
            cwd="/",
            env={"PATH": os.environ["PATH"]},
            log=log,
        )
    assert time.monotonic() - started < 10
    assert "hola" in _texts(log)
    assert any("Sin terminar" in text for text in _texts(log))
