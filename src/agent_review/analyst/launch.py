"""Los topes con los que sale una sesión, a mano o sola (090 D11 y D12)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from agent_review.analyst.model import BY_HAND, SessionRequest
from agent_review.settings import Settings


@dataclass(frozen=True)
class Limits:
    """Los diales publicados y lo gastado hoy."""

    max_calls: int
    timeout_s: float
    daily_max_calls: int
    calls_today: int
    model: str
    judge_max_calls: int
    autonomy: str
    launch: str
    launch_hour: int

    @property
    def left_today(self) -> int:
        return max(self.daily_max_calls - self.calls_today, 0)

    def to_dict(self) -> dict[str, object]:
        return {
            "max_calls": self.max_calls,
            "timeout_s": self.timeout_s,
            "daily_max_calls": self.daily_max_calls,
            "calls_today": self.calls_today,
            "model": self.model,
            "judge_max_calls": self.judge_max_calls,
            "autonomy": self.autonomy,
            "launch": self.launch,
            "launch_hour": self.launch_hour,
        }

    def request(
        self,
        *,
        run_id: str = "",
        node: str = "",
        max_calls: int | None = None,
        timeout_s: float | None = None,
        origin: str = BY_HAND,
    ) -> SessionRequest:
        """La petición, recortada a lo que queda del día."""
        calls = min(max_calls or self.max_calls, self.left_today)
        return SessionRequest(
            max_calls=calls,
            # Lo que deja libre Claude aunque agote lo suyo: el día no se pasa nunca.
            judge_max_calls=min(self.judge_max_calls, self.left_today - calls),
            timeout_s=float(self.timeout_s if timeout_s is None else timeout_s),
            run_id=run_id,
            node=node,
            model=self.model,
            origin=origin,
            autonomy=self.autonomy,
        )


def limits_of(settings: Settings, calls_today: int) -> Limits:
    return Limits(
        max_calls=settings.analyst_max_calls,
        timeout_s=settings.analyst_timeout_s,
        daily_max_calls=settings.analyst_daily_max_calls,
        calls_today=calls_today,
        model=settings.analyst_model.strip(),
        judge_max_calls=settings.analyst_judge_max_calls,
        autonomy=settings.analyst_autonomy,
        launch=settings.analyst_launch,
        launch_hour=settings.analyst_launch_hour,
    )


def start_of_day(now: datetime | None = None) -> datetime:
    """El día del tope empieza a medianoche UTC, igual en cualquier máquina."""
    moment = now or datetime.now(UTC)
    return moment.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
