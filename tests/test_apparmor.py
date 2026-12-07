"""`scripts/apparmor-claude-runner.sh` sin sudo (051 D1, D2).

El script corre de verdad con un `docker` falso en el `PATH` y las rutas del
host (`/etc/apparmor.d`, securityfs) en una carpeta temporal. El falso apunta
cada orden y, si se le pide, hace lo que haría el contenedor.
"""

from __future__ import annotations

import os
import stat
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "apparmor-claude-runner.sh"
NAME = "agent-review-claude-runner"
PERFIL = ROOT / "config" / "apparmor" / NAME

# `docker` falso. `FAKE_RUN` decide qué hace `docker run`: `ok` instala y
# «carga» (crea la entrada en securityfs), `fail` sale con 1 sin tocar nada.
_DOCKER = """#!/usr/bin/env bash
echo "$*" >> "$FAKE_LOG"
case "$1" in
  info) echo "${FAKE_INFO:-[\\"name=apparmor\\"]}" ;;
  build) [ "${FAKE_BUILD:-ok}" = ok ] || exit 1; echo sha256:x ;;
  run)
    [ "${FAKE_RUN:-ok}" = ok ] || exit 1
    cp "$FAKE_SRC" "$APPARMOR_ETC/agent-review-claude-runner"
    mkdir -p "$APPARMOR_SECURITYFS/apparmor/policy/profiles/agent-review-claude-runner.7"
    ;;
esac
"""


@pytest.fixture
def host(tmp_path: Path) -> dict[str, str]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    docker = bin_dir / "docker"
    docker.write_text(_DOCKER, encoding="utf-8")
    docker.chmod(docker.stat().st_mode | stat.S_IXUSR)
    enabled = tmp_path / "enabled"
    enabled.write_text("Y\n", encoding="utf-8")
    etc = tmp_path / "etc"
    etc.mkdir()
    (tmp_path / "sec" / "apparmor" / "policy" / "profiles").mkdir(parents=True)
    return {
        **os.environ,
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "FAKE_LOG": str(tmp_path / "docker.log"),
        "FAKE_SRC": str(PERFIL),
        "APPARMOR_ENABLED_FILE": str(enabled),
        "APPARMOR_ETC": str(etc),
        "APPARMOR_SECURITYFS": str(tmp_path / "sec"),
    }


def _run(env: dict[str, str], *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(SCRIPT), *args], env=env, capture_output=True, text=True, check=False
    )


def _log(env: dict[str, str]) -> list[str]:
    log = Path(env["FAKE_LOG"])
    return log.read_text(encoding="utf-8").splitlines() if log.exists() else []


def test_sin_apparmor_no_hace_nada(host: dict[str, str]) -> None:
    Path(host["APPARMOR_ENABLED_FILE"]).write_text("N\n", encoding="utf-8")
    res = _run(host)
    assert res.returncode == 0
    assert _log(host) == []


def test_instalado_y_cargado_no_lanza_contenedor(host: dict[str, str]) -> None:
    (Path(host["APPARMOR_ETC"]) / NAME).write_bytes(PERFIL.read_bytes())
    perfiles = Path(host["APPARMOR_SECURITYFS"]) / "apparmor" / "policy" / "profiles"
    (perfiles / f"{NAME}.3").mkdir()
    res = _run(host)
    assert res.returncode == 0, res.stderr
    assert "instalado y cargado" in res.stdout
    assert _log(host) == []


def test_con_muchos_perfiles_cargados_sigue_viendo_el_suyo(host: dict[str, str]) -> None:
    """Con `grep -q` y `pipefail`, `ls` moría por SIGPIPE y el perfil parecía no cargado.

    Hace falta más salida de `ls` detrás de la coincidencia de la que cabe en la
    tubería (64 KiB).
    """
    (Path(host["APPARMOR_ETC"]) / NAME).write_bytes(PERFIL.read_bytes())
    perfiles = Path(host["APPARMOR_SECURITYFS"]) / "apparmor" / "policy" / "profiles"
    (perfiles / f"{NAME}.3").mkdir()
    for n in range(4000):
        (perfiles / f"zz-otro-perfil-del-host-con-nombre-largo-{n:05d}.1").mkdir()
    res = _run(host, "--check")
    assert res.returncode == 0, res.stdout + res.stderr
    assert "instalado y cargado" in res.stdout


def test_check_no_instala(host: dict[str, str]) -> None:
    res = _run(host, "--check")
    assert res.returncode == 1
    assert "make apparmor" in res.stdout
    assert "sudo" not in res.stdout
    assert _log(host) == []


def test_si_falta_lo_instala_desde_un_contenedor(host: dict[str, str]) -> None:
    res = _run(host)
    assert res.returncode == 0, res.stderr
    assert (Path(host["APPARMOR_ETC"]) / NAME).read_bytes() == PERFIL.read_bytes()
    log = Path(host["FAKE_LOG"]).read_text(encoding="utf-8")
    run = log[log.index("\nrun ") :]
    # Un solo privilegio (D2): nada de --privileged.
    assert "--privileged" not in run
    assert "--cap-drop ALL --cap-add MAC_ADMIN" in run
    assert "--security-opt apparmor=unconfined" in run
    assert f"{PERFIL}:/perfil/{NAME}:ro" in run
    assert f"{host['APPARMOR_ETC']}:/etc/apparmor.d" in run
    # Compila antes de instalar: si no compila, /etc/apparmor.d no cambia.
    orden = run.split("sh -euc ", 1)[1]
    assert orden.index("apparmor_parser -Q -K") < orden.index("install -m 644")
    assert orden.index("install -m 644") < orden.index("apparmor_parser -r")
    # La imagen se construye antes de usarla.
    assert any(linea.startswith("build ") for linea in _log(host))


def test_si_el_contenedor_falla_da_las_ordenes_de_sudo(host: dict[str, str]) -> None:
    res = _run({**host, "FAKE_RUN": "fail"})
    assert res.returncode == 1
    assert "sudo install -m 644" in res.stderr
    assert "sudo apparmor_parser -r" in res.stderr
    assert not (Path(host["APPARMOR_ETC"]) / NAME).exists()


def test_rootless_para_sin_lanzar_el_contenedor(host: dict[str, str]) -> None:
    res = _run({**host, "FAKE_INFO": '["name=rootless"]'})
    assert res.returncode == 1
    assert "rootless" in res.stderr
    assert "sudo apparmor_parser -r" in res.stderr
    assert not any(linea.startswith(("run ", "build ")) for linea in _log(host))


def test_ni_el_script_ni_el_makefile_ejecutan_sudo() -> None:
    """Solo los mensajes de `a_mano` lo nombran (criterio de hecho de 051)."""
    for path in [*(ROOT / "scripts").glob("*.sh"), *(ROOT / "scripts").glob("*.py")]:
        for linea in path.read_text(encoding="utf-8").splitlines():
            if "sudo" not in linea:
                continue
            assert linea.lstrip().startswith(("echo", "#", '"', "printf")), f"{path}: {linea}"
    assert "sudo" not in (ROOT / "Makefile").read_text(encoding="utf-8")
