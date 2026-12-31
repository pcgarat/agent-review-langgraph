"""Lo que comparten las piezas del analista (090): la sesión y sus estados.

Una sesión es un intento de mejorar el grafo: se pide, Claude Code trabaja en su
clon, el proceso comprueba la rama y abre el PR. La verdad vive en Postgres
(`analyst_sessions`); la cola y los pasos en directo, en Redis.
"""

from __future__ import annotations

import re
import secrets
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from typing import Any

SESSION_ID = re.compile(r"an-[0-9a-f]{8}")
BRANCH_PREFIX = "analista/"

# Estados abiertos, en orden.
QUEUED = "en cola"
PREPARING = "preparando"
WORKING = "trabajando"
CHECKING = "comprobando"
JUDGING = "juzgando"
PUBLISHING = "publicando"
# Estados cerrados.
DONE = "hecha"  # hay PR
NO_GAIN = "sin mejora"
FAILED = "fallida"
CANCELLED = "cancelada"

OPEN_STATES = (QUEUED, PREPARING, WORKING, CHECKING, JUDGING, PUBLISHING)
CLOSED_STATES = (DONE, NO_GAIN, FAILED, CANCELLED)

# Por qué salió una sesión (D11).
BY_HAND = "mano"
ON_WORSE = "empeora"
AT_NIGHT = "noche"


def new_session_id() -> str:
    return "an-" + secrets.token_hex(4)


def branch_of(session_id: str) -> str:
    return BRANCH_PREFIX + session_id


@dataclass(frozen=True)
class SessionRequest:
    """Lo que pide quien lanza. Los topes son de esta sesión (D12)."""

    max_calls: int
    timeout_s: float
    # Corrida de la que parte (`ev-…`). Vacía: la última cerrada.
    run_id: str = ""
    # Nodo a mejorar. Vacío: lo elige Claude.
    node: str = ""
    # Modelo del CLI. Vacío: el del CLI.
    model: str = ""
    # Tope del `juez`, aparte del de Claude. Cero: esta sesión no se juzga.
    judge_max_calls: int = 0
    # Quién la pidió: `mano`, `empeora` o `noche` (D11).
    origin: str = BY_HAND
    # El nivel publicado al lanzarla (D8). Al acabar vale el más bajo de este y el de entonces.
    autonomy: str = "propone"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> SessionRequest:
        return cls(
            max_calls=int(raw["max_calls"]),
            timeout_s=float(raw["timeout_s"]),
            run_id=str(raw.get("run_id") or ""),
            node=str(raw.get("node") or ""),
            model=str(raw.get("model") or ""),
            judge_max_calls=int(raw.get("judge_max_calls") or 0),
            origin=str(raw.get("origin") or BY_HAND),
            autonomy=str(raw.get("autonomy") or "propone"),
        )


@dataclass(frozen=True)
class Usage:
    """Gasto contado por la pasarela, no por Claude (D2)."""

    calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0

    def to_dict(self) -> dict[str, int]:
        return asdict(self)


@dataclass
class AnalystSession:
    id: str
    request: SessionRequest
    actor: str = ""
    state: str = QUEUED
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    started_at: datetime | None = None
    finished_at: datetime | None = None
    base_sha: str = ""
    head_sha: str = ""
    branch: str = ""
    usage: Usage = field(default_factory=Usage)
    # Lo que Claude deja en `resultado.json` e `informe.md`, ya comprobado.
    title: str = ""
    summary: str = ""
    report: str = ""
    # Hipótesis probadas: `[{"node", "hypothesis", "result"}]`. Memoria de la siguiente.
    tried: list[dict[str, str]] = field(default_factory=list)
    pr_url: str = ""
    # Rutas del examen que toca la rama: con alguna, no se juzga (D5).
    protected: list[str] = field(default_factory=list)
    # Lo que dijo el `juez` (`Verdict.to_dict`). Vacío: aún no ha contestado.
    verdict: dict[str, Any] = field(default_factory=dict)
    # Lo que gastó el `juez`, aparte de `usage`, que es lo de Claude. Solo lo escribe él.
    judge_calls: int = 0
    # Qué se aplicó solo y qué lo impidió (`apply.Applied`). Vacío: nivel `propone`.
    applied: dict[str, Any] = field(default_factory=dict)
    # Por qué acabó `fallida` o `cancelada`.
    error: str = ""

    @property
    def closed(self) -> bool:
        return self.state in CLOSED_STATES


@dataclass(frozen=True)
class Outcome:
    """Lo que Claude dice al terminar. `improved` falso: no hay PR."""

    improved: bool
    title: str = ""
    summary: str = ""
    report: str = ""
    tried: tuple[dict[str, str], ...] = ()
    # La configuración candidata que propone. Solo hace falta si la rama trae varias.
    candidate: str = ""


@dataclass(frozen=True)
class GuardResult:
    """La comprobación de la rama (D3, D5). Con `blocked`, no sale del contenedor."""

    blocked: tuple[str, ...] = ()
    protected: tuple[str, ...] = ()
    files: tuple[str, ...] = ()


class AnalystError(Exception):
    """Fallo con un motivo que se puede enseñar en la sesión. Nunca lleva un secreto."""


class AnalystBusy(AnalystError):
    """Ya hay una sesión abierta (D12). Aparte: no es un fallo de la base."""


class SessionCancelled(AnalystError):
    """Alguien pidió cancelar."""
