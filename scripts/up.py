#!/usr/bin/env python3
"""Arranque y mantenimiento del stack local (037).

Subcomandos:

- ``up``: lo que hace ``make up`` (050). Dependencias, ``.env`` con solo la
  contraseña de Postgres, fichero del perfil ``stack``, AppArmor, copia de
  ``pg_data`` si hace falta, Redis y Postgres, build de las imágenes y
  ``docker compose up -d`` del plano de control (escritorio, ``web``, datos).
  El resto se arranca desde el escritorio.
- ``preparar``: lo que hay que hacer antes de ``docker compose up`` para no perder
  estado. Migra Redis de su volumen anónimo a ``redis_data`` con AOF (D9) y alinea
  la contraseña de Postgres con ``.env`` sin borrar ``data/postgres`` (D10).
- ``reset``: borra las reviews y conserva la configuración (D11, spec §4.5).
- ``permisos``: devuelve al dueño del repo lo que es de root en ``var/`` y
  ``data/``, salvo ``data/postgres`` (051 D7).
- ``credenciales``: genera los secretos internos que faltan (D5) y prueba los de
  terceros (D4). Con terminal pide los que fallan, los prueba y los guarda cifrados
  en ``secrets/dev.env``; sin terminal los lista y sale con 1 (D6).

Toda orden de Docker pasa por :class:`Docker`, para probar la lógica con un doble.
Ningún secreto viaja como argumento: la contraseña de Postgres va por stdin.
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import secrets
import shlex
import subprocess
import sys
import time
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from agent_review import config_store
from agent_review.settings import is_missing, secret_declarations
from agent_review.stack_file import NAMES, decrypt_sops, ensure_file, format_line, read_file
from agent_review.teams_bot.threads import CHANNEL_KEY, THREADS_KEY

sys.path.insert(0, str(Path(__file__).resolve().parent))
import credenciales  # noqa: E402
import env as entorno  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]

# Misma imagen que el servicio `redis` de docker-compose.yml (un test lo comprueba).
IMAGEN_REDIS = "redis:7-alpine"
IMAGEN_PG = "postgres:16-alpine"
VOLUMEN_REDIS = "redis_data"
VOLUMEN_PG = "pg_data"
DIR_PG = ROOT / "data" / "postgres"
FICHERO_STACK = ROOT / "data" / "stack.env"
# Se escribe en `redis_data` cuando la migración termina. Sin ella, el volumen
# puede ser el resto de una migración interrumpida (D9).
MARCA_REDIS = ".migrado-037"
USUARIO_PG = "reviews"
BASE_PG = "reviews"
# Nombre del servicio en la red de compose. Desde dentro del contenedor, `-h
# postgres` llega por la IP de la red, a la que `pg_hba` pide contraseña;
# `127.0.0.1` y el socket entran sin ella (`trust`).
HOST_PG = "postgres"
# Default de compose (`${POSTGRES_PASSWORD:-reviews}`) cuando `.env` no la trae.
PASSWORD_PG_POR_DEFECTO = "reviews"

# Lo que `make reset` conserva (spec §4.5). Todo lo demás se borra: una tabla o una
# clave nueva cae en el reset salvo que se añada aquí. Los nombres salen de quien
# los define; `checkpoint_migrations` es de LangGraph (versión del esquema del
# checkpointer: sin ella, el arranque volvería a migrar sobre tablas que existen).
CONSERVAR_POSTGRES = frozenset({*config_store.TABLES, "checkpoint_migrations"})
CONSERVAR_REDIS = frozenset({CHANNEL_KEY, THREADS_KEY})
VACIAR_VOLUMENES = ("claude_artifacts", "claude_checkout")
# Servicios que el reset no para: son los que guardan lo que hay que borrar.
ALMACENES = frozenset({"postgres", "redis"})

# Borra en un solo paso todas las claves menos las de ARGV. SCAN dentro de Lua es
# válido en Redis 7 (replicación por efectos).
_LUA_RESET = """
local keep = {}
for _, k in ipairs(ARGV) do keep[k] = true end
local n = 0
local cursor = '0'
repeat
  local r = redis.call('SCAN', cursor, 'COUNT', 1000)
  cursor = r[1]
  for _, k in ipairs(r[2]) do
    if not keep[k] then
      redis.call('DEL', k)
      n = n + 1
    end
  end
until cursor == '0'
return n
"""


@dataclass(frozen=True)
class Resultado:
    code: int
    stdout: str = ""
    stderr: str = ""


class Docker:
    """Órdenes reales de Docker y Compose. Los tests lo sustituyen."""

    def __init__(self, compose: Sequence[str] = ("docker", "compose")) -> None:
        self._compose = list(compose)

    def compose(self, *args: str, stdin: str | None = None) -> Resultado:
        return self._run([*self._compose, *args], stdin)

    def docker(self, *args: str, stdin: str | None = None) -> Resultado:
        return self._run(["docker", *args], stdin)

    def visible(self, argv: Sequence[str]) -> int:
        """Orden con la salida y la entrada de la terminal (build, AppArmor)."""
        argv = list(argv)
        if argv and argv[0] == "compose":
            argv = [*self._compose, *argv[1:]]
        return subprocess.run(argv, check=False, cwd=ROOT).returncode

    @staticmethod
    def _run(argv: list[str], stdin: str | None) -> Resultado:
        proc = subprocess.run(
            argv, input=stdin, capture_output=True, text=True, check=False, cwd=ROOT
        )
        return Resultado(proc.returncode, proc.stdout, proc.stderr)


def compose_de_entorno() -> list[str]:
    """La orden de Compose que pasa el `Makefile` (`COMPOSE`), o `docker compose`."""
    return shlex.split(os.environ.get("COMPOSE") or "docker compose")


class ErrorDeArranque(RuntimeError):
    """Un paso que no se puede saltar falló. El mensaje ya es para una persona."""


# --- utilidades ----------------------------------------------------------------


def proyecto(io: Docker) -> str:
    res = io.compose("config", "--format", "json")
    if res.code != 0:
        raise ErrorDeArranque(f"docker compose config falló: {res.stderr.strip()[:200]}")
    nombre = json.loads(res.stdout).get("name")
    if not isinstance(nombre, str) or not nombre:
        raise ErrorDeArranque("docker compose config no devuelve el nombre del proyecto")
    return nombre


def servicios(io: Docker) -> list[str]:
    res = io.compose("config", "--services")
    if res.code != 0:
        raise ErrorDeArranque(f"docker compose config falló: {res.stderr.strip()[:200]}")
    return [linea.strip() for linea in res.stdout.splitlines() if linea.strip()]


def _volumen_existe(io: Docker, nombre: str) -> bool:
    return io.docker("volume", "inspect", nombre).code == 0


def _contenedor(io: Docker, servicio: str) -> str | None:
    res = io.compose("ps", "-a", "-q", servicio)
    ident = res.stdout.strip().splitlines()
    return ident[0] if res.code == 0 and ident else None


def _volumen_de_datos(io: Docker, contenedor: str) -> str | None:
    """Nombre del volumen montado en `/data` del contenedor, si es un volumen."""
    res = io.docker("inspect", contenedor, "--format", "{{json .Mounts}}")
    if res.code != 0:
        return None
    for montaje in json.loads(res.stdout or "[]"):
        if montaje.get("Destination") == "/data" and montaje.get("Type") == "volume":
            nombre = montaje.get("Name")
            return nombre if isinstance(nombre, str) else None
    return None


def _esperar(condicion: Callable[[], bool], *, intentos: int, pausa: Callable[[], None]) -> bool:
    for _ in range(intentos):
        if condicion():
            return True
        pausa()
    return False


def asegurar_env(path: Path, password: str, *, movidas: Collection[str] = ()) -> None:
    """Fija `POSTGRES_PASSWORD` y quita de `.env` las claves de `movidas`.

    `movidas` son las que ya guarda `data/stack.env`: así un secreto no queda en
    dos sitios. Todo lo demás se conserva tal cual, con sus comentarios: Compose
    lee de `.env` claves como `COMPOSE_PROJECT_NAME` o `PANEL_PORT`, y perder la
    primera cambiaría el proyecto y con él los volúmenes con nombre.
    """
    if not password:
        password = secrets.token_urlsafe(24)
    if path.is_file():
        lineas = path.read_text(encoding="utf-8").splitlines()
    else:
        lineas = [
            "# Lo que necesita el plano de control (Postgres y lo que lea Compose).",
            "# Las credenciales están en data/stack.env: Despliegue → Arranque.",
        ]
    salida: list[str] = []
    puesta = False
    for linea in lineas:
        limpia = linea.strip()
        if limpia and not limpia.startswith("#") and "=" in limpia:
            clave = limpia.split("=", 1)[0].strip()
            if clave == "POSTGRES_PASSWORD":
                if not puesta:
                    salida.append(format_line(clave, password))
                    puesta = True
                continue
            if clave in movidas:
                continue
        salida.append(linea)
    if not puesta:
        salida.append(format_line("POSTGRES_PASSWORD", password))
    path.write_text("\n".join(salida) + "\n", encoding="utf-8")
    path.chmod(0o600)


def password_de_postgres(actual: Mapping[str, str], cifrado: Mapping[str, str]) -> str:
    """La contraseña que ya había: primero `.env`, si no el inventario cifrado."""
    return actual.get("POSTGRES_PASSWORD", "") or cifrado.get("POSTGRES_PASSWORD", "")


def comprobar_carpetas(raiz: Path = ROOT, *, uid: int | None = None) -> None:
    """Crea `data/` y `var/` si faltan y para si Docker las dejó de root (051 D4).

    Pasa si alguien las borra y ejecuta `docker compose up` sin `make up`: Docker
    crea el punto de montaje como root. Lo de dentro de `var/` no se mira: ahí
    escriben como root los servicios del perfil `stack`.
    """
    yo = os.getuid() if uid is None else uid
    for nombre in ("data", "var"):
        (raiz / nombre).mkdir(exist_ok=True)
    if yo == 0:
        return
    problemas: list[str] = []
    stack = raiz / "data" / "stack.env"
    rutas = [raiz / "data", raiz / "var"]
    llena = False
    if stack.is_dir():
        llena = not _carpeta_vacia(stack)
        problemas.append(
            "data/stack.env es una carpeta con contenido"
            if llena
            else "data/stack.env es una carpeta vacía (la creó Docker)"
        )
    else:
        rutas.append(stack)
    for ruta in rutas:
        if ruta.exists() and ruta.stat().st_uid == 0:
            problemas.append(f"{ruta.relative_to(raiz)} es de root")
    if not problemas:
        return
    if llena:
        # `make permisos` solo borra la carpeta si está vacía: no tira nada que
        # alguien haya puesto ahí.
        consejo = (
            "`make permisos` te la devuelve si es de root; revisa qué tiene, bórrala"
            " con `rm -r data/stack.env` y repite `make up`"
        )
    else:
        consejo = "Arréglalo con `make permisos` y repite `make up`"
    raise ErrorDeArranque("; ".join(problemas) + ". " + consejo)


def _carpeta_vacia(ruta: Path) -> bool:
    """Si no se puede listar, no se sabe: se trata como llena."""
    try:
        return next(ruta.iterdir(), None) is None
    except OSError:
        return False


def asegurar_ficheros_git(casa: Path) -> None:
    """Crea vacíos `~/.gitconfig` y `~/.ssh/known_hosts` si faltan (089).

    `stack-status` los monta y Compose se para si no están. Vacíos no cambian
    nada: hacer oficial y subir la rama dicen qué falta.
    """
    for ruta, modo in ((casa / ".gitconfig", 0o644), (casa / ".ssh" / "known_hosts", 0o600)):
        if ruta.is_dir():
            raise ErrorDeArranque(
                f"{ruta} es una carpeta y tiene que ser un fichero. Si está vacía, la creó"
                " Docker y es de root: bórrala como administrador y repite `make up`"
            )
        if not ruta.exists():
            ruta.parent.mkdir(mode=0o700, exist_ok=True)
            ruta.touch(mode=modo)


def asegurar_plano() -> str:
    """`.env` mínimo y, si falta, `data/stack.env` a partir de lo cifrado o del `.env` viejo."""
    comprobar_carpetas()
    asegurar_ficheros_git(Path.home())
    actual = leer_dotenv(ROOT / ".env")
    cifrado = decrypt_sops(ROOT / "secrets" / "dev.env") or {}
    imported = {**cifrado, **{k: v for k, v in actual.items() if k != "POSTGRES_PASSWORD"}}
    frase = ensure_file(FICHERO_STACK, imported or None)
    en_stack = read_file(FICHERO_STACK)
    movidas = {nombre for nombre in NAMES if not is_missing(en_stack.get(nombre, ""))}
    asegurar_env(ROOT / ".env", password_de_postgres(actual, cifrado), movidas=movidas)
    return frase


def _carpeta_pg_con_datos(io: Docker, destino: str) -> bool:
    """Se mira desde un contenedor: la imagen deja `data/postgres` en 0700 y del
    uid 70, y el usuario del host no puede ni hacer `stat` dentro."""
    return (
        io.docker(
            "run", "--rm", "-v", f"{destino}:/to:ro", IMAGEN_PG, "test", "-f", "/to/PG_VERSION"
        ).code
        == 0
    )


def copiar_postgres(io: Docker) -> str:
    """Si `data/postgres` está vacío y queda el volumen `pg_data`, copia sin borrarlo.

    Antes para `postgres`: copiar ficheros de un clúster en marcha puede dejar
    páginas y WAL desfasados. Si otro contenedor sigue usando el volumen, no copia.
    """
    DIR_PG.mkdir(parents=True, exist_ok=True)
    destino = str(DIR_PG.resolve())
    if _carpeta_pg_con_datos(io, destino):
        return "Postgres: la carpeta del host ya tiene datos"
    nombre_proyecto = proyecto(io)
    volumen = f"{nombre_proyecto}_{VOLUMEN_PG}"
    if not _volumen_existe(io, volumen):
        return "Postgres: no había un volumen antiguo que copiar"
    tiene = io.docker(
        "run",
        "--rm",
        "-v",
        f"{volumen}:/from:ro",
        IMAGEN_PG,
        "test",
        "-f",
        "/from/PG_VERSION",
    )
    if tiene.code != 0:
        return "Postgres: el volumen antiguo no tiene datos"
    if io.compose("stop", "postgres").code != 0:
        raise ErrorDeArranque("no se pudo parar postgres antes de copiar sus datos")
    en_uso = io.docker("ps", "-q", "--filter", f"volume={volumen}")
    if en_uso.code != 0 or en_uso.stdout.strip():
        raise ErrorDeArranque(
            f"{volumen} sigue montado en un contenedor en marcha; páralo y repite `make up`"
        )
    copia = io.docker(
        "run",
        "--rm",
        "-v",
        f"{volumen}:/from:ro",
        "-v",
        f"{destino}:/to",
        IMAGEN_PG,
        "sh",
        "-c",
        # Nunca sobre una carpeta con algo: sería mezclar dos clústeres.
        '[ -z "$(ls -A /to)" ] || { echo "data/postgres no está vacío" >&2; exit 3; }; '
        "cp -a /from/. /to/ && chown -R 70:70 /to",
    )
    if copia.code != 0:
        raise ErrorDeArranque(
            f"no se pudo copiar Postgres de {volumen}: {copia.stderr.strip()[:200]}"
        )
    return f"Postgres: datos copiados de {volumen} a data/postgres"


def leer_dotenv(path: Path) -> dict[str, str]:
    return read_file(path)


# --- Redis (D9) -------------------------------------------------------------------


def migrar_redis(
    io: Docker, nombre_proyecto: str, *, pausa: Callable[[], None] = lambda: time.sleep(1)
) -> str:
    """Pasa el estado de Redis del volumen anónimo a `redis_data` con AOF.

    Arrancar Redis 7 con `appendonly yes` sobre un volumen que solo tiene
    `dump.rdb` crea un AOF vacío e **ignora** el RDB (comprobado el 2026-12-03).
    Por eso la copia se carga primero sin AOF y el AOF se activa en caliente con
    `CONFIG SET`, que lo escribe a partir de lo ya cargado.

    La migración está hecha cuando `redis_data` tiene :data:`MARCA_REDIS`, no
    cuando el volumen existe. Si falla a medias, el volumen se borra para que la
    siguiente vuelta lo intente de nuevo desde el volumen anónimo, que no se toca.
    """
    nuevo = f"{nombre_proyecto}_{VOLUMEN_REDIS}"
    contenedor = _contenedor(io, "redis")
    viejo = _volumen_de_datos(io, contenedor) if contenedor else None
    if _volumen_existe(io, nuevo):
        if _en_volumen(io, nuevo, "test", "-f", f"/v/{MARCA_REDIS}").code == 0:
            return "Redis: ya usa el volumen persistente"
        if viejo is None or viejo == nuevo:
            # Redis ya arranca sobre él: lo creó compose, o una migración anterior
            # a la marca. No hay otro sitio del que copiar.
            _marcar_redis(io, nuevo)
            return "Redis: ya usa el volumen persistente"
        # Redis sigue en el anónimo: es el resto de una migración interrumpida.
        borrado = io.docker("volume", "rm", nuevo)
        if borrado.code != 0:
            raise ErrorDeArranque(
                f"{nuevo} quedó a medias y no se pudo borrar: {borrado.stderr.strip()[:200]}"
            )
    creado = io.docker(
        "volume",
        "create",
        "--label",
        f"com.docker.compose.project={nombre_proyecto}",
        "--label",
        f"com.docker.compose.volume={VOLUMEN_REDIS}",
        nuevo,
    )
    if creado.code != 0:
        raise ErrorDeArranque(f"no se pudo crear {nuevo}: {creado.stderr.strip()[:200]}")
    if viejo is None or viejo == nuevo:
        _marcar_redis(io, nuevo)
        return "Redis: volumen persistente creado (no había datos que copiar)"
    try:
        mensaje = _copiar_redis(io, nombre_proyecto, viejo, nuevo, pausa=pausa)
        _marcar_redis(io, nuevo)
    except BaseException:
        io.docker("volume", "rm", "-f", nuevo)
        raise
    return mensaje


def _en_volumen(io: Docker, volumen: str, *orden: str) -> Resultado:
    """Una orden en un contenedor de usar y tirar con `volumen` en `/v`."""
    return io.docker("run", "--rm", "-v", f"{volumen}:/v", IMAGEN_REDIS, *orden)


def _marcar_redis(io: Docker, volumen: str) -> None:
    marca = _en_volumen(io, volumen, "touch", f"/v/{MARCA_REDIS}")
    if marca.code != 0:
        raise ErrorDeArranque(f"no se pudo marcar {volumen}: {marca.stderr.strip()[:200]}")


# Códigos de la copia: el 3 es «no había dump.rdb», que no es un error.
_SIN_DUMP = 3


def _copiar_redis(
    io: Docker, nombre_proyecto: str, viejo: str, nuevo: str, *, pausa: Callable[[], None]
) -> str:
    # Lo último que haya en memoria, al disco antes de copiar.
    io.compose("exec", "-T", "redis", "redis-cli", "SAVE")
    io.compose("stop", "redis")
    copia = io.docker(
        "run",
        "--rm",
        "-v",
        f"{viejo}:/from:ro",
        "-v",
        f"{nuevo}:/to",
        IMAGEN_REDIS,
        "sh",
        "-c",
        f"cp -a /from/. /to/ || exit 2; test -f /to/dump.rdb || exit {_SIN_DUMP}",
    )
    if copia.code == _SIN_DUMP:
        return "Redis: no había dump.rdb que copiar; se arranca vacío"
    if copia.code != 0:
        raise ErrorDeArranque(
            f"no se pudo copiar el estado de Redis de {viejo[:12]}…: {copia.stderr.strip()[:200]}"
        )
    temporal = f"{nombre_proyecto}-redis-migracion"
    io.docker("rm", "-f", temporal)
    arrancado = io.docker("run", "-d", "--name", temporal, "-v", f"{nuevo}:/data", IMAGEN_REDIS)
    if arrancado.code != 0:
        raise ErrorDeArranque(f"no se pudo arrancar Redis para migrar: {arrancado.stderr[:200]}")
    try:

        def responde() -> bool:
            return io.docker("exec", temporal, "redis-cli", "PING").stdout.strip() == "PONG"

        if not _esperar(responde, intentos=30, pausa=pausa):
            raise ErrorDeArranque("Redis de migración no responde")
        io.docker("exec", temporal, "redis-cli", "CONFIG", "SET", "appendonly", "yes")

        def aof_listo() -> bool:
            info = io.docker("exec", temporal, "redis-cli", "INFO", "persistence").stdout
            campos = dict(
                linea.strip().split(":", 1) for linea in info.splitlines() if ":" in linea
            )
            return (
                campos.get("aof_enabled") == "1"
                and campos.get("aof_rewrite_in_progress") == "0"
                and campos.get("aof_rewrite_scheduled") in (None, "0")
            )

        if not _esperar(aof_listo, intentos=60, pausa=pausa):
            raise ErrorDeArranque("Redis de migración no terminó de escribir el AOF")
        io.docker("exec", temporal, "redis-cli", "SHUTDOWN")
    finally:
        io.docker("rm", "-f", temporal)
    return f"Redis: estado copiado de {viejo[:12]}… a {nuevo} con AOF"


# --- Postgres (D10) ---------------------------------------------------------------


def _sql_literal(valor: str) -> str:
    return "'" + valor.replace("'", "''") + "'"


def alinear_postgres(
    io: Docker, password: str, *, pausa: Callable[[], None] = lambda: time.sleep(1)
) -> str:
    """Si `pg_data` ya existe con otra contraseña, la cambia por la del entorno.

    La espera va por TCP (`-h 127.0.0.1`): en el primer arranque la imagen levanta
    antes un servidor de inicialización que solo escucha en el socket, y
    `pg_isready` por el socket lo daría por listo. La prueba de la contraseña va
    por la IP de la red de compose (:data:`HOST_PG`), la única entrada a la que
    `pg_hba` pide contraseña. El `ALTER ROLE` va por el socket local, en el que
    la imagen confía. La contraseña llega a `psql` por stdin, nunca como argumento.
    """
    io.compose("up", "-d", "postgres")

    def listo() -> bool:
        return (
            io.compose(
                "exec", "-T", "postgres", "pg_isready", "-h", "127.0.0.1", "-U", USUARIO_PG
            ).code
            == 0
        )

    if not _esperar(listo, intentos=60, pausa=pausa):
        raise ErrorDeArranque("Postgres no arranca: mira `docker compose logs postgres`")
    prueba = io.compose(
        "exec",
        "-T",
        "postgres",
        "sh",
        "-c",
        f"read -r PGPASSWORD; export PGPASSWORD; psql -h {HOST_PG} -U {USUARIO_PG} "
        f"-d {BASE_PG} -Atc 'select 1'",
        stdin=password + "\n",
    )
    if prueba.code == 0:
        return "Postgres: la contraseña coincide"
    if "password authentication failed" not in prueba.stderr:
        raise ErrorDeArranque(f"Postgres rechaza la conexión: {prueba.stderr.strip()[:200]}")
    cambio = io.compose(
        "exec",
        "-T",
        "postgres",
        "psql",
        "-v",
        "ON_ERROR_STOP=1",
        "-U",
        USUARIO_PG,
        "-d",
        BASE_PG,
        "-f",
        "-",
        stdin=f"ALTER ROLE {USUARIO_PG} PASSWORD {_sql_literal(password)};\n",
    )
    if cambio.code != 0:
        raise ErrorDeArranque(f"no se pudo alinear la contraseña: {cambio.stderr.strip()[:200]}")
    return "Postgres: contraseña alineada con .env (los datos no se han tocado)"


# --- reset (D11) ------------------------------------------------------------------


def tablas_a_vaciar(tablas: Sequence[str]) -> list[str]:
    return sorted(t for t in tablas if t not in CONSERVAR_POSTGRES)


def reset(io: Docker, nombre_proyecto: str) -> list[str]:
    """Borra las reviews y conserva la configuración. Devuelve lo hecho."""
    hecho: list[str] = []
    aplicacion = [s for s in servicios(io) if s not in ALMACENES]
    if aplicacion:
        io.compose("stop", *aplicacion)
    # Antes de que compose cree `redis_data` vacío: si no, el estado que sigue en
    # el volumen anónimo (y el canal de Teams que el reset conserva) se pierde.
    hecho.append(migrar_redis(io, nombre_proyecto))
    io.compose("up", "-d", *sorted(ALMACENES))

    res = io.compose(
        "exec",
        "-T",
        "postgres",
        "psql",
        "-U",
        USUARIO_PG,
        "-d",
        BASE_PG,
        "-Atc",
        "select tablename from pg_tables where schemaname = 'public'",
    )
    if res.code != 0:
        raise ErrorDeArranque(f"no se pudieron listar las tablas: {res.stderr.strip()[:200]}")
    vaciar = tablas_a_vaciar(res.stdout.split())
    if vaciar:
        trunc = io.compose(
            "exec",
            "-T",
            "postgres",
            "psql",
            "-v",
            "ON_ERROR_STOP=1",
            "-U",
            USUARIO_PG,
            "-d",
            BASE_PG,
            "-f",
            "-",
            stdin=f"TRUNCATE {', '.join(vaciar)};\n",
        )
        if trunc.code != 0:
            raise ErrorDeArranque(f"no se pudo vaciar Postgres: {trunc.stderr.strip()[:200]}")
    hecho.append(f"Postgres: vaciadas {', '.join(vaciar) or 'ninguna tabla'}")

    borradas = io.compose(
        "exec", "-T", "redis", "redis-cli", "EVAL", _LUA_RESET, "0", *sorted(CONSERVAR_REDIS)
    )
    if borradas.code != 0:
        raise ErrorDeArranque(f"no se pudo vaciar Redis: {borradas.stderr.strip()[:200]}")
    hecho.append(f"Redis: {borradas.stdout.strip() or '0'} claves borradas")

    for volumen in VACIAR_VOLUMENES:
        nombre = f"{nombre_proyecto}_{volumen}"
        if not _volumen_existe(io, nombre):
            continue
        io.docker(
            "run",
            "--rm",
            "-v",
            f"{nombre}:/v",
            IMAGEN_REDIS,
            "find",
            "/v",
            "-mindepth",
            "1",
            "-delete",
        )
        hecho.append(f"{volumen}: vaciado")

    io.compose("up", "-d")
    return hecho


# --- permisos (051 D7) -------------------------------------------------------------


def permisos(io: Docker, raiz: Path = ROOT) -> list[str]:
    """Devuelve al dueño de `raiz` lo que es de root en `var/` y `data/`.

    Desde un contenedor, nunca con `rm` ni `chown` desde el host (D5).
    `data/postgres` se salta: tiene que seguir siendo del uid 70 de la imagen. Una
    carpeta vacía en lugar de `data/stack.env` (la crea Docker si falta el
    fichero) se borra; una con contenido se devuelve y se avisa, sin borrarla.
    Devuelve una línea por cambio o aviso.
    """
    dueno = raiz.stat()
    if dueno.st_uid == 0:
        raise ErrorDeArranque("la carpeta del repo es de root: no hay a quién devolver nada")
    carpetas = ("var", "data")
    for nombre in carpetas:
        (raiz / nombre).mkdir(exist_ok=True)
    montajes: list[str] = []
    for nombre in carpetas:
        montajes += ["-v", f"{(raiz / nombre).resolve()}:/r/{nombre}"]
    res = io.docker(
        "run",
        "--rm",
        "--network",
        "none",
        *montajes,
        IMAGEN_REDIS,
        "sh",
        "-c",
        "if [ -d /r/data/stack.env ]; then "
        "if rmdir /r/data/stack.env 2>/dev/null; then echo borrada:/r/data/stack.env; "
        "else echo llena:/r/data/stack.env; fi; fi; "
        "find /r/var /r/data -path /r/data/postgres -prune -o -user 0 -print "
        f"-exec chown -h {dueno.st_uid}:{dueno.st_gid} {{}} +",
    )
    if res.code != 0:
        raise ErrorDeArranque(f"no se pudieron devolver los permisos: {res.stderr.strip()[:200]}")
    hecho: list[str] = []
    for linea in res.stdout.splitlines():
        linea = linea.strip()
        if linea.startswith("borrada:/r/"):
            hecho.append(f"{linea.removeprefix('borrada:/r/')}: carpeta vacía de Docker, borrada")
        elif linea.startswith("llena:/r/"):
            hecho.append(
                f"{linea.removeprefix('llena:/r/')}: es una carpeta con contenido y no se"
                " borra; revisa qué tiene y bórrala con `rm -r` antes de `make up`"
            )
        elif linea.startswith("/r/"):
            hecho.append(f"{linea.removeprefix('/r/')}: ahora es de {dueno.st_uid}:{dueno.st_gid}")
    return hecho


def _permisos(io: Docker) -> int:
    hecho = permisos(io)
    for linea in hecho:
        print(linea)
    if not hecho:
        print("Nada que devolver: var/ y data/ no tienen nada de root (salvo data/postgres).")
    return 0


# --- credenciales (D4–D6) ------------------------------------------------------------


def internos_a_generar(valores: Mapping[str, str]) -> list[str]:
    """Secretos `interno` que faltan y se pueden inventar (D5).

    No entran los `plain` (una URL o el nombre de una cola no se inventan) ni los
    `inventory_only`: `CLAUDE_GATEWAY_TOKEN` vacío significa «usa el fichero del
    volumen», y rellenarlo lo cambiaría.
    """
    declaraciones = secret_declarations()
    nombres: list[str] = []
    for nombre, origen in entorno.origenes().items():
        if origen != "interno":
            continue
        declaracion = declaraciones.get(nombre)
        if declaracion is not None and (
            declaracion.inventory_only or declaracion.expect == "plain"
        ):
            continue
        if is_missing(valores.get(nombre, "")):
            nombres.append(nombre)
    return sorted(nombres)


def generar_internos(
    valores: Mapping[str, str], *, generar: Callable[[], str] | None = None
) -> dict[str, str]:
    """Valores nuevos para los internos que faltan. `DATABASE_URL` sigue a Postgres."""
    nuevo = generar or (lambda: secrets.token_urlsafe(32))
    cambios = {nombre: nuevo() for nombre in internos_a_generar(valores)}
    if "POSTGRES_PASSWORD" in cambios and valores.get("DATABASE_URL"):
        cambios["DATABASE_URL"] = _con_password(
            valores["DATABASE_URL"], cambios["POSTGRES_PASSWORD"]
        )
    return cambios


def _con_password(url: str, password: str) -> str:
    partes = urlsplit(url)
    if not partes.username or not partes.hostname:
        return url
    host = partes.hostname + (f":{partes.port}" if partes.port else "")
    return urlunsplit(partes._replace(netloc=f"{partes.username}:{password}@{host}"))


@dataclass
class Revision:
    """Lo que salió de probar las credenciales de terceros."""

    cambios: dict[str, str] = field(default_factory=dict)
    saltadas: list[credenciales.Prueba] = field(default_factory=list)
    avisos: list[credenciales.Prueba] = field(default_factory=list)
    bloqueantes: list[credenciales.Prueba] = field(default_factory=list)


def revisar_terceros(
    valores: Mapping[str, str],
    io: credenciales.IO,
    *,
    interactivo: bool,
    pedir: Callable[[str], str],
    decir: Callable[[str], None],
) -> Revision:
    """Prueba cada credencial de tercero; con terminal pide la que falla (D4).

    Un valor nuevo se prueba antes de aceptarlo; si tampoco vale, se vuelve a
    pedir. Vacío es saltar: lo apunta el resumen y, si la prueba lo dice, deja la
    variable vacía. Una obligatoria (el VCS) no se puede saltar. Sin terminal no se
    pregunta nada: lo que falla queda en `bloqueantes` (D6).
    """
    revision = Revision()
    for prueba in credenciales.probar(valores, io):
        if prueba.estado == "ok":
            continue
        if prueba.estado == "sin_probar":
            revision.avisos.append(prueba)
            continue
        if not interactivo:
            revision.bloqueantes.append(prueba)
            continue
        decir(f"\n{prueba.nombre}: {prueba.detalle}.")
        if prueba.si_se_salta:
            decir(f"  Si la saltas: {prueba.si_se_salta}.")
        while True:
            nuevo = pedir(f"  Nuevo valor de {prueba.nombre} (vacío para saltar): ").strip()
            if not nuevo:
                if prueba.obligatoria:
                    decir("  No se puede saltar.")
                    revision.bloqueantes.append(prueba)
                else:
                    revision.saltadas.append(prueba)
                    if prueba.vaciar_al_saltar:
                        revision.cambios[prueba.nombre] = ""
                break
            contexto = {**valores, **revision.cambios}
            otra = credenciales.probar_valor(prueba.nombre, nuevo, contexto, io)
            if otra is None or otra.estado == "ok":
                revision.cambios[prueba.nombre] = nuevo
                decir(f"  {prueba.nombre}: funciona.")
                break
            if otra.estado == "sin_probar":
                revision.cambios[prueba.nombre] = nuevo
                revision.avisos.append(otra)
                decir(f"  {prueba.nombre}: guardada sin poder probarla ({otra.detalle}).")
                break
            decir(f"  Tampoco vale: {otra.detalle}.")
    return revision


def _credenciales(
    *,
    nombre_entorno: str = "dev",
    io: credenciales.IO | None = None,
    interactivo: bool | None = None,
    pedir: Callable[[str], str] = getpass.getpass,
    decir: Callable[[str], None] = print,
) -> int:
    """Genera internos, prueba terceros y guarda los cambios cifrados."""
    relativo = entorno._entrada(nombre_entorno)["fichero"]
    entorno._exigir_llave()
    valores = dict(entorno.valores(entorno._descifrar(relativo)))
    generados = generar_internos(valores)
    for nombre in generados:
        decir(f"{nombre}: no estaba; se genera uno nuevo.")
    valores.update(generados)
    revision = revisar_terceros(
        valores,
        io or credenciales.LiveIO(compose_de_entorno()),
        interactivo=sys.stdin.isatty() if interactivo is None else interactivo,
        pedir=pedir,
        decir=decir,
    )
    cambios = {**generados, **revision.cambios}
    if cambios:
        if entorno.set_values(nombre_entorno, cambios) != 0:
            raise ErrorDeArranque(f"no se pudo guardar {relativo}")
        decir(f"\n{relativo} ha cambiado ({', '.join(sorted(cambios))}).")
        decir("  Haz commit para que el resto del equipo tenga los mismos valores.")
    for prueba in revision.avisos:
        decir(f"aviso: {prueba.nombre}: {prueba.detalle}")
    for prueba in revision.saltadas:
        decir(f"saltada: {prueba.nombre}: {prueba.si_se_salta}")
    if revision.bloqueantes:
        decir("\nCredenciales que no funcionan:")
        for prueba in revision.bloqueantes:
            decir(f"  {prueba.nombre}: {prueba.detalle}")
        decir("Ejecuta `make up` en una terminal para renovarlas, o `make env-edit`.")
        return 1
    return 0


# --- make up (D1, spec §4.1) --------------------------------------------------------

# Servicios que no tienen que quedar en marcha: terminan solos.
_DE_UNA_VEZ = frozenset({"nan-gateway-token", "analista-gateway-token"})


def estado_servicios(io: Docker) -> dict[str, tuple[str, str]]:
    """`servicio → (state, health)` de `docker compose ps -a`."""
    res = io.compose("ps", "-a", "--format", "json")
    if res.code != 0:
        return {}
    texto = res.stdout.strip()
    if not texto:
        return {}
    filas: list[object]
    if texto.startswith("["):
        filas = json.loads(texto)
    else:
        filas = [json.loads(linea) for linea in texto.splitlines() if linea.strip()]
    estado: dict[str, tuple[str, str]] = {}
    for fila in filas:
        if isinstance(fila, dict) and isinstance(fila.get("Service"), str):
            estado[fila["Service"]] = (str(fila.get("State", "")), str(fila.get("Health", "")))
    return estado


def esperar_salud(
    io: Docker, *, intentos: int = 60, pausa: Callable[[], None] = lambda: time.sleep(3)
) -> list[str]:
    """Espera a que todo esté en marcha y sano. Devuelve los que no lo están."""
    pendientes: list[str] = []
    for _ in range(intentos):
        estado = estado_servicios(io)
        pendientes = sorted(
            nombre
            for nombre, (state, health) in estado.items()
            if nombre not in _DE_UNA_VEZ and (state != "running" or health not in ("", "healthy"))
        )
        if estado and not pendientes:
            return []
        pausa()
    return pendientes


def _en_runner(io: Docker, *args: str, stdin: str = "") -> Resultado:
    return io.compose("exec", "-T", "claude-runner", *args, stdin=stdin)


def destino_claude(io: Docker) -> str:
    """`anthropic` o `gateway`, según el modelo del CLI publicado en `/config` (036).

    Lo resuelve el `web`, que lee la configuración publicada; el runner solo
    conoce su entorno.
    """
    res = io.compose("exec", "-T", "web", "python", "-m", "agent_review.engines", "destino")
    return res.stdout.strip() if res.code == 0 else ""


def comprobar_token(io: Docker, token: str = "") -> tuple[bool, str]:
    """`claude_session check` en el runner: el token de stdin o, vacío, el guardado."""
    res = _en_runner(io, "python", "-m", "agent_review.claude_session", "check", stdin=token)
    try:
        datos = json.loads(res.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return False, (res.stderr.strip() or "el runner no contestó")[-200:]
    return bool(datos.get("valid")), str(datos.get("detail", ""))


def sesion_claude(
    io: Docker,
    *,
    interactivo: bool,
    pedir: Callable[[str], str],
    decir: Callable[[str], None],
) -> str:
    """D8: prueba el token guardado; si no vale y hay terminal, pide otro.

    Solo con el destino Anthropic: con el clúster el hijo no usa el token. Devuelve
    una línea para el resumen.
    """
    destino = destino_claude(io)
    if destino == "gateway":
        return "Claude: destino clúster; no usa el token de Claude Code"
    if destino != "anthropic":
        return "Claude: no se pudo preguntar a claude-runner"
    valido, detalle = comprobar_token(io)
    if valido:
        return "Claude: el token guardado funciona"
    if not interactivo:
        return f"Claude: sin token que funcione ({detalle}); pégalo en Credenciales del escritorio"
    decir(f"\nToken de Claude Code: {detalle}.")
    decir("  Se genera con `claude setup-token`. Si lo saltas, el motor claude con")
    decir("  destino Anthropic queda parado hasta que lo pegues en Credenciales del escritorio.")
    while True:
        nuevo = pedir("  Token de Claude Code (vacío para saltar): ").strip()
        if not nuevo:
            return "Claude: token saltado; pégalo en Credenciales del escritorio"
        valido, detalle = comprobar_token(io, nuevo)
        if not valido:
            decir(f"  No funciona: {detalle}.")
            continue
        res = _en_runner(io, "python", "-m", "agent_review.claude_session", "write", stdin=nuevo)
        if res.code != 0:
            raise ErrorDeArranque("no se pudo guardar la sesión de Claude en el volumen")
        # Lo que estaba aparcado por falta de sesión lo suelta el worker al verla.
        return "Claude: token nuevo guardado y comprobado"


def _paso(decir: Callable[[str], None], texto: str) -> None:
    decir(f"\n== {texto}")


def up(
    io: Docker,
    *,
    interactivo: bool | None = None,
    pedir: Callable[[str], str] = getpass.getpass,
    decir: Callable[[str], None] = print,
) -> int:
    """`make up`: el escritorio y lo que necesita. El resto se arranca desde él."""
    del interactivo, pedir
    _paso(decir, "Dependencias")
    if io.visible([str(ROOT / "scripts" / "bootstrap-env.sh")]) != 0:
        raise ErrorDeArranque("faltan dependencias; las lista el paso anterior")
    _paso(decir, "Entorno")
    decir(asegurar_plano())
    _paso(decir, "AppArmor")
    if io.visible([str(ROOT / "scripts" / "apparmor-claude-runner.sh")]) != 0:
        raise ErrorDeArranque("no se pudo cargar el perfil AppArmor de claude-runner")
    _paso(decir, "Datos de Postgres")
    decir(copiar_postgres(io))
    _paso(decir, "Redis y Postgres")
    _preparar(io)
    _paso(decir, "Imágenes")
    if io.visible(["compose", "--profile", "stack", "build"]) != 0:
        raise ErrorDeArranque("docker compose build falló")
    _paso(decir, "Contenedores")
    if io.visible(["compose", "up", "-d"]) != 0:
        raise ErrorDeArranque("docker compose up falló")
    _paso(decir, "Salud")
    enfermos = esperar_salud(io)
    _paso(decir, "Listo")
    decir("Escritorio: http://localhost:5174  (la primera visita crea el usuario)")
    puerto = leer_dotenv(ROOT / ".env").get("PANEL_PORT") or "8090"
    decir(f"Panel: http://localhost:{puerto}")
    decir("El resto del stack se arranca en Despliegue → Arranque.")
    if enfermos:
        decir(f"Sin salud todavía: {', '.join(enfermos)}  (make logs S=<servicio>)")
        return 1
    decir("Escritorio en marcha.")
    return 0


# --- CLI --------------------------------------------------------------------------


def _preparar(io: Docker) -> int:
    nombre = proyecto(io)
    print(migrar_redis(io, nombre))
    password = leer_dotenv(ROOT / ".env").get("POSTGRES_PASSWORD") or PASSWORD_PG_POR_DEFECTO
    print(alinear_postgres(io, password))
    return 0


def _reset(io: Docker, entrada: Callable[[str], str] = input) -> int:
    nombre = proyecto(io)
    print("make reset borra las reviews: checkpoints, colas, pausas, DLQ, historial,")
    print("artefactos y clones de Claude. Conserva los diales del panel, la sesión y el")
    print("destino de Claude y el canal de Teams.")
    if entrada(f"Escribe «{nombre}» para continuar: ").strip() != nombre:
        print("Cancelado: no se ha borrado nada.")
        return 1
    for linea in reset(io, nombre):
        print(linea)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("comando", choices=("up", "preparar", "reset", "credenciales", "permisos"))
    args = parser.parse_args(argv)
    # Los pasos se intercalan con la salida de docker y de los scripts: sin esto,
    # con la salida redirigida, los títulos llegarían todos al final.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(line_buffering=True)
    io = Docker(compose_de_entorno())
    try:
        if args.comando == "up":
            return up(io)
        if args.comando == "preparar":
            return _preparar(io)
        if args.comando == "credenciales":
            return _credenciales()
        if args.comando == "permisos":
            return _permisos(io)
        return _reset(io)
    except ErrorDeArranque as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
