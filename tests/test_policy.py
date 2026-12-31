from __future__ import annotations

from pathlib import Path

import pytest

from agent_review.domain.models import (
    AutofixClass,
    Finding,
    FindingAction,
    Impact,
    Owner,
    ProtectedSubject,
    PublicationMode,
    Severity,
    Verification,
)
from agent_review.policy.engine import PolicyEngine, PolicyError


@pytest.fixture
def policy() -> PolicyEngine:
    return PolicyEngine.from_file("tests/fixtures/autonomy.yaml")


def make_finding(**overrides: object) -> Finding:
    base: dict[str, object] = {
        "id": "f1",
        "title": "Titulo",
        "severity": Severity.P3,
        "file": "src/foo.py",
        "line": 10,
        "why_it_matters": "Rompe algo",
        "autofix_class": AutofixClass.GATED_AUTO,
        "owner": Owner.DOWNSTREAM_RESOLVER,
        "failure_scenario": "escenario de prueba",
        "confidence": 75,
        "evidence": ["src/foo.py:10 amor"],
    }
    base.update(overrides)
    return Finding(**base)  # type: ignore[arg-type]


def _engine(
    *,
    max_autonomy: str,
    rules: list[dict] | None = None,
    guards: dict[str, object] | None = None,
) -> PolicyEngine:
    payload: dict[str, object] = {
        "version": 7,
        "default_action": "report",
        "rules": rules
        or [
            {
                "when": {"severity": "P0"},
                "action": "escalate",
                "reason": "critico",
            },
            {
                "when": {"autofix_class": "gated_auto", "severity": "P3"},
                "action": "fix_auto",
                "reason": "seguro",
            },
        ],
    }
    if guards is not None:
        payload["guards"] = guards
    return PolicyEngine(payload, max_autonomy=max_autonomy)


def test_fase1_p0_unverified_degrada_y_se_reporta(policy: PolicyEngine) -> None:
    # 011: P0 sin verificar no llega a la regla de escalate; el gate lo degrada.
    result = policy.decide(make_finding(severity=Severity.P0))
    assert result.action is FindingAction.REPORT
    assert result.severity is Severity.P3
    assert result.matched_rule == "gate:degrade"
    assert "degradado" in result.severity_reason


def test_fase1_p0_verificado_conserva_regla(policy: PolicyEngine) -> None:
    result = policy.decide(
        make_finding(
            severity=Severity.P0,
            verification=Verification.VERIFIED_GROUNDED,
            verification_evidence=["src/foo.py:10 prueba"],
        )
    )
    assert result.action is FindingAction.REPORT  # max_autonomy: report
    assert result.severity is Severity.P0
    assert result.matched_rule.startswith("rule:")


def test_fase1_protected_subject_se_reporta(policy: PolicyEngine) -> None:
    finding = make_finding(protected_subject=ProtectedSubject.CRYPTOGRAPHY, severity=Severity.P3)
    result = policy.decide(finding)
    assert result.action is FindingAction.REPORT
    assert result.policy_version == "1"
    assert "protegido" in result.reason.lower() or result.reason


def test_fase1_manual_se_reporta(policy: PolicyEngine) -> None:
    assert (
        policy.decide(make_finding(autofix_class=AutofixClass.MANUAL)).action
        is FindingAction.REPORT
    )


def test_fase1_gated_auto_p3_se_reporta(policy: PolicyEngine) -> None:
    result = policy.decide(make_finding(severity=Severity.P3, confidence=100))
    assert result.action is FindingAction.REPORT


def test_baja_confianza_se_reporta(policy: PolicyEngine) -> None:
    assert policy.decide(make_finding(confidence=50)).action is FindingAction.REPORT


def test_con_techo_alto_p0_sigue_escalando() -> None:
    engine = _engine(max_autonomy="fix_with_approval")
    assert engine.decide(make_finding(severity=Severity.P0)).action is FindingAction.ESCALATE


def test_p3_en_ruta_segura_es_autofix_si_techo_lo_permite() -> None:
    top = _engine(max_autonomy="fix_auto")
    finding = make_finding(
        severity=Severity.P3, confidence=100, file="tests/Shared/Model/FooTest.php"
    )
    result = top.decide(finding)
    assert result.action is FindingAction.FIX_AUTO
    assert result.matched_rule == "rule:1"
    assert result.policy_version == "7"


def test_ruta_nunca_auto_se_frena_y_en_fase1_es_report(policy: PolicyEngine) -> None:
    guarded = make_finding(severity=Severity.P3, confidence=100, file="infra/main.tf")
    result = policy.decide(guarded)
    assert result.action is FindingAction.REPORT
    assert result.matched_rule == "guard:never_auto_paths"
    assert "protegida" in result.reason
    assert policy.is_never_auto("docker/php/Dockerfile")
    assert policy.is_never_auto("bitbucket-pipelines.yml")
    assert policy.is_never_auto(".cursor/rules/foo.mdc")


def test_escalado_en_ruta_nunca_auto_sigue_siendo_escalado() -> None:
    engine = _engine(max_autonomy="fix_with_approval")
    critical = make_finding(severity=Severity.P0, file=".cursor/rules/x.mdc")
    result = engine.decide(critical)
    assert result.action is FindingAction.ESCALATE
    assert result.matched_rule.startswith("rule:")


def test_no_escalado_en_ruta_nunca_auto_pide_aprobacion() -> None:
    engine = _engine(
        max_autonomy="fix_with_approval",
        guards={"never_auto_paths": [".cursor/**"]},
    )
    minor = make_finding(severity=Severity.P3, confidence=100, file=".cursor/rules/x.mdc")
    result = engine.decide(minor)
    assert result.action is FindingAction.FIX_WITH_APPROVAL
    assert result.matched_rule == "guard:never_auto_paths"


def test_cursor_no_esta_clavado_en_el_motor() -> None:
    """Sin el patrón en el YAML, `.cursor/**` se puede arreglar solo."""
    engine = _engine(max_autonomy="fix_auto")
    assert engine.is_never_auto(".cursor/rules/foo.mdc") is False
    result = engine.decide(
        make_finding(severity=Severity.P3, confidence=100, file=".cursor/rules/foo.mdc")
    )
    assert result.action is FindingAction.FIX_AUTO


def test_techo_global_limita_autofix() -> None:
    capped = _engine(max_autonomy="report")
    result = capped.decide(make_finding(severity=Severity.P3, confidence=75))
    assert result.action is FindingAction.REPORT


def test_decision_lleva_trazabilidad(policy: PolicyEngine) -> None:
    """Una decision debe poder auditarse: que regla y con que version."""
    result = policy.decide(
        make_finding(
            severity=Severity.P0,
            verification=Verification.VERIFIED_STATIC,
            verification_evidence=["tool:semgrep"],
        )
    )
    assert result.policy_version
    assert result.matched_rule == "rule:1"
    assert result.reason


def test_max_inline_comments_en_guards(policy: PolicyEngine) -> None:
    assert policy.guards.get("max_inline_comments") == 20


def test_el_techo_llega_por_argumento_y_el_yaml_no_lo_fija(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """040 D2: el techo es el dial. Un YAML que aún trae `max_autonomy` se ignora."""
    import logging

    config = {"version": 1, "default_action": "report", "rules": []}
    assert PolicyEngine(config).raw()["max_autonomy"] == "report"
    assert PolicyEngine(config, max_autonomy="fix_auto").raw()["max_autonomy"] == "fix_auto"
    with caplog.at_level(logging.WARNING, logger="agent_review.policy.engine"):
        engine = PolicyEngine({**config, "max_autonomy": "fix_auto"}, max_autonomy="report")
    assert engine.raw()["max_autonomy"] == "report"
    assert any("se ignora" in record.getMessage() for record in caplog.records)


def test_from_file_recibe_el_techo_por_argumento(tmp_path: Path) -> None:
    path = tmp_path / "autonomy.yaml"
    path.write_text("version: 1\nmax_autonomy: report\ndefault_action: report\n")
    engine = PolicyEngine.from_file(path, max_autonomy="fix_with_approval")
    assert engine.raw()["max_autonomy"] == "fix_with_approval"


@pytest.mark.parametrize("value", ["escalate", "", "publish"])
def test_un_techo_que_no_es_nivel_de_autonomia_falla(value: str) -> None:
    # `escalate` es un freno por hallazgo, no un techo: el dial no lo admite.
    with pytest.raises(PolicyError, match="max_autonomy"):
        _engine(max_autonomy=value)


def test_techo_fix_with_approval_conserva_escalate_y_degrada_fix_auto() -> None:
    # Techo de Fase 2: `escalate` pasa (freno), `fix_auto` se degrada a
    # `fix_with_approval` (nunca se autoarregla sin aprobacion).
    engine = _engine(max_autonomy="fix_with_approval")
    assert engine.decide(make_finding(severity=Severity.P0)).action is FindingAction.ESCALATE
    degradado = engine.decide(make_finding(severity=Severity.P3, confidence=100))
    assert degradado.action is FindingAction.FIX_WITH_APPROVAL


def test_gate_p1_unverified_degrada_a_p3(policy: PolicyEngine) -> None:
    result = policy.decide(make_finding(severity=Severity.P1))
    assert result.severity is Severity.P3
    assert result.action is FindingAction.REPORT
    assert result.matched_rule == "gate:degrade"
    assert result.publication is PublicationMode.FULL


def test_gate_p1_verified_static_no_degrada(policy: PolicyEngine) -> None:
    result = policy.decide(
        make_finding(
            severity=Severity.P1,
            verification=Verification.VERIFIED_STATIC,
            verification_evidence=["tool:phpstan"],
        )
    )
    assert result.severity is Severity.P1
    assert result.matched_rule != "gate:degrade"
    assert result.publication is PublicationMode.FULL


def test_gate_refuted_drop_no_publica(policy: PolicyEngine) -> None:
    result = policy.decide(
        make_finding(
            severity=Severity.P1,
            verification=Verification.REFUTED,
            verification_evidence=["src/foo.py:10 contraejemplo"],
        )
    )
    assert result.publication is PublicationMode.DROP
    assert result.action is FindingAction.REPORT
    assert result.matched_rule == "gate:refuted"


def test_gate_refuted_summary_solo_resumen() -> None:
    engine = PolicyEngine(
        {
            "version": 1,
            "default_action": "report",
            "severity_gate": {
                "require_verified_for": ["P0", "P1"],
                "verified": ["verified_static", "verified_grounded", "verified_executed"],
                "on_unverified": "degrade",
                "degrade_to": "P3",
                "on_refuted": "summary",
            },
            "rules": [],
        }
    )
    result = engine.decide(
        make_finding(
            severity=Severity.P0,
            verification=Verification.REFUTED,
            verification_evidence=["contra"],
        )
    )
    assert result.publication is PublicationMode.SUMMARY
    assert result.action is FindingAction.REPORT


def test_gate_p3_unverified_indiferente(policy: PolicyEngine) -> None:
    result = policy.decide(make_finding(severity=Severity.P3))
    assert result.severity is Severity.P3
    assert result.matched_rule != "gate:degrade"


def test_gate_degradado_no_entra_en_fix_auto() -> None:
    # G7: aunque las reglas darian fix_auto a un P3, un P1 degradado queda en report.
    engine = PolicyEngine(
        {
            "version": 1,
            "default_action": "report",
            "severity_gate": {
                "require_verified_for": ["P0", "P1"],
                "verified": ["verified_static", "verified_grounded", "verified_executed"],
                "on_unverified": "degrade",
                "degrade_to": "P3",
                "on_refuted": "drop",
            },
            "rules": [
                {
                    "when": {"severity": "P3", "autofix_class": "gated_auto"},
                    "action": "fix_auto",
                    "reason": "seguro",
                }
            ],
        },
        max_autonomy="fix_auto",
    )
    result = engine.decide(
        make_finding(severity=Severity.P1, confidence=100, autofix_class=AutofixClass.GATED_AUTO)
    )
    assert result.severity is Severity.P3
    assert result.action is FindingAction.REPORT
    assert result.matched_rule == "gate:degrade"


def test_gate_mal_formado_falla_al_cargar() -> None:
    with pytest.raises(PolicyError, match="require_verified_for"):
        PolicyEngine(
            {
                "version": 1,
                "severity_gate": {
                    "require_verified_for": [],
                    "verified": ["verified_static"],
                    "on_unverified": "degrade",
                    "degrade_to": "P3",
                    "on_refuted": "drop",
                },
                "rules": [],
            }
        )
    with pytest.raises(PolicyError, match="degrade_to"):
        PolicyEngine(
            {
                "version": 1,
                "severity_gate": {
                    "require_verified_for": ["P0"],
                    "verified": ["verified_static"],
                    "on_unverified": "degrade",
                    "degrade_to": "P9",
                    "on_refuted": "drop",
                },
                "rules": [],
            }
        )
    with pytest.raises(PolicyError, match="possibles"):
        PolicyEngine(
            {
                "version": 1,
                "severity_gate": {
                    "require_verified_for": ["P0"],
                    "verified": ["verified_static"],
                    "on_unverified": "possibles",
                    "degrade_to": "P3",
                    "on_refuted": "drop",
                },
                "rules": [],
            }
        )


# --- Política como dial documento (040 D7) ------------------------------------


def test_la_politica_se_carga_desde_un_documento_o_una_ruta() -> None:
    import yaml

    from agent_review.policy.engine import PolicyError, load_policy

    path = "tests/fixtures/autonomy.yaml"
    with open(path, encoding="utf-8") as handle:
        document = yaml.safe_load(handle)
    assert load_policy(document).raw() == load_policy(path).raw()
    with pytest.raises(PolicyError, match="mapa"):
        load_policy([1])  # type: ignore[arg-type]
    with pytest.raises(PolicyError):
        load_policy({"rules": [{"action": "volar"}]})


def test_la_politica_de_fabrica_es_la_versionada_con_el_escalon() -> None:
    # 073 D4 y ADR-0088: el valor de fábrica es la semilla con `degrade_to: step`,
    # P0–P3 (099) y `hold`; la semilla (lo que escribió la migración 0005) no cambia.
    import yaml

    from agent_review.migrations import AUTONOMY_POLICY_SEED
    from agent_review.policy.engine import load_policy
    from agent_review.settings import Settings

    with open("tests/fixtures/autonomy.yaml", encoding="utf-8") as handle:
        versioned = yaml.safe_load(handle)
    factory = Settings(_env_file=None).autonomy_policy
    assert "max_autonomy" not in factory
    assert AUTONOMY_POLICY_SEED["severity_gate"]["degrade_to"] == "P3"
    assert AUTONOMY_POLICY_SEED["default_action"] == "report"
    assert factory == {
        **{key: value for key, value in versioned.items() if key != "max_autonomy"},
        "default_action": "escalate",
        "severity_gate": {
            **versioned["severity_gate"],
            "require_verified_for": ["P0", "P1", "P2", "P3"],
            "on_unverified": "hold",
            "degrade_to": "step",
        },
    }
    assert AUTONOMY_POLICY_SEED["severity_gate"]["require_verified_for"] == ["P0", "P1"]
    assert AUTONOMY_POLICY_SEED["severity_gate"]["on_unverified"] == "degrade"
    # Sin techo en la política, el del motor es `report`: el del YAML de entonces.
    assert load_policy(factory).raw()["max_autonomy"] == "report"


def test_publicar_la_politica_valida_los_campos_de_cada_regla() -> None:
    from agent_review.policy.engine import PolicyError, validate_policy_document

    ok = {"rules": [{"when": {"severity": ["P1"], "paths": "src/**"}, "action": "report"}]}
    validate_policy_document(ok)
    validate_policy_document({"guards": {"max_inline_comments": 3}})
    bad = [
        ({"max_autonomy": "fix_auto"}, "dial aparte"),
        ({"rules": {"a": 1}}, "lista"),
        ({"rules": [{"when": {"severity": "P0"}}]}, "action"),
        ({"rules": [{"when": {"color": "rojo"}, "action": "report"}]}, "no soportado"),
        ({"rules": [{"when": {"severity": "P9"}, "action": "report"}]}, "invalido"),
        ({"rules": [{"when": {"confidence": ["alta"]}, "action": "report"}]}, "entero"),
        ({"rules": [{"when": {"paths": [1]}, "action": "report"}]}, "glob"),
        ({"guards": ["x"]}, "guards"),
        ({"guards": {"max_inline_comments": None}}, "max_inline_comments"),
        ({"guards": {"max_inline_comments": "tres"}}, "max_inline_comments"),
        ({"guards": {"max_inline_comments": -1}}, "max_inline_comments"),
        ({"guards": {"max_inline_comments": True}}, "max_inline_comments"),
    ]
    for document, message in bad:
        with pytest.raises(PolicyError, match=message):
            validate_policy_document(document)


# --- 073 D4/D5: `hold`, `step` y el motivo del `unproven` ------------------------


def _gate_engine(on_unverified: str, degrade_to: str | None = None) -> PolicyEngine:
    gate: dict[str, object] = {
        "require_verified_for": ["P0", "P1"],
        "verified": ["verified_static", "verified_grounded", "verified_executed"],
        "on_unverified": on_unverified,
        "on_refuted": "drop",
    }
    if degrade_to is not None:
        gate["degrade_to"] = degrade_to
    return PolicyEngine(
        {"version": 1, "default_action": "report", "severity_gate": gate, "rules": []}
    )


def test_sin_degrade_to_el_escalon_es_el_de_fabrica() -> None:
    engine = _gate_engine("degrade")
    assert engine.severity_gate["degrade_to"] == "step"


def test_step_baja_un_escalon() -> None:
    engine = PolicyEngine(
        {
            "version": 1,
            "default_action": "report",
            "severity_gate": {
                "require_verified_for": ["P0", "P1", "P2", "P3"],
                "verified": ["verified_static", "verified_grounded", "verified_executed"],
                "on_unverified": "degrade",
                "degrade_to": "step",
                "on_refuted": "drop",
            },
            "rules": [],
        }
    )
    for original, expected in (
        (Severity.P0, Severity.P1),
        (Severity.P1, Severity.P2),
        (Severity.P2, Severity.P3),
        (Severity.P3, Severity.P3),
    ):
        result = engine.decide(make_finding(severity=original))
        assert result.severity is expected
        assert result.matched_rule == "gate:degrade"
        assert "un escalon" in result.severity_reason


def test_un_degrade_to_fijo_sigue_saltando_a_esa_severidad(policy: PolicyEngine) -> None:
    result = policy.decide(make_finding(severity=Severity.P1))
    assert result.severity is Severity.P3
    assert result.matched_rule == "gate:degrade"


def test_hold_no_publica_un_unproven_que_leyo() -> None:
    engine = _gate_engine("hold")
    result = engine.decide(make_finding(severity=Severity.P1))
    assert result.publication is PublicationMode.DROP
    assert result.matched_rule == "gate:hold"
    assert result.action is FindingAction.REPORT
    assert result.severity is Severity.P1


def test_hold_publica_degradado_lo_que_no_pudo_leer() -> None:
    from agent_review.domain.models import UNREAD_FAILED, UNREAD_NO_BUDGET, UNREAD_NO_VERIFIER

    engine = _gate_engine("hold")
    for cause in (UNREAD_NO_BUDGET, UNREAD_NO_VERIFIER, f"{UNREAD_FAILED}: timeout"):
        result = engine.decide(make_finding(severity=Severity.P1), unverified_cause=cause)
        assert result.publication is PublicationMode.FULL, cause
        assert result.severity is Severity.P2, cause
        assert result.matched_rule == "gate:degrade", cause
        assert cause in result.severity_reason


def test_hold_publica_degradado_un_confirmado_sin_escenario_completo() -> None:
    # 096 D7: el verificador lo confirmó leyendo; esconderlo taparía el defecto.
    from agent_review.domain.models import CONFIRMED_WITHOUT_SCENARIO, could_not_read

    result = _gate_engine("hold").decide(
        make_finding(severity=Severity.P1), unverified_cause=CONFIRMED_WITHOUT_SCENARIO
    )
    assert result.publication is PublicationMode.FULL
    assert result.severity is Severity.P2
    assert result.matched_rule == "gate:degrade"
    assert CONFIRMED_WITHOUT_SCENARIO in result.severity_reason
    # Sí leyó: no cuenta como falta de presupuesto ni como fallo.
    assert not could_not_read(CONFIRMED_WITHOUT_SCENARIO)


def test_hold_publica_un_escalon_abajo_lo_grave_que_quedo_sin_decidir() -> None:
    # 097 D14: el verificador leyó y dijo que no podía ni probarlo ni descartarlo.
    from agent_review.domain.models import (
        SERIOUS_UNDECIDED,
        ProtectedSubject,
        Verdict,
        VerificationResult,
    )
    from agent_review.graph.build import _unverified_cause

    p0 = make_finding(severity=Severity.P0)
    protegido = make_finding(
        severity=Severity.P1, protected_subject=ProtectedSubject.SECRETS_EXPOSURE
    )
    normal = make_finding(severity=Severity.P1)

    def decide(finding: Finding, **fields: object):
        verdict = VerificationResult(
            finding_id=finding.id, verdict=Verdict.UNPROVEN, reason="no lo sé", **fields
        )
        cause = _unverified_cause({finding.id: verdict}, finding)
        return _gate_engine("hold").decide(finding, unverified_cause=cause)

    for finding, severity in ((p0, Severity.P1), (protegido, Severity.P2)):
        result = decide(finding, undecided=True)
        assert (result.publication, result.severity) == (PublicationMode.FULL, severity)
        assert SERIOUS_UNDECIDED in result.severity_reason
        # Cayó por la cita: se retiene, como todo lo demás.
        assert decide(finding).publication is PublicationMode.DROP
    assert decide(normal, undecided=True).publication is PublicationMode.DROP


def test_hold_con_degrade_to_fijo_no_publica_con_el_motivo_de_lectura() -> None:
    # El escalón y el motivo son independientes: `hold` sigue escondiendo.
    engine = _gate_engine("hold", "P3")
    result = engine.decide(make_finding(severity=Severity.P1))
    assert result.publication is PublicationMode.DROP


def test_degrade_publica_el_unproven_aunque_haya_leido() -> None:
    # Con `degrade` el motivo no cambia nada: un P1 sin verificar baja un escalón.
    engine = _gate_engine("degrade")
    assert engine.decide(make_finding(severity=Severity.P1)).severity is Severity.P2


def test_on_unverified_invalido_falla_al_construir() -> None:
    from agent_review.policy.engine import PolicyError

    with pytest.raises(PolicyError, match="on_unverified"):
        _gate_engine("publicar")


def test_could_not_read_reconoce_los_motivos_fijos() -> None:
    from agent_review.domain.models import (
        UNREAD_FAILED,
        UNREAD_NO_BUDGET,
        UNREAD_NO_VERIFIER,
        UNREAD_NOT_SELECTED,
        could_not_read,
        unread_not_selected,
    )

    assert could_not_read(UNREAD_NO_BUDGET)
    assert could_not_read(UNREAD_NO_VERIFIER)
    assert could_not_read(UNREAD_FAILED)
    assert could_not_read(f"{UNREAD_FAILED}: el proveedor respondio 500")
    # Un detalle vacío deja `"verificador fallo:"`: sigue siendo un fallo.
    assert could_not_read(f"{UNREAD_FAILED}:")
    assert could_not_read(f"{UNREAD_FAILED}: ")
    # Un hallazgo que el tope dejó fuera no llegó a leer, pero la decisión 6 lo
    # esconde igual con `hold`: no es «no pudo leer», y tiene motivo propio.
    assert not could_not_read(UNREAD_NOT_SELECTED)
    assert unread_not_selected(UNREAD_NOT_SELECTED)
    assert not unread_not_selected(UNREAD_NO_BUDGET)
    # Un `unproven` por otra causa sí leyó: no es «no pudo leer».
    assert not could_not_read("cita no servida o ausente")
    assert not could_not_read("verificador fallo de otra manera")
    assert not could_not_read("")
    assert not could_not_read(None)


def test_hold_esconde_el_hallazgo_que_el_tope_dejo_fuera() -> None:
    # 073 D6: un hallazgo del umbral sin veredicto (el tope lo dejó fuera) no se
    # publica con `hold`; el motivo propio no lo convierte en «no pudo leer».
    from agent_review.domain.models import UNREAD_NOT_SELECTED

    engine = _gate_engine("hold")
    result = engine.decide(make_finding(severity=Severity.P1), unverified_cause=UNREAD_NOT_SELECTED)
    assert result.publication is PublicationMode.DROP
    assert result.matched_rule == "gate:hold"


@pytest.mark.parametrize("impact", ["upkeep", "intended", "preexisting", "unreached"])
def test_lo_cierto_que_no_es_un_fallo_se_queda_en_la_ficha(impact: str) -> None:
    # 097 D3: baja a P3 y no llega al PR; el motivo dice por qué.
    finding = make_finding(
        severity=Severity.P1,
        verification=Verification.VERIFIED_GROUNDED,
        verification_evidence=["src/foo.py:10 amor"],
    )
    result = _gate_engine("degrade").decide(finding, impact=Impact(impact))
    assert result.matched_rule == "gate:impact"
    assert result.publication is PublicationMode.DROP
    assert result.severity is Severity.P3
    assert result.action is FindingAction.REPORT
    assert "cierto, pero" in result.severity_reason


def test_el_impacto_no_toca_un_fallo_ni_lo_grave_ni_lo_no_confirmado() -> None:
    # 097 D4 y D5.
    engine = _gate_engine("hold")
    seen: dict[str, object] = {
        "verification": Verification.VERIFIED_GROUNDED,
        "verification_evidence": ["src/foo.py:10 amor"],
    }
    for finding, impact in (
        (make_finding(severity=Severity.P1, **seen), Impact.FAILURE),
        (make_finding(severity=Severity.P1, **seen), None),
        (make_finding(severity=Severity.P0, **seen), Impact.UPKEEP),
        (
            make_finding(
                severity=Severity.P1, protected_subject=ProtectedSubject.CRYPTOGRAPHY, **seen
            ),
            Impact.INTENDED,
        ),
    ):
        result = engine.decide(finding, impact=impact)
        assert result.publication is PublicationMode.FULL
        assert result.severity is finding.severity
    sin_confirmar = engine.decide(make_finding(severity=Severity.P1), impact=Impact.UPKEEP)
    assert sin_confirmar.matched_rule == "gate:hold"
