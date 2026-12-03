#!/usr/bin/env python3
"""Arranque y mantenimiento del stack local (037).

Subcomandos:

- ``preparar``: lo que hay que hacer antes de ``docker compose up`` para no perder
  estado. Migra Redis de su volumen anónimo a ``redis_data`` con AOF (D9) y alinea
  la contraseña de Postgres con ``secrets/dev.env`` sin borrar ``pg_data`` (D10).
- ``reset``: borra las reviews y conserva la configuración (D11, spec §4.5).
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
import secrets
import subprocess
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from agent_review.settings import is_missing, secret_declarations

sys.path.insert(0, str(Path(__file__).resolve().parent))
import credenciales  # noqa: E402
import env as entorno  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]

# Misma imagen que el servicio `redis` de docker-compose.yml (un test lo comprueba).
IMAGEN_REDIS = "redis:7-alpine"
VOLUMEN_REDIS = "redis_data"
USUARIO_PG = "reviews"
BASE_PG = "reviews"
# Default de compose (`${POSTGRES_PASSWORD:-reviews}`) cuando `.env` no la trae.
PASSWORD_PG_POR_DEFECTO = "reviews"

# Lo que `make reset` conserva (spec §4.5). Todo lo demás se borra: una tabla o una
# clave nueva cae en el reset salvo que se añada aquí.
CONSERVAR_POSTGRES = frozenset({"panel_config", "panel_config_history", "checkpoint_migrations"})
CONSERVAR_REDIS = frozenset({"reviews:teams:channel", "reviews:teams:threads"})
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

    @staticmethod
    def _run(argv: list[str], stdin: str | None) -> Resultado:
        proc = subprocess.run(
            argv, input=stdin, capture_output=True, text=True, check=False, cwd=ROOT
        )
        return Resultado(proc.returncode, proc.stdout, proc.stderr)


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


def leer_dotenv(path: Path) -> dict[str, str]:
    if not path.is_file():
        return {}
    found: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        found[key.strip()] = value.strip().strip("'").strip('"')
    return found


# --- Redis (D9) -------------------------------------------------------------------


def migrar_redis(
    io: Docker, nombre_proyecto: str, *, pausa: Callable[[], None] = lambda: time.sleep(1)
) -> str:
    """Pasa el estado de Redis del volumen anónimo a `redis_data` con AOF.

    Arrancar Redis 7 con `appendonly yes` sobre un volumen que solo tiene
    `dump.rdb` crea un AOF vacío e **ignora** el RDB (comprobado el 2026-12-03).
    Por eso la copia se carga primero sin AOF y el AOF se activa en caliente con
    `CONFIG SET`, que lo escribe a partir de lo ya cargado.
    """
    nuevo = f"{nombre_proyecto}_{VOLUMEN_REDIS}"
    if _volumen_existe(io, nuevo):
        return "Redis: ya usa el volumen persistente"
    contenedor = _contenedor(io, "redis")
    viejo = _volumen_de_datos(io, contenedor) if contenedor else None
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
        return "Redis: volumen persistente creado (no había datos que copiar)"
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
        "cp -a /from/. /to/ && test -f /to/dump.rdb",
    )
    if copia.code != 0:
        return "Redis: no había dump.rdb que copiar; se arranca vacío"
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

    La prueba va por TCP (`-h 127.0.0.1`), que exige contraseña. El `ALTER ROLE`
    va por el socket local, en el que la imagen confía. La contraseña llega a
    `psql` por stdin, nunca como argumento.
    """
    io.compose("up", "-d", "postgres")

    def listo() -> bool:
        return io.compose("exec", "-T", "postgres", "pg_isready", "-U", USUARIO_PG).code == 0

    if not _esperar(listo, intentos=60, pausa=pausa):
        raise ErrorDeArranque("Postgres no arranca: mira `docker compose logs postgres`")
    prueba = io.compose(
        "exec",
        "-T",
        "postgres",
        "sh",
        "-c",
        f"read -r PGPASSWORD; export PGPASSWORD; psql -h 127.0.0.1 -U {USUARIO_PG} "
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
    return "Postgres: contraseña alineada con secrets/dev.env (pg_data intacto)"


# --- reset (D11) ------------------------------------------------------------------


def tablas_a_vaciar(tablas: Sequence[str]) -> list[str]:
    return sorted(t for t in tablas if t not in CONSERVAR_POSTGRES)


def reset(io: Docker, nombre_proyecto: str) -> list[str]:
    """Borra las reviews y conserva la configuración. Devuelve lo hecho."""
    hecho: list[str] = []
    aplicacion = [s for s in servicios(io) if s not in ALMACENES]
    if aplicacion:
        io.compose("stop", *aplicacion)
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
        io or credenciales.LiveIO(["docker", "compose"]),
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
    parser.add_argument("comando", choices=("preparar", "reset", "credenciales"))
    args = parser.parse_args(argv)
    io = Docker()
    try:
        if args.comando == "preparar":
            return _preparar(io)
        if args.comando == "credenciales":
            return _credenciales()
        return _reset(io)
    except ErrorDeArranque as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
