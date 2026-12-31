from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from agent_review.domain.models import (
    UNREAD_NO_VERIFIER,
    AutofixClass,
    Finding,
    FindingAction,
    Impact,
    ProtectedSubject,
    PublicationMode,
    Severity,
    Verification,
    keeps_severity,
    published_when_held,
    unread_not_selected,
)
from agent_review.globs import path_matches

logger = logging.getLogger(__name__)


class PolicyError(RuntimeError):
    pass


# Escalera unica de autonomia. `escalate` no es un nivel de autonomia (es un
# freno aparte) pero entra en la escala: asi comparar acciones nunca lanza
# KeyError.
_AUTONOMY_RANK = {
    FindingAction.REPORT: 0,
    FindingAction.FIX_WITH_APPROVAL: 1,
    FindingAction.FIX_AUTO: 2,
    FindingAction.ESCALATE: 3,
}

# Valores del techo global (el dial `max_autonomy`, 040 D2).
AUTONOMY_LEVELS = (
    FindingAction.REPORT,
    FindingAction.FIX_WITH_APPROVAL,
    FindingAction.FIX_AUTO,
)

_VERIFIED_DEFAULT = frozenset(
    {
        Verification.VERIFIED_STATIC,
        Verification.VERIFIED_GROUNDED,
        Verification.VERIFIED_EXECUTED,
    }
)

# `severity_gate.degrade_to: step` (073 D4): un `unproven` baja **un** escalón en
# vez de saltar a una severidad fija. Un P1 sin verificar no debe publicarse junto
# a lo más leve. Es el valor de fábrica (`AUTONOMY_POLICY_FACTORY`).
STEP_DEGRADE = "step"

# Un escalón, de P0 a P3. P3 ya no baja.
_ONE_STEP_DOWN = {
    Severity.P0: Severity.P1,
    Severity.P1: Severity.P2,
    Severity.P2: Severity.P3,
    Severity.P3: Severity.P3,
}

# 097 D3: lo cierto que no es un fallo baja a `P3` y se queda en la ficha.
_LOWERED_IMPACT = {
    Impact.UPKEEP: "cierto, pero es de mantenimiento",
    Impact.INTENDED: "cierto, pero es así a propósito",
    Impact.PREEXISTING: "cierto, pero ya estaba antes del PR",
    Impact.UNREACHED: "cierto, pero nadie da la entrada que lo provoca",
}


@dataclass(frozen=True)
class PolicyResult:
    """Resultado de aplicar la politica a un hallazgo, con trazabilidad."""

    action: FindingAction
    reason: str
    matched_rule: str
    policy_version: str
    severity: Severity
    severity_reason: str = ""
    publication: PublicationMode = PublicationMode.FULL


@dataclass(frozen=True)
class Rule:
    index: int
    action: FindingAction
    reason: str
    when: dict[str, Any]


@dataclass(frozen=True)
class _GateOutcome:
    severity: Severity
    severity_reason: str
    publication: PublicationMode
    degraded: bool
    # Regla del gate que decide la publicación (`gate:hold`, `gate:refuted`,
    # `gate:impact`, `gate:unanchored`).
    matched_rule: str = ""


# Lo que el gate rebaja cuando la review no tiene verificador. Lo demás del umbral pide
# un veredicto que nadie puede dar, así que se queda como lo puso la persona (ADR-0088).
_GATED_WITHOUT_VERIFIER = frozenset({Severity.P0, Severity.P1})


def _cause_note(cause: str | None) -> str:
    """Cola del motivo que dice por qué no hay veredicto positivo (073 D7, 096 D7)."""
    text = (cause or "").strip()
    return f" ({text})" if text else ""


def _as_list(value: Any) -> list[Any]:
    if isinstance(value, list):
        return value
    return [value]


def _autonomy(value: str | FindingAction) -> FindingAction:
    """Techo global que llega del dial `max_autonomy` (040 D2).

    `escalate` no es un techo: es un freno por hallazgo. El dial no lo admite.
    """
    try:
        action = FindingAction(value.strip() if isinstance(value, str) else value)
    except ValueError:
        raise PolicyError(f"max_autonomy invalido: {value!r}") from None
    if action not in AUTONOMY_LEVELS:
        raise PolicyError(f"max_autonomy invalido: {value!r}")
    return action


def _match_condition(condition: dict[str, Any], finding: Finding) -> bool:
    """Casa una condicion. Todas las claves del `when` deben cumplirse."""
    for key, expected in condition.items():
        if key == "protected_subject":
            # "*" significa "cualquier tema protegido".
            if expected == "*":
                if finding.protected_subject is None:
                    return False
                continue
            if finding.protected_subject != ProtectedSubject(expected):
                return False
        elif key == "severity":
            if finding.severity not in [Severity(v) for v in _as_list(expected)]:
                return False
        elif key == "autofix_class":
            if finding.autofix_class != AutofixClass(expected):
                return False
        elif key == "confidence":
            if finding.confidence not in _as_list(expected):
                return False
        elif key == "paths":
            patterns = [str(p) for p in _as_list(expected)]
            if not any(path_matches(finding.file, p) for p in patterns):
                return False
        else:
            raise PolicyError(f"Campo no soportado en la politica: {key}")
    return True


def _parse_severities(raw: Any, *, field: str) -> frozenset[Severity]:
    values = _as_list(raw)
    if not values:
        raise PolicyError(f"severity_gate.{field} no puede estar vacio")
    try:
        return frozenset(Severity(item) for item in values)
    except ValueError as exc:
        raise PolicyError(f"severity_gate.{field} invalido: {raw!r}") from exc


def _parse_verified(raw: Any) -> frozenset[Verification]:
    values = _as_list(raw)
    if not values:
        raise PolicyError("severity_gate.verified no puede estar vacio")
    allowed = {
        Verification.VERIFIED_STATIC,
        Verification.VERIFIED_GROUNDED,
        Verification.VERIFIED_EXECUTED,
    }
    parsed: set[Verification] = set()
    for item in values:
        try:
            value = Verification(item)
        except ValueError as exc:
            raise PolicyError(f"severity_gate.verified invalido: {item!r}") from exc
        if value not in allowed:
            raise PolicyError(
                f"severity_gate.verified solo admite veredictos positivos, no {value.value!r}"
            )
        parsed.add(value)
    return frozenset(parsed)


def _validate_severity_gate(gate: dict[str, Any]) -> dict[str, Any]:
    """Normaliza y valida el bloque; falla al arrancar si esta mal formado."""
    require = _parse_severities(gate.get("require_verified_for"), field="require_verified_for")
    verified = _parse_verified(gate.get("verified", [v.value for v in _VERIFIED_DEFAULT]))
    degrade_raw = gate.get("degrade_to", STEP_DEGRADE)
    if degrade_raw == STEP_DEGRADE:
        degrade_to: Severity | None = None
    else:
        try:
            degrade_to = Severity(degrade_raw)
        except ValueError as exc:
            raise PolicyError(f"severity_gate.degrade_to invalido: {degrade_raw!r}") from exc
    on_unverified = str(gate.get("on_unverified", "degrade"))
    if on_unverified == "possibles":
        raise PolicyError(
            "severity_gate.on_unverified=possibles aun no esta implementado; usa degrade u hold"
        )
    if on_unverified not in {"degrade", "hold"}:
        raise PolicyError(f"severity_gate.on_unverified invalido: {on_unverified!r}")
    on_refuted = str(gate.get("on_refuted", "drop"))
    if on_refuted not in {"drop", "summary"}:
        raise PolicyError(f"severity_gate.on_refuted invalido: {on_refuted!r}")
    return {
        "require_verified_for": require,
        "verified": verified,
        "degrade_to": degrade_to,
        "on_unverified": on_unverified,
        "on_refuted": on_refuted,
    }


class PolicyEngine:
    """Enrutamiento por hallazgo. Determinista y auditable: sin LLM.

    Ver docs/iniciativas/archivo/001-diseno-base/spec.md, apartado 3.
    """

    _RANK = _AUTONOMY_RANK

    def __init__(
        self, config: dict[str, Any], *, max_autonomy: str | FindingAction = "report"
    ) -> None:
        # El techo es el dial `max_autonomy` (040 D2), no el YAML. Un YAML que aún
        # lo declare se acepta y se ignora: el texto viejo de la política no rompe
        # el arranque, pero tampoco vuelve a ser una segunda fuente del techo.
        if "max_autonomy" in config:
            logger.warning(
                "max_autonomy en la política se ignora: el techo es el dial max_autonomy"
            )
        self._max_autonomy = _autonomy(max_autonomy)
        self._default = FindingAction(config.get("default_action", "report"))
        self._version = str(config.get("version", "0"))
        self._guards: dict[str, Any] = config.get("guards", {}) or {}
        gate = config.get("severity_gate")
        if gate is None:
            self._severity_gate: dict[str, Any] = {}
            self._gate: dict[str, Any] | None = None
        elif not isinstance(gate, dict):
            raise PolicyError("severity_gate debe ser un mapa")
        elif not gate:
            self._severity_gate = {}
            self._gate = None
        else:
            self._gate = _validate_severity_gate(gate)
            # Vista cruda para L2 / raw(): listas serializables como en el YAML.
            raw_degrade = self._gate["degrade_to"]
            self._severity_gate = {
                "require_verified_for": [s.value for s in self._gate["require_verified_for"]],
                "verified": [v.value for v in self._gate["verified"]],
                "on_unverified": self._gate["on_unverified"],
                "degrade_to": STEP_DEGRADE if raw_degrade is None else raw_degrade.value,
                "on_refuted": self._gate["on_refuted"],
            }
        self._rules: list[Rule] = [
            Rule(
                index=index,
                action=FindingAction(rule["action"]),
                reason=str(rule.get("reason", "")),
                when=rule.get("when", {}) or {},
            )
            for index, rule in enumerate(config.get("rules", []))
        ]

    @classmethod
    def from_file(
        cls, path: str | Path, *, max_autonomy: str | FindingAction = "report"
    ) -> PolicyEngine:
        return load_policy(path, max_autonomy=max_autonomy)

    @property
    def version(self) -> str:
        return self._version

    @property
    def guards(self) -> dict[str, Any]:
        return self._guards

    @property
    def severity_gate(self) -> dict[str, Any]:
        """Bloque `severity_gate` del YAML (011); vacío si no está declarado."""
        return self._severity_gate

    def raw(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "version": self._version,
            "max_autonomy": self._max_autonomy.value,
            "guards": self._guards,
        }
        if self._severity_gate:
            payload["severity_gate"] = self._severity_gate
        return payload

    def _cap(self, action: FindingAction) -> FindingAction:
        """Aplica el techo global.

        Con `max_autonomy: report` (Fase 1) todo se degrada a report, tambien
        escalate: se informa la razon pero el grafo no pausa ni arregla.
        Con techos mayores, escalate nunca se rebaja (freno de seguridad).
        """
        if self._max_autonomy is FindingAction.REPORT:
            return FindingAction.REPORT
        if action is FindingAction.ESCALATE:
            return action
        if self._RANK[action] <= self._RANK[self._max_autonomy]:
            return action
        return self._max_autonomy

    def is_never_auto(self, file: str) -> bool:
        patterns = [str(p) for p in self._guards.get("never_auto_paths", [])]
        return any(path_matches(file, pattern) for pattern in patterns)

    def _apply_gate(
        self,
        finding: Finding,
        unverified_cause: str | None = None,
        impact: Impact | None = None,
    ) -> _GateOutcome:
        """Severidad efectiva y modo de publicacion (011, 073). Sin bloque: no-op."""
        if self._gate is None:
            return _GateOutcome(
                severity=finding.severity,
                severity_reason="",
                publication=PublicationMode.FULL,
                degraded=False,
            )

        if finding.verification is Verification.REFUTED:
            mode = (
                PublicationMode.DROP
                if self._gate["on_refuted"] == "drop"
                else PublicationMode.SUMMARY
            )
            return _GateOutcome(
                severity=finding.severity,
                severity_reason="refutado por el verificador",
                publication=mode,
                degraded=False,
                matched_rule="gate:refuted",
            )

        require: frozenset[Severity] = self._gate["require_verified_for"]
        verified: frozenset[Verification] = self._gate["verified"]
        nobody_to_ask = (
            unverified_cause == UNREAD_NO_VERIFIER
            and finding.severity not in _GATED_WITHOUT_VERIFIER
        )
        if (
            finding.severity in require
            and finding.verification not in verified
            and not nobody_to_ask
        ):
            # 073 D4/D5: un `unproven` que leyó se esconde con `hold`; el que no
            # pudo leer (presupuesto, fallo, sin verificador), se quedó sin veredicto o
            # confirmó sin un escenario completo (096 D7) se publica degradado siempre.
            # Esconder un P0 porque el verificador no pudo trabajar, o escribió mal
            # su respuesta, sería peor que publicarlo un escalón abajo.
            if self._gate["on_unverified"] == "hold" and not published_when_held(unverified_cause):
                # Lo que el tope dejó fuera también se esconde, pero nadie lo leyó.
                reason = (
                    "sin publicar" + _cause_note(unverified_cause)
                    if unread_not_selected(unverified_cause)
                    else "sin publicar: el verificador no confirmó el hallazgo después de leer"
                )
                return _GateOutcome(
                    severity=finding.severity,
                    severity_reason=reason,
                    publication=PublicationMode.DROP,
                    degraded=False,
                    matched_rule="gate:hold",
                )
            degrade_to = self._gate["degrade_to"]
            severity = _ONE_STEP_DOWN[finding.severity] if degrade_to is None else degrade_to
            if degrade_to is None:
                reason = (
                    f"sin verificacion: {finding.severity.value} degradado un escalon "
                    f"a {severity.value}"
                )
            else:
                reason = f"sin verificacion: {finding.severity.value} degradado a {severity.value}"
            if published_when_held(unverified_cause) or unread_not_selected(unverified_cause):
                reason += _cause_note(unverified_cause)
            return _GateOutcome(
                severity=severity,
                severity_reason=reason,
                publication=PublicationMode.FULL,
                degraded=True,
            )

        lowered = _LOWERED_IMPACT.get(impact) if impact is not None else None
        if lowered is not None and finding.verification in verified and not keeps_severity(finding):
            return _GateOutcome(
                severity=Severity.P3,
                severity_reason=f"sin publicar: {lowered}",
                publication=PublicationMode.DROP,
                degraded=False,
                matched_rule="gate:impact",
            )

        return _GateOutcome(
            severity=finding.severity,
            severity_reason="",
            publication=PublicationMode.FULL,
            degraded=False,
        )

    def _positive_verdicts(self) -> frozenset[Verification]:
        return _VERIFIED_DEFAULT if self._gate is None else self._gate["verified"]

    def decide(
        self,
        finding: Finding,
        *,
        unverified_cause: str | None = None,
        impact: Impact | None = None,
        unanchored: str | None = None,
    ) -> PolicyResult:
        """Decide la acción y la publicación de un hallazgo (073: con su motivo).

        `unverified_cause` es el `reason` del `VerificationResult` cuando el
        veredicto fue `unproven`. El motor solo distingue los motivos fijos
        (`published_when_held`); no interpreta la prosa del verificador.

        `impact` es la consecuencia que dio el verificador a un confirmado (097 D3): si
        no es un fallo, baja a `P3` y no se publica en el PR. Sigue en la ficha.

        `unanchored` es el motivo de L0 si la cita no está en el diff (098 D6): solo se
        publica si el verificador lo confirma. Es más estricto que el gate a propósito:
        nadie ha visto en el código lo que afirma, así que tampoco sale degradado.
        """
        gate = self._apply_gate(finding, unverified_cause, impact)
        if (
            unanchored is not None
            and gate.publication is not PublicationMode.DROP
            and finding.verification not in self._positive_verdicts()
        ):
            gate = _GateOutcome(
                severity=finding.severity,
                severity_reason=f"sin publicar: sin ancla ({unanchored}) y sin confirmar",
                publication=PublicationMode.DROP,
                degraded=False,
                matched_rule="gate:unanchored",
            )

        if gate.publication is PublicationMode.DROP:
            return PolicyResult(
                action=FindingAction.REPORT,
                reason=gate.severity_reason or "Hallazgo refutado: no se publica",
                matched_rule=gate.matched_rule or "gate:refuted",
                policy_version=self._version,
                severity=gate.severity,
                severity_reason=gate.severity_reason,
                publication=PublicationMode.DROP,
            )

        effective = (
            finding
            if gate.severity is finding.severity
            else finding.model_copy(update={"severity": gate.severity})
        )

        action = self._default
        reason = "Sin regla aplicable"
        matched = "default"
        for rule in self._rules:
            if _match_condition(rule.when, effective):
                action = rule.action
                reason = rule.reason or "Regla de politica"
                matched = f"rule:{rule.index}"
                break

        if gate.degraded:
            # G7: un degradado nunca escala ni entra en fix_*.
            action = FindingAction.REPORT
            reason = gate.severity_reason
            matched = "gate:degrade"
        elif gate.publication is PublicationMode.SUMMARY:
            # Refutado que solo va al resumen: no pide HITL ni fix.
            action = FindingAction.REPORT
            matched = "gate:refuted"
            if not reason or reason == "Sin regla aplicable":
                reason = gate.severity_reason

        # La guarda de rutas nunca-auto frena cualquier arreglo, pero no rebaja un
        # escalado: un P0 o un tema protegido en `migrations/**` debe llegar a una
        # persona como escalado, no como "¿lo arreglo?" sobre algo que el nodo `fix`
        # bloquearia siempre (ADR-0009).
        if (
            not gate.degraded
            and gate.publication is PublicationMode.FULL
            and self.is_never_auto(finding.file)
            and action is not FindingAction.ESCALATE
        ):
            return PolicyResult(
                action=self._cap(FindingAction.FIX_WITH_APPROVAL),
                reason=f"Ruta protegida ({finding.file}): requiere aprobacion",
                matched_rule="guard:never_auto_paths",
                policy_version=self._version,
                severity=gate.severity,
                severity_reason=gate.severity_reason,
                publication=gate.publication,
            )

        return PolicyResult(
            action=self._cap(action),
            reason=reason,
            matched_rule=matched,
            policy_version=self._version,
            severity=gate.severity,
            severity_reason=gate.severity_reason,
            publication=gate.publication,
        )


def load_policy(
    source: str | Path | Mapping[str, Any], *, max_autonomy: str | FindingAction = "report"
) -> PolicyEngine:
    """Motor de política desde un documento ya cargado o la ruta de un YAML.

    La política vive en el dial `autonomy_policy` (040 D7); la ruta queda para las
    herramientas. El techo llega aparte, del dial `max_autonomy` (040 D2). Un
    documento mal formado lanza `PolicyError`.
    """
    data: object
    if isinstance(source, Mapping):
        data = dict(source)
    elif not isinstance(source, (str, Path)):
        data = source
    else:
        try:
            data = yaml.safe_load(Path(source).read_text(encoding="utf-8")) or {}
        except OSError as exc:
            raise PolicyError(f"no se pudo leer la politica en {source}: {exc}") from exc
        except yaml.YAMLError as exc:
            raise PolicyError(f"la politica en {source} no es YAML valido: {exc}") from exc
    if not isinstance(data, dict):
        raise PolicyError("la politica debe ser un mapa")
    try:
        return PolicyEngine(data, max_autonomy=max_autonomy)
    except PolicyError:
        raise
    except (KeyError, ValueError, TypeError, AttributeError) as exc:
        raise PolicyError(f"politica invalida: {exc}") from exc


# Campos que admite el `when` de una regla (`_match_condition`).
_WHEN_FIELDS = frozenset({"protected_subject", "severity", "autofix_class", "confidence", "paths"})


def validate_policy_document(document: Mapping[str, Any]) -> PolicyEngine:
    """Cargador del dial `autonomy_policy` (040 D7): lo que el motor no comprueba.

    El motor valida las acciones y el gate al construirse, pero un campo de `when`
    desconocido solo fallaría al decidir el primer hallazgo. Publicar lo rechaza
    antes. `max_autonomy` no va aquí: es su propio dial (040 D2).
    """
    if "max_autonomy" in document:
        raise PolicyError("max_autonomy es un dial aparte; no va en la politica")
    guards = document.get("guards", {})
    if guards is not None and not isinstance(guards, dict):
        raise PolicyError("guards debe ser un mapa")
    if guards and "max_inline_comments" in guards:
        # Lo leen los dos motores al montar (076 D6): un valor roto pararía todas
        # las reviews en vez de responder 400 al publicar.
        cap = guards["max_inline_comments"]
        if isinstance(cap, bool) or not isinstance(cap, int) or cap < 0:
            raise PolicyError(f"guards.max_inline_comments debe ser un entero no negativo: {cap!r}")
    rules = document.get("rules", [])
    if not isinstance(rules, list):
        raise PolicyError("rules debe ser una lista")
    for index, rule in enumerate(rules, start=1):
        if not isinstance(rule, dict) or "action" not in rule:
            raise PolicyError(f"la regla {index} debe ser un mapa con action")
        when = rule.get("when", {}) or {}
        if not isinstance(when, dict):
            raise PolicyError(f"la regla {index}: when debe ser un mapa")
        for key, expected in when.items():
            _check_condition(index, key, expected)
    return load_policy(document)


def _check_condition(index: int, key: str, expected: Any) -> None:
    where = f"la regla {index}: when.{key}"
    if key not in _WHEN_FIELDS:
        raise PolicyError(f"la regla {index}: campo no soportado en when: {key!r}")
    try:
        if key == "protected_subject" and expected != "*":
            ProtectedSubject(expected)
        elif key == "severity":
            for item in _as_list(expected):
                Severity(item)
        elif key == "autofix_class":
            AutofixClass(expected)
    except ValueError:
        raise PolicyError(f"{where} invalido: {expected!r}") from None
    if key == "confidence" and any(
        isinstance(item, bool) or not isinstance(item, int) for item in _as_list(expected)
    ):
        raise PolicyError(f"{where} debe ser un entero o una lista de enteros")
    if key == "paths" and any(not isinstance(item, str) for item in _as_list(expected)):
        raise PolicyError(f"{where} debe ser un glob o una lista de globs")
