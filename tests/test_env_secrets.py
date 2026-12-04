"""Invariante 2 de la iniciativa 035: los ficheros de entorno versionados.

Se comprueba **sin la llave**: sops cifra valores, no nombres, asi que el inventario
de `secrets/<entorno>.env` se lee en claro. La guarda tiene tres patas:

1. Toda clave del fichero esta clasificada (`Settings` o las excepciones nombradas).
2. Toda clave secreta tiene valor cifrado **o vacio** (sops no cifra vacios).
3. Ninguna clave legible viaja cifrada.
"""

from __future__ import annotations

import fnmatch
import importlib.util
import os
import re
import stat
import sys
from pathlib import Path

import pytest

_PATH = Path(__file__).resolve().parents[1] / "scripts" / "env.py"
_SPEC = importlib.util.spec_from_file_location("env_secrets", _PATH)
assert _SPEC is not None and _SPEC.loader is not None
env_secrets = importlib.util.module_from_spec(_SPEC)
sys.modules["env_secrets"] = env_secrets
_SPEC.loader.exec_module(env_secrets)

CIFRADO = "ENC[AES256_GCM,data:abc,type:str]"


def test_clasificacion_no_solapa_ni_deja_huecos() -> None:
    secretos, legibles = env_secrets.clasificacion()
    assert not secretos & legibles, "una clave no puede ser secreta y legible a la vez"
    extra = set(env_secrets.SECRETOS_EXTRA) | set(env_secrets.LEGIBLES_EXTRA)
    assert extra <= secretos | legibles


def test_regex_de_sops_cubre_todas_las_secretas() -> None:
    patron = env_secrets.regex_cifrado()
    secretos, _ = env_secrets.clasificacion()
    faltan = sorted(n for n in secretos if not patron.fullmatch(n))
    assert not faltan, f"sin cifrar en .sops.yaml: {faltan}"


def test_los_ficheros_versionados_pasan_el_check() -> None:
    assert env_secrets.check(sorted(env_secrets.entornos())) == 0


def test_registro_apunta_a_ficheros_y_compose_existentes() -> None:
    raiz = env_secrets.ROOT
    for nombre, entrada in env_secrets.entornos().items():
        assert (raiz / entrada["fichero"]).is_file(), f"{nombre}: falta el fichero"
        assert (raiz / entrada["compose"]).is_file(), f"{nombre}: falta el compose"


def test_secreto_en_claro_falla() -> None:
    fallos = env_secrets.problemas("TWG_BBC_TOKEN=valor-legible\n")
    assert any("TWG_BBC_TOKEN" in f and "en claro" in f for f in fallos)


def test_clave_legible_cifrada_falla() -> None:
    fallos = env_secrets.problemas(f"REVIEWS_URL={CIFRADO}\n")
    assert any("REVIEWS_URL" in f and "ruido" in f for f in fallos)


def test_variable_retirada_falla_con_su_motivo() -> None:
    """040 D1: `PANEL_CONFIG_LOCK` se retiró; el check pide borrarla."""
    fallos = env_secrets.problemas("PANEL_CONFIG_LOCK=\n")
    assert len(fallos) == 1 and "PANEL_CONFIG_LOCK: retirada" in fallos[0]


def test_clave_sin_clasificar_falla() -> None:
    fallos = env_secrets.problemas("UNA_CLAVE_INVENTADA=lo-que-sea\n")
    assert any("UNA_CLAVE_INVENTADA" in f and "sin clasificar" in f for f in fallos)


@pytest.mark.parametrize("clave", ["TWG_BBC_TOKEN", "NAN_API_KEY", "ENVIRONMENT"])
def test_vacio_es_legitimo(clave: str) -> None:
    assert env_secrets.problemas(f"{clave}=\n") == []


def test_metadata_de_sops_no_cuenta_como_inventario() -> None:
    texto = "TWG_BBC_TOKEN=ENC[AES256_GCM,data:x,type:str]\nsops_mac=ABC\nsops_version=3.11.0\n"
    assert env_secrets.problemas(texto) == []


def test_clave_repetida_falla() -> None:
    fallos = env_secrets.problemas("PROGRESS_KEY=a\nPROGRESS_KEY=b\n")
    assert any("mas de una vez" in f for f in fallos)


def _sin_variables_de_llave(monkeypatch) -> None:
    for nombre in ("SOPS_AGE_KEY_FILE", "SOPS_AGE_KEY", "SOPS_AGE_KEY_CMD", "XDG_CONFIG_HOME"):
        monkeypatch.delenv(nombre, raising=False)


def test_la_llave_por_defecto_de_sops_basta(monkeypatch, tmp_path) -> None:
    """El PC nuevo no debe exportar nada: `~/.config/sops/age/keys.txt` sirve.

    sops busca ahí por defecto, y el script no puede ser más estricto que la
    herramienta: exigir `SOPS_AGE_KEY_FILE` obligaba a exportar una variable que
    sops no necesita.
    """
    _sin_variables_de_llave(monkeypatch)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(env_secrets.shutil, "which", lambda _: "/usr/bin/sops")
    llave = tmp_path / ".config" / "sops" / "age" / "keys.txt"
    llave.parent.mkdir(parents=True)
    llave.write_text("# creada: prueba\n", encoding="utf-8")
    env_secrets._exigir_llave()  # no lanza


def test_sin_ninguna_llave_el_error_dice_donde_ponerla(monkeypatch, tmp_path) -> None:
    _sin_variables_de_llave(monkeypatch)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(env_secrets.shutil, "which", lambda _: "/usr/bin/sops")
    with pytest.raises(SystemExit) as fallo:
        env_secrets._exigir_llave()
    assert "keys.txt" in str(fallo.value)


def test_entorno_desconocido_nombra_los_validos() -> None:
    with pytest.raises(SystemExit) as fallo:
        env_secrets.materialize("prod", Path("/tmp/no-deberia-existir.env"))
    assert "dev" in str(fallo.value)


# --- materialize: 0600, atomico y sin restos si sops falla (invariante 4) ---


def _sops_falso(tmp_path: Path, monkeypatch, *, salida: str, codigo: int = 0) -> None:
    """Pone un `sops` de mentira en el PATH y una llave en el HOME temporal."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    sops = bin_dir / "sops"
    sops.write_text(
        f"#!/bin/sh\nprintf '%s' '{salida}'\necho 'fallo simulado' >&2\nexit {codigo}\n",
        encoding="utf-8",
    )
    sops.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("HOME", str(tmp_path))
    _sin_variables_de_llave(monkeypatch)
    llave = tmp_path / ".config" / "sops" / "age" / "keys.txt"
    llave.parent.mkdir(parents=True)
    llave.write_text("# llave de prueba\n", encoding="utf-8")


def test_materialize_escribe_0600_con_el_plano(monkeypatch, tmp_path) -> None:
    _sops_falso(tmp_path, monkeypatch, salida="ENVIRONMENT=development\n")
    destino = tmp_path / "salida" / ".env"
    destino.parent.mkdir()
    assert env_secrets.materialize("dev", destino) == 0
    assert destino.read_text(encoding="utf-8") == "ENVIRONMENT=development\n"
    assert stat.S_IMODE(destino.stat().st_mode) == 0o600


def test_materialize_con_sops_fallando_no_deja_nada(monkeypatch, tmp_path) -> None:
    _sops_falso(tmp_path, monkeypatch, salida="", codigo=1)
    salida = tmp_path / "salida"
    salida.mkdir()
    with pytest.raises(SystemExit) as fallo:
        env_secrets.materialize("dev", salida / ".env")
    assert "no pudo descifrar" in str(fallo.value)
    assert list(salida.iterdir()) == [], "ni `.env` ni temporales a medias"


def test_materialize_no_pisa_el_env_anterior_si_sops_falla(monkeypatch, tmp_path) -> None:
    _sops_falso(tmp_path, monkeypatch, salida="", codigo=1)
    destino = tmp_path / ".env"
    destino.write_text("ANTERIOR=1\n", encoding="utf-8")
    with pytest.raises(SystemExit):
        env_secrets.materialize("dev", destino)
    assert destino.read_text(encoding="utf-8") == "ANTERIOR=1\n"


# --- set: reescritura de claves (make twg-credentials) ---


def test_aplicar_reemplaza_conserva_comentarios_y_orden() -> None:
    texto = "# cabecera\nA=1\n# nota\nB=2\n"
    assert env_secrets._aplicar(texto, {"B": "nuevo"}) == "# cabecera\nA=1\n# nota\nB=nuevo\n"


def test_aplicar_anade_las_claves_nuevas_al_final() -> None:
    assert env_secrets._aplicar("A=1\n", {"C": "3"}) == "A=1\nC=3\n"


def test_aplicar_no_toca_un_comentario_con_la_misma_clave() -> None:
    assert env_secrets._aplicar("# A=viejo\nA=1\n", {"A": "2"}) == "# A=viejo\nA=2\n"


def test_set_valida_la_clasificacion_con_secretos_en_claro() -> None:
    assert env_secrets.problemas("TWG_BBC_TOKEN=en-claro\n", cifrado=False) == []
    fallos = env_secrets.problemas("INVENTADA=x\n", cifrado=False)
    assert any("sin clasificar" in f for f in fallos)


# --- el regex guardado en el fichero debe ser el de .sops.yaml ---


def test_regex_embebido_igual_al_de_sops_yaml_pasa() -> None:
    patron = env_secrets.regex_cifrado().pattern
    assert env_secrets.deriva_de_regex(f"A=1\nsops_encrypted_regex={patron}\n") == []


def test_regex_embebido_desfasado_falla() -> None:
    fallos = env_secrets.deriva_de_regex("A=1\nsops_encrypted_regex=^(A)$\n")
    assert any("env-reencrypt" in f for f in fallos)


def test_los_ficheros_versionados_llevan_el_regex_de_sops_yaml() -> None:
    for entrada in env_secrets.entornos().values():
        texto = (env_secrets.ROOT / entrada["fichero"]).read_text(encoding="utf-8")
        assert env_secrets.deriva_de_regex(texto) == [], entrada["fichero"]


# --- check: la rama de fallo ---


def test_check_devuelve_1_si_un_secreto_falta_en_el_regex(monkeypatch, capsys) -> None:
    monkeypatch.setattr(env_secrets, "regex_cifrado", lambda: re.compile(r"^(NADA)$"))
    assert env_secrets.check(["dev"]) == 1
    assert "no esta en `encrypted_regex`" in capsys.readouterr().err


# --- invariante 5: un compose por entorno ---


def test_dos_entornos_con_el_mismo_compose_fallan() -> None:
    registro = {
        "dev": {"fichero": "secrets/dev.env", "compose": "docker-compose.yml", "proposito": "x"},
        "prod": {"fichero": "secrets/prod.env", "compose": "docker-compose.yml", "proposito": "y"},
    }
    fallos = env_secrets.compose_compartidos(registro)
    assert len(fallos) == 1 and "invariante 5" in fallos[0]


def test_el_registro_versionado_no_comparte_compose() -> None:
    assert env_secrets.compose_compartidos(env_secrets.entornos()) == []


# --- secretos dentro de comentarios: sops no los cifra ---


@pytest.mark.parametrize("cifrado", [True, False])
def test_secreto_con_valor_en_un_comentario_falla(cifrado: bool) -> None:
    fallos = env_secrets.problemas("#  TWG_BBC_TOKEN = abc123\n", cifrado=cifrado)
    assert any("TWG_BBC_TOKEN" in f and "comentario" in f for f in fallos)


@pytest.mark.parametrize("linea", ["# NAN_API_KEY=", "# NAN_API_KEY=''", "# REVIEWS_URL=http://x"])
def test_comentario_vacio_o_legible_pasa(linea: str) -> None:
    assert env_secrets.problemas(f"{linea}\n") == []


def test_prosa_en_comentario_no_cuenta() -> None:
    assert env_secrets.problemas("# el token TWG_BBC_TOKEN se pide al admin\n") == []


# --- llave sin fichero y XDG_CONFIG_HOME: lo que sops acepta, el script tambien ---


@pytest.mark.parametrize("variable", ["SOPS_AGE_KEY", "SOPS_AGE_KEY_CMD"])
def test_la_llave_por_variable_basta(monkeypatch, tmp_path, variable: str) -> None:
    _sin_variables_de_llave(monkeypatch)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(env_secrets.shutil, "which", lambda _: "/usr/bin/sops")
    monkeypatch.setenv(variable, "AGE-SECRET-KEY-PRUEBA")
    env_secrets._exigir_llave()  # no lanza


def test_xdg_config_home_cambia_la_ruta_por_defecto(monkeypatch, tmp_path) -> None:
    _sin_variables_de_llave(monkeypatch)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.setattr(env_secrets.shutil, "which", lambda _: "/usr/bin/sops")
    llave = tmp_path / "xdg" / "sops" / "age" / "keys.txt"
    llave.parent.mkdir(parents=True)
    llave.write_text("# llave de prueba\n", encoding="utf-8")
    env_secrets._exigir_llave()  # no lanza


# --- todo secrets/*.env esta registrado ---


def test_un_env_sin_registrar_falla(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(env_secrets, "ROOT", tmp_path)
    monkeypatch.setattr(env_secrets, "DIR_SECRETOS", tmp_path / "secrets")
    (tmp_path / "secrets").mkdir()
    (tmp_path / "secrets" / "dev.env").write_text("", encoding="utf-8")
    (tmp_path / "secrets" / "olvidado.env").write_text("TWG_BBC_TOKEN=x\n", encoding="utf-8")
    registro = {"dev": {"fichero": "secrets/dev.env", "compose": "c.yml", "proposito": "x"}}
    fallos = env_secrets.ficheros_sin_registrar(registro)
    assert len(fallos) == 1 and "olvidado.env" in fallos[0]


def test_el_repo_no_tiene_envs_sin_registrar() -> None:
    assert env_secrets.ficheros_sin_registrar(env_secrets.entornos()) == []


# --- el temporal del `.env` lleva un nombre que git y docker ignoran ---


def test_el_temporal_esta_ignorado_por_git_y_docker(monkeypatch, tmp_path) -> None:
    vistos: list[str] = []
    real = env_secrets.tempfile.mkstemp

    def espia(**kwargs):
        descriptor, ruta = real(**kwargs)
        vistos.append(Path(ruta).name)
        return descriptor, ruta

    monkeypatch.setattr(env_secrets.tempfile, "mkstemp", espia)
    env_secrets._escribir_atomico(tmp_path / ".env", "A=1\n", 0o600)
    patron = ".*.tmp.*"
    for ignore in (".gitignore", ".dockerignore"):
        lineas = (env_secrets.ROOT / ignore).read_text(encoding="utf-8").splitlines()
        assert patron in lineas, f"{ignore} no ignora los temporales"
    assert fnmatch.fnmatch(vistos[0], patron)


def test_las_claves_extra_declaran_su_origen() -> None:
    """037 D3: `POSTGRES_PASSWORD` se genera, `NAN_API_KEY` se prueba y se pide."""
    origenes = env_secrets.origenes()
    assert origenes["POSTGRES_PASSWORD"] == "interno"
    assert origenes["NAN_API_KEY"] == "tercero"
    assert "ENVIRONMENT" not in origenes and "DATABASE_URL" not in origenes
    assert origenes["GITHUB_TOKEN"] == "tercero"
