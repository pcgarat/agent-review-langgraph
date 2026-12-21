"""Credenciales de terceros en `make up` (037 D4–D6): probar, pedir y guardar.

Sin red ni llave: un doble responde a las pruebas y las funciones de `env.py`
que descifran y guardan se sustituyen.
"""

from __future__ import annotations

import importlib.util
import sys
from collections.abc import Mapping
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[1]


def _cargar(nombre: str, fichero: str):  # noqa: ANN202
    spec = importlib.util.spec_from_file_location(nombre, _ROOT / "scripts" / fichero)
    assert spec is not None and spec.loader is not None
    modulo = importlib.util.module_from_spec(spec)
    sys.modules[nombre] = modulo
    spec.loader.exec_module(modulo)
    return modulo


up = _cargar("stack_up", "up.py")
cred = up.credenciales
entorno = up.entorno

_VALIDO = "ghp_token_que_funciona"
_GITHUB = "https://api.github.com/repos/acme/app"


class FakeIO:
    """Una URL y un `Authorization` deciden la respuesta. Apunta, sin el valor."""

    def __init__(self, validos: Mapping[str, set[str]] | None = None) -> None:
        # URL → valores de token que aceptan. Sin URL registrada: red caída.
        self.validos = {k: set(v) for k, v in (validos or {}).items()}
        self.llamadas: list[str] = []

    def http(self, method, url, *, headers=None, body=None):  # noqa: ANN001, ANN201
        self.llamadas.append(f"{method} {url}")
        if url not in self.validos:
            return cred.ProbeResult(None, "ConnectError")
        auth = (headers or {}).get("Authorization", "")
        token = auth.split(" ", 1)[1] if " " in auth else ""
        return cred.ProbeResult(200 if token in self.validos[url] else 401, "")

    def twg(self, *, workspace, repo, token, site, user):  # noqa: ANN001, ANN201
        return cred.ProbeResult(0 if token == _VALIDO else 1, "401 Unauthorized")

    def git_ls_remote(self, url, token, *, username="x-token-auth"):  # noqa: ANN001, ANN201
        self.llamadas.append(f"git {url}")
        return cred.ProbeResult(0 if token == _VALIDO else 128, "Authentication failed")


def _valores(**extra: str) -> dict[str, str]:
    base = {
        "VCS_PROVIDER": "github",
        "GITHUB_OWNER": "acme",
        "GITHUB_REPO": "app",
        "GITHUB_TOKEN": _VALIDO,
        "LLM_API_KEY": "llm-key",
    }
    base.update(extra)
    return base


# --- cobertura ----------------------------------------------------------------------


def test_toda_credencial_de_tercero_se_prueba_o_dice_por_que_no() -> None:
    terceros = {n for n, origen in entorno.origenes().items() if origen == "tercero"}
    sin_cubrir = terceros - cred.PROBADAS - set(cred.NO_SE_PRUEBAN)
    assert not sin_cubrir, f"tercero sin prueba ni motivo: {sorted(sin_cubrir)}"


def test_el_cluster_de_la_prueba_es_el_del_gateway() -> None:
    gateway = (_ROOT / "config" / "nan-gateway.yaml").read_text(encoding="utf-8")
    assert "api.nan.builders" in gateway
    assert cred.NAN_MODELS_URL.startswith("https://api.nan.builders/")


# --- pruebas ------------------------------------------------------------------------


def test_lo_que_se_prueba_depende_de_los_modulos_activos() -> None:
    io = FakeIO({_GITHUB: {_VALIDO}})
    nombres = [p.nombre for p in cred.probar(_valores(LLM_API_KEY=""), io)]
    # VCS y clúster siempre; LLM y Teams sin secretos; tokens opcionales vacíos no
    # se prueban. Los interruptores son diales (040 D9): manda lo que trae el entorno.
    assert nombres == ["GITHUB_TOKEN", "NAN_API_KEY"]
    encendido = _valores(
        TEAMS_BOT_TOKEN="bot",
        SANDBOX_GIT_TOKEN="otro",
        CLAUDE_GIT_TOKEN="otro",
    )
    nombres = [p.nombre for p in cred.probar(encendido, io)]
    assert {"LLM_API_KEY", "TEAMS_BOT_ID", "SANDBOX_GIT_TOKEN", "CLAUDE_GIT_TOKEN"} <= set(nombres)


def test_el_vcs_es_obligatorio_y_un_token_opcional_se_vacia_al_saltar() -> None:
    io = FakeIO({_GITHUB: {_VALIDO}})
    pruebas = {p.nombre: p for p in cred.probar(_valores(SANDBOX_GIT_TOKEN="malo"), io)}
    assert pruebas["GITHUB_TOKEN"].estado == "ok"
    assert pruebas["GITHUB_TOKEN"].obligatoria
    assert pruebas["SANDBOX_GIT_TOKEN"].estado == "rechazada"
    assert pruebas["SANDBOX_GIT_TOKEN"].vaciar_al_saltar


def test_nan_vacia_usa_la_del_llm_y_con_valor_se_prueba() -> None:
    io = FakeIO({cred.NAN_MODELS_URL: {"nan-buena"}})
    sin_valor = cred.probar_nan(cred.settings_de(_valores()), io, _valores())
    assert sin_valor.estado == "ok"
    assert io.llamadas == []
    mala = cred.probar_nan(cred.settings_de(_valores()), io, _valores(NAN_API_KEY="nan-mala"))
    assert mala.estado == "rechazada"
    buena = cred.probar_nan(cred.settings_de(_valores()), io, _valores(NAN_API_KEY="nan-buena"))
    assert buena.estado == "ok"
    nada = cred.probar_nan(cred.settings_de(_valores(LLM_API_KEY="")), io, {})
    assert nada.estado == "falta"


def test_la_red_caida_no_es_un_rechazo() -> None:
    prueba = cred.probar_github(cred.settings_de(_valores()), FakeIO())
    assert prueba.estado == "sin_probar"


@pytest.mark.parametrize(
    ("codigo", "estado"),
    [
        (200, "ok"),
        (401, "rechazada"),
        (403, "rechazada"),
        (404, "rechazada"),
        (408, "sin_probar"),
        (429, "sin_probar"),
        (500, "sin_probar"),
        (503, "sin_probar"),
    ],
)
def test_un_429_o_un_5xx_hablan_del_servicio_no_de_la_credencial(codigo: int, estado: str) -> None:
    """Un proveedor caído no pide la credencial ni la vacía al saltarla."""
    assert cred._http("X", cred.ProbeResult(codigo, "")).estado == estado


def _git_falso(tmp_path: Path, mensaje: str) -> dict[str, str]:
    script = tmp_path / "git"
    script.write_text(f"#!/bin/sh\necho '{mensaje}' >&2\nexit 128\n", encoding="utf-8")
    script.chmod(0o755)
    return {"PATH": f"{tmp_path}:/usr/bin:/bin"}


def test_un_fallo_de_red_de_git_no_es_un_rechazo(tmp_path: Path) -> None:
    """`git` sale con 128 tanto si no hay red como si rechaza el token."""
    sin_red = _git_falso(
        tmp_path,
        "fatal: unable to access 'https://github.com/acme/app.git/': "
        "Could not resolve host: github.com",
    )
    resultado = cred._run(["git", "ls-remote", "x"], sin_red)
    assert resultado.status is None
    settings = cred.settings_de(_valores())

    class SinRed(FakeIO):
        def git_ls_remote(self, url, token, *, username="x-token-auth"):  # noqa: ANN001, ANN201
            return resultado

    assert cred.probar_git("SANDBOX_GIT_TOKEN", "tok", settings, SinRed()).estado == "sin_probar"


def test_un_rechazo_de_git_sigue_siendo_un_rechazo(tmp_path: Path) -> None:
    entorno_git = _git_falso(
        tmp_path, "fatal: Authentication failed for 'https://github.com/acme/app.git/'"
    )
    assert cred._run(["git", "ls-remote", "x"], entorno_git).status == 128


def test_la_prueba_de_postgres_no_entra_por_loopback(monkeypatch: pytest.MonkeyPatch) -> None:
    """`127.0.0.1` y el socket son `trust` en la imagen: la prueba pasaría siempre."""
    vistos: list[list[str]] = []

    def run(argv, env, **kwargs):  # noqa: ANN001, ANN202
        vistos.append(argv)
        return cred.ProbeResult(0, "")

    monkeypatch.setattr(cred, "_run", run)
    cred.LiveIO(["docker", "compose"]).postgres(password="x", user="reviews", database="reviews")
    argv = vistos[0]
    assert argv[argv.index("-h") + 1] == "postgres"


# --- secretos internos (D5) ----------------------------------------------------------


def test_se_generan_los_internos_que_faltan_y_no_los_overrides() -> None:
    faltan = up.internos_a_generar({})
    assert "PANEL_SESSION_SECRET" not in faltan
    assert "CLAUDE_RUNNER_TOKEN" in faltan
    assert "POSTGRES_PASSWORD" in faltan
    # Vacío significa «usa el fichero del volumen»: rellenarlo lo cambiaría.
    assert "CLAUDE_GATEWAY_TOKEN" not in faltan
    # Una URL o el nombre de una cola no se inventan.
    assert "CLAUDE_RUNNER_URL" not in faltan
    assert "TEAMS_NOTICES_KEY" not in faltan
    # Los de tercero se piden, no se generan.
    assert "GITHUB_TOKEN" not in faltan


def test_una_password_nueva_de_postgres_arrastra_database_url() -> None:
    valores = {n: "ya-hay-valor" for n in up.internos_a_generar({}) if n != "POSTGRES_PASSWORD"}
    valores["DATABASE_URL"] = "postgresql://reviews:reviews@localhost:5432/reviews"
    cambios = up.generar_internos(valores, generar=lambda: "nueva")
    assert cambios == {
        "POSTGRES_PASSWORD": "nueva",
        "DATABASE_URL": "postgresql://reviews:nueva@localhost:5432/reviews",
    }


# --- pedir, probar y guardar (D4, D6) -----------------------------------------------


def _revisar(valores: dict[str, str], respuestas: list[str], *, interactivo: bool = True):  # noqa: ANN202
    pendientes = list(respuestas)
    dicho: list[str] = []
    preguntas: list[str] = []

    def pedir(texto: str) -> str:
        preguntas.append(texto)
        return pendientes.pop(0)

    revision = up.revisar_terceros(
        valores,
        FakeIO({_GITHUB: {_VALIDO}}),
        interactivo=interactivo,
        pedir=pedir,
        decir=dicho.append,
    )
    return revision, preguntas, "\n".join(dicho)


def test_sin_terminal_no_pregunta_y_lo_lista() -> None:
    revision, preguntas, _ = _revisar(_valores(GITHUB_TOKEN="caducado"), [], interactivo=False)
    assert preguntas == []
    assert [p.nombre for p in revision.bloqueantes] == ["GITHUB_TOKEN"]
    assert revision.cambios == {}


def test_con_terminal_pide_prueba_y_guarda_el_que_funciona() -> None:
    revision, preguntas, dicho = _revisar(_valores(GITHUB_TOKEN="caducado"), ["sigue-mal", _VALIDO])
    assert len(preguntas) == 2
    assert revision.cambios == {"GITHUB_TOKEN": _VALIDO}
    assert revision.bloqueantes == []
    assert "Tampoco vale" in dicho
    assert _VALIDO not in dicho and "caducado" not in dicho


def test_el_vcs_no_se_puede_saltar() -> None:
    revision, _, dicho = _revisar(_valores(GITHUB_TOKEN="caducado"), [""])
    assert [p.nombre for p in revision.bloqueantes] == ["GITHUB_TOKEN"]
    assert "No se puede saltar" in dicho


def test_saltar_un_opcional_lo_vacia_y_lo_apunta() -> None:
    revision, _, _ = _revisar(_valores(SANDBOX_GIT_TOKEN="malo"), [""])
    assert revision.cambios == {"SANDBOX_GIT_TOKEN": ""}
    assert [p.nombre for p in revision.saltadas] == ["SANDBOX_GIT_TOKEN"]
    assert revision.bloqueantes == []


def test_credenciales_genera_guarda_y_recuerda_el_commit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    texto = "\n".join(f"{k}={v}" for k, v in _valores(GITHUB_TOKEN="caducado").items())
    guardado: dict[str, str] = {}
    monkeypatch.setattr(entorno, "_entrada", lambda nombre: {"fichero": "secrets/dev.env"})
    monkeypatch.setattr(entorno, "_exigir_llave", lambda: None)
    monkeypatch.setattr(entorno, "_descifrar", lambda relativo: texto)

    def set_values(nombre: str, cambios: dict[str, str]) -> int:
        guardado.update(cambios)
        return 0

    monkeypatch.setattr(entorno, "set_values", set_values)
    dicho: list[str] = []
    codigo = up._credenciales(
        io=FakeIO({_GITHUB: {_VALIDO}}),
        interactivo=True,
        pedir=lambda _texto: _VALIDO,
        decir=dicho.append,
    )
    assert codigo == 0
    assert guardado["GITHUB_TOKEN"] == _VALIDO
    assert "CLAUDE_RUNNER_TOKEN" in guardado  # interno generado
    assert any("Haz commit" in linea for linea in dicho)
    assert not any(_VALIDO in linea for linea in dicho)


def test_credenciales_sin_terminal_sale_con_uno_y_no_guarda(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    completos = {n: "x" * 20 for n in up.internos_a_generar({})}
    texto = "\n".join(
        f"{k}={v}" for k, v in {**completos, **_valores(GITHUB_TOKEN="caducado")}.items()
    )
    llamadas: list[object] = []
    monkeypatch.setattr(entorno, "_entrada", lambda nombre: {"fichero": "secrets/dev.env"})
    monkeypatch.setattr(entorno, "_exigir_llave", lambda: None)
    monkeypatch.setattr(entorno, "_descifrar", lambda relativo: texto)
    monkeypatch.setattr(entorno, "set_values", lambda *a: llamadas.append(a) or 0)
    dicho: list[str] = []
    codigo = up._credenciales(
        io=FakeIO({_GITHUB: {_VALIDO}}), interactivo=False, decir=dicho.append
    )
    assert codigo == 1
    assert llamadas == []
    assert any("GITHUB_TOKEN" in linea for linea in dicho)


# --- LangSmith (079) ----------------------------------------------------------------


class LangSmithIO(FakeIO):
    """Responde como LangSmith a un lote vacío: 422 en la región de la clave, 403 fuera."""

    def __init__(self, regiones: Mapping[str, int | None]) -> None:
        super().__init__()
        self.regiones = dict(regiones)
        self.cabeceras: list[Mapping[str, str]] = []
        self.cuerpos: list[bytes | None] = []

    def http(self, method, url, *, headers=None, body=None):  # noqa: ANN001, ANN201
        self.llamadas.append(f"{method} {url}")
        self.cabeceras.append(dict(headers or {}))
        self.cuerpos.append(body)
        base = url.removesuffix("/runs/batch")
        return cred.ProbeResult(self.regiones.get(base), "ConnectError")


_UE, _US = (base for _region, base in cred.LANGSMITH_APIS)


def _langsmith(io: LangSmithIO, clave: str = "lsv2_tr_clave_de_prueba") -> object:
    return cred.probar_langsmith(cred.settings_de(_valores(LANGSMITH_API_KEY=clave)), io)


def test_langsmith_se_prueba_escribiendo_un_lote_vacio_en_la_ue() -> None:
    io = LangSmithIO({_UE: 422, _US: 403})
    prueba = _langsmith(io)
    assert (prueba.estado, prueba.detalle) == ("ok", "aceptada en la región UE (HTTP 422)")
    assert io.llamadas == [f"POST {_UE}/runs/batch"]
    assert io.cabeceras[0]["x-api-key"] == "lsv2_tr_clave_de_prueba"
    assert io.cuerpos[0] == b'{"post":[],"patch":[]}'
    assert "lsv2_tr" not in prueba.detalle


def test_langsmith_dice_la_region_en_la_que_vale() -> None:
    io = LangSmithIO({_UE: 403, _US: 422})
    prueba = _langsmith(io)
    assert (prueba.estado, prueba.detalle) == ("ok", "aceptada en la región EE. UU. (HTTP 422)")
    assert len(io.llamadas) == 2


def test_langsmith_rechazada_en_las_dos_regiones() -> None:
    prueba = _langsmith(LangSmithIO({_UE: 403, _US: 403}))
    assert prueba.estado == "rechazada"


def test_langsmith_sin_red_queda_sin_probar() -> None:
    prueba = _langsmith(LangSmithIO({_UE: None, _US: 422}))
    assert prueba.estado == "sin_probar"


def test_langsmith_solo_se_prueba_si_el_entorno_trae_la_clave() -> None:
    io = LangSmithIO({_UE: 422})
    sin_clave = [p.nombre for p in cred.probar(_valores(), io)]
    assert "LANGSMITH_API_KEY" not in sin_clave
    con_clave = cred.probar(_valores(LANGSMITH_API_KEY="lsv2_tr_clave_de_prueba"), io)
    prueba = next(p for p in con_clave if p.nombre == "LANGSMITH_API_KEY")
    assert prueba.estado == "ok"
    assert prueba.si_se_salta == "las reviews no dejarán traza en LangSmith"
