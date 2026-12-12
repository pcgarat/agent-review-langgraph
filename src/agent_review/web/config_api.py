"""Contrato JSON de la configuración de diales (iniciativa 027, spec 029 P9).

`GET /api/config` y `POST /config` vivían en `ui.py` junto a las páginas HTML, que
se retiran en el bloque R de la 029. Se separan aquí para que el contrato de la SPA
no comparta módulo con el HTML servido: mover el endpoint es más barato que
reescribir su test cuando desaparezca la página.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request, status

from agent_review.config_store import ConfigReadError, ConfigStore
from agent_review.deployment import deployment_for_panel
from agent_review.models_config import ROLES
from agent_review.output_budgets import output_budgets
from agent_review.panel_config import (
    document_dials,
    factory_values,
    initial_values,
    startup_readers,
)
from agent_review.settings import CLUSTER_MODELS, Settings, get_settings
from agent_review.web.auth import Session, require_command_session, require_session
from agent_review.web.deps import get_deployment, get_engines, get_read_model
from agent_review.web.read_model import PanelReadModel

router = APIRouter()

logger = logging.getLogger(__name__)


@router.get("/api/config")
def config_document(
    session: Annotated[Session, Depends(require_session)],
    request: Request,
    model: Annotated[PanelReadModel, Depends(get_read_model)],
) -> dict[str, object]:
    """El documento vigente en JSON, con las revisiones fijadas (027, 029 P9, 039).

    `values` es el documento guardado; `initial`, el valor publicado de cada dial
    (con el default del código si falta en el documento) y `factory`, el default
    del código. El entorno no interviene (039 D1).

    `engines` es el anuncio del worker (036 D4): qué motores y modelos puede
    montar. `null` si no hay anuncio vigente (worker caído o sin Redis).

    `documents` nombra los diales cuyo valor es un objeto (040 D7): se publican
    como objeto o como texto YAML.

    La página es para una persona; esta lectura permite a un `curl`, al CLI o a la
    SPA saber qué hay publicado sin parsear el formulario.

    `pins` **se omite** cuando `dial_pins()` devuelve `None`, que significa «no se
    pudo leer» (el checkpointer no respondió). Publicar `[]` convertiría ese fallo
    en «ninguna review fijó revisión», una afirmación distinta y falsa; omitirlo es
    compatible con el cliente, que lo tipa opcional.
    """
    del session  # cualquier rol lee: el documento no es secreto
    settings = get_settings()
    store = config_store(request, settings)
    try:
        publication = store.read()
    except ConfigReadError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    document: dict[str, object] = {
        "revision": publication.revision,
        "values": publication.overrides,
        "initial": initial_values(settings, publication.overrides),
        "factory": factory_values(),
        "documents": sorted(document_dials()),
        # Quién lee cada dial solo al arrancar (053 D9): el aviso de reinicio.
        "startup": startup_readers(),
        "actor": publication.actor,
        "updated_at": publication.updated_at.isoformat() if publication.updated_at else None,
        "engines": get_engines(request),
        "output_budgets": output_budgets(),
        # Variables que siguen en el entorno. Sin anuncio del worker no se rellenan
        # con los defaults de este proceso, que no las tiene.
        "deployment": deployment_for_panel(get_deployment(request), settings),
    }
    pins = dial_pins(model)
    if pins is not None:
        document["pins"] = [{"review_key": key, "revision": revision} for key, revision in pins]
    return document


@router.post("/api/config/node-prompts/{role}/preview")
def preview_node_prompt(
    role: str,
    body: dict[str, object],
    request: Request,
    session: Annotated[Session, Depends(require_session)],
) -> dict[str, object]:
    """Capas que recibiría el modelo con esta guía, sin guardar nada (059)."""
    del session
    from agent_review.adapters.tool_loop import tool_protocol
    from agent_review.node_prompts import MAX_PERSONA_CHARS
    from agent_review.ports.context import (
        CAP_GIT_BLAME,
        CAP_GIT_LOG,
        CAP_GIT_SHOW,
        ContextLimits,
    )
    from agent_review.prompt_assembly import ManifestError, PromptCall, assemble_prompt
    from agent_review.reviewer_prompts import PERSONA_ROLES

    if role not in PERSONA_ROLES:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "ese rol no tiene guía")
    guide = body.get("guide")
    if not isinstance(guide, str) or not guide.strip():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "guide está vacío")
    if len(guide) > MAX_PERSONA_CHARS:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            f"guide supera los {MAX_PERSONA_CHARS} caracteres",
        )
    try:
        settings = published_settings(request, get_settings())
    except ConfigReadError as exc:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "No se pudo leer lo publicado"
        ) from exc
    tools = role in settings.review_tools_roles_list
    protocol = ""
    if tools:
        git_caps = (
            frozenset({CAP_GIT_BLAME, CAP_GIT_LOG, CAP_GIT_SHOW})
            if settings.sandbox_runner_url.strip()
            else frozenset()
        )
        protocol = tool_protocol(
            read_state=settings.review_tools_read_state,
            read_diff=settings.review_tools_diff_pages_per_batch > 0,
            capabilities=git_caps,
        ).strip()
    try:
        sections = assemble_prompt(
            role,
            PromptCall(
                guide=guide,
                pr_title="<título del PR>",
                pr_description="<cuerpo del PR>",
                tools=tools,
                limits=ContextLimits(
                    max_turns=settings.review_tools_max_turns,
                    max_calls=settings.review_tools_max_calls,
                    max_bytes=settings.review_tools_max_bytes,
                    calls_per_turn=settings.review_tools_calls_per_turn,
                ),
                max_findings=settings.llm_max_findings,
                protocol=protocol,
                markers=True,
            ),
        )
    except ManifestError as exc:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, str(exc)) from exc
    return {
        "sections": [
            {
                "name": section.name,
                "owner": section.owner,
                "channel": section.channel,
                "chars": len(section.text),
                "text": section.text,
            }
            for section in sections
        ]
    }


@router.post("/config")
async def save_config(
    request: Request,
    session: Annotated[Session, Depends(require_command_session)],
) -> dict[str, int]:
    """Publica el formulario entero como documento completo. Una revisión vieja no escribe.

    Un motor o un modelo que el worker no puede montar no se publica (036 D4):
    `400` con el dial en `field`. Si cambia el motor o el modelo del CLI, lo que
    esperaba aparcado por el destino anterior vuelve a la cola.
    """
    from agent_review.engines import ChoiceError, check_choice
    from agent_review.panel_config import (
        ConfigError,
        RevisionConflict,
        StaleForm,
        apply_document,
        document_for,
    )

    revision, values, painted = await config_form(request)
    settings = get_settings()
    store = config_store(request, settings)
    engines = get_engines(request)
    try:
        current = store.read().overrides
        document = document_for(
            settings,
            values,
            published=current,
            painted=painted,
            integrations=announced_integrations(engines),
        )
        before = apply_document(settings, current)
        after = apply_document(settings, document)
        changed = changed_dials(before, after)
        if changed & ENGINE_DIALS:
            check_choice(after, engines, changed=changed)
        published = store.publish(expected=revision, overrides=document, actor=session.user)
    except ChoiceError as exc:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, {"detail": str(exc), "field": exc.field}
        ) from exc
    except (RevisionConflict, StaleForm) as exc:
        # Las dos se resuelven recargando: la revisión la movió otro y el formulario
        # se pintó con otros valores iniciales. El cuerpo lleva cuál es la vigente.
        detail: dict[str, object] = {"detail": str(exc)}
        if isinstance(exc, RevisionConflict):
            detail["revision"] = exc.current
        else:
            detail["stale"] = True
        raise HTTPException(status.HTTP_409_CONFLICT, detail) from exc
    except ConfigError as exc:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, {"detail": str(exc), "field": exc.field}
        ) from exc
    except ConfigReadError as exc:
        # La escritura no llegó a confirmarse: es la infraestructura, no el
        # formulario. Un 400 culparía al operador de un Postgres caído.
        logger.warning("No se pudo publicar la configuración: %s", exc)
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "No se pudo guardar la configuración"
        ) from exc
    release_parked_for(request, before, after)
    return {"revision": published.revision}


def announced_integrations(engines: Mapping[str, Any] | None) -> Mapping[str, object] | None:
    """Lo que el worker anuncia que le falta por integración (040 D9), o `None`."""
    if not engines:
        return None
    found = engines.get("integrations")
    return found if isinstance(found, dict) else None


# Diales de la sección «Motor»: solo ellos pasan por `check_choice`. El registro
# entra porque los modelos de cada rol se validan contra él (040 D7).
ENGINE_DIALS = frozenset(
    {"review_engine", "claude_model", "models_registry"} | {f"llm_model_{role}" for role in ROLES}
)


def changed_dials(before: Settings, after: Settings) -> set[str]:
    """Diales cuyo valor efectivo cambia con este guardado."""
    from agent_review.panel_config import catalog

    return {
        item.name for item in catalog() if getattr(before, item.name) != getattr(after, item.name)
    }


def release_parked_for(request: Request, before: Settings, after: Settings) -> None:
    """Suelta lo aparcado por un destino que ya no se usa (antes, el selector de /claude).

    - El CLI pasa a un modelo del clúster: lo que esperaba sesión o cupo de
      Anthropic.
    - El CLI vuelve a `claude`: lo que esperaba al gateway o al clúster.
    - El motor pasa a `llm`: todo eso, porque un job del CI ya no usa el CLI. Uno
      lanzado desde el panel con `claude` se volverá a aparcar, que es lo correcto.

    Lo que no se puede soltar (sin Redis) no tumba el guardado: ya está publicado.
    """
    engine_to_llm = before.review_engine != after.review_engine == "llm"
    model_changed = before.claude_model != after.claude_model
    if not (engine_to_llm or model_changed):
        return
    login = getattr(request.app.state, "claude_login", None)
    if login is None:
        return
    try:
        if engine_to_llm:
            login.release_for_cluster()
            login.release_for_anthropic()
        elif after.claude_model in CLUSTER_MODELS:
            login.release_for_cluster()
        else:
            login.release_for_anthropic()
    except Exception:
        logger.warning("No se pudo soltar lo aparcado tras cambiar el motor", exc_info=True)


async def config_form(
    request: Request,
) -> tuple[int, dict[str, object], dict[str, object] | None]:
    """Cuerpo del formulario, con `400` propio.

    FastAPI tiparía el cuerpo como objeto y un array daría `422` con el detalle de
    pydantic; el resto de comandos del panel responde `400` para un cuerpo que no
    encaja, así que aquí se parsea igual.
    """
    try:
        body = await request.json()
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "El cuerpo no es JSON") from exc
    if not isinstance(body, dict):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "el cuerpo debe traer revision y values")
    revision = body.get("revision")
    values = body.get("values")
    if not isinstance(revision, int) or isinstance(revision, bool) or not isinstance(values, dict):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "el cuerpo debe traer revision y values")
    painted = body.get("initial")
    if painted is not None and not isinstance(painted, dict):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "initial debe ser un objeto")
    return revision, values, painted


def published_settings(request: Request, settings: Settings) -> Settings:
    """`Settings` con lo publicado encima. Sube `ConfigReadError` si no se lee."""
    from agent_review.panel_config import apply_document

    return apply_document(settings, config_store(request, settings).read().overrides)


def config_store(request: Request, settings: Settings) -> ConfigStore:
    """Almacén del proceso. Los tests inyectan uno en `app.state.config_store`."""
    store: ConfigStore | None = getattr(request.app.state, "config_store", None)
    if store is None:
        from agent_review.config_store import build_config_store

        store = build_config_store(settings)
        request.app.state.config_store = store
    return store


def build_config_store_for_panel(settings: Settings) -> ConfigStore:
    """Almacén del panel, validado en el arranque (027, ADR-0031).

    Construir el almacén al arrancar, y no en la primera petición, deja el fallo de
    Postgres en el arranque, como en el worker.
    """
    from agent_review.config_store import build_config_store

    return build_config_store(settings)


def dial_pins(model: object) -> list[tuple[str, int]] | None:
    """Fotos fijadas por las reviews en curso; `None` si no se pudieron leer."""
    reader = getattr(model, "dial_pins", None)
    if not callable(reader):
        return []
    found = reader()
    if found is None:
        return None
    if not isinstance(found, list):
        return []
    pins: list[tuple[str, int]] = []
    for item in found:
        if (
            isinstance(item, tuple)
            and len(item) == 2
            and isinstance(item[0], str)
            and isinstance(item[1], int)
            and not isinstance(item[1], bool)
        ):
            pins.append((item[0], item[1]))
    return pins
