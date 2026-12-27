"""`scripts/up.py` (037): migración de Redis, contraseña de Postgres y reset.

Sin Docker: un doble responde por orden y apunta lo que se ejecutó.
"""

from __future__ import annotations

import importlib.util
import json
import re
import sys
from collections.abc import Callable
from pathlib import Path

import pytest
import yaml

_ROOT = Path(__file__).resolve().parents[1]
_PATH = _ROOT / "scripts" / "up.py"
_SPEC = importlib.util.spec_from_file_location("stack_up", _PATH)
assert _SPEC is not None and _SPEC.loader is not None
up = importlib.util.module_from_spec(_SPEC)
sys.modules["stack_up"] = up
_SPEC.loader.exec_module(up)

Regla = Callable[[tuple[str, ...], "str | None"], "up.Resultado | None"]


class FakeDocker(up.Docker):
    """Cada llamada se apunta como `("compose"|"docker", *args)` con su stdin."""

    def __init__(self, reglas: list[tuple[str, object]]) -> None:
        super().__init__()
        self.reglas = reglas
        self.llamadas: list[tuple[str, ...]] = []
        self.stdins: list[str | None] = []

    def _responder(self, argv: tuple[str, ...], stdin: str | None) -> up.Resultado:
        self.llamadas.append(argv)
        self.stdins.append(stdin)
        texto = " ".join(argv)
        for patron, respuesta in self.reglas:
            if re.search(patron, texto):
                return respuesta(argv, stdin) if callable(respuesta) else respuesta  # type: ignore[return-value]
        return up.Resultado(0)

    def compose(self, *args: str, stdin: str | None = None) -> up.Resultado:
        return self._responder(("compose", *args), stdin)

    def docker(self, *args: str, stdin: str | None = None) -> up.Resultado:
        return self._responder(("docker", *args), stdin)

    def visible(self, argv) -> int:  # noqa: ANN001
        self.llamadas.append(("visible", *[Path(a).name if "/" in a else a for a in argv]))
        self.stdins.append(None)
        texto = " ".join(self.llamadas[-1])
        for patron, respuesta in self.reglas:
            if re.search(patron, texto):
                return respuesta.code  # type: ignore[union-attr]
        return 0

    def ejecutado(self, patron: str) -> bool:
        return any(re.search(patron, " ".join(c)) for c in self.llamadas)


def _sin_pausa() -> None:
    return None


def _mounts(nombre: str) -> up.Resultado:
    return up.Resultado(0, json.dumps([{"Type": "volume", "Name": nombre, "Destination": "/data"}]))


_AOF_LISTO = up.Resultado(
    0, "aof_enabled:1\r\naof_rewrite_in_progress:0\r\naof_rewrite_scheduled:0\r\n"
)


# --- Redis -------------------------------------------------------------------------


def test_la_imagen_de_la_migracion_es_la_del_servicio_redis() -> None:
    compose = yaml.safe_load((_ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
    assert compose["services"]["redis"]["image"] == up.IMAGEN_REDIS


def test_redis_tiene_volumen_con_nombre_y_aof() -> None:
    compose = yaml.safe_load((_ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
    redis = compose["services"]["redis"]
    assert f"{up.VOLUMEN_REDIS}:/data" in redis["volumes"]
    assert redis["command"] == ["redis-server", "--appendonly", "yes"]
    assert up.VOLUMEN_REDIS in compose["volumes"]


def test_si_el_volumen_persistente_esta_marcado_no_se_toca_nada() -> None:
    io = FakeDocker([(r"volume inspect p_redis_data", up.Resultado(0))])
    assert "ya usa" in up.migrar_redis(io, "p", pausa=_sin_pausa)
    assert io.ejecutado(rf"p_redis_data:/v .* test -f /v/{re.escape(up.MARCA_REDIS)}")
    assert not io.ejecutado(r"volume create|volume rm|compose stop|/from:ro|touch")


def test_un_volumen_sin_marca_que_redis_ya_usa_se_marca_sin_copiar() -> None:
    """Lo creó compose, o una migración anterior a la marca: no hay de dónde copiar."""
    io = FakeDocker(
        [
            (r"volume inspect p_redis_data", up.Resultado(0)),
            (r"test -f /v/", up.Resultado(1)),
            (r"ps -a -q redis", up.Resultado(0, "abc123\n")),
            (r"inspect abc123", _mounts("p_redis_data")),
        ]
    )
    assert "ya usa" in up.migrar_redis(io, "p", pausa=_sin_pausa)
    assert io.ejecutado(rf"touch /v/{re.escape(up.MARCA_REDIS)}")
    assert not io.ejecutado(r"volume rm|compose stop|/from:ro")


def test_un_volumen_a_medias_se_borra_y_se_migra_de_nuevo() -> None:
    """Redis sigue en el anónimo y `redis_data` no tiene marca: migración interrumpida."""
    io = FakeDocker(
        [
            (r"volume inspect p_redis_data", up.Resultado(0)),
            (r"test -f /v/", up.Resultado(1)),
            (r"ps -a -q redis", up.Resultado(0, "abc123\n")),
            (r"inspect abc123", _mounts("anonimo0123456789")),
            (r"redis-cli PING", up.Resultado(0, "PONG\n")),
            (r"INFO persistence", _AOF_LISTO),
        ]
    )
    assert "copiado" in up.migrar_redis(io, "p", pausa=_sin_pausa)
    orden = [" ".join(c) for c in io.llamadas]
    borrar = next(i for i, c in enumerate(orden) if c == "docker volume rm p_redis_data")
    crear = next(i for i, c in enumerate(orden) if "volume create" in c)
    marcar = next(i for i, c in enumerate(orden) if "touch" in c)
    copiar = next(i for i, c in enumerate(orden) if "/from:ro" in c)
    assert borrar < crear < copiar < marcar


def test_sin_contenedor_previo_solo_se_crea_el_volumen() -> None:
    io = FakeDocker(
        [(r"volume inspect", up.Resultado(1)), (r"ps -a -q redis", up.Resultado(0, ""))]
    )
    assert "no había datos" in up.migrar_redis(io, "p", pausa=_sin_pausa)
    assert io.ejecutado(r"volume create .*com.docker.compose.project=p.* p_redis_data")
    assert not io.ejecutado(r"compose stop redis")


def test_la_migracion_copia_carga_sin_aof_y_activa_aof_en_caliente() -> None:
    io = FakeDocker(
        [
            (r"volume inspect", up.Resultado(1)),
            (r"ps -a -q redis", up.Resultado(0, "abc123\n")),
            (r"inspect abc123", _mounts("anonimo0123456789")),
            (r"redis-cli PING", up.Resultado(0, "PONG\n")),
            (r"INFO persistence", _AOF_LISTO),
        ]
    )
    mensaje = up.migrar_redis(io, "p", pausa=_sin_pausa)
    assert "copiado" in mensaje
    orden = [" ".join(c) for c in io.llamadas]

    def indice(patron: str) -> int:
        return next(i for i, c in enumerate(orden) if re.search(patron, c))

    # SAVE antes de parar, parar antes de copiar, copiar antes de cargar.
    assert indice(r"redis-cli SAVE") < indice(r"compose stop redis") < indice(r"/from:ro")
    # La carga es un Redis **sin** `--appendonly`: con él ignoraría el dump.rdb.
    carga = orden[indice(r"run -d --name p-redis-migracion")]
    assert "appendonly" not in carga
    assert indice(r"CONFIG SET appendonly yes") < indice(r"redis-cli SHUTDOWN")
    assert io.ejecutado(r"rm -f p-redis-migracion")
    # La marca va al final: solo una migración completa cuenta como hecha.
    assert indice(r"redis-cli SHUTDOWN") < indice(r"touch /v/")


def test_sin_dump_no_se_arranca_la_carga() -> None:
    io = FakeDocker(
        [
            (r"volume inspect", up.Resultado(1)),
            (r"ps -a -q redis", up.Resultado(0, "abc123\n")),
            (r"inspect abc123", _mounts("anonimo")),
            (r"/from:ro", up.Resultado(3)),
        ]
    )
    assert "se arranca vacío" in up.migrar_redis(io, "p", pausa=_sin_pausa)
    assert not io.ejecutado(r"CONFIG SET")
    assert io.ejecutado(r"touch /v/")


def test_si_la_copia_falla_se_aborta_y_se_borra_el_volumen_nuevo() -> None:
    io = FakeDocker(
        [
            (r"volume inspect", up.Resultado(1)),
            (r"ps -a -q redis", up.Resultado(0, "abc123\n")),
            (r"inspect abc123", _mounts("anonimo")),
            (r"/from:ro", up.Resultado(2, "", "cp: no space left on device")),
        ]
    )
    with pytest.raises(up.ErrorDeArranque, match="no se pudo copiar"):
        up.migrar_redis(io, "p", pausa=_sin_pausa)
    assert " ".join(io.llamadas[-1]) == "docker volume rm -f p_redis_data"
    assert not io.ejecutado(r"touch")


def test_si_el_aof_no_termina_se_aborta_y_se_limpia() -> None:
    io = FakeDocker(
        [
            (r"volume inspect", up.Resultado(1)),
            (r"ps -a -q redis", up.Resultado(0, "abc123\n")),
            (r"inspect abc123", _mounts("anonimo")),
            (r"redis-cli PING", up.Resultado(0, "PONG\n")),
            (r"INFO persistence", up.Resultado(0, "aof_enabled:1\naof_rewrite_in_progress:1\n")),
        ]
    )
    with pytest.raises(up.ErrorDeArranque, match="AOF"):
        up.migrar_redis(io, "p", pausa=_sin_pausa)
    # Se limpia el temporal y se borra el volumen a medias: la siguiente vuelta
    # vuelve a copiar del anónimo en vez de dar la migración por hecha.
    assert " ".join(io.llamadas[-2]).endswith("rm -f p-redis-migracion")
    assert " ".join(io.llamadas[-1]) == "docker volume rm -f p_redis_data"
    assert not io.ejecutado(r"touch")


# --- Postgres ----------------------------------------------------------------------


def test_contrasena_que_coincide_no_cambia_nada() -> None:
    io = FakeDocker([])
    assert "coincide" in up.alinear_postgres(io, "s3cr'et", pausa=_sin_pausa)
    assert not io.ejecutado(r"-f -")


def test_la_espera_va_por_tcp_y_la_prueba_por_la_red_de_compose() -> None:
    """El socket responde ya en el servidor de inicialización, y `127.0.0.1` es
    `trust` en el `pg_hba` de la imagen: ni uno ni otro sirven para la prueba."""
    io = FakeDocker([])
    up.alinear_postgres(io, "x", pausa=_sin_pausa)
    assert io.ejecutado(r"pg_isready -h 127\.0\.0\.1 -U reviews")
    prueba = next(" ".join(c) for c in io.llamadas if "select 1" in " ".join(c))
    assert "psql -h postgres " in prueba
    assert "127.0.0.1" not in prueba


def test_contrasena_rechazada_se_alinea_por_stdin_sin_argumentos() -> None:
    io = FakeDocker(
        [
            (
                r"psql -h postgres",
                up.Resultado(2, "", 'FATAL:  password authentication failed for user "reviews"'),
            )
        ]
    )
    assert "alineada" in up.alinear_postgres(io, "s3cr'et", pausa=_sin_pausa)
    # El secreto nunca está en la línea de órdenes: solo en stdin, con la comilla escapada.
    assert all("s3cr" not in " ".join(c) for c in io.llamadas)
    assert "ALTER ROLE reviews PASSWORD 's3cr''et';\n" in io.stdins


def test_otro_error_de_postgres_no_se_disfraza_de_contrasena() -> None:
    io = FakeDocker([(r"psql -h postgres", up.Resultado(2, "", "could not connect"))])
    with pytest.raises(up.ErrorDeArranque, match="rechaza"):
        up.alinear_postgres(io, "x", pausa=_sin_pausa)
    assert not io.ejecutado(r"-f -")


def test_postgres_que_no_arranca_falla_con_pista() -> None:
    io = FakeDocker([(r"pg_isready", up.Resultado(1))])
    with pytest.raises(up.ErrorDeArranque, match="logs postgres"):
        up.alinear_postgres(io, "x", pausa=_sin_pausa)


# --- reset -------------------------------------------------------------------------


def test_reset_conserva_la_configuracion_y_vacia_lo_demas() -> None:
    tablas = "\n".join(
        [
            "checkpoints",
            "checkpoint_blobs",
            "checkpoint_writes",
            "checkpoint_migrations",
            "panel_config",
            "panel_config_history",
        ]
    )
    io = FakeDocker(
        [
            (r"config --services", up.Resultado(0, "api\nworker\nweb\npostgres\nredis\n")),
            (r"pg_tables", up.Resultado(0, tablas)),
            (r"EVAL", up.Resultado(0, "42\n")),
        ]
    )
    hecho = up.reset(io, "p")
    assert io.ejecutado(r"compose stop api worker web$")
    orden = [" ".join(c) for c in io.llamadas]
    # La migración de Redis va antes de que compose cree `redis_data` vacío.
    migrar = next(i for i, c in enumerate(orden) if "volume inspect p_redis_data" in c)
    assert migrar < orden.index("compose up -d postgres redis")
    assert "TRUNCATE checkpoint_blobs, checkpoint_writes, checkpoints;\n" in io.stdins
    evaluar = next(c for c in io.llamadas if "EVAL" in c)
    assert set(evaluar[-2:]) == {"reviews:teams:channel", "reviews:teams:threads"}
    assert io.ejecutado(r"p_claude_artifacts:/v .* find /v -mindepth 1 -delete")
    assert io.ejecutado(r"p_claude_checkout:/v")
    assert not io.ejecutado(r"claude_session|gateway_token|volume rm|down")
    assert " ".join(io.llamadas[-1]) == "compose up -d"
    assert "Redis: 42 claves borradas" in hecho


def test_una_tabla_nueva_cae_en_el_reset_salvo_que_se_conserve() -> None:
    assert up.tablas_a_vaciar(["panel_config", "tabla_nueva"]) == ["tabla_nueva"]


def test_lo_que_conserva_el_reset_es_la_configuracion() -> None:
    import inspect

    from agent_review import config_store, migrations
    from agent_review.teams_bot import threads

    # Los nombres salen de quien los define: renombrar una clave o una tabla en
    # `src/` no la deja fuera del reset sin que este test lo note.
    assert set(config_store.TABLES) <= up.CONSERVAR_POSTGRES
    assert {threads.CHANNEL_KEY, threads.THREADS_KEY} == up.CONSERVAR_REDIS
    assert "claude_session" not in up.VACIAR_VOLUMENES
    ddl = inspect.getsource(migrations)
    for tabla in config_store.TABLES:
        assert f"CREATE TABLE IF NOT EXISTS {tabla} (" in ddl


def test_compose_sale_de_la_variable_del_makefile(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COMPOSE", "docker-compose")
    assert up.compose_de_entorno() == ["docker-compose"]
    monkeypatch.delenv("COMPOSE")
    assert up.compose_de_entorno() == ["docker", "compose"]
    makefile = (_ROOT / "Makefile").read_text(encoding="utf-8")
    prefijo = 'COMPOSE="$(COMPOSE)" $(UV) run --extra $(EXTRAS) python scripts/up.py'
    for orden in ("up", "reset"):
        assert f"{prefijo} {orden}" in makefile


def test_reset_sin_confirmacion_no_borra_nada(capsys: pytest.CaptureFixture[str]) -> None:
    io = FakeDocker([(r"config --format json", up.Resultado(0, json.dumps({"name": "p"})))])
    assert up._reset(io, entrada=lambda _prompt: "otra-cosa") == 1
    assert not io.ejecutado(r"stop|EVAL|TRUNCATE|find")
    assert "no se ha borrado nada" in capsys.readouterr().out


def test_make_down_nunca_borra_volumenes() -> None:
    makefile = (_ROOT / "Makefile").read_text(encoding="utf-8")
    receta = makefile.split("\ndown:", 1)[1].split("\n\n", 1)[0]
    assert " -v" not in receta and "--volumes" not in receta


# --- make up (AR17) ------------------------------------------------------------------

_SANOS = up.Resultado(
    0,
    "\n".join(
        json.dumps({"Service": n, "State": e, "Health": h})
        for n, e, h in (
            ("api", "running", "healthy"),
            ("worker", "running", "healthy"),
            ("nan-gateway-token", "exited", ""),
            ("nan-gateway-egress", "running", ""),
        )
    ),
)


def _check(valido: bool, detalle: str = "pista") -> up.Resultado:
    return up.Resultado(0 if valido else 1, json.dumps({"valid": valido, "detail": detalle}))


def _up(
    io: FakeDocker,
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[int, list[str]]:
    monkeypatch.setattr(up, "asegurar_plano", lambda: "Stack: prueba")
    monkeypatch.setattr(up, "copiar_postgres", lambda _io: "Postgres: prueba")
    monkeypatch.setattr(up, "_preparar", lambda io_: 0)
    monkeypatch.setattr(up, "esperar_salud", lambda io_: [])
    dicho: list[str] = []
    codigo = up.up(io, interactivo=False, decir=dicho.append)
    return codigo, dicho


def test_la_contrasena_de_postgres_sale_del_env_o_del_cifrado() -> None:
    vieja = {"POSTGRES_PASSWORD": "vieja"}
    cifrada = {"POSTGRES_PASSWORD": "cifrada"}
    assert up.password_de_postgres(vieja, cifrada) == "vieja"
    assert up.password_de_postgres({}, cifrada) == "cifrada"
    assert up.password_de_postgres({}, {}) == ""


def test_copia_el_volumen_antiguo_sin_borrarlo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    destino = tmp_path / "postgres"
    monkeypatch.setattr(up, "DIR_PG", destino)
    io = FakeDocker(
        [
            (r"test -f /to/PG_VERSION", up.Resultado(1)),
            (r"config --format json", up.Resultado(0, json.dumps({"name": "agente"}))),
            (r"volume inspect agente_pg_data", up.Resultado(0)),
            (r"test -f /from/PG_VERSION", up.Resultado(0)),
            (r"ps -q --filter volume=agente_pg_data", up.Resultado(0, "")),
            (r"cp -a /from", up.Resultado(0)),
        ]
    )
    assert up.copiar_postgres(io) == "Postgres: datos copiados de agente_pg_data a data/postgres"
    texto = " ".join(" ".join(c) for c in io.llamadas)
    assert "chown -R 70:70" in texto
    assert "ls -A /to" in texto
    assert not io.ejecutado(r"volume rm")
    orden = [" ".join(c) for c in io.llamadas]
    parar = next(i for i, c in enumerate(orden) if c == "compose stop postgres")
    copiar = next(i for i, c in enumerate(orden) if "cp -a /from" in c)
    assert parar < copiar


def test_no_copia_si_el_volumen_sigue_en_uso(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(up, "DIR_PG", tmp_path / "postgres")
    io = FakeDocker(
        [
            (r"test -f /to/PG_VERSION", up.Resultado(1)),
            (r"config --format json", up.Resultado(0, json.dumps({"name": "agente"}))),
            (r"volume inspect agente_pg_data", up.Resultado(0)),
            (r"test -f /from/PG_VERSION", up.Resultado(0)),
            (r"ps -q --filter volume=agente_pg_data", up.Resultado(0, "abc123\n")),
        ]
    )
    with pytest.raises(up.ErrorDeArranque, match="sigue montado"):
        up.copiar_postgres(io)
    assert not io.ejecutado(r"cp -a /from")


def test_no_copia_si_la_carpeta_ya_tiene_datos(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Se mira desde un contenedor: en el host la carpeta es del uid 70 y 0700."""
    destino = tmp_path / "postgres"
    destino.mkdir()
    destino.chmod(0o000)
    monkeypatch.setattr(up, "DIR_PG", destino)
    io = FakeDocker([(r"test -f /to/PG_VERSION", up.Resultado(0))])
    try:
        assert "ya tiene datos" in up.copiar_postgres(io)
    finally:
        destino.chmod(0o700)
    assert len(io.llamadas) == 1


def test_el_env_conserva_lo_que_lee_compose(tmp_path: Path) -> None:
    env = tmp_path / ".env"
    env.write_text(
        "# mío\nCOMPOSE_PROJECT_NAME=reviews-dev\nPANEL_PORT=9000\n"
        "POSTGRES_PASSWORD=vieja\nTWG_BBC_TOKEN=tok\n",
        encoding="utf-8",
    )
    up.asegurar_env(env, "vieja", movidas={"TWG_BBC_TOKEN"})
    assert env.read_text(encoding="utf-8") == (
        "# mío\nCOMPOSE_PROJECT_NAME=reviews-dev\nPANEL_PORT=9000\nPOSTGRES_PASSWORD=vieja\n"
    )
    up.asegurar_env(env, "vieja")
    assert up.leer_dotenv(env)["COMPOSE_PROJECT_NAME"] == "reviews-dev"


def test_make_up_levanta_el_escritorio_y_no_el_perfil(monkeypatch: pytest.MonkeyPatch) -> None:
    io = FakeDocker([])
    codigo, dicho = _up(io, monkeypatch)
    assert codigo == 0
    orden = [" ".join(c) for c in io.llamadas]

    def indice(patron: str) -> int:
        return next(i for i, c in enumerate(orden) if re.search(patron, c))

    assert indice("bootstrap-env.sh") < indice("apparmor-claude-runner.sh")
    assert indice("apparmor-claude-runner.sh") < indice(r"visible compose --profile stack build")
    assert indice(r"visible compose --profile stack build") < indice(r"visible compose up -d")
    assert not io.ejecutado("claude_session")
    assert not io.ejecutado(r"up --build")
    assert any("http://localhost:5174" in linea for linea in dicho)
    assert any("Arranque" in linea for linea in dicho)


def test_sin_dependencias_se_para(monkeypatch: pytest.MonkeyPatch) -> None:
    io = FakeDocker([(r"bootstrap-env.sh", up.Resultado(1))])
    with pytest.raises(up.ErrorDeArranque, match="dependencias"):
        _up(io, monkeypatch)
    assert not io.ejecutado(r"compose up|apparmor")


def test_con_el_cluster_no_se_pide_el_token() -> None:
    io = FakeDocker([(r"web python -m agent_review.engines destino", up.Resultado(0, "gateway\n"))])
    preguntas: list[str] = []
    linea = up.sesion_claude(
        io, interactivo=True, pedir=preguntas.append, decir=lambda _texto: None
    )
    assert preguntas == []
    assert "clúster" in linea
    assert not io.ejecutado("claude_session")


def test_token_que_no_vale_se_pide_se_prueba_y_se_escribe_por_stdin() -> None:
    def check(argv: tuple[str, ...], stdin: str | None) -> up.Resultado:
        return _check(stdin == "sk-bueno", "401 OAuth access token is invalid")

    io = FakeDocker(
        [
            (r"web python -m agent_review.engines destino", up.Resultado(0, "anthropic\n")),
            (r"claude_session check", check),
        ]
    )
    pendientes = ["sk-malo", "sk-bueno"]
    preguntas: list[str] = []
    dicho: list[str] = []

    def pedir(texto: str) -> str:
        preguntas.append(texto)
        return pendientes.pop(0)

    linea = up.sesion_claude(io, interactivo=True, pedir=pedir, decir=dicho.append)
    assert len(preguntas) == 2
    escrito = [stdin for c, stdin in zip(io.llamadas, io.stdins, strict=True) if "write" in c]
    assert escrito == ["sk-bueno"]
    assert all("sk-bueno" not in " ".join(c) for c in io.llamadas)
    assert not any("sk-bueno" in linea_dicha for linea_dicha in dicho)
    assert "token nuevo guardado" in linea


def test_sin_terminal_el_token_que_no_vale_solo_se_avisa() -> None:
    io = FakeDocker(
        [
            (r"web python -m agent_review.engines destino", up.Resultado(0, "anthropic\n")),
            (r"claude_session check", _check(False, "no hay token guardado")),
        ]
    )
    linea = up.sesion_claude(io, interactivo=False, pedir=lambda _t: "", decir=lambda _t: None)
    assert "Credenciales del escritorio" in linea
    assert not io.ejecutado("claude_session write")


def test_esperar_salud_ignora_los_de_una_vez_y_nombra_los_enfermos() -> None:
    assert up.esperar_salud(FakeDocker([(r"ps -a", _SANOS)]), intentos=1, pausa=_sin_pausa) == []
    enfermo = up.Resultado(
        0, json.dumps([{"Service": "web", "State": "running", "Health": "unhealthy"}])
    )
    assert up.esperar_salud(FakeDocker([(r"ps -a", enfermo)]), intentos=2, pausa=_sin_pausa) == [
        "web"
    ]


# --- sin sudo (051) ----------------------------------------------------------------


def test_make_up_crea_data_y_var_si_faltan(tmp_path: Path) -> None:
    up.comprobar_carpetas(tmp_path, uid=1000)
    assert (tmp_path / "data").is_dir()
    assert (tmp_path / "var").is_dir()


def test_make_up_para_si_docker_dejo_stack_env_como_carpeta(tmp_path: Path) -> None:
    (tmp_path / "data" / "stack.env").mkdir(parents=True)
    with pytest.raises(up.ErrorDeArranque, match="make permisos"):
        up.comprobar_carpetas(tmp_path, uid=1000)


def _de_root(monkeypatch: pytest.MonkeyPatch, *nombres: str) -> None:
    real = Path.stat

    def stat(self: Path, **kwargs: object):  # noqa: ANN202
        resultado = real(self, **kwargs)  # type: ignore[arg-type]
        if self.name not in nombres:
            return resultado
        campos = list(resultado)
        campos[4] = 0  # st_uid
        return type(resultado)(campos)

    monkeypatch.setattr(Path, "stat", stat)


def test_make_up_para_si_data_es_de_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "data").mkdir()
    _de_root(monkeypatch, "data")
    with pytest.raises(up.ErrorDeArranque, match=r"data es de root.*make permisos"):
        up.comprobar_carpetas(tmp_path, uid=1000)


def test_una_carpeta_stack_env_de_root_se_dice_una_vez(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "data" / "stack.env").mkdir(parents=True)
    _de_root(monkeypatch, "stack.env")
    with pytest.raises(up.ErrorDeArranque) as error:
        up.comprobar_carpetas(tmp_path, uid=1000)
    assert str(error.value).count("data/stack.env") == 1
    assert "carpeta vacía" in str(error.value)


def test_una_carpeta_stack_env_con_contenido_pide_borrarla(tmp_path: Path) -> None:
    """`make permisos` no la borra: repetirlo no arreglaría nada."""
    carpeta = tmp_path / "data" / "stack.env"
    carpeta.mkdir(parents=True)
    (carpeta / "algo").write_text("x", encoding="utf-8")
    with pytest.raises(up.ErrorDeArranque, match=r"con contenido.*rm -r data/stack.env"):
        up.comprobar_carpetas(tmp_path, uid=1000)


def test_permisos_devuelve_desde_un_contenedor_y_salta_postgres(tmp_path: Path) -> None:
    salida = "borrada:/r/data/stack.env\n/r/var/tooling\n/r/var/tooling/a.json\n"
    io = FakeDocker([(r"run --rm", up.Resultado(0, salida))])
    hecho = up.permisos(io, tmp_path)
    (orden,) = io.llamadas
    texto = " ".join(orden)
    dueno = tmp_path.stat()
    assert f"{tmp_path / 'var'}:/r/var" in texto
    assert f"{tmp_path / 'data'}:/r/data" in texto
    assert "-path /r/data/postgres -prune" in texto
    assert f"chown -h {dueno.st_uid}:{dueno.st_gid}" in texto
    # Solo una carpeta vacía: rmdir no borra nada con contenido.
    assert "rmdir /r/data/stack.env" in texto
    assert not re.search(r"(^|[;&|] *)rm ", orden[-1])
    assert hecho == [
        "data/stack.env: carpeta vacía de Docker, borrada",
        f"var/tooling: ahora es de {dueno.st_uid}:{dueno.st_gid}",
        f"var/tooling/a.json: ahora es de {dueno.st_uid}:{dueno.st_gid}",
    ]


def test_permisos_avisa_de_una_carpeta_stack_env_con_contenido(tmp_path: Path) -> None:
    io = FakeDocker([(r"run --rm", up.Resultado(0, "llena:/r/data/stack.env\n"))])
    (linea,) = up.permisos(io, tmp_path)
    assert linea.startswith("data/stack.env: es una carpeta con contenido y no se borra")
    assert "rm -r" in linea


def test_permisos_crea_las_carpetas_antes_de_montarlas(tmp_path: Path) -> None:
    """Si faltaran, Docker las crearía como root al montarlas."""
    up.permisos(FakeDocker([]), tmp_path)
    assert (tmp_path / "var").is_dir()
    assert (tmp_path / "data").is_dir()


def test_el_makefile_tiene_permisos() -> None:
    texto = (_ROOT / "Makefile").read_text(encoding="utf-8")
    assert "python scripts/up.py permisos" in texto


# --- Lo que `stack-status` monta del home (089) --------------------------------


def test_make_up_crea_vacios_los_ficheros_de_git_que_faltan(tmp_path: Path) -> None:
    up.asegurar_ficheros_git(tmp_path)
    conocidos = tmp_path / ".ssh" / "known_hosts"
    assert (tmp_path / ".gitconfig").read_bytes() == b""
    assert conocidos.read_bytes() == b""
    assert conocidos.stat().st_mode & 0o077 == 0
    assert conocidos.parent.stat().st_mode & 0o077 == 0


def test_make_up_no_toca_los_ficheros_de_git_que_ya_estan(tmp_path: Path) -> None:
    (tmp_path / ".gitconfig").write_text("[user]\n", encoding="utf-8")
    up.asegurar_ficheros_git(tmp_path)
    assert (tmp_path / ".gitconfig").read_text(encoding="utf-8") == "[user]\n"


def test_make_up_para_si_gitconfig_es_una_carpeta(tmp_path: Path) -> None:
    (tmp_path / ".gitconfig").mkdir()
    with pytest.raises(up.ErrorDeArranque, match="es una carpeta"):
        up.asegurar_ficheros_git(tmp_path)
