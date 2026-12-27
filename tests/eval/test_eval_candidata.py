"""Candidatas YAML del evaluador (088 AF19). Sin red."""

from __future__ import annotations

import json
from pathlib import Path

import harness
import pytest
import yaml
from candidata import CandidataError, apply_candidata, load_candidata
from harness import Recording, case_fingerprint, load_case, prompt_fingerprint

from agent_review.models_registry import ModelRegistry
from agent_review.node_prompts import factory_document
from agent_review.ports.llm import LlmReply
from agent_review.settings import Settings

ROOT = Path(__file__).resolve().parents[2]
GOLD = ROOT / "tests" / "eval" / "gold"
EJEMPLO = Path(__file__).resolve().parent / "candidatas" / "ejemplo.yaml"


def test_el_ejemplo_carga_y_solo_cambia_lo_declarado() -> None:
    candidata = load_candidata(EJEMPLO)
    assert set(candidata.guias) == {"select"}
    assert candidata.diales["verifier_max_findings"] == 10
    factory = Settings(database_url="", redis_url="")
    overlay = apply_candidata(factory, candidata)
    assert overlay.node_prompts["select"]["guide"] == candidata.guias["select"]["guide"]
    assert overlay.node_prompts["depth"]["guide"] == factory.node_prompts["depth"]["guide"]
    assert overlay.verifier_max_findings == 10
    assert factory.verifier_max_findings != 10 or overlay.verifier_max_findings == 10


@pytest.mark.parametrize(
    ("cuerpo", "motivo"),
    [
        ("guias:\n  nadie:\n    guide: hola\n", "rol desconocido"),
        ("guias:\n  select:\n    guide: '  '\n", "guía vacía"),
        ("guias:\n  fixer:\n    system: x\n    instructions: y\n", "fixer"),
        ("guias:\n  cli:\n    instructions: x\n", "cli"),
        ("modelos:\n  fixer: m\n", "fixer"),
        ("guias:\n  select:\n    guide: busca el corte en el diff\n", "fragmento match"),
        ("guias:\n  correctness:\n    guide: mira reembolso.py\n", "ruta de un caso"),
        ("diales:\n  no_existe: 1\n", "dial desconocido"),
        ("otra: 1\n", "clave desconocida"),
    ],
)
def test_la_candidata_rechaza_lo_que_la_spec_prohibe(
    tmp_path: Path, cuerpo: str, motivo: str
) -> None:
    path = tmp_path / "mala.yaml"
    path.write_text(cuerpo, encoding="utf-8")
    with pytest.raises(CandidataError, match=motivo):
        load_candidata(path, gold=GOLD)


@pytest.mark.parametrize("role", sorted(set(factory_document()) - {"fixer", "cli"}))
def test_la_guia_de_fabrica_de_cualquier_rol_carga(tmp_path: Path, role: str) -> None:
    # `fin` está en «findings» y `valid` en «validate»: buscar subcadenas
    # rechazaba hasta la fábrica sin tocar.
    path = tmp_path / "fabrica.yaml"
    path.write_text(yaml.safe_dump({"guias": {role: factory_document()[role]}}), encoding="utf-8")
    assert load_candidata(path, gold=GOLD).guias[role] == factory_document()[role]


@pytest.mark.parametrize(
    ("cuerpo", "motivo"),
    [
        ("diales:\n  verifier_max_findings: veinte\n", "se espera un entero"),
        ("diales:\n  verifier_max_findings: -3\n", "no puede ser negativo"),
        ("diales:\n  llm_diff_strategy: raro\n", "debe ser uno de"),
        ("diales:\n  autonomy_policy: nada\n", "se espera un mapa"),
        ("guias:\n  verifier:\n    instructions: juzga el hallazgo\n", "no contienen"),
    ],
)
def test_un_valor_que_el_panel_no_publicaria_se_rechaza_al_cargar(
    tmp_path: Path, cuerpo: str, motivo: str
) -> None:
    path = tmp_path / "mala.yaml"
    path.write_text(cuerpo, encoding="utf-8")
    with pytest.raises(CandidataError, match=motivo):
        load_candidata(path, gold=GOLD)


@pytest.mark.parametrize(
    "frase",
    [
        "Evita la repetición.",
        "Evita el exceso de detalle.",
        "Respeta el tope de hallazgos.",
        "Descarta los falsos negativos.",
    ],
)
def test_una_guia_con_palabras_corrientes_no_es_una_fuga(tmp_path: Path, frase: str) -> None:
    # 092: las etiquetas dicen el defecto con frases, no con una palabra suelta que
    # cualquier guía puede llevar.
    guia = f"{factory_document()['correctness']['guide']}\n{frase}\n"
    path = tmp_path / "legitima.yaml"
    path.write_text(
        yaml.safe_dump({"guias": {"correctness": {"guide": guia}}}, allow_unicode=True),
        encoding="utf-8",
    )
    assert load_candidata(path, gold=GOLD).guias["correctness"]["guide"] == guia


def test_el_rechazo_por_fuga_dice_el_fragmento(tmp_path: Path) -> None:
    path = tmp_path / "fuga.yaml"
    path.write_text("guias:\n  select:\n    guide: busca el corte en el diff\n", encoding="utf-8")
    with pytest.raises(CandidataError, match="«corte»"):
        load_candidata(path, gold=GOLD)


def test_un_modelo_que_no_vale_se_rechaza_al_aplicar(tmp_path: Path) -> None:
    factory = Settings(database_url="", redis_url="")
    persona = ModelRegistry.from_settings(factory, gated=False).model_for("correctness")
    path = tmp_path / "modelo.yaml"
    for modelos, motivo in (
        ({"security": "no-existe"}, "no esta declarado"),
        ({"verifier": persona}, "sello de goma"),
    ):
        path.write_text(yaml.safe_dump({"modelos": modelos}), encoding="utf-8")
        with pytest.raises(CandidataError, match=motivo):
            apply_candidata(factory, load_candidata(path, gold=GOLD))


class _PorRol:
    def __init__(self, role: str) -> None:
        self.role = role
        self.systems: list[str] = []

    def complete(self, **kwargs: object) -> LlmReply:
        self.systems.append(str(kwargs.get("system", "")))
        if self.role == "orchestrator":
            text = f"{kwargs.get('system', '')}\n{kwargs.get('prompt', '')}"
            if '"depth"' in text and "lite" in text:
                body = json.dumps({"depth": "full", "reason": "cambio"})
            elif '{"intent"' in text:
                body = json.dumps({"intent": "revisar"})
            elif '{"reviewers"' in text:
                body = json.dumps({"reviewers": [{"role": "correctness", "reason": "logica"}]})
            else:
                body = "{}"
        elif self.role == "verifier":
            body = json.dumps({"verdict": "unproven", "reason": "no"})
        else:
            body = json.dumps({"findings": []})
        return LlmReply(text=body, prompt_tokens=10, completion_tokens=5)


def test_una_guia_de_select_cambiada_altera_el_prompt(tmp_path: Path) -> None:
    # Checkpoint F: el harness pasa las guías de la candidata; la huella cambia.
    case_dir = GOLD / "s-reembolso"
    case = load_case(case_dir)
    factory = Settings(database_url="", redis_url="")
    candidata = load_candidata(EJEMPLO)
    overlay = apply_candidata(factory, candidata)
    factory_prompts = _select_system(case, factory)
    overlay_prompts = _select_system(case, overlay)
    assert factory_prompts != overlay_prompts
    assert candidata.guias["select"]["guide"].strip() in overlay_prompts
    assert prompt_fingerprint(
        role="orchestrator",
        system=factory_prompts,
        prompt="x",
        max_tokens=16,
    ) != prompt_fingerprint(
        role="orchestrator",
        system=overlay_prompts,
        prompt="x",
        max_tokens=16,
    )


def _select_system(case: harness.Case, settings: Settings) -> str:
    roles = ModelRegistry.from_settings(settings, gated=False).roles
    recording = Recording(
        case=case.name,
        case_fingerprint=case_fingerprint(case),
        calls={},
        config=harness.CONFIG_GRAFO,
    )
    visto: dict[str, str] = {}

    def port_for(role: str) -> _PorRol:
        port = _PorRol(role)
        if role == "orchestrator":
            original = port.complete

            def complete(**kwargs: object) -> LlmReply:
                text = f"{kwargs.get('system', '')}\n{kwargs.get('prompt', '')}"
                if '{"reviewers"' in text:
                    visto["system"] = str(kwargs.get("system", ""))
                return original(**kwargs)

            port.complete = complete  # type: ignore[method-assign]
        return port

    models = harness.CaseModels.recording(roles, recording, port_for)
    harness.run_graph_case(case, settings=settings, models=models)
    return visto["system"]
