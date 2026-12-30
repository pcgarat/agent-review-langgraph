#!/usr/bin/env python3
"""Pruebas de las credenciales de terceros, sin el stack en marcha (037 D4, §4.2).

Cada prueba se registra por nombre de variable en :data:`PRUEBAS` y hace una
lectura contra el sistema que emite la credencial: un ``GET``, un ``git
ls-remote`` o ``twg bb repo get``. No imprime valores. La usan ``make status``
(para pintar filas) y ``make up`` (para decidir qué pedir).

Qué se prueba lo deciden los módulos activos de ``Settings``, no el motor: una
prueba que no aplica no aparece. Los secretos internos no están aquí: no hay un
tercero al que preguntar y ``make status`` los contrasta con el stack levantado.
"""

from __future__ import annotations

import base64
import os
import subprocess
import tempfile
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Protocol
from urllib.parse import quote

import httpx

from agent_review.models_config import (
    _REFERENCE,
    ModelsConfigError,
    env_for,
    load_models_config,
    resolved_api_key,
)
from agent_review.settings import Settings, integration_present, is_missing

ROOT = Path(__file__).resolve().parents[1]
_TIMEOUT_S = 8.0
# Lo que `nan-gateway` usa para hablar con el clúster (config/nan-gateway.yaml).
NAN_MODELS_URL = "https://api.nan.builders/v1/models"
# APIs regionales de LangSmith (079). La clave solo vale en la región de su
# organización; la nuestra es la UE (079 Q1), así que se prueba primero.
LANGSMITH_APIS: tuple[tuple[str, str], ...] = (
    ("UE", "https://eu.api.smith.langchain.com"),
    ("EE. UU.", "https://api.smith.langchain.com"),
)
# Un lote vacío: con una clave buena, LangSmith responde 422 («empty batch») sin
# crear nada; con una mala o de otra región, 403. Comprobado el 2026-12-21.
_LANGSMITH_LOTE_VACIO = b'{"post":[],"patch":[]}'
_LANGSMITH_ACEPTADA = frozenset({200, 202, 422})

_PROBE_PY = """
import os, urllib.error, urllib.request
body = os.environ.get("PROBE_BODY", "")
req = urllib.request.Request(
    os.environ["PROBE_URL"],
    data=body.encode() if body else None,
    method=os.environ.get("PROBE_METHOD", "GET"),
)
for env_name, header in (
    ("PROBE_AUTHORIZATION", "Authorization"),
    ("PROBE_SIGNATURE", "X-Reviews-Signature"),
    ("PROBE_PANEL", "X-Panel-Session"),
):
    value = os.environ.get(env_name, "")
    if value:
        req.add_header(header, value)
try:
    with urllib.request.urlopen(req, timeout=8) as resp:
        print(resp.status)
except urllib.error.HTTPError as exc:
    print(exc.code)
except Exception as exc:
    print("ERR", type(exc).__name__)
"""


@dataclass(frozen=True)
class ProbeResult:
    """Resultado de una prueba. ``status`` es un HTTP o un codigo de proceso.

    ``None`` significa que no hubo respuesta (red, binario, contenedor). ``detail``
    ya va redactado: quien lo rellena no mete el secreto.
    """

    status: int | None
    detail: str = ""


class LiveIO:
    """Pruebas reales. Los secretos viajan por entorno, no por la linea de comandos."""

    def __init__(self, compose: list[str]) -> None:
        self._compose = compose

    def http(
        self,
        method: str,
        url: str,
        *,
        headers: Mapping[str, str] | None = None,
        body: bytes | None = None,
    ) -> ProbeResult:
        try:
            response = httpx.request(
                method,
                url,
                headers=dict(headers or {}),
                content=body,
                timeout=_TIMEOUT_S,
                follow_redirects=False,
            )
        except httpx.HTTPError as exc:
            return ProbeResult(None, type(exc).__name__)
        return ProbeResult(response.status_code, "")

    def container_http(
        self,
        service: str,
        method: str,
        url: str,
        *,
        headers: Mapping[str, str] | None = None,
        body: bytes | None = None,
    ) -> ProbeResult:
        incoming = dict(headers or {})
        env = os.environ.copy()
        env.update(
            {
                "PROBE_URL": url,
                "PROBE_METHOD": method,
                "PROBE_BODY": body.decode() if body else "",
                "PROBE_AUTHORIZATION": incoming.get("Authorization", ""),
                "PROBE_SIGNATURE": incoming.get("X-Reviews-Signature", ""),
                "PROBE_PANEL": incoming.get("X-Panel-Session", ""),
            }
        )
        argv = [
            *self._compose,
            "exec",
            "-T",
            "-e",
            "PROBE_URL",
            "-e",
            "PROBE_METHOD",
            "-e",
            "PROBE_BODY",
            "-e",
            "PROBE_AUTHORIZATION",
            "-e",
            "PROBE_SIGNATURE",
            "-e",
            "PROBE_PANEL",
            service,
            "python",
            "-c",
            _PROBE_PY,
        ]
        result = _run(argv, env)
        if result.status is not None and result.status >= 100 and not result.detail:
            return result
        if result.status is None:
            return result
        return ProbeResult(None, result.detail or "sin respuesta")

    def postgres(self, *, password: str, user: str, database: str) -> ProbeResult:
        env = os.environ.copy()
        env["PGPASSWORD"] = password
        argv = [
            *self._compose,
            "exec",
            "-T",
            "-e",
            "PGPASSWORD",
            "postgres",
            "psql",
            # Por la IP de la red de compose: a `127.0.0.1` y al socket la imagen
            # los deja entrar sin contraseña (`trust`), y la prueba pasaría siempre.
            "-h",
            "postgres",
            "-U",
            user,
            "-d",
            database,
            "-c",
            "select 1",
        ]
        return _run(argv, env, redact=[password])

    def redis(self, *, password: str) -> ProbeResult:
        env = os.environ.copy()
        argv = [*self._compose, "exec", "-T"]
        if password:
            env["REDISCLI_AUTH"] = password
            argv.extend(["-e", "REDISCLI_AUTH"])
        argv.extend(["redis", "redis-cli", "ping"])
        return _run(argv, env, redact=[password])

    def twg(self, *, workspace: str, repo: str, token: str, site: str, user: str) -> ProbeResult:
        env = os.environ.copy()
        env["TWG_BBC_TOKEN"] = token
        if site:
            env["TWG_SITE"] = site
        if user:
            env["TWG_USER"] = user
        argv = [
            "twg",
            "bb",
            "repo",
            "get",
            repo,
            "-w",
            workspace,
            "-r",
            repo,
            "--output",
            "json",
            "--output-summary",
            "none",
        ]
        return _run(argv, env, redact=[token], timeout=20.0)

    def git_ls_remote(self, url: str, token: str, *, username: str = "x-token-auth") -> ProbeResult:
        # Askpass evita el token en la URL, que git repetiria en el error.
        with tempfile.TemporaryDirectory() as tmp:
            askpass = Path(tmp) / "askpass"
            askpass.write_text(
                "#!/bin/sh\n"
                'case "$1" in\n'
                "  Username*) printf '%s\\n' \"$STATUS_GIT_USER\" ;;\n"
                "  *) printf '%s\\n' \"$STATUS_GIT_TOKEN\" ;;\n"
                "esac\n",
                encoding="utf-8",
            )
            askpass.chmod(0o700)
            env = os.environ.copy()
            env["STATUS_GIT_TOKEN"] = token
            env["STATUS_GIT_USER"] = username
            env["GIT_ASKPASS"] = str(askpass)
            env["GIT_TERMINAL_PROMPT"] = "0"
            return _run(["git", "ls-remote", url, "HEAD"], env, redact=[token], timeout=20.0)


def _run(
    argv: list[str],
    env: Mapping[str, str],
    *,
    redact: list[str] | None = None,
    timeout: float = _TIMEOUT_S,
) -> ProbeResult:
    try:
        completed = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            env=dict(env),
            timeout=timeout,
            check=False,
            cwd=ROOT,
        )
    except subprocess.TimeoutExpired:
        return ProbeResult(None, "tiempo agotado")
    except FileNotFoundError:
        return ProbeResult(None, "binario ausente")
    if completed.returncode == 0:
        text = (completed.stdout or "").strip()
        # El salto HTTP dentro del contenedor imprime solo el codigo.
        if text.isdigit():
            return ProbeResult(int(text), "")
        if text.startswith("ERR "):
            return ProbeResult(None, text.split(maxsplit=1)[1])
        return ProbeResult(0, "")
    message = _redact((completed.stderr or completed.stdout or "").strip(), redact or [])
    first = message.splitlines()[0][:180] if message else "fallo"
    if _es_de_red(message):
        # Sin respuesta del otro lado: «no se pudo probar», no «rechazada».
        return ProbeResult(None, first)
    return ProbeResult(completed.returncode, first)


def _redact(text: str, secrets: list[str]) -> str:
    redacted = text
    for secret in secrets:
        if len(secret) >= 4:
            redacted = redacted.replace(secret, "***")
    return redacted


# --- pruebas por variable ------------------------------------------------------

Estado = Literal["ok", "falta", "rechazada", "sin_probar"]


@dataclass(frozen=True)
class Prueba:
    """Veredicto sobre una credencial de tercero.

    ``falta`` y ``rechazada`` se piden; ``sin_probar`` (red, faltan datos para
    probar) solo avisa. ``si_se_salta`` es lo que deja de funcionar. Una prueba
    ``obligatoria`` no se puede saltar (sin VCS no hay review). ``vaciar_al_saltar``:
    saltarla la deja vacía y se usa lo que hay por defecto.
    """

    nombre: str
    estado: Estado
    detalle: str
    si_se_salta: str = ""
    obligatoria: bool = False
    vaciar_al_saltar: bool = False


class IO(Protocol):
    def http(
        self,
        method: str,
        url: str,
        *,
        headers: Mapping[str, str] | None = None,
        body: bytes | None = None,
    ) -> ProbeResult: ...

    def twg(
        self, *, workspace: str, repo: str, token: str, site: str, user: str
    ) -> ProbeResult: ...

    def git_ls_remote(
        self, url: str, token: str, *, username: str = "x-token-auth"
    ) -> ProbeResult: ...


# Respuestas que hablan del servicio, no de la credencial: no se piden ni se vacían.
_HTTP_DE_PASO = frozenset({408, 429})

# Fallos de red de `git`, `twg` o `docker compose exec`. Salen con un código como
# cualquier rechazo (git, 128), así que :func:`_run` los reconoce por el texto.
# Solo deciden «no se pudo probar»: nunca dan una credencial por buena.
_FALLOS_DE_RED = (
    "could not resolve host",
    "failed to connect",
    "connection refused",
    "connection timed out",
    "operation timed out",
    "network is unreachable",
    "temporary failure in name resolution",
    "no route to host",
    "the requested url returned error: 5",
)


def _es_de_red(detalle: str) -> bool:
    texto = detalle.lower()
    return any(marca in texto for marca in _FALLOS_DE_RED)


def _http(nombre: str, result: ProbeResult, *, ok: frozenset[int] = frozenset({200})) -> Prueba:
    if result.status is None:
        return Prueba(nombre, "sin_probar", f"configurado; no se pudo probar ({result.detail})")
    if result.status in ok:
        return Prueba(nombre, "ok", f"aceptada (HTTP {result.status})")
    if result.status in {401, 403}:
        return Prueba(nombre, "rechazada", f"credencial rechazada (HTTP {result.status})")
    if result.status in _HTTP_DE_PASO or result.status >= 500:
        return Prueba(
            nombre, "sin_probar", f"configurado; el servicio respondió HTTP {result.status}"
        )
    return Prueba(nombre, "rechazada", f"HTTP {result.status}")


def probar_github(settings: Settings, io: IO) -> Prueba:
    nombre = "GITHUB_TOKEN"
    token = settings.github_token
    if is_missing(token):
        return Prueba(nombre, "falta", "sin configurar")
    owner = settings.github_owner.strip()
    repo = settings.github_repo.strip()
    if not owner or not repo:
        return Prueba(nombre, "sin_probar", "configurado; falta owner o repo para probarlo")
    base = (settings.github_api_url or "https://api.github.com").rstrip("/")
    result = io.http(
        "GET",
        f"{base}/repos/{quote(owner)}/{quote(repo)}",
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "agent-review-status",
        },
    )
    return _http(nombre, result)


def probar_bitbucket(settings: Settings, io: IO) -> Prueba:
    nombre = "TWG_BBC_TOKEN"
    token = settings.twg_bbc_token
    if is_missing(token):
        return Prueba(nombre, "falta", "sin configurar")
    workspace = settings.bitbucket_workspace.strip()
    repo = settings.bitbucket_repo.strip()
    if not workspace or not repo:
        return Prueba(nombre, "sin_probar", "configurado; falta workspace o repo para probarlo")
    result = io.twg(
        workspace=workspace,
        repo=repo,
        token=token,
        site=settings.twg_site.strip(),
        user=settings.twg_user.strip(),
    )
    if result.detail == "binario ausente":
        return _http(nombre, _bitbucket_rest(io, workspace, repo, token, settings.twg_user.strip()))
    if result.status == 0:
        return Prueba(nombre, "ok", "twg bb repo get acepto el token")
    if result.status is None:
        return Prueba(nombre, "sin_probar", f"configurado; {result.detail}")
    return Prueba(nombre, "rechazada", result.detail or "twg rechazo el token")


def _bitbucket_rest(io: IO, workspace: str, repo: str, token: str, user: str) -> ProbeResult:
    url = f"https://api.bitbucket.org/2.0/repositories/{quote(workspace)}/{quote(repo)}"
    bearer = io.http("GET", url, headers={"Authorization": f"Bearer {token}"})
    if bearer.status != 401 or not user:
        return bearer
    encoded = base64.b64encode(f"{user}:{token}".encode()).decode()
    return io.http("GET", url, headers={"Authorization": f"Basic {encoded}"})


def claves_llm(settings: Settings) -> Iterator[tuple[str, str, str]]:
    """`(variable, base_url, valor)` de cada clave del LLM, una vez por variable.

    La variable sale de la referencia `${VAR}` de cada proveedor del registro
    (`models_registry`, 040 D7; aquí, el de `settings`). Un registro roto no da
    claves: no se publica y el worker no lo monta.
    """
    try:
        config = load_models_config(settings.models_registry)
    except ModelsConfigError:
        return
    env = env_for(settings)
    vistas: set[str] = set()
    for provider in config.providers.values():
        reference = _REFERENCE.match(provider.api_key.strip())
        if reference is None or reference.group(1) in vistas:
            continue
        vistas.add(reference.group(1))
        yield reference.group(1), provider.base_url.rstrip("/"), resolved_api_key(provider, env)


def probar_llm(settings: Settings, io: IO, nombre: str) -> Prueba:
    for variable, base, valor in claves_llm(settings):
        if variable != nombre:
            continue
        if not valor or is_missing(valor):
            return Prueba(nombre, "falta", "sin configurar")
        result = io.http("GET", f"{base}/models", headers={"Authorization": f"Bearer {valor}"})
        return _http(nombre, result)
    return Prueba(nombre, "sin_probar", "ningún proveedor la usa")


def probar_nan(settings: Settings, io: IO, valores: Mapping[str, str]) -> Prueba:
    """La clave de `nan-gateway`. Vacía, el gateway usa `LLM_API_KEY` (compose)."""
    nombre = "NAN_API_KEY"
    valor = valores.get(nombre, "").strip()
    if not valor or is_missing(valor):
        if not is_missing(settings.llm_api_key):
            return Prueba(nombre, "ok", "vacía; el gateway usa LLM_API_KEY")
        return Prueba(nombre, "falta", "sin configurar (ni LLM_API_KEY)")
    result = io.http("GET", NAN_MODELS_URL, headers={"Authorization": f"Bearer {valor}"})
    return _http(nombre, result)


def probar_teams(settings: Settings, io: IO) -> list[Prueba]:
    pruebas: list[Prueba] = []
    for nombre, valor in (
        ("TEAMS_BOT_ID", settings.teams_bot_id),
        ("TEAMS_BOT_TENANT_ID", settings.teams_bot_tenant_id),
    ):
        if not valor.strip():
            pruebas.append(Prueba(nombre, "falta", "sin configurar"))
    token = settings.teams_bot_token
    if is_missing(token):
        pruebas.append(Prueba("TEAMS_BOT_TOKEN", "falta", "sin configurar"))
        return pruebas
    if pruebas:
        pruebas.append(
            Prueba("TEAMS_BOT_TOKEN", "sin_probar", "configurado; falta id o tenant para probarlo")
        )
        return pruebas
    body = (
        f"grant_type=client_credentials&client_id={quote(settings.teams_bot_id.strip())}"
        f"&client_secret={quote(token)}"
        "&scope=https%3A%2F%2Fapi.botframework.com%2F.default"
    ).encode()
    result = io.http(
        "POST",
        f"https://login.microsoftonline.com/{quote(settings.teams_bot_tenant_id.strip())}"
        "/oauth2/v2.0/token",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        body=body,
    )
    pruebas.append(_http("TEAMS_BOT_TOKEN", result))
    return pruebas


def probar_langsmith(settings: Settings, io: IO) -> Prueba:
    """La clave «Tracing Only» solo escribe: se prueba con un lote vacío (079 D3).

    No lee el dial `langsmith_endpoint` (vive en la base, no en el entorno): prueba
    las dos regiones y dice en cuál vale. Un rechazo en una región no es definitivo
    hasta probar la otra; un fallo de red o del servicio corta y queda sin probar.
    """
    nombre = "LANGSMITH_API_KEY"
    clave = settings.langsmith_api_key
    if is_missing(clave):
        return Prueba(nombre, "falta", "sin configurar")
    for region, base in LANGSMITH_APIS:
        result = io.http(
            "POST",
            f"{base}/runs/batch",
            headers={"x-api-key": clave, "Content-Type": "application/json"},
            body=_LANGSMITH_LOTE_VACIO,
        )
        if result.status in _LANGSMITH_ACEPTADA:
            return Prueba(nombre, "ok", f"aceptada en la región {region} (HTTP {result.status})")
        if result.status not in {401, 403}:
            return _http(nombre, result, ok=_LANGSMITH_ACEPTADA)
    return Prueba(nombre, "rechazada", "credencial rechazada en todas las regiones")


def probar_git(nombre: str, token: str, settings: Settings, io: IO) -> Prueba:
    """`git ls-remote` del repo configurado con `token`, sin ponerlo en la URL."""
    if is_missing(token):
        return Prueba(nombre, "falta", "sin configurar")
    if settings.vcs_provider == "github":
        repo = settings.configured_repo()
        host = "https://github.com"
        username = "x-access-token"
    else:
        if settings.bitbucket_workspace.strip() and settings.bitbucket_repo.strip():
            repo = f"{settings.bitbucket_workspace.strip()}/{settings.bitbucket_repo.strip()}"
        else:
            repo = settings.configured_repo()
        host = "https://bitbucket.org"
        username = "x-token-auth"
    if not repo:
        return Prueba(nombre, "sin_probar", "configurado; falta owner/repo para probar el clon")
    result = io.git_ls_remote(f"{host}/{repo}.git", token, username=username)
    if result.status == 0:
        return Prueba(nombre, "ok", "ls-remote acepto el token")
    if result.status is None:
        return Prueba(nombre, "sin_probar", f"configurado; {result.detail}")
    return Prueba(nombre, "rechazada", result.detail or "git rechazo el token")


def registry_host(settings: Settings) -> str:
    """Host para el que está emitido el token. No sale del perfil publicado."""
    return settings.sandbox_registry_host.strip()


def probar_registro(settings: Settings, io: IO) -> Prueba:
    nombre = "SANDBOX_REGISTRY_TOKEN"
    user = settings.sandbox_registry_user.strip()
    token = settings.sandbox_registry_token
    host = registry_host(settings)
    if is_missing(token):
        return Prueba(nombre, "falta", "sin configurar")
    if not user:
        return Prueba(nombre, "sin_probar", "configurado; falta el usuario")
    if not host:
        return Prueba(nombre, "sin_probar", "configurado; falta SANDBOX_REGISTRY_HOST")
    url = f"https://{host}/v2/"
    without = io.http("GET", url)
    encoded = base64.b64encode(f"{user}:{token}".encode()).decode()
    with_secret = io.http("GET", url, headers={"Authorization": f"Basic {encoded}"})
    if without.status == 200 and with_secret.status == 200:
        return Prueba(nombre, "sin_probar", "el registro no exige credencial")
    if without.status is None or with_secret.status is None:
        detail = without.detail if without.status is None else with_secret.detail
        return Prueba(nombre, "sin_probar", f"configurado; no alcanzable ({detail})")
    if without.status != 401:
        return Prueba(
            nombre,
            "sin_probar",
            f"configurado; el servicio no exige credencial (HTTP {without.status})",
        )
    if with_secret.status == 401:
        return Prueba(nombre, "rechazada", "credencial rechazada")
    if with_secret.status != 200:
        return Prueba(
            nombre,
            "sin_probar",
            f"configurado; respuesta no concluyente (HTTP {with_secret.status})",
        )
    return Prueba(nombre, "ok", "el registro acepto el usuario")


# Las que `probar` puede devolver. Con `NO_SE_PRUEBAN`, cubren todas las `tercero`.
PROBADAS = frozenset(
    {
        "GITHUB_TOKEN",
        "TWG_BBC_TOKEN",
        "LLM_API_KEY",
        "NAN_API_KEY",
        "TEAMS_BOT_ID",
        "TEAMS_BOT_TENANT_ID",
        "TEAMS_BOT_TOKEN",
        "LANGSMITH_API_KEY",
        "SANDBOX_GIT_TOKEN",
        "CLAUDE_GIT_TOKEN",
        "SANDBOX_REGISTRY_TOKEN",
    }
)

# Credenciales de tercero que no se prueban al arrancar, con el motivo. Una
# `tercero` nueva tiene que estar en `probar` o aquí (lo comprueba un test).
NO_SE_PRUEBAN: Mapping[str, str] = {
    "ANALYST_GITHUB_TOKEN": "la comprueba el analista al lanzar una sesión (090)",
    "TWG_TOKEN": "es de Fase 4 (`twg jira`): nada la usa hoy",
}


def settings_de(valores: Mapping[str, str]) -> Settings:
    """`Settings` construidos solo con `valores` (el `dev.env` descifrado)."""
    campos = Settings.model_fields
    datos = {k.lower(): v for k, v in valores.items() if k.lower() in campos}
    return Settings(_env_file=None, **datos)


def probar(valores: Mapping[str, str], io: IO) -> list[Prueba]:
    """Las pruebas que aplican con estos valores, en orden estable.

    VCS siempre (obligatoria). LLM y Teams si el entorno trae sus secretos: el
    interruptor es un dial y se enciende sin reiniciar (040 D9). `NAN_API_KEY`
    siempre: el gateway arranca siempre (037 D2). Los tokens opcionales de
    clonado y del registro, solo si tienen valor.
    """
    settings = settings_de(valores)
    pruebas: list[Prueba] = []
    vcs = (
        probar_github(settings, io)
        if settings.vcs_provider == "github"
        else probar_bitbucket(settings, io)
    )
    pruebas.append(_con(vcs, "no arranca: sin VCS no hay review", obligatoria=True))
    if integration_present(settings, "llm_reviewer_enabled"):
        for variable, _base, _valor in claves_llm(settings):
            pruebas.append(
                _con(probar_llm(settings, io, variable), "el motor llm no estará disponible")
            )
    pruebas.append(
        _con(
            probar_nan(settings, io, valores),
            "el destino «clúster» del motor claude no estará disponible",
        )
    )
    if integration_present(settings, "teams_enabled"):
        for prueba in probar_teams(settings, io):
            pruebas.append(_con(prueba, "el canal de Teams no funcionará"))
    if integration_present(settings, "langsmith_enabled"):
        pruebas.append(
            _con(probar_langsmith(settings, io), "las reviews no dejarán traza en LangSmith")
        )
    opcionales = (
        ("SANDBOX_GIT_TOKEN", settings.sandbox_git_token),
        ("CLAUDE_GIT_TOKEN", settings.claude_git_token),
    )
    for nombre, valor in opcionales:
        if not is_missing(valor):
            pruebas.append(
                _con(
                    probar_git(nombre, valor, settings, io),
                    "se vacía y se usa el token de VCS o el clon anónimo",
                    vaciar=True,
                )
            )
    if not is_missing(settings.sandbox_registry_token):
        pruebas.append(
            _con(
                probar_registro(settings, io),
                "se vacía; el sandbox no podrá bajar la imagen",
                vaciar=True,
            )
        )
    return pruebas


def _con(
    prueba: Prueba, si_se_salta: str, *, obligatoria: bool = False, vaciar: bool = False
) -> Prueba:
    return Prueba(
        prueba.nombre,
        prueba.estado,
        prueba.detalle,
        si_se_salta=si_se_salta,
        obligatoria=obligatoria,
        vaciar_al_saltar=vaciar,
    )


def probar_valor(nombre: str, valor: str, valores: Mapping[str, str], io: IO) -> Prueba | None:
    """Prueba `valor` como `nombre`, con el resto de valores como contexto."""
    candidatos = {**valores, nombre: valor}
    return next((p for p in probar(candidatos, io) if p.nombre == nombre), None)
