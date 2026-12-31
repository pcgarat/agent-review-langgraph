"""El veredicto del `juez` (090 D5–D7): recuentos, ruido y conclusión. Sin red ni ficheros.

De los casos apartados solo existe aquí la suma de su grupo. Ni un nombre, ni una
etiqueta, ni el motivo por el que uno no se pudo medir.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from statistics import mean
from typing import Any

from agent_review.analyst.model import Usage
from agent_review.eval_runs import MIN_ROLE_LABELS

BETTER = "mejora"
WORSE = "empeora"
UNCLEAR = "no concluyente"
SMALL_SAMPLE = "muestra insuficiente"
INVALID = "invalida"
NOT_JUDGED = "no juzgada"

# Pasadas por lado, como el examen de un nodo (088 D5): con una sola no hay ruido que medir.
PASSES = 3

# Lo que se suma de cada pasada. Todo lo demás sale de aquí.
COUNTS = ("tp", "fn", "fp", "fp_labeled")
# Métrica → si subir es mejorar.
METRICS = {"recall": True, "precision": True, "trampas": False}

Counts = Mapping[str, int]
# `examen.verdict_with_noise` de `main`: el `juez` no tiene otro umbral de ruido.
NoiseRule = Callable[..., tuple[str, float]]


@dataclass(frozen=True)
class GroupScore:
    """Un grupo de casos, sin la propuesta y con ella. Solo agregados (D7)."""

    verdict: str
    cases: int = 0
    labels: int = 0
    reason: str = ""
    current: dict[str, float | None] = field(default_factory=dict)
    candidate: dict[str, float | None] = field(default_factory=dict)
    noise: dict[str, float] = field(default_factory=dict)


@dataclass(frozen=True)
class Verdict:
    """Lo que el `juez` dice de una rama. `proposal` es la candidata, ya validada."""

    verdict: str
    reason: str = ""
    seen: GroupScore | None = None
    held: GroupScore | None = None
    passes: int = PASSES
    usage: Usage = field(default_factory=Usage)
    # Los ajustes que cambia, con la forma de la configuración candidata. Vacío: código.
    proposal: dict[str, Any] = field(default_factory=dict)
    # Si el código de partida que midió es la versión desplegada, que es donde se publicaría.
    deployed: bool = False
    # Revisión de Configuración sobre la que midió los dos lados. `None`: no llegó a leerla.
    config_revision: int | None = None

    @property
    def accepted(self) -> bool:
        return self.verdict == BETTER

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> Verdict:
        def group(name: str) -> GroupScore | None:
            value = raw.get(name)
            return GroupScore(**value) if isinstance(value, Mapping) else None

        return cls(
            verdict=str(raw["verdict"]),
            reason=str(raw.get("reason") or ""),
            seen=group("seen"),
            held=group("held"),
            passes=int(raw.get("passes") or PASSES),
            usage=Usage(**(raw.get("usage") or {})),
            proposal=dict(raw.get("proposal") or {}),
            deployed=raw.get("deployed") is True,
            config_revision=raw.get("config_revision"),
        )


def not_judged(reason: str, *, usage: Usage | None = None) -> Verdict:
    return Verdict(NOT_JUDGED, reason, usage=usage or Usage())


def add_usage(left: Usage, right: Usage) -> Usage:
    return Usage(
        left.calls + right.calls,
        left.prompt_tokens + right.prompt_tokens,
        left.completion_tokens + right.completion_tokens,
    )


def score_group(
    current: Sequence[Sequence[Counts]],
    candidate: Sequence[Sequence[Counts]],
    *,
    noise_rule: NoiseRule,
) -> GroupScore:
    """`current[pasada][caso]` y lo mismo de la candidata, sobre los mismos casos."""
    cases = len(current[0])
    left = [_ratios(_total(one_pass)) for one_pass in current]
    right = [_ratios(_total(one_pass)) for one_pass in candidate]
    # Las etiquetas son del caso, no de la pasada: valen las de cualquiera.
    first = _total(current[0])
    labels = first["tp"] + first["fn"]
    noise: dict[str, float] = {}
    verdicts: list[str] = []
    for metric, higher_better in METRICS.items():
        before = [item[metric] for item in left]
        after = [item[metric] for item in right]
        known_before = [value for value in before if value is not None]
        known_after = [value for value in after if value is not None]
        if not known_before or not known_after:
            continue
        verdict, spread = noise_rule(known_before, known_after, higher_better=higher_better)
        noise[metric] = round(spread, 4)
        verdicts.append(verdict)
    return GroupScore(
        verdict=SMALL_SAMPLE if labels < MIN_ROLE_LABELS else _combine(verdicts),
        cases=cases,
        labels=labels,
        current=_means(left),
        candidate=_means(right),
        noise=noise,
    )


def conclude(seen: GroupScore, held: GroupScore) -> str:
    """Mejora solo si mejoran los dos. Si no, el peor de los dos."""
    order = (INVALID, WORSE, UNCLEAR, SMALL_SAMPLE, BETTER)
    return min(seen.verdict, held.verdict, key=order.index)


def _combine(verdicts: Sequence[str]) -> str:
    better, worse = BETTER in verdicts, WORSE in verdicts
    if better == worse:
        # Ninguno, o uno a cambio del otro: no es una mejora.
        return UNCLEAR
    return BETTER if better else WORSE


def _total(cases: Sequence[Counts]) -> dict[str, int]:
    return {name: sum(int(item[name]) for item in cases) for name in COUNTS}


def _ratios(counts: Counts) -> dict[str, float | None]:
    def ratio(whole: int) -> float | None:
        return round(counts["tp"] / whole, 4) if whole else None

    return {
        "recall": ratio(counts["tp"] + counts["fn"]),
        "precision": ratio(counts["tp"] + counts["fp"]),
        "trampas": float(counts["fp_labeled"]),
    }


def _means(passes: Sequence[Mapping[str, float | None]]) -> dict[str, float | None]:
    found: dict[str, float | None] = {}
    for metric in METRICS:
        values = [value for item in passes if (value := item[metric]) is not None]
        found[metric] = round(mean(values), 4) if values else None
    return found
