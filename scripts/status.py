#!/usr/bin/env python3
"""Estado del stack y de las credenciales con las que habla con otros sistemas.

No imprime valores secretos. Una credencial se prueba con una lectura: un GET,
un ``SELECT 1`` o un ``git ls-remote``. Los secretos compartidos (webhook,
decision, sesion, bearer interno) no tienen un tercero al que preguntar: se
contrastan con el servicio en marcha. Sin la credencial debe responder 401; con
ella, pasar esa comprobacion. No se encola una review ni se lanza una verificacion.

``make status`` sale con codigo 1 si falta una credencial de un modulo activo o
si una prueba la rechaza. Un modulo apagado no cuenta como fallo.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import subprocess
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from agent_review.models_config import ModelsConfigError, load_models_config, role_dials
from agent_review.settings import Settings, clone_token, integration_present, is_missing
from agent_review.stack_file import read_file

# `credenciales.py` vive al lado: las pruebas de terceros son las mismas que usa
# `make up` (037 D4).
sys.path.insert(0, str(Path(__file__).resolve().parent))
import credenciales  # noqa: E402
from credenciales import LiveIO, ProbeResult  # noqa: E402

__all__ = ["LiveIO", "ProbeResult"]

ROOT = Path(__file__).resolve().parents[1]
_FAIL = frozenset({"falta", "fallo"})
# Puertos que compose no publica. Solo orientan: el estado real sale de `ps`.
_INTERNAL = {
    "sandbox-runner": "red interna sandbox-runner:8099",
    "claude-runner": "red interna claude-runner:8098",
    "teams-bot": "red interna teams-bot:3978",
    "postgres": "red interna postgres:5432",
    "redis": "red interna redis:6379",
    "worker": "sin puerto",
    "fix-worker": "sin puerto",
    "eval-worker": "sin puerto",
    "analista": "sin puerto",
    "juez": "sin puerto",
    "analista-gateway": "red interna analista-gateway:4100",
}
_JUMPHOSTS = ("api", "worker", "web", "fix-worker", "sandbox-runner", "claude-runner")


@dataclass(frozen=True)
class ServiceInfo:
    name: str
    state: str
    health: str
    profiles: tuple[str, ...]
    published: tuple[str, ...]


@dataclass(frozen=True)
class Row:
    section: str
    level: str
    name: str
    detail: str


def redact_url(url: str) -> str:
    """URL sin la contrasena. Un valor vacio no se disfraza de configurado."""
    raw = url.strip()
    if not raw:
        return ""
    parts = urlsplit(raw)
    if parts.username is None and parts.password is None:
        return raw
    host = parts.hostname or ""
    port = f":{parts.port}" if parts.port else ""
    user = f"{parts.username}:***@" if parts.username else "***@"
    return urlunsplit((parts.scheme, f"{user}{host}{port}", parts.path, "", ""))


def parse_ps(blob: str) -> dict[str, tuple[str, str, tuple[str, ...]]]:
    """``docker compose ps --format json``: una linea JSON por contenedor."""
    found: dict[str, tuple[str, str, tuple[str, ...]]] = {}
    for line in blob.splitlines():
        line = line.strip()
        if not line:
            continue
        item = json.loads(line)
        urls: list[str] = []
        for publisher in item.get("Publishers") or []:
            port = int(publisher.get("PublishedPort") or 0)
            if port <= 0:
                continue
            url = f"http://127.0.0.1:{port}"
            if url not in urls:
                urls.append(url)
        found[str(item.get("Service") or "")] = (
            str(item.get("State") or ""),
            str(item.get("Health") or ""),
            tuple(urls),
        )
    return found


def services_from_config(payload: Mapping[str, object]) -> list[tuple[str, tuple[str, ...]]]:
    services = payload.get("services")
    if not isinstance(services, dict):
        return []
    listed: list[tuple[str, tuple[str, ...]]] = []
    for name, spec in services.items():
        profiles: tuple[str, ...] = ()
        if isinstance(spec, dict):
            raw = spec.get("profiles") or ()
            if isinstance(raw, list):
                profiles = tuple(str(item) for item in raw)
        listed.append((str(name), profiles))
    return listed


def stack_rows(
    defined: list[tuple[str, tuple[str, ...]]],
    running_ps: Mapping[str, tuple[str, str, tuple[str, ...]]],
) -> list[Row]:
    rows: list[Row] = []
    for name, profiles in defined:
        state, health, published = running_ps.get(name, ("missing", "", ()))
        where = ", ".join(published) if published else _INTERNAL.get(name, "sin puerto")
        if state == "missing":
            if profiles:
                rows.append(
                    Row(
                        "contenedores",
                        "omitido",
                        name,
                        f"perfil {', '.join(profiles)} apagado",
                    )
                )
            else:
                rows.append(Row("contenedores", "aviso", name, f"no creado  {where}"))
            continue
        health_bit = f" ({health})" if health else ""
        detail = f"{state}{health_bit}  {where}"
        if state != "running" or health == "unhealthy":
            level = "fallo"
        elif health == "starting":
            level = "aviso"
        else:
            level = "ok"
        rows.append(Row("contenedores", level, name, detail))
    return rows


def _configured_secret(value: str) -> bool:
    return not is_missing(value)


def _plain(section: str, name: str, value: str, *, redacted: str | None = None) -> Row:
    shown = value.strip() if redacted is None else redacted
    if not shown:
        return Row(section, "falta", name, "sin configurar")
    return Row(section, "ok", name, shown)


def _auth_row(
    section: str,
    name: str,
    without: ProbeResult,
    with_secret: ProbeResult,
    *,
    ok_status: frozenset[int],
    ok_detail: str,
) -> Row:
    """El servicio exige la credencial y la nuestra la atraviesa."""
    if without.status is None:
        return Row(section, "aviso", name, f"configurado; no alcanzable ({without.detail})")
    if without.status != 401:
        return Row(
            section,
            "aviso",
            name,
            f"configurado; el servicio no exige credencial (HTTP {without.status})",
        )
    if with_secret.status is None:
        return Row(
            section,
            "aviso",
            name,
            f"configurado; no alcanzable ({with_secret.detail})",
        )
    if with_secret.status == 401:
        return Row(section, "fallo", name, "credencial rechazada")
    if with_secret.status not in ok_status:
        return Row(
            section,
            "aviso",
            name,
            f"configurado; respuesta no concluyente (HTTP {with_secret.status})",
        )
    return Row(section, "ok", name, ok_detail)


def _hit(
    io: LiveIO,
    services: list[ServiceInfo],
    method: str,
    host_url: str | None,
    internal_url: str,
    *,
    headers: Mapping[str, str] | None = None,
    body: bytes | None = None,
) -> ProbeResult:
    if host_url:
        return io.http(method, host_url, headers=headers, body=body)
    running = {item.name for item in services if item.state == "running"}
    host = next((name for name in _JUMPHOSTS if name in running), None)
    if host is None:
        return ProbeResult(None, "ningun contenedor en la red")
    return io.container_http(host, method, internal_url, headers=headers, body=body)


def _published(services: list[ServiceInfo], name: str) -> str | None:
    for item in services:
        if item.name == name and item.published:
            return item.published[0]
    return None


def _running(services: list[ServiceInfo], name: str) -> bool:
    return any(item.name == name and item.state == "running" for item in services)


def build_rows(
    settings: Settings,
    services: list[ServiceInfo],
    io: LiveIO,
    dotenv: Mapping[str, str],
) -> list[Row]:
    rows = _service_rows(services)
    rows.extend(_postgres_rows(settings, services, io, dotenv))
    rows.extend(_redis_rows(settings, services, io))
    rows.extend(_vcs_rows(settings, io))
    rows.extend(_webhook_rows(settings, services, io))
    rows.extend(_decision_rows(settings, services, io))
    rows.extend(_llm_rows(settings, io))
    rows.extend(_nan_rows(settings, io, dotenv))
    rows.extend(_sandbox_rows(settings, services, io))
    rows.extend(_teams_rows(settings, services, io))
    rows.extend(_claude_rows(settings, services, io))
    rows.extend(_panel_rows(settings, services, io))
    return rows


def _service_rows(services: list[ServiceInfo]) -> list[Row]:
    return stack_rows(
        [(item.name, item.profiles) for item in services],
        {
            item.name: (item.state, item.health, item.published)
            for item in services
            if item.state != "missing"
        },
    )


def _postgres_rows(
    settings: Settings,
    services: list[ServiceInfo],
    io: LiveIO,
    dotenv: Mapping[str, str],
) -> list[Row]:
    section = "Postgres"
    url = settings.database_url
    rows = [_plain(section, "DATABASE_URL", url, redacted=redact_url(url))]
    password = dotenv.get("POSTGRES_PASSWORD", "").strip()
    from_url = urlsplit(url).password or ""
    if password and from_url and password != from_url:
        rows.append(
            Row(
                section,
                "aviso",
                "POSTGRES_PASSWORD",
                "no coincide con la de DATABASE_URL; la prueba usa POSTGRES_PASSWORD",
            )
        )
    elif not password:
        password = from_url
    if not password or is_missing(password):
        rows.append(Row(section, "falta", "POSTGRES_PASSWORD", "sin configurar"))
        return rows
    parts = urlsplit(url)
    user = parts.username or "reviews"
    database = parts.path.lstrip("/") or "reviews"
    if not _running(services, "postgres"):
        rows.append(Row(section, "aviso", "POSTGRES_PASSWORD", "configurado; contenedor parado"))
        return rows
    result = io.postgres(password=password, user=user, database=database)
    if result.status == 0:
        rows.append(Row(section, "ok", "POSTGRES_PASSWORD", "aceptada (select 1)"))
    elif result.status is None:
        rows.append(Row(section, "aviso", "POSTGRES_PASSWORD", f"configurado; {result.detail}"))
    else:
        rows.append(Row(section, "fallo", "POSTGRES_PASSWORD", result.detail or "rechazada"))
    return rows


def _redis_rows(settings: Settings, services: list[ServiceInfo], io: LiveIO) -> list[Row]:
    section = "Redis"
    url = settings.redis_url
    shown = redact_url(url)
    if not shown:
        return [Row(section, "falta", "REDIS_URL", "sin configurar")]
    if not _running(services, "redis"):
        return [Row(section, "aviso", "REDIS_URL", f"{shown}  contenedor parado")]
    result = io.redis(password=urlsplit(url).password or "")
    if result.status == 0:
        return [Row(section, "ok", "REDIS_URL", f"{shown}  PONG")]
    return [Row(section, "fallo", "REDIS_URL", result.detail or "redis no respondio PONG")]


def _vcs_rows(settings: Settings, io: LiveIO) -> list[Row]:
    if settings.vcs_provider == "github":
        return _github_rows(settings, io)
    return _bitbucket_rows(settings, io)


def _github_rows(settings: Settings, io: LiveIO) -> list[Row]:
    section = "GitHub"
    rows = [
        _plain(section, "GITHUB_OWNER", settings.github_owner),
        _plain(section, "GITHUB_REPO", settings.github_repo),
        _plain(section, "GITHUB_API_URL", settings.github_api_url),
    ]
    rows.append(_row(section, credenciales.probar_github(settings, io)))
    return rows


def _bitbucket_rows(settings: Settings, io: LiveIO) -> list[Row]:
    section = "Bitbucket"
    rows = [
        _plain(section, "BITBUCKET_WORKSPACE", settings.bitbucket_workspace),
        _plain(section, "BITBUCKET_REPO", settings.bitbucket_repo),
        _plain(section, "TWG_SITE", settings.twg_site),
        _plain(section, "TWG_USER", settings.twg_user),
    ]
    rows.append(_row(section, credenciales.probar_bitbucket(settings, io)))
    return rows


_NIVEL = {"ok": "ok", "falta": "falta", "rechazada": "fallo", "sin_probar": "aviso"}


def _row(section: str, prueba: credenciales.Prueba, *, name: str | None = None) -> Row:
    """Fila de `make status` a partir del veredicto de `credenciales`."""
    return Row(section, _NIVEL[prueba.estado], name or prueba.nombre, prueba.detalle)


def _webhook_rows(settings: Settings, services: list[ServiceInfo], io: LiveIO) -> list[Row]:
    section = "CI (webhook)"
    secret = settings.tooling_webhook_secret
    if not _configured_secret(secret):
        return [Row(section, "falta", "TOOLING_WEBHOOK_SECRET", "sin configurar")]
    body = b"{}"
    signature = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    without, with_secret = _pair(
        io,
        services,
        "POST",
        _join(_published(services, "api"), "/webhook/tooling"),
        "http://api:8000/webhook/tooling",
        body=body,
        headers={"X-Reviews-Signature": signature},
    )
    return [
        _auth_row(
            section,
            "TOOLING_WEBHOOK_SECRET",
            without,
            with_secret,
            ok_status=frozenset({400}),
            ok_detail="la firma coincide; el cuerpo vacio no encola nada",
        )
    ]


def _decision_rows(settings: Settings, services: list[ServiceInfo], io: LiveIO) -> list[Row]:
    section = "Decision"
    secret = settings.reviews_decision_token
    if not _configured_secret(secret):
        return [Row(section, "falta", "REVIEWS_DECISION_TOKEN", "sin configurar")]
    body = b"{}"
    without, with_secret = _pair(
        io,
        services,
        "POST",
        _join(_published(services, "api"), "/reviews/status-probe/decision"),
        "http://api:8000/reviews/status-probe/decision",
        body=body,
        headers={"Authorization": f"Bearer {secret}"},
    )
    return [
        _auth_row(
            section,
            "REVIEWS_DECISION_TOKEN",
            without,
            with_secret,
            ok_status=frozenset({400}),
            ok_detail="el bearer coincide; el cuerpo vacio no decide nada",
        )
    ]


def _join(base: str | None, path: str) -> str | None:
    if not base:
        return None
    return f"{base.rstrip('/')}{path}"


def _pair(
    io: LiveIO,
    services: list[ServiceInfo],
    method: str,
    host_url: str | None,
    internal_url: str,
    *,
    body: bytes | None = None,
    headers: Mapping[str, str],
) -> tuple[ProbeResult, ProbeResult]:
    without = _hit(io, services, method, host_url, internal_url, body=body)
    with_secret = _hit(io, services, method, host_url, internal_url, headers=headers, body=body)
    return without, with_secret


def _llm_rows(settings: Settings, io: LiveIO) -> list[Row]:
    section = "LLM"
    # El interruptor es un dial (040 D9): se prueba si el entorno trae los secretos.
    if not integration_present(settings, "llm_reviewer_enabled"):
        return [Row(section, "omitido", "LLM_REVIEWER_ENABLED", "sin secretos de modelos")]
    try:
        load_models_config(settings.models_registry)
    except ModelsConfigError as exc:
        return [Row(section, "fallo", "models_registry", str(exc).splitlines()[0][:180])]
    roles = ", ".join(
        f"{role}={model}"
        for role, model in role_dials(settings).items()
        if model and model != "off"
    )
    rows = [_plain(section, "models_registry", roles or "sin modelo en los diales")]
    for variable, _base, _valor in credenciales.claves_llm(settings):
        rows.append(_row(section, credenciales.probar_llm(settings, io, variable)))
    return rows


def _nan_rows(settings: Settings, io: LiveIO, dotenv: Mapping[str, str]) -> list[Row]:
    """`NAN_API_KEY` no es campo de `Settings`: la lee `nan-gateway` del `.env`."""
    return [_row("Clúster (nan-gateway)", credenciales.probar_nan(settings, io, dotenv))]


def _sandbox_rows(settings: Settings, services: list[ServiceInfo], io: LiveIO) -> list[Row]:
    section = "Sandbox"
    rows: list[Row] = []
    url = settings.sandbox_runner_url.strip() or (
        "http://sandbox-runner:8099" if _running(services, "sandbox-runner") else ""
    )
    if not settings.sandbox_runner_url.strip():
        detail = "sin configurar"
        if url:
            detail = "sin configurar; la prueba usa el DNS interno del compose"
        rows.append(Row(section, "falta", "SANDBOX_RUNNER_URL", detail))
    else:
        rows.append(Row(section, "ok", "SANDBOX_RUNNER_URL", url))
    token = settings.sandbox_runner_token
    if not _configured_secret(token):
        rows.append(Row(section, "falta", "SANDBOX_RUNNER_TOKEN", "sin configurar"))
    elif not url:
        rows.append(
            Row(section, "aviso", "SANDBOX_RUNNER_TOKEN", "configurado; no hay URL que probar")
        )
    else:
        target = f"{url.rstrip('/')}/workspaces/status-probe/file?path=README"
        host = target if _host_reachable(url) else None
        without = _hit(io, services, "GET", host, target)
        with_secret = _hit(
            io,
            services,
            "GET",
            host,
            target,
            headers={"Authorization": f"Bearer {token}"},
        )
        rows.append(
            _auth_row(
                section,
                "SANDBOX_RUNNER_TOKEN",
                without,
                with_secret,
                # 410: el id no existe. 404: el fichero no esta. Los dos pasan el bearer.
                ok_status=frozenset({404, 410}),
                ok_detail="el bearer coincide; no hay ese workspace",
            )
        )
    if not integration_present(settings, "sandbox_enabled"):
        rows.append(
            Row(section, "omitido", "SANDBOX_ENABLED", "sin token de clonado (git y registro)")
        )
        return rows
    rows.extend(
        _git_token_rows(section, "SANDBOX_GIT_TOKEN", settings.sandbox_git_token, settings, io)
    )
    rows.extend(_registry_rows(settings, io))
    return rows


def _host_reachable(url: str) -> bool:
    host = (urlsplit(url).hostname or "").lower()
    return host in {"localhost", "127.0.0.1", "::1"}


def _git_token_rows(
    section: str, name: str, token: str, settings: Settings, io: LiveIO
) -> list[Row]:
    return [_row(section, credenciales.probar_git(name, token, settings, io))]


def _registry_rows(settings: Settings, io: LiveIO) -> list[Row]:
    section = "Sandbox"
    rows = [
        _plain(section, "SANDBOX_REGISTRY_USER", settings.sandbox_registry_user.strip()),
        _plain(section, "SANDBOX_REGISTRY_HOST", settings.sandbox_registry_host.strip()),
    ]
    rows.append(_row(section, credenciales.probar_registro(settings, io)))
    return rows


def _teams_rows(settings: Settings, services: list[ServiceInfo], io: LiveIO) -> list[Row]:
    section = "Teams"
    if not integration_present(settings, "teams_enabled"):
        return [Row(section, "omitido", "TEAMS_ENABLED", "sin secretos del bot")]
    rows = [
        _plain(section, "TEAMS_BOT_ID", settings.teams_bot_id),
        _plain(section, "TEAMS_BOT_TENANT_ID", settings.teams_bot_tenant_id),
        _plain(section, "TEAMS_NOTICES_KEY", settings.teams_notices_key),
    ]
    for prueba in credenciales.probar_teams(settings, io):
        if prueba.nombre == "TEAMS_BOT_TOKEN":
            rows.append(_row(section, prueba))
    shared = settings.teams_bot_shared_secret
    if not _configured_secret(shared):
        rows.append(Row(section, "falta", "TEAMS_BOT_SHARED_SECRET", "sin configurar"))
        return rows
    without, with_secret = _pair(
        io,
        services,
        "GET",
        _join(_published(services, "teams-bot"), "/healthz"),
        f"http://teams-bot:{settings.teams_bot_port}/healthz",
        headers={"Authorization": f"Bearer {shared}"},
    )
    rows.append(
        _auth_row(
            section,
            "TEAMS_BOT_SHARED_SECRET",
            without,
            with_secret,
            ok_status=frozenset({200}),
            ok_detail="el bearer coincide",
        )
    )
    return rows


def _claude_rows(settings: Settings, services: list[ServiceInfo], io: LiveIO) -> list[Row]:
    # Sin mirar el motor: es un dial de la base de datos (039) y el worker monta los
    # dos motores siempre (036 D3), así que el runner tiene que contestar igual.
    section = "Claude"
    url = settings.claude_runner_url.strip() or (
        "http://claude-runner:8098" if _running(services, "claude-runner") else ""
    )
    rows = []
    if not settings.claude_runner_url.strip():
        rows.append(Row(section, "falta", "CLAUDE_RUNNER_URL", "sin configurar"))
    else:
        rows.append(Row(section, "ok", "CLAUDE_RUNNER_URL", url))
    token = settings.claude_runner_token
    if not _configured_secret(token):
        rows.append(Row(section, "falta", "CLAUDE_RUNNER_TOKEN", "sin configurar"))
    elif not url:
        rows.append(Row(section, "aviso", "CLAUDE_RUNNER_TOKEN", "configurado; no hay URL"))
    else:
        target = f"{url.rstrip('/')}/session"
        host = target if _host_reachable(url) else None
        without = _hit(io, services, "GET", host, target)
        with_secret = _hit(
            io,
            services,
            "GET",
            host,
            target,
            headers={"Authorization": f"Bearer {token}"},
        )
        rows.append(
            _auth_row(
                section,
                "CLAUDE_RUNNER_TOKEN",
                without,
                with_secret,
                ok_status=frozenset({200}),
                ok_detail="el bearer coincide",
            )
        )
    rows.extend(_clone_credential_rows(section, settings, io))
    return rows


def _clone_credential_rows(section: str, settings: Settings, io: LiveIO) -> list[Row]:
    """`CLAUDE_GIT_TOKEN` si está puesto; si no, el token de VCS que ya publica."""
    if _configured_secret(settings.claude_git_token):
        return _git_token_rows(section, "CLAUDE_GIT_TOKEN", settings.claude_git_token, settings, io)
    name = "GITHUB_TOKEN" if settings.vcs_provider == "github" else "TWG_BBC_TOKEN"
    token = clone_token(settings)
    if not _configured_secret(token):
        return [Row(section, "falta", name, "sin configurar; el checkout de Claude lo reutiliza")]
    rows = _git_token_rows(section, name, token, settings, io)
    if rows and rows[0].level == "ok":
        return [Row(section, "ok", name, "el checkout de Claude lo reutiliza; " + rows[0].detail)]
    return rows


def _panel_rows(settings: Settings, services: list[ServiceInfo], io: LiveIO) -> list[Row]:
    section = "Panel"
    active = settings.panel_enabled or _running(services, "web")
    if not active:
        return [Row(section, "omitido", "PANEL_ENABLED", "apagado")]
    rows: list[Row] = []
    setup = _hit(
        io,
        services,
        "GET",
        _join(_published(services, "web"), "/api/setup"),
        "http://web:8090/api/setup",
    )
    state = _hit(
        io,
        services,
        "GET",
        _join(_published(services, "web"), "/api/state"),
        "http://web:8090/api/state",
    )
    if setup.status is None:
        rows.append(Row(section, "aviso", "cuentas", f"no alcanzable ({setup.detail})"))
    elif setup.status != 200:
        rows.append(Row(section, "aviso", "cuentas", f"HTTP {setup.status}"))
    elif state.status != 401:
        rows.append(Row(section, "aviso", "cuentas", "el panel no exige sesión"))
    else:
        rows.append(Row(section, "ok", "cuentas", "la entrada es nombre y contraseña"))
    console = settings.sandbox_console_token
    if not _configured_secret(console):
        rows.append(Row(section, "falta", "SANDBOX_CONSOLE_TOKEN", "sin configurar"))
        return rows
    url = settings.sandbox_runner_url.strip() or (
        "http://sandbox-runner:8099" if _running(services, "sandbox-runner") else ""
    )
    if not url:
        rows.append(
            Row(section, "aviso", "SANDBOX_CONSOLE_TOKEN", "configurado; no hay URL del runner")
        )
        return rows
    target = f"{url.rstrip('/')}/verify/status-probe/console"
    host = target if _host_reachable(url) else None
    without = _hit(io, services, "GET", host, target)
    with_secret = _hit(
        io, services, "GET", host, target, headers={"Authorization": f"Bearer {console}"}
    )
    rows.append(
        _auth_row(
            section,
            "SANDBOX_CONSOLE_TOKEN",
            without,
            with_secret,
            ok_status=frozenset({404}),
            ok_detail="el bearer coincide; no hay esa consola",
        )
    )
    return rows


def render(rows: list[Row]) -> str:
    lines = [
        "== status ==",
        "Prueba de lectura: no imprime secretos ni encola reviews.",
        "Un secreto compartido vale si el servicio responde 401 sin el y deja pasar con el.",
        "",
    ]
    current = ""
    for row in rows:
        if row.section != current:
            if current:
                lines.append("")
            current = row.section
            lines.append(f"-- {current} --")
        lines.append(f"  [{row.level}]".ljust(13) + f"{row.name:<24} {row.detail}")
    lines.append("")
    return "\n".join(lines)


def exit_code(rows: list[Row]) -> int:
    return 1 if any(row.level in _FAIL for row in rows) else 0


def _read_dotenv(path: Path) -> dict[str, str]:
    return read_file(path)


def _env_files() -> tuple[Path, Path]:
    """`.env` solo lleva la contraseña de Postgres (050); las credenciales están
    en `data/stack.env`, que gana si una clave está en los dos."""
    return (ROOT / ".env", ROOT / "data" / "stack.env")


def _load_stack(compose: list[str]) -> list[ServiceInfo]:
    config = subprocess.run(
        [*compose, "config", "--format", "json"],
        capture_output=True,
        text=True,
        check=False,
        cwd=ROOT,
    )
    if config.returncode != 0:
        raise RuntimeError("docker compose config fallo")
    defined = services_from_config(json.loads(config.stdout))
    ps = subprocess.run(
        [*compose, "ps", "-a", "--format", "json"],
        capture_output=True,
        text=True,
        check=False,
        cwd=ROOT,
    )
    if ps.returncode != 0:
        raise RuntimeError("docker compose ps fallo")
    live = parse_ps(ps.stdout)
    services: list[ServiceInfo] = []
    for name, profiles in defined:
        state, health, published = live.get(name, ("missing", "", ()))
        services.append(
            ServiceInfo(
                name=name,
                state=state,
                health=health,
                profiles=profiles,
                published=published,
            )
        )
    return services


def main() -> int:
    os.chdir(ROOT)
    compose = os.environ.get("COMPOSE", "docker compose").split()
    files = _env_files()
    dotenv = {key: value for path in files for key, value in _read_dotenv(path).items()}
    settings = Settings(_env_file=files)
    try:
        services = _load_stack(compose)
    except (RuntimeError, json.JSONDecodeError, OSError) as exc:
        rows = [Row("contenedores", "aviso", "docker", str(exc)[:180])]
        rows.extend(build_rows(settings, [], LiveIO(compose), dotenv))
        print(render(rows), end="")
        return exit_code(rows)
    rows = build_rows(settings, services, LiveIO(compose), dotenv)
    print(render(rows), end="")
    return exit_code(rows)


if __name__ == "__main__":
    raise SystemExit(main())
