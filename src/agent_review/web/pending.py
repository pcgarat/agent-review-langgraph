"""Qué servicio hay que reiniciar o recrear, y por qué dato (053 D10, ADR-0059).

Cruza dos fuentes: la hora de arranque y el entorno desfasado que da
`stack-status`, y el historial de `panel_config`. Un servicio tiene pendiente un
dial si arrancó antes de la última revisión que lo cambió. Nada de aquí lleva un
valor: solo nombres.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import UTC, datetime

from agent_review.config_store import HistoryEntry
from agent_review.stack_status.report import RESTARTABLE_SERVICES

_ABSENT = object()


def last_changes(history: Sequence[HistoryEntry], names: Sequence[str]) -> dict[str, datetime]:
    """Hora de la última revisión que cambió cada dial. Sin cambio, no sale."""
    changed: dict[str, datetime] = {}
    previous: dict[str, object] = {name: _ABSENT for name in names}
    for entry in sorted(history, key=lambda item: item.revision):
        for name in names:
            value = entry.overrides.get(name, _ABSENT)
            if value != previous[name]:
                changed[name] = _aware(entry.updated_at)
                previous[name] = value
    return changed


def pending_restarts(
    services: Sequence[Mapping[str, object]],
    readers: Mapping[str, Sequence[str]],
    changes: Mapping[str, datetime],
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
        for dial, who in readers.items():
            when = changes.get(dial)
            if name in who and when is not None and when > started:
                reasons.append({"kind": "dial", "name": dial})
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
