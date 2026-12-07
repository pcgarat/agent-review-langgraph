"""Qué servicio hay que reiniciar o recrear, y por qué dato (053 D10, ADR-0059).

Cruza dos fuentes: la hora de arranque y el entorno desfasado que da
`stack-status`, y el historial de `panel_config`. Un servicio tiene pendiente un
dial si el valor publicado hoy no es el que estaba publicado cuando arrancó: un
cambio deshecho antes de reiniciar no pide nada. Nada de aquí lleva un valor:
solo nombres.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import UTC, datetime

from agent_review.config_store import HistoryEntry
from agent_review.stack_status.report import RESTARTABLE_SERVICES

_ABSENT = object()


def oldest_start(services: Sequence[Mapping[str, object]]) -> datetime | None:
    """El arranque más antiguo: el historial anterior a él no hace falta."""
    starts = [moment for item in services if (moment := _parse(item.get("started_at")))]
    return min(starts) if starts else None


def changed_since(
    history: Sequence[HistoryEntry], names: Sequence[str], started: datetime
) -> list[str]:
    """Diales cuyo valor publicado hoy no es el que regía en `started`."""
    ordered = sorted(history, key=lambda item: item.revision)
    if not ordered:
        return []
    before = [entry for entry in ordered if _aware(entry.updated_at) <= started]
    at_start = before[-1].overrides if before else {}
    now = ordered[-1].overrides
    return [name for name in names if at_start.get(name, _ABSENT) != now.get(name, _ABSENT)]


def pending_restarts(
    services: Sequence[Mapping[str, object]],
    readers: Mapping[str, Sequence[str]],
    history: Sequence[HistoryEntry],
) -> list[dict[str, object]]:
    """Un registro por servicio con algo pendiente, en el orden de `services`."""
    found: list[dict[str, object]] = []
    for service in services:
        name = str(service.get("name", ""))
        started = _parse(service.get("started_at"))
        if name == "" or started is None:
            continue
        reasons: list[dict[str, str]] = [
            {"kind": "env", "name": str(key)} for key in _names(service.get("env"))
        ]
        mine = [dial for dial, who in readers.items() if name in who]
        reasons.extend(
            {"kind": "dial", "name": dial} for dial in changed_since(history, mine, started)
        )
        if not reasons:
            continue
        recreate = any(reason["kind"] == "env" for reason in reasons)
        found.append(
            {
                "name": name,
                "action": "recreate" if recreate else "restart",
                "restartable": name in RESTARTABLE_SERVICES,
                "reasons": reasons,
            }
        )
    return found


def _names(raw: object) -> list[str]:
    return [str(item) for item in raw] if isinstance(raw, list) else []


def _parse(raw: object) -> datetime | None:
    if not isinstance(raw, str) or raw == "":
        return None
    try:
        return _aware(datetime.fromisoformat(raw))
    except ValueError:
        return None


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)
