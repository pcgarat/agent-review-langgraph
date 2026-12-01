"""Invariante 2 de la iniciativa 035: los ficheros de entorno versionados.

Se comprueba **sin la llave**: sops cifra valores, no nombres, asi que el inventario
de `secrets/<entorno>.env` se lee en claro. La guarda tiene tres patas:

1. Toda clave del fichero esta clasificada (`Settings` o las excepciones nombradas).
2. Toda clave secreta tiene valor cifrado **o vacio** (sops no cifra vacios).
3. Ninguna clave legible viaja cifrada.
"""

from __future__ import annotations

import importlib.util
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


def test_la_llave_por_defecto_de_sops_basta(monkeypatch, tmp_path) -> None:
    """El PC nuevo no debe exportar nada: `~/.config/sops/age/keys.txt` sirve.

    sops busca ahí por defecto, y el script no puede ser más estricto que la
    herramienta: exigir `SOPS_AGE_KEY_FILE` obligaba a exportar una variable que
    sops no necesita.
    """
    monkeypatch.delenv("SOPS_AGE_KEY_FILE", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(env_secrets.shutil, "which", lambda _: "/usr/bin/sops")
    llave = tmp_path / ".config" / "sops" / "age" / "keys.txt"
    llave.parent.mkdir(parents=True)
    llave.write_text("# creada: prueba\n", encoding="utf-8")
    env_secrets._exigir_llave()  # no lanza


def test_sin_ninguna_llave_el_error_dice_donde_ponerla(monkeypatch, tmp_path) -> None:
    monkeypatch.delenv("SOPS_AGE_KEY_FILE", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(env_secrets.shutil, "which", lambda _: "/usr/bin/sops")
    with pytest.raises(SystemExit) as fallo:
        env_secrets._exigir_llave()
    assert "keys.txt" in str(fallo.value)


def test_entorno_desconocido_nombra_los_validos() -> None:
    with pytest.raises(SystemExit) as fallo:
        env_secrets.materialize("prod", Path("/tmp/no-deberia-existir.env"))
    assert "dev" in str(fallo.value)
