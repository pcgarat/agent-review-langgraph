"""Servicio `web` del panel de operacion (iniciativa 019, OP11/OP12/OP13/OP14).

Proceso aparte, opt-in por el perfil de compose `panel` (W1): lee el estado de Redis
y el recorrido del checkpointer y encola comandos, pero **nunca** escribe el estado
del grafo, que sigue teniendo un unico escritor (el worker, W3).

Arranque: `python -m agent_review.web.main` (uvicorn en `PANEL_PORT`).
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from typing import Annotated, Any

import httpx
import uvicorn
from fastapi import (
    Cookie,
    Depends,
    FastAPI,
    Header,
    HTTPException,
    Query,
    Request,
    Response,
    status,
)
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse

from agent_review.claude_activity import (
    activity_paths,
    read_activity,
    review_target,
    transcript_events,
)
from agent_review.claude_backend import remove_legacy_choice
from agent_review.claude_session import load_token, session_active, write_session
from agent_review.config_store import ConfigReadError
from agent_review.decision import require_decision_item
from agent_review.domain.history import ReviewSummary
from agent_review.domain.models import FindingDecision
from agent_review.eval_runs import EvalRunStore, EvalRunUnavailable, PostgresEvalRunStore
from agent_review.goldset import (
    GOLDSET_CONFIRM,
    GoldsetEmpty,
    GoldsetError,
    launch_cases,
    launch_estimate,
    list_cases,
)
from agent_review.history_store import ReviewHistory
from agent_review.ports.reasoning import ReasoningReader
from agent_review.queue import RedisReviewQueue, ReviewQueue
from agent_review.settings import (
    Settings,
    get_settings,
    is_missing,
    is_production,
    require_panel_secrets,
)
from agent_review.stack_file import secret_tail
from agent_review.vcs_token import (
    BitbucketRejected,
    BitbucketUnavailable,
    clear_token,
    probe_bitbucket,
    read_token,
    write_token,
)
from agent_review.web.accounts import (
    AccountRejected,
    Accounts,
    MemoryAccounts,
    PostgresAccounts,
    User,
)
from agent_review.web.analyst_api import router as analyst_router
from agent_review.web.auth import (
    Role,
    Session,
    accounts_of,
    clear_session_cookie,
    require_command_session,
    require_session,
    session_payload,
    set_session_cookie,
)
from agent_review.web.bandeja import build_bandeja
from agent_review.web.bandeja import router as bandeja_router
from agent_review.web.catalog_api import router as catalog_router
from agent_review.web.commands import (
    CommandEffect,
    CommandError,
    CommandService,
    build_command_service,
)
from agent_review.web.config_api import published_settings
from agent_review.web.config_api import router as config_router
from agent_review.web.deps import (
    build_reasoning_reader,
    get_console,
    get_history,
    get_read_model,
    get_reasoning,
    recent_reviews,
)
from agent_review.web.eval_api import router as eval_router
from agent_review.web.help_api import router as help_router
from agent_review.web.launch import LaunchError, LaunchService
from agent_review.web.read_model import PanelReadModel, build_panel_read_model
from agent_review.web.reasoning import reasoning_stream
from agent_review.web.review_detail import has_transcript
from agent_review.web.review_detail import router as review_detail_router
from agent_review.web.runner_client import RunnerConsoleClient, build_runner_client
from agent_review.web.stack import router as stack_router
from agent_review.worker.cancel import build_cancellation

logger = logging.getLogger(__name__)


def _settings() -> Settings:
    return get_settings()


def _accounts(settings: Settings) -> Accounts:
    """Postgres si responde. En desarrollo, sin base, memoria: el alta no sobrevive al proceso."""
    store: PostgresAccounts | None = None
    try:
        store = PostgresAccounts(settings.database_url)
        store.setup_required()
        return store
    except Exception as exc:
        if store is not None:
            store.close()
        if is_production(settings):
            raise RuntimeError("Postgres es obligatorio para las cuentas del panel") from exc
        logger.warning("Sin Postgres para las cuentas del panel; uso memoria: %s", exc)
        return MemoryAccounts()


def published_teams(store: Any, settings: Settings) -> bool:
    """`teams_enabled` publicado ahora (dial, 040 D9). Sin lectura, apagado."""
    from agent_review.panel_config import apply_document

    try:
        return apply_document(settings, store.read().overrides).teams_enabled
    except ConfigReadError:
        return False


def ensure_stack_file(settings: Settings) -> None:
    """Crea `data/stack.env` si falta (051 D4). Un fallo no tumba el panel.

    Sin el fichero, Arranque lo dice y el perfil `stack` no arranca; el resto del
    panel sirve igual.
    """
    raw = settings.stack_env_file.strip()
    if raw == "":
        return
    from agent_review.stack_file import ensure_owned

    try:
        logger.info(ensure_owned(Path(raw)))
    except OSError as exc:
        logger.error("no se pudo crear %s: %s", raw, exc)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    # Contrato propio del panel: no recibe credencial de VCS ni clave del LLM (solo
    # lee estado y encola comandos), asi que no se le exige el contrato del worker.
    settings = _settings()
    require_panel_secrets(settings)
    ensure_stack_file(settings)
    # El almacen se resuelve al arrancar, no en la primera visita a /config: un
    # Postgres obligatorio que no responde tiene que tumbar el proceso, igual que en
    # el worker (ADR-0031). Un almacen ya puesto en `app.state` (los tests) manda:
    # construirlo aqui lo pisaria y volveria a abrir el pool en cada arranque.
    accounts_owned = getattr(app.state, "accounts", None) is None
    if getattr(app.state, "config_store", None) is None:
        from agent_review.web.config_api import build_config_store_for_panel

        app.state.config_store = build_config_store_for_panel(settings)
    # Las cuentas van detrás de las migraciones: la 0014 crea las tablas. Un test
    # que ya dejó un almacén en memoria no se sustituye por Postgres.
    if accounts_owned:
        app.state.accounts = _accounts(settings)
    from agent_review.config_store import ConfigReadError
    from agent_review.panel_config import apply_document

    with suppress(ConfigReadError):
        settings = apply_document(settings, app.state.config_store.read().overrides)
    app.state.read_model = build_panel_read_model(settings)
    cancellation = build_cancellation(settings)
    if cancellation is not None:
        # La bandeja y el formulario del detalle comparten sello y cola: la
        # primera respuesta, venga de donde venga, es la que se encola.
        bandeja = build_bandeja(
            settings, teams_enabled=lambda: published_teams(app.state.config_store, settings)
        )
        app.state.bandeja = bandeja
        app.state.commands = build_command_service(
            queue=bandeja.queue,
            paused=bandeja.paused,
            cancellation=cancellation,
            submitter=bandeja.submitter,
        )
    app.state.console = build_runner_client(settings)
    app.state.reasoning = build_reasoning_reader(settings)
    app.state.claude_login = build_claude_login(settings)
    # La caché del catálogo es de este proceso (054). Un test que ya dejó uno no se pisa.
    if getattr(app.state, "model_catalog", None) is None:
        from agent_review.catalog.models_dev import ModelsDevCatalog

        app.state.model_catalog = ModelsDevCatalog()
    # El destino que guardaba /claude antes de 036 ya no manda (D17).
    remove_legacy_choice(Path(settings.claude_session_path))
    try:
        yield
    finally:
        close = getattr(app.state.read_model, "close", None)
        if callable(close):
            close()
        close_config = getattr(app.state.config_store, "close", None)
        if callable(close_config):
            close_config()
        if accounts_owned:
            app.state.accounts.close()
            app.state.accounts = None


app = FastAPI(title="Panel de operacion", version="0.1.0", lifespan=lifespan)


def get_launcher(request: Request) -> LaunchService:
    """Encola un lanzamiento. Los tests inyectan uno en `app.state.launcher`."""
    launcher: LaunchService | None = getattr(request.app.state, "launcher", None)
    if launcher is None:
        settings = _settings()
        queue = RedisReviewQueue(url=settings.redis_url)
        if not queue.available():
            raise HTTPException(
                status.HTTP_503_SERVICE_UNAVAILABLE,
                "Lanzar una review necesita Redis, que no esta disponible",
            )
        owner = request.app
        launcher = LaunchService(queue, expected_repo=lambda: launch_repo(owner))
        request.app.state.launcher = launcher
    return launcher


def launch_repo(owner: FastAPI) -> str:
    """Repo que admite un lanzamiento, leído en cada uso (053 D13).

    `web` no recibe `VCS_PROVIDER` por entorno. Manda el que anuncia el worker en
    marcha, que es quien revisará: lo guardado en `data/stack.env` no cuenta hasta
    recrearlo. Sin anuncio, se lee el fichero, como los bearers. La identidad es
    un dial y sale de lo publicado.
    """
    settings = _settings()
    provider = _running_provider(owner) or _saved_provider(settings)
    if provider:
        settings = settings.model_copy(update={"vcs_provider": provider})
    store = getattr(owner.state, "config_store", None)
    if store is not None:
        from agent_review.config_store import ConfigReadError
        from agent_review.panel_config import apply_document

        with suppress(ConfigReadError):
            settings = apply_document(settings, store.read().overrides)
    return settings.configured_repo()


_PROVIDERS = frozenset({"twg", "github"})


def _running_provider(owner: FastAPI) -> str:
    """`vcs_provider` del anuncio del worker, o "" si no lo hay."""
    from agent_review.web.deps import build_deployment_reader

    reader = getattr(owner.state, "deployment_reader", None)
    if reader is None:
        reader = build_deployment_reader(_settings())
        owner.state.deployment_reader = reader
    snapshot = reader()
    items = snapshot.get("items") if isinstance(snapshot, dict) else None
    for item in items if isinstance(items, list) else []:
        if isinstance(item, dict) and item.get("name") == "vcs_provider":
            value = str(item.get("value", "")).strip().lower()
            return value if value in _PROVIDERS else ""
    return ""


def _saved_provider(settings: Settings) -> str:
    """`VCS_PROVIDER` de `data/stack.env`, o "" si no se puede leer."""
    raw = settings.stack_env_file.strip()
    if not raw:
        return ""
    from agent_review.stack_file import value_of

    try:
        provider = value_of(Path(raw), "VCS_PROVIDER").strip().lower()
    except OSError:
        return ""
    return provider if provider in _PROVIDERS else ""


def get_commands(request: Request) -> CommandService:
    """Servicio de comandos del proceso (OP29-OP32). Los tests inyectan uno propio."""
    commands: CommandService | None = getattr(request.app.state, "commands", None)
    if commands is None:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Los comandos necesitan Redis, que no esta disponible",
        )
    return commands


@app.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok"}


# --- Sesion del panel (029, P6/P7) -----------------------------------------------


@app.get("/api/session")
def read_session(session: Annotated[Session, Depends(require_session)]) -> dict[str, str]:
    """Quien ha entrado y que rol tiene (029, P7).

    La SPA no puede leer la cookie (`HttpOnly`), asi que pregunta. Es la unica
    fuente del rol en el cliente: no hay una segunda copia que se desincronice.
    """
    return session_payload(session)


@app.get("/api/setup")
def read_setup(request: Request) -> dict[str, bool]:
    """Si la primera visita tiene que crear al operador. Publico."""
    return {"required": accounts_of(request).setup_required()}


@app.post("/api/setup", status_code=status.HTTP_201_CREATED)
async def create_setup(request: Request) -> Response:
    """Crea al primer operador si no hay nadie, y deja la cookie.

    Publico solo con la tabla vacia. Dos altas a la vez dejan una fila: la que
    pierde recibe `409`.
    """
    body = await _json_object(request)
    store = accounts_of(request)
    try:
        user = store.create_first(body.get("username"), body.get("password"))
    except AccountRejected as exc:
        raise HTTPException(exc.status_code, exc.detail) from exc
    return _entered(request, store, user, status.HTTP_201_CREATED)


@app.post("/api/session")
async def open_session(request: Request) -> Response:
    """Comprueba nombre y contraseña y deja la cookie.

    Un nombre que no existe y una clave mala responden el mismo `401`. Ni la
    contraseña ni el id de sesion vuelven en el cuerpo.
    """
    body = await _json_object(request)
    username = body.get("username")
    password = body.get("password")
    if (
        not isinstance(username, str)
        or not username.strip()
        or not isinstance(password, str)
        or not password
    ):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Falta el usuario o la contraseña")
    store = accounts_of(request)
    user = store.authenticate(username, password)
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "El usuario o la contraseña no valen")
    return _entered(request, store, user, status.HTTP_200_OK)


@app.post("/api/users", status_code=status.HTTP_201_CREATED)
async def create_user(
    request: Request,
    session: Annotated[Session, Depends(require_command_session)],
) -> JSONResponse:
    """Un operador crea otra cuenta. No hay pantalla: el contrato si."""
    del session
    body = await _json_object(request)
    try:
        user = accounts_of(request).create_user(
            body.get("username"), body.get("password"), body.get("role")
        )
    except AccountRejected as exc:
        raise HTTPException(exc.status_code, exc.detail) from exc
    return JSONResponse(
        {"user": user.username, "role": user.role}, status_code=status.HTTP_201_CREATED
    )


@app.delete("/api/session", status_code=status.HTTP_204_NO_CONTENT)
def close_session(
    request: Request,
    x_panel_session: str | None = Header(default=None),
    panel_session: str | None = Cookie(default=None),
) -> Response:
    """Borra la fila, si habia, y la cookie. Idempotente: sin sesion tambien es `204`."""
    token = (x_panel_session or panel_session or "").strip()
    store = getattr(request.app.state, "accounts", None)
    if store is not None and token:
        store.revoke(token)
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    clear_session_cookie(response, _published_settings(request))
    return response


def _published_settings(request: Request) -> Settings:
    """Settings con el documento publicado. Sin lectura, los defaults del proceso.

    `panel_public_url` es un dial: el default del proceso es la URL del
    escritorio (`http://localhost:5174`) y la cookie sale sin `Secure` mientras
    ese dial no sea https.
    """
    settings = _settings()
    store = getattr(request.app.state, "config_store", None)
    if store is None:
        return settings
    from agent_review.config_store import ConfigReadError
    from agent_review.panel_config import apply_document

    try:
        return apply_document(settings, store.read().overrides)
    except ConfigReadError:
        return settings


def _entered(request: Request, store: Accounts, user: User, code: int) -> JSONResponse:
    session = Session(user=user.username, role=Role(user.role))
    response = JSONResponse(session_payload(session), status_code=code)
    set_session_cookie(response, _published_settings(request), store.open_session(user))
    return response


async def _json_object(request: Request) -> dict[str, object]:
    try:
        body = await request.json()
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "El cuerpo no es JSON") from exc
    if not isinstance(body, dict):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "El cuerpo no es JSON")
    return body


@app.get("/api/state")
def get_state(
    session: Annotated[Session, Depends(require_session)],
    model: Annotated[PanelReadModel, Depends(get_read_model)],
) -> dict[str, object]:
    """Estado operativo (OP13): cola, en vuelo, pausas por `kind`, descartes y presupuesto."""
    del session  # la sesion autoriza; el estado es el mismo para cualquier rol
    return model.state().model_dump(mode="json")


@app.get("/api/trace/{review_key:path}")
def get_trace(
    review_key: str,
    session: Annotated[Session, Depends(require_session)],
    model: Annotated[PanelReadModel, Depends(get_read_model)],
) -> dict[str, object]:
    """Recorrido de una review desde el checkpointer (OP14); `404` si no existe.

    El `:path` es necesario porque la `review_key` lleva `/` y `:`
    (`cqm/emotivoo-v2:42:<sha>:<pipeline>`); sin el, el routing cortaria en el
    primer `/`.
    """
    del session
    trace = model.trace(review_key)
    if trace is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Sin recorrido para {review_key}")
    return trace.model_dump(mode="json")


class ClaudeTokenRejected(Exception):
    """La llamada real con el token no funcionó. El mensaje es la pista del CLI."""


class ClaudeCheckUnavailable(Exception):
    """No se pudo preguntar a `claude-runner`. El token no se guarda a ciegas."""


TokenCheck = Callable[[str], tuple[bool, str]]


def runner_token_check(
    url: str, bearer: str | Callable[[], str], *, timeout_s: float = 180.0
) -> TokenCheck:
    """`POST {url}/session/check` con el bearer de solo comprobación (037 D7)."""

    def check(token: str) -> tuple[bool, str]:
        secret = bearer() if callable(bearer) else bearer
        headers = {"Authorization": f"Bearer {secret}"} if not is_missing(secret) else {}
        try:
            response = httpx.post(
                f"{url.rstrip('/')}/session/check",
                json={"token": token},
                headers=headers,
                timeout=timeout_s,
            )
            response.raise_for_status()
            payload = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise ClaudeCheckUnavailable(str(exc)) from exc
        if not isinstance(payload, dict):
            raise ClaudeCheckUnavailable("respuesta sin objeto")
        return bool(payload.get("valid")), str(payload.get("detail") or "")

    return check


class ClaudeLogin:
    """Guarda la sesión y suelta solo lo parqueado por falta de ella."""

    def __init__(
        self,
        *,
        path: Path,
        queue: ReviewQueue,
        ttl_s: float,
        check: TokenCheck | None = None,
    ) -> None:
        self._path = path
        self._queue = queue
        self._ttl = ttl_s
        # Sin comprobación (sin runner configurado) se guarda como antes.
        self._check = check

    def save(self, token: str) -> int:
        """Prueba el token con una llamada real y solo entonces lo guarda."""
        if self._check is not None:
            valid, detail = self._check(token)
            if not valid:
                raise ClaudeTokenRejected(detail or "el token no funciona")
        write_session(self._path, token, ttl_s=self._ttl)
        return self.release_waiting_session()

    def release_waiting_session(self) -> int:
        """Suelta lo parqueado por falta de sesión. No toca el cupo."""
        released = self._queue.release_parked(reason="session")
        self._queue.clear_notice("session")
        logger.info("%d reviews paradas por sesion vuelven a la cola", len(released))
        return len(released)

    def release_for_cluster(self) -> int:
        """Al pasar al clúster ni la sesión ni el cupo de Anthropic paran nada.

        Suelta lo parado por sesión y la espera de cupo (`quota-wait`), y borra
        el enfriamiento. El job que agotó el cupo (`quota`) se queda: se lanzó
        contra Anthropic y relanzarlo lo decide el operador.
        """
        released = self.release_waiting_session()
        self._queue.clear_notice("quota")
        waiting = self._queue.release_parked(reason="quota-wait")
        logger.info("%d reviews en espera de cupo vuelven a la cola", len(waiting))
        return released + len(waiting)

    def release_for_anthropic(self) -> int:
        """Al volver a Anthropic, lo que esperaba al clúster deja de esperar.

        Suelta lo parado por el gateway caído y por el enfriamiento del clúster,
        y borra ese enfriamiento (ADR-0038). Sin token, el worker los volverá a
        aparcar como `session`.
        """
        self._queue.clear_notice("cluster-wait")
        self._queue.clear_notice("gateway")
        released = self._queue.release_parked(reason="gateway")
        released += self._queue.release_parked(reason="cluster-wait")
        logger.info("%d reviews que esperaban al cluster vuelven a la cola", len(released))
        return len(released)


def _check_bearer(settings: Settings) -> str:
    """El bearer de comprobación: el del entorno, o el fichero del perfil si falta."""
    configured = settings.claude_check_token
    if not is_missing(configured):
        return configured
    path = settings.stack_env_file.strip()
    if path == "":
        return ""
    from agent_review.stack_file import value_of

    return value_of(Path(path), "CLAUDE_CHECK_TOKEN")


def build_claude_login(settings: Settings) -> ClaudeLogin:
    url = settings.claude_runner_url.strip()
    return ClaudeLogin(
        path=Path(settings.claude_session_path),
        queue=RedisReviewQueue(url=settings.redis_url),
        ttl_s=settings.claude_session_ttl_s,
        check=runner_token_check(url, lambda: _check_bearer(settings)) if url else None,
    )


def get_claude_login(request: Request) -> ClaudeLogin:
    login: ClaudeLogin | None = getattr(request.app.state, "claude_login", None)
    if login is None:
        login = build_claude_login(_settings())
        request.app.state.claude_login = login
    return login


@app.get("/api/claude/session")
def read_claude_session(
    session: Annotated[Session, Depends(require_session)],
) -> dict[str, object]:
    """Si el fichero de sesión sigue. No dice si el token vale, ni lo devuelve."""
    path = Path(get_settings().claude_session_path)
    return {"active": session_active(path), **_tail(session, load_token(path))}


def _tail(session: Session, token: str | None) -> dict[str, object]:
    """El final de un secreto, solo para quien puede cambiarlo."""
    tail = secret_tail(token) if session.can_command() else ""
    return {"tail": tail} if tail else {}


@app.post("/api/claude/session")
async def save_claude_session(
    request: Request,
    session: Annotated[Session, Depends(require_command_session)],
    login: Annotated[ClaudeLogin, Depends(get_claude_login)],
) -> dict[str, int]:
    """El operador deja el token en el fichero `0600`. La respuesta no lo devuelve.

    Antes lo prueba con una llamada real (037 D7): `400` con la pista si no
    funciona, `503` si el runner no contesta. Ninguno de los dos guarda nada.
    """
    del session
    token = await _claude_token(request)
    try:
        released = await run_in_threadpool(login.save, token)
    except ClaudeTokenRejected as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"El token no funciona: {exc}") from exc
    except ClaudeCheckUnavailable as exc:
        logger.warning("No se pudo comprobar el token de Claude: %s", exc)
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "No se pudo comprobar el token: claude-runner no responde",
        ) from exc
    except OSError as exc:
        logger.exception("No se pudo guardar la sesion de Claude")
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "No se pudo guardar la sesion"
        ) from exc
    return {"released": released}


async def _claude_token(request: Request) -> str:
    try:
        body = await request.json()
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "El cuerpo no es JSON") from exc
    if not isinstance(body, dict):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "El cuerpo no es JSON")
    token = body.get("token")
    if not isinstance(token, str) or not token.strip():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Falta el token")
    return token.strip()


@app.get("/api/credentials/twg")
def read_twg_credential(
    session: Annotated[Session, Depends(require_session)],
) -> dict[str, object]:
    """Si el escritorio sustituyó el token. No devuelve el valor."""
    token = read_token(get_settings().twg_bbc_token_file)
    return {"override": token is not None, **_tail(session, token)}


@app.post("/api/credentials/twg")
async def save_twg_credential(
    request: Request,
    session: Annotated[Session, Depends(require_command_session)],
) -> dict[str, bool]:
    """Prueba el token contra el repositorio publicado y solo entonces lo escribe."""
    del session
    token = await _claude_token(request)
    if any(char.isspace() for char in token):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "El token no es una sola linea")
    settings = get_settings()
    path = settings.twg_bbc_token_file.strip()
    if not path:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "No hay fichero de sustitucion configurado"
        )
    try:
        published = published_settings(request, settings)
    except ConfigReadError as exc:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "No se pudo leer lo publicado"
        ) from exc
    if published.vcs_provider == "github":
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Este despliegue no usa twg")
    workspace = published.bitbucket_workspace.strip()
    repo = published.bitbucket_repo.strip()
    if not workspace or not repo:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "Falta el espacio o el repositorio publicado"
        )
    try:
        await run_in_threadpool(
            probe_bitbucket,
            workspace=workspace,
            repo=repo,
            token=token,
            user=published.twg_user.strip(),
        )
    except BitbucketRejected as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    except BitbucketUnavailable as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    try:
        write_token(Path(path), token)
    except OSError as exc:
        logger.exception("No se pudo guardar el token de twg")
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "No se pudo guardar el token"
        ) from exc
    return {"override": True}


@app.delete("/api/credentials/twg")
def clear_twg_credential(
    session: Annotated[Session, Depends(require_command_session)],
) -> dict[str, bool]:
    """Borra la sustitución. El entorno no se toca."""
    del session
    path = get_settings().twg_bbc_token_file.strip()
    if path:
        try:
            clear_token(Path(path))
        except OSError as exc:
            raise HTTPException(
                status.HTTP_503_SERVICE_UNAVAILABLE, "No se pudo retirar el token"
            ) from exc
    return {"override": False}


@app.post("/api/launch", status_code=status.HTTP_202_ACCEPTED)
async def launch_review(
    request: Request,
    session: Annotated[Session, Depends(require_command_session)],
    launcher: Annotated[LaunchService, Depends(get_launcher)],
) -> dict[str, object]:
    """Encola una review a partir de la URL del pull request.

    No resuelve el commit: el worker lo lee del VCS. La respuesta no lleva
    `review_key` porque aun no hay SHA.
    """
    url = await _launch_url(request)
    try:
        # Motor publicado ahora (036 D9): sin leerlo no se encola, porque una
        # review con el motor equivocado es peor que un `503`.
        engine = published_settings(request, _settings()).review_engine
    except ConfigReadError as exc:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "No se pudo leer el motor publicado"
        ) from exc
    try:
        launched = launcher.launch(url, actor=session.user, engine=engine)
    except LaunchError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    except Exception as exc:
        logger.exception("No se pudo encolar el lanzamiento")
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    return {
        "status": "encolada",
        "repo": launched.repo,
        "pr_id": launched.pr_id,
        "pipeline_id": launched.pipeline_id,
        "engine": launched.engine,
        "actor": session.user,
    }


def _eval_store(request: Request) -> EvalRunStore:
    """El almacén de corridas. Los tests dejan uno en `app.state`."""
    existing = getattr(request.app.state, "eval_run_store", None)
    if isinstance(existing, EvalRunStore):
        return existing
    store = PostgresEvalRunStore(_settings().database_url)
    request.app.state.eval_run_store = store
    return store


@app.get("/api/eval-runs")
def list_eval_runs(
    request: Request,
    session: Annotated[Session, Depends(require_session)],
) -> dict[str, object]:
    """Corridas, de la más reciente a la más antigua, sin los informes."""
    del session
    try:
        runs = _eval_store(request).list_runs()
    except EvalRunUnavailable as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "La base no responde") from exc
    return {"runs": runs}


@app.get("/api/eval-runs/{run_id}")
def get_eval_run(
    run_id: str,
    request: Request,
    session: Annotated[Session, Depends(require_session)],
) -> dict[str, object]:
    """Una corrida con sus celdas. Un id que no está es 404."""
    del session
    try:
        run = _eval_store(request).get(run_id)
    except EvalRunUnavailable as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "La base no responde") from exc
    if run is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No hay esa corrida")
    return run.public()


def _goldset_root(request: Request) -> Path | None:
    """Los tests apuntan a un directorio. En producción se descubre el del repo."""
    root = getattr(request.app.state, "goldset_root", None)
    return root if isinstance(root, Path) else None


def _goldset_queue(request: Request) -> ReviewQueue:
    """Cola del lanzamiento. Los tests dejan una en `app.state.goldset_queue`."""
    existing = getattr(request.app.state, "goldset_queue", None)
    if isinstance(existing, ReviewQueue):
        return existing
    settings = _settings()
    queue = RedisReviewQueue(url=settings.redis_url)
    if not queue.available():
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Lanzar el gold set necesita Redis, que no esta disponible",
        )
    request.app.state.goldset_queue = queue
    return queue


@app.post("/api/goldset/launch", status_code=status.HTTP_202_ACCEPTED, response_model=None)
async def launch_goldset(
    request: Request,
    session: Annotated[Session, Depends(require_command_session)],
) -> dict[str, object] | JSONResponse:
    """Encola cada caso como una review. La ficha es la de cualquier review.

    El SHA ya va en el job: la respuesta trae `review_key`. El worker no llama
    al VCS del despliegue. Gasta tokens: sin `confirm` responde `409` con la
    estimación (083 D2), como `POST /api/eval/jobs`. Es asíncrona solo para
    leer el cuerpo: el disco, Redis y Postgres van en un hilo aparte para no
    parar el bucle de eventos.
    """
    confirmed = await _confirmed(request)
    return await run_in_threadpool(_launch_goldset, request, session, confirmed=confirmed)


def _launch_goldset(
    request: Request, session: Session, *, confirmed: bool
) -> dict[str, object] | JSONResponse:
    if not confirmed:
        try:
            cases = list_cases(_goldset_root(request))
        except GoldsetError as exc:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content={"detail": GOLDSET_CONFIRM, "estimate": launch_estimate(len(cases))},
        )
    try:
        launched = launch_cases(
            _goldset_queue(request),
            actor=session.user,
            root=_goldset_root(request),
            runs=_eval_store(request),
        )
    except GoldsetEmpty as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except GoldsetError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    except EvalRunUnavailable as exc:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "No se pudo abrir la corrida"
        ) from exc
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("No se pudo encolar el gold set")
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    return {
        "status": "encolada",
        "actor": session.user,
        "run_id": launched[0].eval_run_id if launched else "",
        "runs": [
            {
                "case": item.goldset,
                "review_key": item.review_key,
                "repo": item.repo,
                "pr_id": item.pr_id,
            }
            for item in launched
        ],
    }


async def _confirmed(request: Request) -> bool:
    """`{"confirm": true}` en el cuerpo. Sin cuerpo, o ilegible, no hay confirmación."""
    try:
        body = await request.json()
    except ValueError:
        return False
    return isinstance(body, dict) and body.get("confirm") is True


async def _launch_url(request: Request) -> str:
    try:
        body = await request.json()
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "El cuerpo no es JSON") from exc
    if not isinstance(body, dict):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "El cuerpo no es JSON")
    url = body.get("url")
    if not isinstance(url, str) or not url.strip():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Falta la URL del pull request")
    return url


@app.post("/api/reviews/{review_key:path}/cancel")
def cancel_review(
    review_key: str,
    session: Annotated[Session, Depends(require_command_session)],
    commands: Annotated[CommandService, Depends(get_commands)],
) -> dict[str, object]:
    """Cancela una review (OP29/OP30): marca para lo que corre, comando para la pausa."""
    return _run_command(commands.cancel, review_key, session)


@app.post("/api/reviews/{review_key:path}/retry")
def retry_review(
    review_key: str,
    session: Annotated[Session, Depends(require_command_session)],
    commands: Annotated[CommandService, Depends(get_commands)],
) -> dict[str, object]:
    """Reencola un descarte de la DLQ con `attempts=0` (OP31)."""
    return _run_command(commands.retry, review_key, session)


@app.post("/api/reviews/{review_key:path}/forget")
def forget_review(
    review_key: str,
    session: Annotated[Session, Depends(require_command_session)],
    commands: Annotated[CommandService, Depends(get_commands)],
) -> dict[str, object]:
    """Encola el borrado local de la ejecucion (ADR-0034).

    La transcripcion se retira aqui: el panel es quien tiene el volumen. El
    hilo y el artefacto los borra el worker al tomar el job.
    """
    result = _run_command(commands.forget, review_key, session)
    _drop_claude_activity(review_key)
    return result


@app.post("/api/reviews/{review_key:path}/relaunch")
def relaunch_review(
    review_key: str,
    request: Request,
    session: Annotated[Session, Depends(require_command_session)],
    commands: Annotated[CommandService, Depends(get_commands)],
) -> dict[str, object]:
    """Borra la ejecución y, al terminar, encola un lanzamiento nuevo.

    El motor es el publicado ahora, el mismo que usaría `POST /api/launch`.
    """
    try:
        engine = published_settings(request, _settings()).review_engine
    except ConfigReadError as exc:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "No se pudo leer el motor publicado"
        ) from exc
    result = _run_command(
        lambda key, *, actor: commands.relaunch(key, actor=actor, engine=engine),
        review_key,
        session,
    )
    _drop_claude_activity(review_key)
    return result


@app.post("/api/reviews/{review_key:path}/resume")
def resume_review(
    review_key: str,
    session: Annotated[Session, Depends(require_command_session)],
    commands: Annotated[CommandService, Depends(get_commands)],
) -> dict[str, object]:
    """Reencola la reanudacion de una pausa humana (OP32)."""
    return _run_command(commands.resume, review_key, session)


@app.post("/api/reviews/{review_key:path}/decision")
async def decide_review(
    review_key: str,
    request: Request,
    session: Annotated[Session, Depends(require_command_session)],
    commands: Annotated[CommandService, Depends(get_commands)],
) -> dict[str, object]:
    """Encola una decision humana explicita sobre una pausa (022, H1/H2).

    A diferencia del resto de comandos, lleva cuerpo (`items`): la decision se
    construye con `build_decision`, la misma que el CLI, la API y Teams. El `actor`
    no viaja: es el de la sesion (OP51). Un cuerpo mal formado es `400`; una decision
    que no cubre los pendientes es `409`.
    """
    items = await _decision_items(request)
    return _run_command(
        lambda key, *, actor: commands.decide(key, actor=actor, items=items), review_key, session
    )


async def _decision_items(request: Request) -> list[FindingDecision]:
    """Parsea `{"items": [...]}`; un cuerpo que no encaja con el contrato es `400`."""
    try:
        body = await request.json()
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "El cuerpo no es JSON") from exc
    if not isinstance(body, dict) or not isinstance(body.get("items"), list):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Falta `items`")
    try:
        return [require_decision_item(item) for item in body["items"]]
    except ValueError as exc:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, f"Item de decision invalido: {exc}"
        ) from exc


def _drop_claude_activity(review_key: str) -> None:
    target = review_target(review_key)
    if target is None:
        return
    repo, pr_id, head_sha = target
    status_path, log_path = activity_paths(
        Path(_settings().claude_session_path),
        repo=repo,
        pr_id=pr_id,
        head_sha=head_sha,
    )
    for path in (status_path, log_path):
        try:
            path.unlink()
        except OSError:
            continue


def _run_command(
    operation: Callable[..., CommandEffect],
    review_key: str,
    session: Session,
) -> dict[str, object]:
    # El actor auditado es **siempre** el de la sesion autenticada: un nombre que
    # mandara el cliente permitiria firmar el comando (y la `HitlDecision` de una
    # reanudacion) en nombre de otro.
    actor = session.user
    try:
        effect = operation(review_key, actor=actor)
    except CommandError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except Exception as exc:
        # Un fallo de Redis al marcar no puede devolver `200`: la cancelacion no ocurrio.
        logger.exception("Comando fallido sobre %s", review_key)
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    return {"review_key": review_key, "effect": effect.value, "actor": actor}


@app.get("/api/reviews/{review_key:path}/claude")
def claude_activity(
    review_key: str,
    session: Annotated[Session, Depends(require_session)],
) -> dict[str, object]:
    """Qué hace el CLI en este commit: cuándo empezó, si sigue, y las líneas."""
    del session
    target = review_target(review_key)
    if target is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "La review no identifica un commit")
    repo, pr_id, head_sha = target
    return read_activity(
        Path(_settings().claude_session_path), repo=repo, pr_id=pr_id, head_sha=head_sha
    )


@app.get("/api/reviews/{review_key:path}/claude/events")
def claude_transcript(
    review_key: str,
    session: Annotated[Session, Depends(require_session)],
    last_event_id: Annotated[str | None, Header(alias="Last-Event-ID")] = None,
) -> StreamingResponse:
    """Líneas ya escritas y las que lleguen, hasta que la ejecución termine."""
    del session
    target = _claude_target(review_key)
    repo, pr_id, head_sha = target
    # `404` antes de abrir el stream cuando no hay transcripción. Un `200` sin
    # eventos hace que `EventSource` reintente sin fin; un `404` lo rinde y deja
    # el hilo del servidor libre (mismo criterio que la consola del sandbox).
    if not has_transcript(review_key, _settings()):
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, f"Sin transcripcion de Claude para {review_key}"
        )
    return StreamingResponse(
        transcript_events(
            Path(_settings().claude_session_path),
            repo=repo,
            pr_id=pr_id,
            head_sha=head_sha,
            start_offset=_resume_offset(last_event_id),
        ),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def _resume_offset(last_event_id: str | None) -> int:
    """El byte desde el que reanudar, o `0` si el navegador no manda nada.

    Un `Last-Event-ID` que no es un entero es de otra versión del contrato: se
    ignora y se repite el transcript entero, que es lo que hacía antes.
    """
    if last_event_id is None:
        return 0
    try:
        return max(0, int(last_event_id.strip()))
    except ValueError:
        return 0


@app.get("/api/reviews/{review_key:path}/claude/download")
def claude_download(
    review_key: str,
    session: Annotated[Session, Depends(require_session)],
) -> FileResponse:
    """El fichero entero de la conversación. No es un canal anónimo."""
    del session
    repo, pr_id, head_sha = _claude_target(review_key)
    _status, log_path = activity_paths(
        Path(_settings().claude_session_path), repo=repo, pr_id=pr_id, head_sha=head_sha
    )
    if not log_path.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No hay conversación de esta review")
    return FileResponse(log_path, media_type="text/plain; charset=utf-8", filename=log_path.name)


def _claude_target(review_key: str) -> tuple[str, int, str]:
    target = review_target(review_key)
    if target is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "La review no identifica un commit")
    return target


@app.get("/api/reviews/{review_key:path}/console")
def review_console(
    review_key: str,
    session: Annotated[Session, Depends(require_session)],
    model: Annotated[PanelReadModel, Depends(get_read_model)],
    console: Annotated[RunnerConsoleClient, Depends(get_console)],
) -> StreamingResponse:
    """Consola en vivo de la verificacion de una review (OP24).

    Resuelve el `run_key` de la wave pausada y reenvia el SSE del runner. Si la
    review no tiene una verificacion en curso, o el runner ya no tiene su buffer
    (efimero), `404`: la consola es best-effort y nunca altera el informe (W8).
    """
    del session
    if not console.available():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "El runner no esta configurado")
    run_key = _run_key_of(model, review_key)
    if run_key is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, f"Sin verificacion en curso para {review_key}"
        )
    stream = console.open(run_key)
    if stream is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, f"El runner no tiene la consola de {review_key}"
        )

    def _events() -> Iterator[str]:
        for line in stream:
            yield f"{line}\n"

    return StreamingResponse(_events(), media_type="text/event-stream")


@app.get("/api/history")
def get_history_api(
    session: Annotated[Session, Depends(require_session)],
    history: Annotated[ReviewHistory | None, Depends(get_history)],
    repo: Annotated[str | None, Query()] = None,
    pr_id: Annotated[int | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> list[ReviewSummary]:
    """Reviews terminadas, la más reciente primero (021 R9). Vacío sin Redis."""
    del session
    return recent_reviews(history, repo=repo, pr_id=pr_id, limit=limit)


@app.get("/api/reviews/{review_key:path}/reasoning")
def review_reasoning(
    review_key: str,
    session: Annotated[Session, Depends(require_session)],
    reader: Annotated[ReasoningReader | None, Depends(get_reasoning)],
    last_event_id: Annotated[str | None, Header(alias="Last-Event-ID")] = None,
) -> StreamingResponse:
    """Razonamiento de los revisores de una review, en vivo (021 R5).

    Cualquier sesion del panel puede leerlo (Q3): no ejecuta nada. Repite lo
    guardado y sigue mientras la review razona; `404` si no hay razonamiento (TTL
    vencido, sink desactivado o una review sin persona LLM). Con `Last-Event-ID`
    del navegador reanuda tras ese evento en vez de repetirlo.
    """
    del session
    if reader is None or not reader.exists(review_key):
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, f"No hay razonamiento guardado de {review_key}"
        )
    return StreamingResponse(
        reasoning_stream(reader, review_key, resume_from=last_event_id),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def _run_key_of(model: PanelReadModel, review_key: str) -> str | None:
    """Primer `run_key` de la wave de fix de la review, o `None` si no esta en `fix`."""
    for item in model.state().paused.fix:
        if item.review_key != review_key:
            continue
        for job in item.jobs:
            run_key = str(job.get("run_key", ""))
            if run_key:
                return run_key
    return None


app.include_router(analyst_router)
app.include_router(bandeja_router)
app.include_router(catalog_router)
app.include_router(config_router)
app.include_router(eval_router)
app.include_router(help_router)
app.include_router(review_detail_router)
app.include_router(stack_router)


def main() -> None:
    from agent_review.prompt_assembly import ensure_manifest

    ensure_manifest()
    settings = get_settings()
    logging.basicConfig(level=settings.log_level.upper())
    uvicorn.run(app, host="0.0.0.0", port=settings.panel_port)


if __name__ == "__main__":  # pragma: no cover - entrada del proceso
    main()
