"""El gold set desde el escritorio (083): casos, trabajos de medida y candidatas.

`web` no mide: encola un trabajo en `reviews:evals` y el `eval-worker` lo corre
con la misma función que `make eval`. Lo que gasta tokens no se encola sin
`confirm`: la API lo exige, no solo el botón (D2).
"""

from __future__ import annotations

import logging
import os
import re
from collections.abc import Callable
from pathlib import Path
from typing import Annotated, Any, Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from agent_review.eval_jobs import (
    CONFIG_COMPLETA,
    CONFIG_CORRECTNESS,
    CONFIG_GRAFO,
    EvalRefused,
    EvalRequest,
    EvalUnavailable,
    candidate_diff,
    case_overview,
    compare_runs,
    config_of_recording,
    default_config,
    estimate,
    load_modules,
    promote,
)
from agent_review.eval_queue import EvalJob, EvalQueue, RedisEvalQueue
from agent_review.eval_recordings import (
    Candidate,
    PostgresRecordingStore,
    RecordingStore,
)
from agent_review.eval_runs import (
    EvalRunStore,
    EvalRunUnavailable,
    PostgresEvalRunStore,
    measure_digest,
)
from agent_review.gold_git import recording_relpath
from agent_review.goldset import GoldsetError, goldset_root, list_cases
from agent_review.settings import Settings
from agent_review.web.auth import (
    Session,
    require_command_session,
    require_operador,
    require_session,
)

logger = logging.getLogger(__name__)

router = APIRouter()

_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
_CANDIDATE = re.compile(r"gr-[0-9a-f]{8}")
_RUN = re.compile(r"ev-[0-9a-f]{8}")
_JOB = re.compile(r"ej-[0-9a-f]{8}")
CONFIRM = "La medida gasta tokens: vuelve a pedirla con confirm"
PROMOTE_CONFIRM = "Hacer oficial cambia la base: vuelve a pedirla con confirm"
PUSH_CONFIRM = "Subir la rama publica commits: vuelve a pedirla con confirm"
PUSH_UNSEEN = "Falta la rama y el commit del resumen: vuelve a abrirlo"
_GIT_TIMEOUT_S = 60.0
# Un commit o un push: 60 s de git, más las comprobaciones previas de
# `stack-status`. Si `web` corta antes, da por fallido lo que puede acabar bien.
_GIT_WRITE_TIMEOUT_S = 300.0
_CONNECT_TIMEOUT_S = 5.0
# La huella solo da un aviso: la ficha no espera más por ella.
_DIGEST_TIMEOUT_S = 5.0


class EvalJobBody(BaseModel):
    """Lo mismo que las variables de `make eval`. `confirm` es el sí del diálogo.

    `config` es lo que se mide (088 AF39): `grafo`, el grafo de producción, o
    `correctness`, un revisor. Sin ella, como la consola: `tools` o `verifier`
    piden `correctness`; si no, `grafo`. Con una candidata manda su grabación.
    """

    model_config = ConfigDict(extra="forbid")

    mode: Literal["report", "record", "live", "banco"] = "report"
    cases: list[str] = Field(default_factory=list)
    config: Literal["grafo", "correctness"] | None = None
    tools: bool = False
    verifier: bool = False
    strict: bool = False
    candidate: str = ""
    confirm: bool = False


class ConfirmBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirm: bool = False


class PushBody(ConfirmBody):
    """`branch` y `head` son los de la vista previa: se sube eso o nada."""

    branch: str = ""
    head: str = ""


def _settings() -> Settings:
    return Settings()


def _root(request: Request) -> Path | None:
    """Los tests apuntan a un directorio. En producción se descubre el del repo."""
    root = getattr(request.app.state, "goldset_root", None)
    return root if isinstance(root, Path) else None


def eval_queue(request: Request) -> EvalQueue:
    """La cola de trabajos. Los tests dejan una en `app.state.eval_queue`."""
    existing = getattr(request.app.state, "eval_queue", None)
    if isinstance(existing, EvalQueue):
        return existing
    queue = RedisEvalQueue(url=_settings().redis_url)
    if not queue.available():
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Medir el gold set necesita Redis, que no está disponible",
        )
    request.app.state.eval_queue = queue
    return queue


def recording_store(request: Request) -> RecordingStore:
    """Las candidatas. Los tests dejan un almacén en `app.state`."""
    existing = getattr(request.app.state, "eval_recording_store", None)
    if isinstance(existing, RecordingStore):
        return existing
    store = PostgresRecordingStore(_settings().database_url)
    request.app.state.eval_recording_store = store
    return store


def _run_store(request: Request) -> EvalRunStore:
    existing = getattr(request.app.state, "eval_run_store", None)
    if isinstance(existing, EvalRunStore):
        return existing
    store = PostgresEvalRunStore(_settings().database_url)
    request.app.state.eval_run_store = store
    return store


@router.get("/api/goldset")
def list_goldset(
    request: Request,
    session: Annotated[Session, Depends(require_session)],
) -> dict[str, object]:
    """Casos con su tamaño, sus etiquetas, sus grabaciones y sus candidatas.

    No incluye el diff. Un caso que el harness no carga sale con `error`: un
    caso con un formato nuevo no tumba la lista (riesgo del montaje, D6).
    """
    del session
    root = _root(request)
    try:
        cases = list_cases(root)
    except GoldsetError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    candidates: dict[str, list[dict[str, object]]] = {}
    candidates_available = True
    try:
        for item in recording_store(request).list():
            candidates.setdefault(item.case_name, []).append(item.summary())
    except Exception as exc:  # noqa: BLE001 - sin base, la lista sigue
        logger.warning("No se pudieron leer las candidatas: %s", exc)
        candidates_available = False
    base = root or goldset_root()
    rows: list[dict[str, object]] = []
    for case in cases:
        row: dict[str, object] = {"name": case.name, "title": case.title, "pr_id": case.pr_id}
        try:
            row.update(case_overview(base / case.name))
        except Exception as exc:  # noqa: BLE001 - se enseña, no se cae
            row["error"] = str(exc)
        row["candidates"] = candidates.get(case.name, [])
        rows.append(row)
    return {"cases": rows, "candidates_available": candidates_available}


def _request_of(body: EvalJobBody, request: Request) -> EvalRequest:
    """La petición de `eval_jobs`. Desde aquí una grabación siempre es candidata."""
    names = tuple(dict.fromkeys(body.cases))
    root = goldset_root()
    for name in names:
        if _NAME.fullmatch(name) is None or not (root / name / "labels.yaml").is_file():
            raise HTTPException(status.HTTP_400_BAD_REQUEST, f"No hay caso {name!r}")
    tools = body.tools
    verifier = body.verifier
    config = body.config or default_config(tools=tools, verifier=verifier)
    recording = ""
    if body.mode == "banco":
        # La comparativa mide fábrica y por grupos: no es ninguna de las dos.
        if body.config == CONFIG_GRAFO:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST, "La comparativa no mide el grafo de producción"
            )
        config = CONFIG_CORRECTNESS
    if body.candidate:
        found = _candidate(request, body.candidate)
        recording = found.recording_name
        own, tools = config_of_recording(recording)
        if body.config is not None and own != CONFIG_COMPLETA and body.config != own:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                f"La candidata {found.id} es una {recording}: se mide con {own}",
            )
        config = own
        if config != CONFIG_CORRECTNESS:
            verifier = False
    elif config == CONFIG_CORRECTNESS and verifier and body.mode in ("report", "record"):
        # Como `make eval VERIFIER=1`: el verificador implica herramientas.
        tools = True
    try:
        return EvalRequest(
            mode=body.mode,
            cases=names,
            tools=tools,
            verifier=verifier,
            strict=body.strict,
            # Vacío: la de la configuración (`default_recording`).
            recording=recording,
            config=config,
            sink="candidate",
            origin="escritorio",
            candidate=body.candidate,
        )
    except EvalRefused as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc


@router.post("/api/eval/jobs", status_code=status.HTTP_202_ACCEPTED, response_model=None)
def create_eval_job(
    body: EvalJobBody,
    request: Request,
    session: Annotated[Session, Depends(require_command_session)],
) -> dict[str, object] | JSONResponse:
    """Encola una medida. Si gasta y no trae `confirm`, `409` con la estimación."""
    pedida = _request_of(body, request)
    try:
        estimated = estimate(pedida)
    except EvalRefused as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    if estimated["spends"] and not body.confirm:
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content={"detail": CONFIRM, "estimate": estimated},
        )
    job = EvalJob(request=pedida.to_dict(), estimate=estimated, actor=session.user)
    try:
        eval_queue(request).enqueue(job)
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("No se pudo encolar la medida")
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    logger.info("Medida del gold set %s encolada por %s", job.job_id, session.user)
    return {"job_id": job.job_id, "state": "en cola", "estimate": estimated}


@router.get("/api/eval/jobs/{job_id}")
def get_eval_job(
    job_id: str,
    request: Request,
    session: Annotated[Session, Depends(require_session)],
) -> dict[str, Any]:
    """Estado y avance de un trabajo. La verdad de la medida es su corrida."""
    del session
    if _JOB.fullmatch(job_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No hay ese trabajo")
    found = eval_queue(request).status(job_id)
    if found is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No hay ese trabajo")
    return found


def _candidate(request: Request, candidate_id: str) -> Candidate:
    if _CANDIDATE.fullmatch(candidate_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No hay esa candidata")
    try:
        found = recording_store(request).get(candidate_id)
    except Exception as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "La base no responde") from exc
    if found is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No hay esa candidata")
    return found


@router.get("/api/eval/candidates/{candidate_id}")
def get_candidate(
    candidate_id: str,
    request: Request,
    session: Annotated[Session, Depends(require_session)],
) -> dict[str, object]:
    """Una candidata con su diferencia, si se puede medir y quién es la oficial (093 D5)."""
    del session
    found = _candidate(request, candidate_id)
    try:
        candidates = recording_store(request).list(found.case_name)
    except Exception:
        candidates = []
    try:
        body = candidate_diff(found, root=_root(request), candidates=candidates)
    except EvalRefused as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    body["code_matches"] = _code_matches(request)
    return body


def _code_matches(request: Request) -> bool | None:
    """Si `web` lleva el código y los prompts de la rama; `None` si no se sabe (093 D4)."""
    try:
        rama = _branch_digest(request)
    except HTTPException:
        # `stack-status` no responde o es anterior a esta ruta.
        return None
    if rama == "":
        return None
    return rama == measure_digest()


_MAKE_UP = "`web` lleva otro código que la rama: haz `make up` y vuelve a intentarlo"


@router.post("/api/eval/candidates/{candidate_id}/promote")
def promote_candidate(
    candidate_id: str,
    body: ConfirmBody,
    request: Request,
    session: Annotated[Session, Depends(require_command_session)],
) -> dict[str, object]:
    """Escribe la candidata en su caso y pide el commit de ese fichero (089)."""
    if not body.confirm:
        raise HTTPException(status.HTTP_409_CONFLICT, PROMOTE_CONFIRM)
    found = _candidate(request, candidate_id)
    root = _root(request) or goldset_root()
    if not os.access(root, os.W_OK):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "el gold set no se puede escribir desde aquí",
        )
    ready = _commit_ready(request)
    if not ready.get("ready"):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            str(ready.get("reason") or "ahora no se puede hacer el commit"),
        )
    try:
        written = promote(found.id, recordings=recording_store(request), root=root)
    except EvalUnavailable as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    except EvalRefused as exc:
        detail = str(exc)
        if "no se puede medir" in detail and _code_matches(request) is False:
            detail = f"{detail}; {_MAKE_UP}"
        raise HTTPException(status.HTTP_409_CONFLICT, detail) from exc
    relative = recording_relpath(found.case_name, found.recording_name)
    message = f"chore(eval): hacer oficial la grabación de {found.case_name} ({found.id})"
    commit_body = f"Hecha oficial desde el escritorio por {session.user}."
    try:
        committed = _commit_recording(request, relative, message, commit_body)
    except HTTPException as exc:
        return {
            "path": relative,
            "candidate": found.id,
            "committed": False,
            "sha": "",
            "branch": str(ready.get("branch") or ""),
            "commit_error": str(exc.detail),
            "commit_unknown": exc.status_code == status.HTTP_504_GATEWAY_TIMEOUT,
        }
    return {
        "path": relative,
        "candidate": found.id,
        "committed": True,
        "sha": committed.get("sha", ""),
        "branch": committed.get("branch", ""),
        "created": committed.get("created", "true") == "true",
        "written": str(written),
    }


@router.get("/api/eval/push")
def preview_push(
    request: Request,
    session: Annotated[Session, Depends(require_operador)],
) -> dict[str, object]:
    del session
    return _push_preview(request)


@router.post("/api/eval/push")
def push_now(
    body: PushBody,
    request: Request,
    session: Annotated[Session, Depends(require_command_session)],
) -> dict[str, object]:
    del session
    if not body.confirm:
        raise HTTPException(status.HTTP_409_CONFLICT, PUSH_CONFIRM)
    if not body.branch or not body.head:
        raise HTTPException(status.HTTP_409_CONFLICT, PUSH_UNSEEN)
    return _push_branch(request, body.branch, body.head)


def _commit_ready(request: Request) -> dict[str, object]:
    fake: Callable[[], dict[str, object]] | None = getattr(
        request.app.state, "gold_commit_ready", None
    )
    if fake is not None:
        return fake()
    return _stack_json("GET", "/gold/commit-ready")


def _branch_digest(request: Request) -> str:
    fake: Callable[[], str] | None = getattr(request.app.state, "gold_code_digest", None)
    if fake is not None:
        return fake()
    payload = _stack_json("GET", "/gold/code-digest", timeout_s=_DIGEST_TIMEOUT_S)
    return str(payload.get("code_digest") or "")


def _commit_recording(request: Request, path: str, message: str, body: str) -> dict[str, str]:
    fake: Callable[[str, str, str], dict[str, str]] | None = getattr(
        request.app.state, "gold_commit", None
    )
    if fake is not None:
        return fake(path, message, body)
    payload = _stack_json(
        "POST", "/gold/commit", json={"path": path, "message": message, "body": body}
    )
    return {key: str(payload.get(key, "")) for key in ("sha", "branch", "path", "created")}


def _push_preview(request: Request) -> dict[str, object]:
    fake: Callable[[], dict[str, object]] | None = getattr(
        request.app.state, "gold_push_preview", None
    )
    if fake is not None:
        return fake()
    return _stack_json("GET", "/gold/push")


def _push_branch(request: Request, branch: str, head: str) -> dict[str, object]:
    fake: Callable[[str, str], dict[str, object]] | None = getattr(
        request.app.state, "gold_push", None
    )
    if fake is not None:
        return fake(branch, head)
    return _stack_json("POST", "/gold/push", json={"branch": branch, "head": head})


def _stack_json(
    method: str,
    path: str,
    *,
    json: dict[str, str] | None = None,
    timeout_s: float | None = None,
) -> dict[str, object]:
    """Pregunta a `stack-status`. Un `504` es «no se sabe si se hizo»: solo en un POST."""
    writes = method == "POST"
    if timeout_s is None:
        timeout_s = _GIT_WRITE_TIMEOUT_S if writes else _GIT_TIMEOUT_S
    target = _settings().stack_status_url.strip().rstrip("/")
    if target == "":
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "stack-status no está disponible",
        )
    try:
        response = httpx.request(
            method,
            f"{target}{path}",
            json=json,
            timeout=httpx.Timeout(timeout_s, connect=_CONNECT_TIMEOUT_S),
        )
    except httpx.HTTPError as exc:
        if writes and not isinstance(exc, httpx.ConnectError | httpx.ConnectTimeout):
            raise HTTPException(
                status.HTTP_504_GATEWAY_TIMEOUT, "stack-status no llegó a contestar"
            ) from exc
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "stack-status no responde"
        ) from exc
    if response.status_code >= 400:
        detail: object
        try:
            detail = response.json().get("detail", response.text)
        except ValueError:
            detail = response.text
        raise HTTPException(response.status_code, str(detail))
    payload = response.json()
    if not isinstance(payload, dict):
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "stack-status respondió mal")
    return payload


@router.get("/api/eval-runs/{run_id}/compare/{other_id}")
def compare_eval_runs(
    run_id: str,
    other_id: str,
    request: Request,
    session: Annotated[Session, Depends(require_session)],
) -> dict[str, object]:
    """`run_id` frente a `other_id`, celda a celda con `compare()`."""
    del session
    if _RUN.fullmatch(run_id) is None or _RUN.fullmatch(other_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No hay esa corrida")
    store = _run_store(request)
    try:
        current = store.get(run_id)
        baseline = store.get(other_id)
    except EvalRunUnavailable as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "La base no responde") from exc
    if current is None or baseline is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No hay esa corrida")
    try:
        load_modules()
    except EvalRefused as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    return {
        "run": run_id,
        "baseline": other_id,
        "cells": compare_runs(current, baseline),
    }
