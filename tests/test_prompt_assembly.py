"""Ensamblador de la hoja de persona (059, bloque 1)."""

import shutil
from pathlib import Path

import pytest

from agent_review.ports.context import ContextLimits
from agent_review.prompt_assembly import (
    ManifestError,
    PromptCall,
    assemble_prompt,
    references_root,
    render,
    validate_manifest,
)

_ROOT = references_root()
_GONE = (
    "do not attempt any file write.",
    "Compact return",
    "20 minutes of wall clock",
    "read-oriented",
    "full artifact file",
    "lone file path",
    "run_dir",
)


def _call(**kwargs: object) -> PromptCall:
    base: dict[str, object] = {"guide": "Caza el fallo de la cuenta."}
    base.update(kwargs)
    return PromptCall(**base)  # type: ignore[arg-type]


def test_seis_capas_en_orden() -> None:
    sections = assemble_prompt("correctness", _call(), root=_ROOT)
    assert [section.name for section in sections] == [
        "guia",
        "normas",
        "contrato",
        "protocolo",
        "contexto",
        "material",
    ]
    assert [section.channel for section in sections] == ["system"] * 4 + ["user"] * 2
    assert sections[0].owner == "dial"
    assert sections[1].owner == "skill"
    assert sections[0].text.startswith("<persona>")
    assert "Caza el fallo de la cuenta." in sections[0].text


def test_el_sistema_lleva_la_hoja_y_ningun_tramo() -> None:
    sections = assemble_prompt(
        "security",
        _call(tools=True, limits=ContextLimits(max_turns=4, max_calls=8, calls_per_turn=3)),
        root=_ROOT,
    )
    system = render(sections, "system")
    assert "You are a specialist code reviewer." in system
    assert "<calibration>" in system
    assert "Primary (directly changed code)" in system
    assert '"severity"' in system
    assert "van en español" in system
    assert "Como máximo 10 hallazgos." in system
    assert "4 turns, 8 tool requests and 3 requests per turn" in system
    assert "You only have the tools announced to you." in system
    for phrase in _GONE:
        assert phrase not in system


def test_sin_herramientas_el_presupuesto_no_promete_un_bucle() -> None:
    system = render(assemble_prompt("arch", _call(), root=_ROOT), "system")
    assert "You have no tools." in system
    assert "You are read-only." in system
    assert "tools announced" not in system


def test_el_defecto_anclado_es_hallazgo() -> None:
    sin = render(assemble_prompt("correctness", _call(), root=_ROOT), "system")
    assert "emit that finding" in sin
    assert "whose line you did not see" in sin
    assert "es un hallazgo" in sin
    assert "No hay un pase posterior" in sin
    assert "name what you could not check" not in sin

    con = render(
        assemble_prompt(
            "correctness",
            _call(tools=True, limits=ContextLimits(max_turns=4, max_calls=8, calls_per_turn=3)),
            root=_ROOT,
        ),
        "system",
    )
    assert "do not leave it only in `residual_risks`" in con
    assert "Never guess a finding you did not inspect." in con
    assert "No hay un pase posterior" in con


def test_el_contexto_lleva_el_pr_y_el_diff_numerado() -> None:
    call = _call(
        repo="acme/api",
        pr_id=83,
        pr_url="https://github.com/acme/api/pull/83",
        files=("src/a.py",),
        numbered_diff="12 +return cuenta",
        context_l1="CONTEXT: src/a.py",
        notebook="ya visto: nada",
    )
    sections = assemble_prompt("correctness", call, root=_ROOT)
    context = sections[4].text
    material = sections[5].text
    assert "repo: acme/api" in context
    assert "pr: 83" in context
    assert "https://github.com/acme/api/pull/83" in context
    run_id = next(line for line in context.splitlines() if line.startswith("Run ID:"))
    assert run_id.strip() == "Run ID:"
    assert "Reviewer name: correctness" in context
    assert "Intent:" in context
    assert "src/a.py" in context
    assert "12 +return cuenta" in context
    assert "carries its number in the new file" in context
    assert "CONTEXT: src/a.py" in material
    assert "ya visto: nada" in material


def test_un_manifiesto_roto_no_ensambla(tmp_path: Path) -> None:
    shutil.copytree(_ROOT, tmp_path / "references")
    root = tmp_path / "references"
    validate_manifest(root)
    template = root / "subagent-template.md"
    text = template.read_text(encoding="utf-8").replace("<calibration>", "", 1)
    template.write_text(text, encoding="utf-8")
    with pytest.raises(ManifestError, match="calibration"):
        validate_manifest(root)


def test_un_tramo_duplicado_no_ensambla(tmp_path: Path) -> None:
    shutil.copytree(_ROOT, tmp_path / "references")
    root = tmp_path / "references"
    template = root / "subagent-template.md"
    text = template.read_text(encoding="utf-8")
    broken = text.replace("Compact return", "Compact return Compact return", 1)
    template.write_text(broken, encoding="utf-8")
    with pytest.raises(ManifestError, match="A2"):
        validate_manifest(root)
