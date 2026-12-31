"""Puertos del analista (090). Se inyectan: los tests no usan red, GitHub ni Claude."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from agent_review.analyst.model import (
    AnalystSession,
    GuardResult,
    Outcome,
    SessionRequest,
    Usage,
)
from agent_review.analyst.verdict import Verdict


@dataclass(frozen=True)
class GatewayGrant:
    """Lo que Claude recibe de la pasarela: una dirección y una clave de sesión."""

    base_url: str
    # Fuera del `repr`: no puede acabar en un log.
    key: str = field(repr=False)


@runtime_checkable
class GatewayAdmin(Protocol):
    """Las sesiones de la pasarela (D2)."""

    def open(self, session_id: str, *, max_calls: int, ttl_s: float) -> GatewayGrant: ...

    def usage(self, session_id: str) -> Usage: ...

    def close(self, session_id: str) -> Usage:
        """Anula la clave y devuelve el gasto final. Repetirlo no falla."""
        ...


@runtime_checkable
class AnalystStore(Protocol):
    """Las sesiones en Postgres. La verdad."""

    def create(self, request: SessionRequest, *, actor: str) -> AnalystSession:
        """Abre una sesión `en cola`. Lanza `AnalystBusy` si ya hay una abierta."""
        ...

    def get(self, session_id: str) -> AnalystSession | None: ...

    def list_sessions(self, *, limit: int = 50) -> list[AnalystSession]:
        """De la más reciente a la más antigua."""
        ...

    def active(self) -> AnalystSession | None: ...

    def save(self, session: AnalystSession) -> None:
        """Escribe todos los campos menos `id`, `request`, `actor` y `created_at`.

        Tampoco `judge_calls`: lo escribe el `juez`, que puede acabar después.
        """
        ...

    def claim(self, session_id: str) -> AnalystSession | None:
        """El servicio se queda la sesión: de `en cola` a `preparando`, en un solo paso.

        `None` si ya no estaba `en cola`: alguien la canceló o ya se empezó.
        """
        ...

    def close_queued(self, session_id: str, *, state: str, error: str) -> AnalystSession | None:
        """Cierra una sesión que nadie ha empezado, en un solo paso.

        `None` si ya no estaba `en cola`. Con `claim`, solo gana uno de los dos: ni el
        servicio reabre una cancelada, ni `web` cierra por debajo una empezada.
        """
        ...

    def calls_since(self, moment: datetime) -> int:
        """Llamadas gastadas por las sesiones creadas desde `moment` (tope diario)."""
        ...

    def close_open(self, *, reason: str) -> list[str]:
        """Pasa a `fallida` lo que quedó empezado de otro arranque. No toca `en cola`."""
        ...


@runtime_checkable
class AnalystQueue(Protocol):
    """La cola y lo que se ve en directo, en Redis."""

    def enqueue(self, session_id: str) -> None: ...

    def dequeue(self, *, timeout_s: float = 5.0) -> str | None: ...

    def ack(self) -> None: ...

    def abandon_inflight(self) -> list[str]: ...

    def request_cancel(self, session_id: str) -> None: ...

    def cancel_requested(self, session_id: str) -> bool: ...

    def append_event(self, session_id: str, event: dict[str, Any]) -> None:
        """Un paso: `{"at": <epoch>, "kind": …, "text": …}`. Se guardan los últimos."""
        ...

    def events(self, session_id: str, *, after: int = 0) -> tuple[list[dict[str, Any]], int]:
        """Los pasos posteriores al cursor `after`, y el cursor siguiente."""
        ...


@dataclass(frozen=True)
class Prepared:
    """El clon listo para Claude."""

    clone: Path
    inputs: Path
    delivery: Path
    branch: str
    base_sha: str


@runtime_checkable
class Workspace(Protocol):
    def prepare(self, session: AnalystSession) -> Prepared:
        """Clon limpio desde `main`, rama nueva y mediciones exportadas."""
        ...

    def bundle(self, prepared: Prepared) -> Path | None:
        """La rama en un *bundle*, hecho como Claude. `None` si no hay commits nuevos."""
        ...

    def moved(self, base_sha: str) -> bool:
        """Si `main` ha cambiado el grafo o el examen desde ese commit (D9)."""
        ...


@runtime_checkable
class ClaudeWorker(Protocol):
    def run(
        self,
        session: AnalystSession,
        prepared: Prepared,
        grant: GatewayGrant,
        *,
        on_event: Callable[[dict[str, Any]], None],
        cancelled: Callable[[], bool],
    ) -> Outcome:
        """Una sesión entera de Claude Code. Lanza `SessionCancelled` o `AnalystError`."""
        ...


@runtime_checkable
class Guard(Protocol):
    def check(
        self, session: AnalystSession, prepared: Prepared, bundle: Path, secrets: Sequence[str]
    ) -> tuple[GuardResult, str]:
        """Importa el *bundle* en `salida.git` y lo comprueba. Devuelve también el HEAD."""
        ...


@runtime_checkable
class JudgeDesk(Protocol):
    def judge(
        self,
        session: AnalystSession,
        *,
        candidate: str,
        on_progress: Callable[[str], None],
        cancelled: Callable[[], bool],
    ) -> Verdict:
        """Encarga la rama al `juez` y espera (D5). Un fallo suyo no tumba la sesión: sale
        como `no juzgada`. Solo lanza `SessionCancelled`."""
        ...

    def abandon(self) -> None:
        """Al arrancar: retira lo que encargó el proceso anterior. Lanza si no puede, para
        que el arranque lo repita."""
        ...


@runtime_checkable
class Publisher(Protocol):
    def ready(self) -> str:
        """Vacío si se puede publicar; si no, el motivo (falta el token)."""
        ...

    def publish(
        self,
        session: AnalystSession,
        *,
        head_sha: str,
        body: str,
        secrets: Sequence[str],
        cancelled: Callable[[], bool] = lambda: False,
    ) -> str:
        """Sube la rama desde `salida.git` y abre el PR. Devuelve su dirección.

        Si la cancelan durante la subida, no abre el PR y lanza `SessionCancelled`."""
        ...

    def auto_merge(self, session: AnalystSession, *, secrets: Sequence[str]) -> None:
        """Pide a GitHub que acepte el PR cuando el CI esté en verde (D8). Lanza
        `AnalystError` si no puede, o si `main` no exige el CI."""
        ...


@runtime_checkable
class Applier(Protocol):
    def apply(
        self,
        session: AnalystSession,
        result: GuardResult,
        secrets: Sequence[str],
        *,
        cancelled: Callable[[], bool],
        on_published: Callable[[dict[str, Any]], None],
    ) -> dict[str, Any]:
        """Aplica lo que permita el nivel de autonomía, con el PR ya abierto (D8, D9).

        Vacío con el nivel `propone`. Lo que no puede aplicar lo cuenta, no lo lanza. Mira
        `cancelled` justo antes de cada cambio, y llama a `on_published` en cuanto los
        ajustes están en vigor, antes de seguir con el PR."""
        ...
