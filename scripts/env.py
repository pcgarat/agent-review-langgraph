"""Materializa, edita y valida los ficheros de entorno versionados (iniciativa 035).

`secrets/<entorno>.env` se versiona cifrado en sitio con `sops`; la llave privada de
age vive fuera del repo. Este script es la unica pieza que sabe descifrarlo a
`.env`, editarlo y comprobar que los secretos siguen cifrados.

Uso:
  python scripts/env.py materialize [--env dev] [--output .env]
  python scripts/env.py edit        [--env dev]
  python scripts/env.py check       [--env dev | --all]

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

import yaml

from agent_review.settings import Secret, Settings

ROOT = Path(__file__).resolve().parent.parent
REGISTRO = ROOT / "config" / "envs.yaml"
SOPS_CONFIG = ROOT / ".sops.yaml"

# Claves que se cifran y no son campos `Secret` de `Settings`, cada una con su
# motivo (spec D14 y D15). Anadir aqui es la unica forma de que `check` las acepte.
SECRETOS_EXTRA: dict[str, str] = {
    "POSTGRES_PASSWORD": "no es campo de la app; lo lee `docker-compose.yml`",
    "ENVIRONMENT": "campo no secreto, pero cifrado para que un entorno no se cuele (D11)",
    "VCS_PROVIDER": "campo no secreto, pero cifrado para que un entorno no se cuele (D11)",
    "NAN_API_KEY": "lo lee `nan-gateway`; no se versiona: su valor es la key quemada de P7",
}

# Claves legibles que no son campos de `Settings` (las lee compose o el panel).
LEGIBLES_EXTRA: dict[str, str] = {
    "REVIEWS_URL": "URL publica del panel; no es un secreto",
}

CIFRADO = "ENC["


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
    de `ENVIRONMENT` y `VCS_PROVIDER`, que no son `Secret` pero se cifran (D11).
    """
    secretos = {n.upper() for n, f in Settings.model_fields.items() if _es_secreto(f)}
    legibles = {n.upper() for n, f in Settings.model_fields.items() if not _es_secreto(f)}
    return (
        frozenset(secretos | set(SECRETOS_EXTRA)),
        frozenset((legibles - set(SECRETOS_EXTRA)) | set(LEGIBLES_EXTRA)),
    )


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
    fallos: list[str] = []
    vistos: set[str] = set()
    for clave, valor in valores(texto):
        if clave in vistos:
            fallos.append(f"{clave}: aparece mas de una vez")
            continue
        vistos.add(clave)
        if clave in secretos:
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
    return [*fallos, *[f"{entrada['fichero']}: {p}" for p in problemas(contenido)]]


def check(nombres: list[str]) -> int:
    """Invariante 2 para los entornos pedidos. Sin llave, sin red."""
    registro = entornos()
    fallos: list[str] = []
    patron = regex_cifrado()
    secretos, _ = clasificacion()
    for clave in sorted(secretos - {c for c in secretos if patron.fullmatch(c)}):
        fallos.append(f".sops.yaml: `{clave}` es secreta y no esta en `encrypted_regex`")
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


def materialize(nombre: str, destino: Path) -> int:
    """Descifra `secrets/<entorno>.env` a `destino` con `0600`, de forma atomica."""
    registro = entornos()
    if nombre not in registro:
        raise SystemExit(f"entorno desconocido: `{nombre}`; declarados: {sorted(registro)}")
    entrada = registro[nombre]
    if not (ROOT / entrada["compose"]).is_file():
        raise SystemExit(f"{nombre}: el compose `{entrada['compose']}` no existe; no materializo")
    _exigir_llave()
    fichero = ROOT / entrada["fichero"]
    if not fichero.is_file():
        raise SystemExit(f"{nombre}: no existe `{entrada['fichero']}`")
    proceso = subprocess.run(
        ["sops", "decrypt", str(fichero)], cwd=ROOT, capture_output=True, text=True
    )
    if proceso.returncode != 0:
        raise SystemExit(f"sops no pudo descifrar {entrada['fichero']}:\n{proceso.stderr.strip()}")
    # Fichero temporal en el mismo directorio: `os.replace` es atomico y no deja
    # un `.env` a medias si el descifrado falla.
    _escribir_atomico(destino, proceso.stdout, 0o600)
    print(f"materializado {destino} desde {entrada['fichero']} (0600)")
    print("  es efimero: lo reescribe `make env`; no lo edites, usa `make env-edit`")
    return 0


def set_values(nombre: str, asignaciones: dict[str, str]) -> int:
    """Actualiza claves de un fichero cifrado sin escribir el plano en disco.

    El texto descifrado vive solo en memoria: se recifra pasandolo por stdin de
    `sops` con `--filename-override`, para que la `creation_rule` del repo siga
    aplicando. Lo usa `make twg-credentials`, que no puede pedirte editar a mano.
    """
    registro = entornos()
    if nombre not in registro:
        raise SystemExit(f"entorno desconocido: `{nombre}`; declarados: {sorted(registro)}")
    _exigir_llave()
    relativo = registro[nombre]["fichero"]
    fichero = ROOT / relativo
    if not fichero.is_file():
        raise SystemExit(f"{nombre}: no existe `{relativo}`")
    plano = subprocess.run(
        ["sops", "decrypt", str(fichero)], cwd=ROOT, capture_output=True, text=True
    )
    if plano.returncode != 0:
        raise SystemExit(f"sops no pudo descifrar {relativo}:\n{plano.stderr.strip()}")
    texto = _aplicar(plano.stdout, asignaciones)
    fallos = problemas(texto, cifrado=False)
    if fallos:
        for fallo in fallos:
            print(f"[fallo] {fallo}", file=sys.stderr)
        return 1
    cifrado = subprocess.run(
        ["sops", "encrypt", "--filename-override", relativo],
        cwd=ROOT,
        input=texto,
        capture_output=True,
        text=True,
    )
    if cifrado.returncode != 0:
        raise SystemExit(f"sops no pudo cifrar {relativo}:\n{cifrado.stderr.strip()}")
    _escribir_atomico(fichero, cifrado.stdout, 0o644)
    print(f"{relativo}: actualizadas {len(asignaciones)} clave(s)")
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
    descriptor, temporal = tempfile.mkstemp(dir=destino.parent, prefix=f".{destino.name}.")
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
    registro = entornos()
    if nombre not in registro:
        raise SystemExit(f"entorno desconocido: `{nombre}`; declarados: {sorted(registro)}")
    _exigir_llave()
    fichero = registro[nombre]["fichero"]
    proceso = subprocess.run(["sops", "edit", fichero], cwd=ROOT)
    if proceso.returncode != 0:
        return proceso.returncode
    # `sops edit` anade en claro una clave que no este en `encrypted_regex`: el
    # check va aqui para que el commit se frene en la maquina, no en el PR.
    return check([nombre])


def _rutas_de_llave() -> list[Path]:
    """Dónde busca sops la llave de age, en su orden.

    `SOPS_AGE_KEY_FILE` si esta definida, y siempre `~/.config/sops/age/keys.txt`,
    que es la ruta por defecto de sops. Se comprueban las dos porque sops cae a la
    segunda aunque la variable apunte a un fichero que no existe: ser mas estricto
    que la herramienta obligaria a exportar una variable sin necesidad.
    """
    rutas: list[Path] = []
    variable = os.environ.get("SOPS_AGE_KEY_FILE")
    if variable:
        rutas.append(Path(variable).expanduser())
    rutas.append(Path.home() / ".config" / "sops" / "age" / "keys.txt")
    return rutas


def _exigir_llave() -> None:
    if shutil.which("sops") is None:
        raise SystemExit("falta `sops` en el PATH (ver docs/operacion.md §3)")
    if any(ruta.is_file() for ruta in _rutas_de_llave()):
        return
    buscadas = "\n".join(f"  {ruta}" for ruta in _rutas_de_llave())
    raise SystemExit(
        "no encuentro tu llave privada de age. Se pide a quien mantiene el repo y\n"
        "se copia a una de estas rutas (sin exportar nada mas):\n"
        f"{buscadas}\n"
        "La ruta por defecto de sops es `~/.config/sops/age/keys.txt`."
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("comando", choices=("materialize", "edit", "check", "set"))
    parser.add_argument("--env", default="dev", help="entorno (por defecto: dev)")
    parser.add_argument("--output", default=".env", help="destino de materialize")
    parser.add_argument("--all", action="store_true", help="check de todos los entornos")
    args = parser.parse_args(argv)
    if args.comando == "materialize":
        return materialize(args.env, ROOT / args.output)
    if args.comando == "edit":
        return edit(args.env)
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
