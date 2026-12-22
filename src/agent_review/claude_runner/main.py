"""Proceso `claude-runner` (025 R4, ADR-0028).

Checkout en un volumen propio y subproceso `claude` con entorno cerrado. El
worker pide el stdout por HTTP; este proceso no escribe el artefacto. El fetch
puede usar el token de VCS (ADR-0032) y el subproceso `claude` no lo hereda.
"""

from __future__ import annotations

import hmac
import json
import logging
import os
import pwd
import shutil
import threading
from collections.abc import Sequence
from pathlib import Path

import uvicorn
from fastapi import FastAPI, Header, HTTPException, Query, status
from pydantic import BaseModel, Field, field_validator

from agent_review.adapters.claude_cli import (
    CHILD_USER,
    SubprocessClaudeRunner,
    TokenCheck,
    check_token,
)
from agent_review.adapters.text_utils import redact_text
from agent_review.claude_activity import ClaudeActivity
from agent_review.claude_backend import (
    ResolvedBackend,
    child_gateway_env,
    gateway_domain,
    gateway_healthy,
    load_gateway_token,
    resolve_backend,
)
from agent_review.claude_runner.checkout import CheckoutError, checkout_directory, prepare_checkout
from agent_review.claude_session import (
    CHILD_TOKEN_ENV,
    clear_session,
    load_token,
    session_active,
)
from agent_review.git_remote import GitRefError
from agent_review.ports.claude import (
    ClaudeCeiling,
    ClaudeClusterLimited,
    ClaudeProcessCrashed,
    ClaudeQuotaExceeded,
)
from agent_review.settings import (
    CLAUDE_MODELS,
    CLAUDE_PANEL_TIMEOUT_MAX_S,
    CLAUDE_PANEL_TIMEOUT_MIN_S,
    CLAUDE_PANEL_TURNS_MAX,
    CLAUDE_PANEL_TURNS_MIN,
    Settings,
    clone_token,
    get_settings,
    is_missing,
    require_claude_runner_secrets,
)

logger = logging.getLogger(__name__)

# Tras cargar Settings, el proceso no conserva estos valores en su copia del
# entorno. **No basta**: el kernel guarda el entorno de arranque en
# `/proc/1/environ`, que sigue siendo legible por root. La defensa real es que el
# hijo no sea root (ver `CHILD_USER` en `adapters/claude_cli.py`).
_SECRET_ENV = (
    "CLAUDE_GIT_TOKEN",
    "CLAUDE_GATEWAY_TOKEN",
    "CLAUDE_RUNNER_TOKEN",
    "CLAUDE_CHECK_TOKEN",
    "TWG_BBC_TOKEN",
    "GITHUB_TOKEN",
    "TEAMS_BOT_TOKEN",
    "TEAMS_BOT_SHARED_SECRET",
    "REVIEWS_DECISION_TOKEN",
)

_locks_guard = threading.Lock()
_checkout_locks: dict[str, threading.Lock] = {}
# Una comprobación del token a la vez: comparten el directorio de estado del CLI.
_check_lock = threading.Lock()


class RunBody(BaseModel):
    repo: str
    pr_id: int = Field(ge=1)
    head_sha: str
    base_sha: str
    # Vacío: manda el entorno de este proceso. El worker manda el dial publicado.
    max_turns: int | None = Field(
        default=None, ge=CLAUDE_PANEL_TURNS_MIN, le=CLAUDE_PANEL_TURNS_MAX
    )
    timeout_s: float | None = Field(
        default=None, ge=CLAUDE_PANEL_TIMEOUT_MIN_S, le=CLAUDE_PANEL_TIMEOUT_MAX_S
    )
    # Modelo del CLI de esta review (036 D15): `claude` o uno del clúster. Vacío:
    # el valor inicial de este proceso (`CLAUDE_MODEL`, o el destino de entorno).
    model: str | None = Field(default=None, max_length=64)
    # Prompt publicado del rol `cli`, con el hueco `{base_sha}` (041). Vacío: fábrica.
    instructions: str = Field(default="", max_length=12_000)

    @field_validator("model")
    @classmethod
    def _known_model(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        if value.strip() not in CLAUDE_MODELS:
            raise ValueError(f"modelo desconocido: debe ser uno de {sorted(CLAUDE_MODELS)}")
        return value.strip()


class RunResponse(BaseModel):
    stdout: str


class CheckBody(BaseModel):
    # Vacío: se prueba el token guardado. Con valor: el que el panel va a guardar.
    token: str | None = Field(default=None, max_length=4096)


class CheckResponse(BaseModel):
    valid: bool
    detail: str


def build_app(settings: Settings | None = None) -> FastAPI:
    current = settings or get_settings()
    app = FastAPI(title="Claude Runner", version="0.1.0")

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/session")
    def session(
        authorization: str | None = Header(default=None),
        model: str | None = Query(default=None, max_length=64),
    ) -> dict[str, object]:
        """¿Puede correr el CLI con `model`? Si el fichero caducó, lo retira.

        `reason` es `session` (falta el token de Anthropic) o `gateway` (el
        gateway del clúster no responde). El worker aparca con ese motivo. Sin
        `model`, el valor inicial de este proceso. No devuelve el token.
        """
        _verify_token(current, authorization)
        backend = _backend_or_422(model, current)
        blocker = _session_blocker(current, backend)
        return {"active": blocker is None, "reason": blocker}

    @app.post("/session/check", response_model=CheckResponse)
    def session_check(
        body: CheckBody, authorization: str | None = Header(default=None)
    ) -> CheckResponse:
        """¿Funciona el token con una llamada real? (037 §4.3)

        Un turno y un prompt trivial contra Anthropic, sea cual sea el destino
        elegido. No borra nada: quien pregunta decide. Lo usan `make up` y el panel
        al guardar; no se llama en cada review. Abre con el bearer del runner o con
        el de solo comprobación (`CLAUDE_CHECK_TOKEN`), que es el que tiene el panel.
        """
        _verify_check_token(current, authorization)
        candidate = (body.token or "").strip() or load_token(_session_path(current))
        if not candidate:
            return CheckResponse(valid=False, detail="no hay token guardado")
        result = check_session_token(current, candidate)
        return CheckResponse(valid=result.valid, detail=result.detail)

    @app.post("/run", response_model=RunResponse)
    def run(body: RunBody, authorization: str | None = Header(default=None)) -> RunResponse:
        _verify_token(current, authorization)
        logger.info("claude %s#%s @ %s", body.repo, body.pr_id, body.head_sha)
        token = load_token(_session_path(current))
        credential = clone_token(current)
        secrets = [credential, current.claude_runner_token, token or ""]
        backend = resolve_backend(body.model, current)
        logger.info("modelo del CLI: %s", backend.model or "claude")
        try:
            upstream_env, domains, upstream_secrets, quota_is_cluster = _upstream(
                current, token, backend
            )
            secrets = [credential, current.claude_runner_token, *upstream_secrets]
            directory = checkout_directory(
                _workspace_root(current), repo=body.repo, head_sha=body.head_sha
            )
            with _directory_lock(directory):
                max_turns, timeout_s = resolve_ceilings(
                    current, max_turns=body.max_turns, timeout_s=body.timeout_s
                )
                # La skill diffea contra el merge-base, no contra la punta de
                # la rama destino que manda el worker.
                merge_base = prepare_checkout(
                    directory,
                    repo=body.repo,
                    head_sha=body.head_sha,
                    base_sha=body.base_sha,
                    git_token=credential,
                    provider=current.vcs_provider,
                    timeout_s=timeout_s,
                )
                extra = dict(upstream_env)
                config_dir = _config_dir(current)
                write_runner_settings(
                    config_dir,
                    workspace_root=_workspace_root(current),
                    allowed_domains=domains,
                    secret_files=_secret_files(current),
                )
                ensure_bundled_skill(config_dir)
                # El hijo no es root: necesita poder leer la config (la skill) y
                # escribir su estado de sesión. El checkout lo sigue escribiendo
                # git como root; el hijo solo lo lee.
                _grant_child(config_dir)
                extra["CLAUDE_CONFIG_DIR"] = str(config_dir)
                # El CLI escribe su estado en `HOME`, y el proceso corre como
                # root: un `HOME` dentro de la config ya cedida evita dejar al
                # hijo sin sitio donde escribir.
                home = config_dir / "home"
                home.mkdir(parents=True, exist_ok=True)
                _grant_child(home)
                extra["HOME"] = str(home)
                # `/tmp` del contenedor es de root (`1777` lo deja escribir, pero
                # el sandbox lo vuelve a montar). Un TMPDIR propio evita depender
                # de los permisos del `/tmp` compartido.
                tmp = config_dir / "tmp"
                tmp.mkdir(parents=True, exist_ok=True)
                _grant_child(tmp)
                extra["TMPDIR"] = str(tmp)
                # La imagen trae el binario. Una review no debe sustituirlo.
                extra["DISABLE_UPDATES"] = "1"
                activity = ClaudeActivity(
                    _session_path(current),
                    repo=body.repo,
                    pr_id=body.pr_id,
                    head_sha=body.head_sha,
                )
                activity.start()

                def _line(text: str) -> None:
                    activity.append(redact_text(text, secrets))

                try:
                    stdout = SubprocessClaudeRunner(
                        argv_prefix=[current.claude_bin],
                        max_turns=max_turns,
                        timeout_s=timeout_s,
                        extra_env=extra,
                        cwd=directory,
                        redact=secrets,
                        user=CHILD_USER,
                        quota_is_cluster=quota_is_cluster,
                    ).run(
                        repo=body.repo,
                        pr_id=body.pr_id,
                        head_sha=body.head_sha,
                        base_sha=merge_base,
                        on_line=_line,
                        instructions=body.instructions.strip() or None,
                    )
                finally:
                    activity.finish()
        except GitRefError as exc:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, _safe(str(exc), secrets)) from exc
        except CheckoutError as exc:
            raise HTTPException(status.HTTP_502_BAD_GATEWAY, _safe(str(exc), secrets)) from exc
        except ClaudeCeiling as exc:
            raise HTTPException(status.HTTP_504_GATEWAY_TIMEOUT, _safe(str(exc), secrets)) from exc
        except ClaudeQuotaExceeded as exc:
            raise HTTPException(
                status.HTTP_429_TOO_MANY_REQUESTS, _safe(str(exc), secrets)
            ) from exc
        except ClaudeClusterLimited as exc:
            # No es el 429 del cupo de Anthropic: el worker lo espera un rato.
            raise HTTPException(
                status.HTTP_503_SERVICE_UNAVAILABLE, _safe(str(exc), secrets)
            ) from exc
        except ClaudeProcessCrashed as exc:
            rejected = _reject_session_if_invalid(current, token, backend)
            if rejected is not None:
                raise HTTPException(status.HTTP_409_CONFLICT, rejected) from exc
            raise HTTPException(status.HTTP_502_BAD_GATEWAY, _safe(str(exc), secrets)) from exc
        return RunResponse(stdout=redact_text(stdout, secrets))

    return app


def check_session_token(settings: Settings, token: str) -> TokenCheck:
    """Llamada real de un turno con `token`, en un estado del CLI aparte.

    No comparte `CLAUDE_CONFIG_DIR` con las reviews: una comprobación a la vez
    y sin pisar el estado de una review en curso.
    """
    root = Path(settings.claude_workspace_root).resolve().parent / "claude-check"
    with _check_lock:
        home = root / "home"
        tmp = root / "tmp"
        for path in (root, home, tmp):
            path.mkdir(parents=True, exist_ok=True)
        root.chmod(0o700)
        _grant_child(root)
        result = check_token(
            argv_prefix=[settings.claude_bin],
            extra_env={
                CHILD_TOKEN_ENV: token,
                "CLAUDE_CONFIG_DIR": str(root),
                "HOME": str(home),
                "TMPDIR": str(tmp),
                "DISABLE_UPDATES": "1",
            },
            cwd=home,
            user=CHILD_USER,
            redact=[token],
        )
    logger.info(
        "comprobacion del token de Claude: %s",
        "vale" if result.valid else ("no vale" if result.conclusive else "sin respuesta"),
    )
    return result


def _reject_session_if_invalid(
    settings: Settings, token: str | None, backend: ResolvedBackend
) -> str | None:
    """Tras una caída sin motivo clasificado, ¿era el token? (037 D7)

    Solo con el destino Anthropic y un token guardado: con el clúster el hijo no
    usa el token. Si la comprobación lo rechaza de forma concluyente, retira la
    sesión y devuelve la pista. Si vale, o no se pudo comprobar (tiempo agotado,
    cupo, la API caída), `None` y la caída sigue siendo una caída: un fallo
    pasajero no borra un token bueno.

    Solo se retira si el fichero sigue guardando **ese** token: el panel puede
    haber guardado otro mientras esta review corría o esperaba a comprobar.
    """
    if not token or backend.kind != "anthropic":
        return None
    try:
        result = check_session_token(settings, token)
    except Exception:  # noqa: BLE001 - la caída original manda
        logger.exception("No se pudo comprobar el token tras la caida")
        return None
    if result.valid:
        return None
    if not result.conclusive:
        logger.warning("No se pudo comprobar el token tras la caida: se conserva")
        return None
    if not clear_session(_session_path(settings), only_if=token):
        logger.info("El token rechazado ya no es el guardado; se conserva el nuevo")
        return None
    logger.warning("El token de Claude no vale; se retira la sesion")
    return _safe(f"sesion de Claude rechazada: {result.detail}", [token])


def resolve_ceilings(
    settings: Settings, *, max_turns: int | None, timeout_s: float | None
) -> tuple[int, float]:
    """El cuerpo manda si viene. Si no, el entorno de este proceso."""
    return (
        settings.claude_max_turns if max_turns is None else max_turns,
        settings.claude_timeout_s if timeout_s is None else timeout_s,
    )


def _workspace_root(settings: Settings) -> Path:
    return Path(settings.claude_workspace_root)


def _session_path(settings: Settings) -> Path:
    return Path(settings.claude_session_path)


def _backend_or_422(model: str | None, settings: Settings) -> ResolvedBackend:
    try:
        return resolve_backend(model, settings)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc


def _session_blocker(settings: Settings, backend: ResolvedBackend) -> str | None:
    """Anthropic mira el token. El clúster mira el health del gateway."""
    if backend.kind == "gateway":
        return None if gateway_healthy(settings.claude_gateway_url) else "gateway"
    return None if session_active(_session_path(settings)) else "session"


def _upstream(
    settings: Settings, token: str | None, backend: ResolvedBackend
) -> tuple[dict[str, str], list[str], list[str], bool]:
    """Entorno de auth, dominio de la jaula, secretos y si un 429 se reencola.

    Con el clúster el hijo no recibe el token OAuth aunque el fichero exista.
    El bool es ese 429: no es el cupo de Anthropic.
    """
    gateway_token = load_gateway_token(settings)
    if backend.kind == "anthropic":
        # El master key no entra en el hijo, pero el volumen está montado: se
        # redacta igual por si aparece en la salida.
        extra = {CHILD_TOKEN_ENV: token} if token else {}
        return extra, ["api.anthropic.com"], [token or "", gateway_token], False
    url = settings.claude_gateway_url.strip()
    if not url or not gateway_token:
        raise ClaudeProcessCrashed("el destino del cluster no tiene URL o token")
    try:
        domain = gateway_domain(url)
    except ValueError as exc:
        raise ClaudeProcessCrashed("CLAUDE_GATEWAY_URL no tiene host") from exc
    extra = child_gateway_env(url=url, token=gateway_token, model=backend.model)
    return extra, [domain], [gateway_token], True


def _verify_token(settings: Settings, authorization: str | None) -> None:
    token = settings.claude_runner_token.strip()
    if is_missing(token):
        return
    expected = f"Bearer {token}"
    if not authorization or not hmac.compare_digest(expected, authorization):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Token del runner invalido")


def _verify_check_token(settings: Settings, authorization: str | None) -> None:
    """El bearer del runner o el de solo comprobación. Sin ninguno, abierto (dev)."""
    accepted = [
        f"Bearer {value.strip()}"
        for value in (settings.claude_runner_token, settings.claude_check_token)
        if not is_missing(value)
    ]
    if not accepted:
        return
    if authorization and any(hmac.compare_digest(item, authorization) for item in accepted):
        return
    raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Token del runner invalido")


def _directory_lock(directory: Path) -> threading.Lock:
    key = str(directory)
    with _locks_guard:
        lock = _checkout_locks.get(key)
        if lock is None:
            lock = threading.Lock()
            _checkout_locks[key] = lock
        return lock


def _bundled_skill() -> Path:
    override = os.environ.get("CLAUDE_SKILL_SOURCE", "").strip()
    if override:
        return Path(override)
    return Path("/opt/claude-skills/ce-code-review")


def _config_dir(settings: Settings) -> Path:
    """Config del CLI fuera del árbol del PR, para no cargar su `.claude/`."""
    path = Path(settings.claude_workspace_root).resolve().parent / "claude-config"
    path.mkdir(parents=True, exist_ok=True)
    path.chmod(0o700)
    return path


def _safe(text: str, secrets: list[str]) -> str:
    return redact_text(text, secrets)[-500:]


def _drop_secret_env() -> None:
    for key in _SECRET_ENV:
        os.environ.pop(key, None)


def _grant_child(path: Path) -> None:
    """Deja `path` al alcance del usuario sin privilegios del hijo.

    Recorre lo que hay dentro (la config ya trae la skill copiada) porque un
    directorio `0700` de root no se puede atravesar. No toca el checkout: lo lee
    el sandbox, que ve el mundo con `--ro-bind / /`.
    """
    if os.geteuid() != 0:
        return
    try:
        entry = pwd.getpwnam(CHILD_USER)
    except KeyError:  # pragma: no cover - lo valida `require_child_user`
        return
    for target in (path, *path.rglob("*")):
        try:
            os.chown(target, entry.pw_uid, entry.pw_gid)
        except OSError:
            logger.warning("no se pudo ceder %s al hijo (%s)", target, CHILD_USER)


def _secret_files(settings: Settings) -> list[str]:
    """Ficheros con secretos que la jaula no lee. El hijo recibe lo suyo por entorno."""
    path = settings.claude_gateway_token_file.strip()
    return [path] if path else []


def runner_sandbox_settings(
    *,
    workspace_root: Path,
    allowed_domains: Sequence[str] = ("api.anthropic.com",),
    secret_files: Sequence[str] = (),
) -> dict[str, object]:
    """Sandbox obligatorio: un dominio, sin salir, checkout no escribible."""
    return {
        "sandbox": {
            "enabled": True,
            "failIfUnavailable": True,
            "allowUnsandboxedCommands": False,
            # Docker no deja montar un /proc nuevo. Sin esto cada Bash muere
            # antes de git. La jaula ve los procesos del contenedor.
            "enableWeakerNestedSandbox": True,
            "filesystem": {
                # El cwd es un checkout dentro de esta raíz. denyWrite de un
                # antepasado tapa el árbol aunque el sandbox permita el cwd.
                "denyWrite": [str(workspace_root.resolve())],
                "allowWrite": ["/tmp"],
                # El entorno de arranque del runner queda en /proc/1/environ. La
                # defensa principal es que el hijo no sea root; esto lo tapa
                # también para las herramientas que corren dentro de la jaula.
                # El master key del gateway llega montado; el hijo que lo
                # necesita ya lo tiene en el entorno.
                "denyRead": ["/proc/1/environ", "/proc/1/cmdline", *secret_files],
            },
            "network": {
                "allowedDomains": list(allowed_domains),
                "strictAllowlist": True,
            },
        }
    }


def write_runner_settings(
    config_dir: Path,
    *,
    workspace_root: Path,
    allowed_domains: Sequence[str] = ("api.anthropic.com",),
    secret_files: Sequence[str] = (),
) -> Path:
    config_dir.mkdir(parents=True, exist_ok=True)
    path = config_dir / "settings.json"
    payload = json.dumps(
        runner_sandbox_settings(
            workspace_root=workspace_root,
            allowed_domains=allowed_domains,
            secret_files=secret_files,
        ),
        indent=2,
    )
    path.write_text(payload + "\n", encoding="utf-8")
    return path


def ensure_bundled_skill(config_dir: Path, source: Path | None = None) -> None:
    """Vuelca la skill de la imagen si el config dir todavía no la tiene."""
    origin = _bundled_skill() if source is None else source
    dest = config_dir / "skills" / "ce-code-review"
    if (dest / "SKILL.md").is_file():
        return
    if not (origin / "SKILL.md").is_file():
        raise RuntimeError("la imagen no trae la skill ce-code-review")
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(origin, dest)


def require_sandbox_binaries() -> None:
    """Sin bubblewrap o sin socat el CLI no arranca: no hay sandbox de red."""
    missing = [name for name in ("bwrap", "socat") if shutil.which(name) is None]
    if missing:
        joined = " y ".join(missing)
        raise RuntimeError(f"el sandbox de claude no puede arrancar sin {joined} en el PATH")


def require_child_user() -> None:
    """Como root, el hijo debe poder bajar a un uid sin privilegios.

    Sin ese usuario no se arranca: correr el CLI como root deja `/proc/1/environ`
    (los tokens del runner) al alcance de un `Read` pedido por el modelo.
    """
    if os.geteuid() != 0:
        return
    try:
        entry = pwd.getpwnam(CHILD_USER)
    except KeyError as exc:
        raise RuntimeError(
            f"el usuario {CHILD_USER!r} no existe y el proceso es root: "
            "el CLI correria sin bajar privilegios"
        ) from exc
    if entry.pw_uid == 0:
        raise RuntimeError(f"{CHILD_USER!r} tiene uid 0: no baja privilegios")


def require_claude_binary(binary: str) -> None:
    """El proceso no sirve si el ejecutable no esta en el PATH de la imagen."""
    if shutil.which(binary) is None:
        raise RuntimeError(
            f"no se encontro el ejecutable {binary!r}. "
            "La imagen de claude-runner instala el paquete apt claude-code; "
            "el comando es claude."
        )


def main() -> None:
    settings = get_settings()
    require_claude_runner_secrets(settings)
    require_claude_binary(settings.claude_bin)
    require_sandbox_binaries()
    require_child_user()
    config_dir = _config_dir(settings)
    write_runner_settings(config_dir, workspace_root=_workspace_root(settings))
    ensure_bundled_skill(config_dir)
    _drop_secret_env()
    logging.basicConfig(level=settings.log_level)
    uvicorn.run(
        build_app(settings),
        host="0.0.0.0",
        port=settings.claude_runner_port,
    )


if __name__ == "__main__":
    main()
