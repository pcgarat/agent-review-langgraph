"""Materializa, edita y valida los ficheros de entorno versionados (iniciativa 035).

`secrets/<entorno>.env` se versiona cifrado en sitio con `sops`; la llave privada de
age vive fuera del repo. Este script es la unica pieza que sabe descifrarlo a
`.env`, editarlo y comprobar que los secretos siguen cifrados.

Uso:
  python scripts/env.py materialize [--env dev] [--output .env]
  python scripts/env.py edit        [--env dev]
  python scripts/env.py check       [--env dev | --all]
  python scripts/env.py reencrypt   [--env dev]   # tras ampliar `encrypted_regex`

`check` **no necesita la llave**: sops cifra valores, no nombres, asi que el
inventario se lee sin descifrar. Es el invariante 2 de la spec y corre en `make ci`.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Literal, NamedTuple

import yaml

from agent_review.settings import (
    RETIRED_VARIABLES,
    Secret,
    Settings,
    dial_names,
    secret_declarations,
)

ROOT = Path(__file__).resolve().parent.parent
REGISTRO = ROOT / "config" / "envs.yaml"
SOPS_CONFIG = ROOT / ".sops.yaml"


class Extra(NamedTuple):
    """Clave cifrada que no es un campo `Secret` de `Settings`.

    `origin` es el mismo eje que `Secret.origin` (037 D3): `tercero` se prueba y se
    pide, `interno` se genera. `None`: es configuración que se cifra por otro motivo
    y `make up` no la toca.
    """

    motivo: str
    origin: Literal["tercero", "interno"] | None


# Claves que se cifran y no son campos `Secret` de `Settings`, cada una con su
# motivo (spec D14 y D15). Anadir aqui es la unica forma de que `check` las acepte.
SECRETOS_EXTRA: dict[str, Extra] = {
    "POSTGRES_PASSWORD": Extra("no es campo de la app; lo lee `docker-compose.yml`", "interno"),
    "ENVIRONMENT": Extra(
        "campo no secreto, pero cifrado para que un entorno no se cuele (D11)", None
    ),
    "VCS_PROVIDER": Extra(
        "lo lee claude-runner, que no consulta la base; cifrado para que un entorno no se cuele",
        None,
    ),
    "NAN_API_KEY": Extra(
        "lo lee `nan-gateway`, no la app; la del clúster se renueva con `make up` (037 D4)",
        "tercero",
    ),
    "DATABASE_URL": Extra(
        "campo no secreto, pero la URL lleva dentro la contrasena de Postgres", None
    ),
    # Provisional hasta la LS3 de la 079, que la declara en `Settings` con `Secret` y
    # la quita de aquí: la clave ya está en el fichero y tiene que ir cifrada.
    "LANGSMITH_API_KEY": Extra(
        "clave de LangSmith (079); aún no la lee la app, la declara `Settings` en la LS3",
        "tercero",
    ),
}

# Claves legibles que no son campos de `Settings` (las lee compose o el panel).
LEGIBLES_EXTRA: dict[str, str] = {
    "REVIEWS_URL": "URL publica del panel; no es un secreto",
}

CIFRADO = "ENC["
SUFIJO_TEMPORAL = ".tmp."
DIR_SECRETOS = ROOT / "secrets"


def entornos() -> dict[str, dict[str, str]]:
    """Registro de `config/envs.yaml`, con los campos obligatorios comprobados."""
    datos = yaml.safe_load(REGISTRO.read_text(encoding="utf-8")) or {}
    registro = datos.get("entornos") or {}
    if not isinstance(registro, dict) or not registro:
        raise SystemExit(f"{REGISTRO}: no hay entornos declarados")
    for nombre, entrada in registro.items():
        if not isinstance(entrada, dict):
            raise SystemExit(f"{REGISTRO}: el entorno `{nombre}` no es un mapa")
        for campo in ("fichero", "compose", "proposito"):
            if not entrada.get(campo):
                raise SystemExit(f"{REGISTRO}: al entorno `{nombre}` le falta `{campo}`")
    return registro


def clasificacion() -> tuple[frozenset[str], frozenset[str]]:
    """Claves secretas y legibles, derivadas de `Settings` mas las excepciones.

    Una excepcion de `SECRETOS_EXTRA` gana sobre el campo de `Settings`: es el caso
    de `ENVIRONMENT`, que no es `Secret` pero se cifra (D11). `VCS_PROVIDER` es un dial.
    """
    secretos = {n.upper() for n, f in Settings.model_fields.items() if _es_secreto(f)}
    legibles = {n.upper() for n, f in Settings.model_fields.items() if not _es_secreto(f)}
    return (
        frozenset(secretos | set(SECRETOS_EXTRA)),
        frozenset((legibles - set(SECRETOS_EXTRA)) | set(LEGIBLES_EXTRA)),
    )


def origenes() -> dict[str, Literal["tercero", "interno"]]:
    """Origen de cada credencial del entorno (037 D3): `tercero` o `interno`.

    Sale de la declaración de `Settings` y de `SECRETOS_EXTRA`; la configuración
    cifrada sin origen (`ENVIRONMENT`, `DATABASE_URL`…) no aparece.
    """
    resultado = {nombre: s.origin for nombre, s in secret_declarations().items()}
    for nombre, extra in SECRETOS_EXTRA.items():
        if extra.origin is not None:
            resultado[nombre] = extra.origin
    return resultado


def _es_secreto(campo: object) -> bool:
    metadata = getattr(campo, "metadata", ())
    return any(isinstance(m, Secret) for m in metadata)


def valores(texto: str) -> list[tuple[str, str]]:
    """Pares (clave, valor) de un dotenv, en orden y sin comentarios.

    Se descarta el bloque de metadatos que sops escribe al final (`sops_version`,
    `sops_mac`, `sops_age__...`): es estructura del cifrado, no inventario.
    """
    pares: list[tuple[str, str]] = []
    for linea in texto.splitlines():
        limpia = linea.strip()
        if not limpia or limpia.startswith("#") or "=" not in limpia:
            continue
        clave, valor = limpia.split("=", 1)
        clave = clave.strip()
        if clave.startswith("sops_"):
            continue
        pares.append((clave, valor.strip().strip('"').strip("'")))
    return pares


def problemas(texto: str, *, cifrado: bool = True) -> list[str]:
    """Invariante 2: particion completa de las claves y ningun secreto en claro.

    `cifrado=False` valida el plano antes de recifrarlo (modo `set`): ahi los valores
    secretos estan en claro por definicion y solo interesa la clasificacion.
    """
    secretos, legibles = clasificacion()
    diales = {nombre.upper() for nombre in dial_names()}
    retiradas = {nombre.upper(): motivo for nombre, motivo in RETIRED_VARIABLES.items()}
    fallos: list[str] = []
    vistos: set[str] = set()
    for clave, valor in valores(texto):
        if clave in vistos:
            fallos.append(f"{clave}: aparece mas de una vez")
            continue
        vistos.add(clave)
        if clave in retiradas:
            # 040 D1: el proceso la ignora con un aviso; aqui se rechaza para borrarla.
            fallos.append(f"{clave}: retirada; {retiradas[clave]}")
        elif clave in diales:
            # 039 D1: el proceso la ignoraria; dejarla aqui solo engana a quien lee.
            fallos.append(f"{clave}: es un dial; vive en la base de datos, no en el entorno")
        elif clave in secretos:
            if cifrado and valor and not valor.startswith(CIFRADO):
                fallos.append(f"{clave}: es secreta y esta en claro")
        elif clave in legibles:
            if cifrado and valor.startswith(CIFRADO):
                fallos.append(f"{clave}: es legible y esta cifrada (ruido en el diff)")
        else:
            fallos.append(
                f"{clave}: sin clasificar; anadela a `Settings` (con `Secret` o sin el) "
                "o a `SECRETOS_EXTRA`/`LEGIBLES_EXTRA` de scripts/env.py"
            )
    fallos.extend(secretos_comentados(texto, secretos))
    return fallos


# `# CLAVE=valor`: sops no cifra comentarios, asi que un valor ahi viaja en claro.
_ASIGNACION_COMENTADA = re.compile(r"^\s*#\s*([A-Z][A-Z0-9_]*)\s*=(.*)$")


def secretos_comentados(texto: str, secretos: frozenset[str]) -> list[str]:
    """Secretos con valor dentro de un comentario, que sops deja legible.

    Vale en los dos modos: en `set` (plano) el comentario tambien saldria en claro
    al recifrar. Un `# CLAVE=` vacio es documentacion y se admite.
    """
    fallos: list[str] = []
    for linea in texto.splitlines():
        encontrada = _ASIGNACION_COMENTADA.match(linea)
        if not encontrada or encontrada.group(1) not in secretos:
            continue
        valor = encontrada.group(2).strip().strip('"').strip("'")
        if valor:
            fallos.append(
                f"{encontrada.group(1)}: es secreta y tiene valor en un comentario, "
                "que sops no cifra; descomentala o deja `# CLAVE=` vacia"
            )
    return fallos


def regex_cifrado() -> re.Pattern[str]:
    """Patron que sops aplica a `secrets/<entorno>.env` segun `.sops.yaml`."""
    datos = yaml.safe_load(SOPS_CONFIG.read_text(encoding="utf-8")) or {}
    for regla in datos.get("creation_rules") or []:
        patron = regla.get("path_regex")
        if patron and re.fullmatch(patron, "secrets/dev.env"):
            return re.compile(regla.get("encrypted_regex") or "")
    raise SystemExit(f"{SOPS_CONFIG}: ninguna `creation_rule` cubre `secrets/<entorno>.env`")


def comprobar_entorno(nombre: str, registro: dict[str, dict[str, str]]) -> list[str]:
    """Problemas de un entorno: fichero, compose y contenido."""
    entrada = registro[nombre]
    fichero = ROOT / entrada["fichero"]
    fallos: list[str] = []
    if not (ROOT / entrada["compose"]).is_file():
        fallos.append(f"{nombre}: el compose `{entrada['compose']}` no existe")
    if not fichero.is_file():
        return [*fallos, f"{nombre}: no existe `{entrada['fichero']}`"]
    contenido = fichero.read_text(encoding="utf-8")
    fallos.extend(f"{entrada['fichero']}: {p}" for p in problemas(contenido))
    fallos.extend(f"{entrada['fichero']}: {p}" for p in deriva_de_regex(contenido))
    return fallos


def ficheros_sin_registrar(registro: dict[str, dict[str, str]]) -> list[str]:
    """Todo `secrets/*.env` versionado tiene entrada en el registro.

    Sin ella, `check --all` no lo miraria y un secreto en claro pasaria el CI.
    """
    registrados = {(ROOT / e["fichero"]).resolve() for e in registro.values()}
    return [
        f"{fichero.relative_to(ROOT)}: no esta en {REGISTRO.name}; registralo o borralo"
        for fichero in sorted(DIR_SECRETOS.glob("*.env"))
        if fichero.resolve() not in registrados
    ]


def compose_compartidos(registro: dict[str, dict[str, str]]) -> list[str]:
    """Invariante 5: cada compose pertenece a un solo entorno del registro.

    Dos entornos con el mismo compose harian que el `.env` de uno gobernara el
    compose del otro (D11). El cableado Makefile -> compose del registro llega con
    `prod` (D12); hasta entonces la garantia es esta, sobre el registro.
    """
    duenos: dict[str, list[str]] = {}
    for nombre, entrada in registro.items():
        duenos.setdefault(entrada["compose"], []).append(nombre)
    return [
        f"{REGISTRO.name}: `{compose}` lo comparten {sorted(nombres)}; cada entorno "
        "necesita su compose (invariante 5)"
        for compose, nombres in sorted(duenos.items())
        if len(nombres) > 1
    ]


def deriva_de_regex(texto: str) -> list[str]:
    """El `encrypted_regex` que lleva el fichero debe ser el de `.sops.yaml`.

    `sops edit` cifra con el regex **guardado en el fichero** al crearlo, no con el de
    `.sops.yaml`: ampliar el regex sin recifrar deja la clave nueva en claro.
    """
    embebidos = [v for c, v in _pares_crudos(texto) if c == "sops_encrypted_regex"]
    if not embebidos:
        return []  # sin metadatos de sops no hay nada que comparar
    if embebidos[-1] != regex_cifrado().pattern:
        return [
            "su `encrypted_regex` no es el de `.sops.yaml`; recifra con "
            "`make env-reencrypt` antes de editar"
        ]
    return []


def _pares_crudos(texto: str) -> list[tuple[str, str]]:
    """Pares (clave, valor) sin filtrar los metadatos de sops ni tocar el valor."""
    pares: list[tuple[str, str]] = []
    for linea in texto.splitlines():
        limpia = linea.strip()
        if limpia and not limpia.startswith("#") and "=" in limpia:
            clave, valor = limpia.split("=", 1)
            pares.append((clave.strip(), valor.strip()))
    return pares


def check(nombres: list[str]) -> int:
    """Invariante 2 para los entornos pedidos. Sin llave, sin red."""
    registro = entornos()
    fallos: list[str] = []
    patron = regex_cifrado()
    secretos, _ = clasificacion()
    for clave in sorted(secretos - {c for c in secretos if patron.fullmatch(c)}):
        fallos.append(f".sops.yaml: `{clave}` es secreta y no esta en `encrypted_regex`")
    fallos.extend(compose_compartidos(registro))
    fallos.extend(ficheros_sin_registrar(registro))
    for nombre in nombres:
        if nombre not in registro:
            raise SystemExit(f"entorno desconocido: `{nombre}`; declarados: {sorted(registro)}")
        fallos.extend(comprobar_entorno(nombre, registro))
    for fallo in fallos:
        print(f"[fallo] {fallo}", file=sys.stderr)
    if fallos:
        return 1
    print(f"env-check: OK ({', '.join(nombres)})")
    return 0


def _entrada(nombre: str) -> dict[str, str]:
    """Entrada del registro para `nombre`, o el error que nombra los validos."""
    registro = entornos()
    if nombre not in registro:
        raise SystemExit(f"entorno desconocido: `{nombre}`; declarados: {sorted(registro)}")
    return registro[nombre]


def _descifrar(relativo: str) -> str:
    """Texto plano de `relativo`, solo en memoria."""
    if not (ROOT / relativo).is_file():
        raise SystemExit(f"no existe `{relativo}`")
    proceso = subprocess.run(
        ["sops", "decrypt", relativo], cwd=ROOT, capture_output=True, text=True
    )
    if proceso.returncode != 0:
        raise SystemExit(f"sops no pudo descifrar {relativo}:\n{proceso.stderr.strip()}")
    return proceso.stdout


def _recifrar(relativo: str, texto: str) -> None:
    """Cifra `texto` con la `creation_rule` **actual** de `.sops.yaml` y lo escribe.

    El plano entra por stdin con `--filename-override`: nunca toca el disco.
    """
    cifrado = subprocess.run(
        ["sops", "encrypt", "--filename-override", relativo],
        cwd=ROOT,
        input=texto,
        capture_output=True,
        text=True,
    )
    if cifrado.returncode != 0:
        raise SystemExit(f"sops no pudo cifrar {relativo}:\n{cifrado.stderr.strip()}")
    _escribir_atomico(ROOT / relativo, cifrado.stdout, 0o644)


def materialize(nombre: str, destino: Path) -> int:
    """Descifra `secrets/<entorno>.env` a `destino` con `0600`, de forma atomica."""
    entrada = _entrada(nombre)
    if not (ROOT / entrada["compose"]).is_file():
        raise SystemExit(f"{nombre}: el compose `{entrada['compose']}` no existe; no materializo")
    _exigir_llave()
    plano = _descifrar(entrada["fichero"])
    # Fichero temporal en el mismo directorio: `os.replace` es atomico y no deja
    # un `.env` a medias si el descifrado falla.
    _escribir_atomico(destino, plano, 0o600)
    print(f"materializado {destino} desde {entrada['fichero']} (0600)")
    print("  es efimero: lo reescribe `make env`; no lo edites, usa `make env-edit`")
    return 0


def set_values(nombre: str, asignaciones: dict[str, str]) -> int:
    """Actualiza claves de un fichero cifrado sin escribir el plano en disco.

    El texto descifrado vive solo en memoria y se recifra con la `creation_rule`
    del repo. Lo usa `make twg-credentials`, que no puede pedirte editar a mano.
    """
    relativo = _entrada(nombre)["fichero"]
    _exigir_llave()
    texto = _aplicar(_descifrar(relativo), asignaciones)
    fallos = problemas(texto, cifrado=False)
    if fallos:
        for fallo in fallos:
            print(f"[fallo] {fallo}", file=sys.stderr)
        return 1
    _recifrar(relativo, texto)
    print(f"{relativo}: actualizadas {len(asignaciones)} clave(s)")
    return check([nombre])


def reencrypt(nombre: str) -> int:
    """Recifra con el `encrypted_regex` actual de `.sops.yaml` (spec §4.6, paso 3).

    Hace falta tras ampliar el regex: `sops edit` sigue usando el que quedo guardado
    en el fichero, y una clave secreta nueva se escribiria en claro.
    """
    relativo = _entrada(nombre)["fichero"]
    _exigir_llave()
    _recifrar(relativo, _descifrar(relativo))
    print(f"{relativo}: recifrado con el `encrypted_regex` de .sops.yaml")
    return check([nombre])


def _aplicar(texto: str, asignaciones: dict[str, str]) -> str:
    """Reemplaza `CLAVE=...` conservando comentarios y orden; añade las nuevas."""
    pendientes = dict(asignaciones)
    salida: list[str] = []
    for linea in texto.splitlines():
        limpia = linea.strip()
        es_par = "=" in limpia and not limpia.startswith("#")
        clave = limpia.split("=", 1)[0].strip() if es_par else None
        if clave and clave in pendientes:
            salida.append(f"{clave}={pendientes.pop(clave)}")
        else:
            salida.append(linea)
    for clave, valor in pendientes.items():
        salida.append(f"{clave}={valor}")
    return "\n".join(salida) + "\n"


def _escribir_atomico(destino: Path, contenido: str, modo: int) -> None:
    # Prefijo `.<nombre>.tmp.`: `.gitignore` y `.dockerignore` lo cubren por si un
    # SIGKILL deja el temporal (en claro, si es el `.env`) antes del `os.replace`.
    descriptor, temporal = tempfile.mkstemp(
        dir=destino.parent, prefix=f".{destino.name}{SUFIJO_TEMPORAL}"
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as salida:
            salida.write(contenido)
        os.chmod(temporal, modo)
        os.replace(temporal, destino)
    except BaseException:
        Path(temporal).unlink(missing_ok=True)
        raise


def edit(nombre: str) -> int:
    """`sops edit` sobre el fichero cifrado y despues el `check` (spec §4.6)."""
    relativo = _entrada(nombre)["fichero"]
    _exigir_llave()
    # Con el regex desfasado, `sops edit` escribiria en claro la clave nueva: se
    # frena antes de abrir el editor, no despues.
    deriva = deriva_de_regex((ROOT / relativo).read_text(encoding="utf-8"))
    if deriva:
        for fallo in deriva:
            print(f"[fallo] {relativo}: {fallo}", file=sys.stderr)
        return 1
    proceso = subprocess.run(["sops", "edit", relativo], cwd=ROOT)
    if proceso.returncode != 0:
        return proceso.returncode
    # `sops edit` anade en claro una clave que no este en `encrypted_regex`: el
    # check va aqui para que el commit se frene en la maquina, no en el PR.
    return check([nombre])


# Llave sin fichero: el valor en la variable (CI con la llave en un secret) o un
# comando que la imprime. sops las acepta y este script no puede ser mas estricto.
VARIABLES_DE_LLAVE = ("SOPS_AGE_KEY", "SOPS_AGE_KEY_CMD")


def _rutas_de_llave() -> list[Path]:
    """Donde busca sops la llave de age en fichero, en su orden.

    `SOPS_AGE_KEY_FILE` si esta definida, y siempre `<config>/sops/age/keys.txt`,
    la ruta por defecto de sops, con `<config>` = `$XDG_CONFIG_HOME` o `~/.config`
    (sops usa `os.UserConfigDir`). Se comprueban las dos porque sops cae a la segunda
    aunque la variable apunte a un fichero que no existe.
    """
    rutas: list[Path] = []
    variable = os.environ.get("SOPS_AGE_KEY_FILE")
    if variable:
        rutas.append(Path(variable).expanduser())
    config = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    rutas.append(Path(config) / "sops" / "age" / "keys.txt")
    return rutas


def _exigir_llave() -> None:
    if shutil.which("sops") is None:
        raise SystemExit("falta `sops` en el PATH (ver docs/operacion.md §3)")
    if any(os.environ.get(nombre) for nombre in VARIABLES_DE_LLAVE):
        return
    if any(ruta.is_file() for ruta in _rutas_de_llave()):
        return
    buscadas = "\n".join(f"  {ruta}" for ruta in _rutas_de_llave())
    raise SystemExit(
        "no encuentro tu llave privada de age. Se pide a quien mantiene el repo y\n"
        "se copia a una de estas rutas (sin exportar nada mas):\n"
        f"{buscadas}\n"
        "La ruta por defecto de sops es `~/.config/sops/age/keys.txt`. En CI vale\n"
        "tambien `SOPS_AGE_KEY` (la llave en la variable) o `SOPS_AGE_KEY_CMD`."
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("comando", choices=("materialize", "edit", "check", "set", "reencrypt"))
    parser.add_argument("--env", default="dev", help="entorno (por defecto: dev)")
    parser.add_argument("--output", default=".env", help="destino de materialize")
    parser.add_argument("--all", action="store_true", help="check de todos los entornos")
    args = parser.parse_args(argv)
    if args.comando == "materialize":
        return materialize(args.env, ROOT / args.output)
    if args.comando == "edit":
        return edit(args.env)
    if args.comando == "reencrypt":
        return reencrypt(args.env)
    if args.comando == "set":
        # `CLAVE=valor` por stdin: un secreto en argv acaba en `ps` y en el historial.
        asignaciones = dict(valores(sys.stdin.read()))
        if not asignaciones:
            raise SystemExit("`set` espera lineas CLAVE=valor por stdin")
        return set_values(args.env, asignaciones)
    nombres = sorted(entornos()) if args.all else [args.env]
    return check(nombres)


if __name__ == "__main__":
    sys.exit(main())
