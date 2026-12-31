"""Markdown de fábrica de cada rol (044, 059, 088).

Las personas de la skill se leen de `references/personas/`. En una persona ese
texto es la guía de fábrica. `arch`, `previous_comments` y los tres que la skill no
tiene (`verifier`, `fixer`, `cli`) viven en este paquete: en esos tres, la ayuda lo
enseña y el modelo no lo recibe. Las guías de los pasos del orquestador
(`depth`, `intent`, `select`) también viven aquí y sí viajan: son la guía de
fábrica de esos roles en `node_prompts` (ADR-0080). En la imagen, `references/`
está en `/app/ce-code-review/references`.
"""

from __future__ import annotations

from pathlib import Path

# Rol del grafo → fichero de `references/personas/`. `OWNED_GUIDE_ROLES` no están.
SKILL_PERSONA_FILES: dict[str, str] = {
    "correctness": "correctness-reviewer.md",
    "security": "security-reviewer.md",
    "project_standards": "project-standards-reviewer.md",
    "testing": "testing-reviewer.md",
    "maintainability": "maintainability-reviewer.md",
    "performance": "performance-reviewer.md",
    "api_contract": "api-contract-reviewer.md",
    "data_migration": "data-migration-reviewer.md",
    "reliability": "reliability-reviewer.md",
    "adversarial": "adversarial-reviewer.md",
    "julik_frontend_races": "julik-frontend-races-reviewer.md",
    "swift_ios": "swift-ios-reviewer.md",
    "agent_native": "agent-native-reviewer.md",
    "learnings": "learnings-researcher.md",
    "deployment_verification": "deployment-verification-agent.md",
}

# Personas con guía nuestra. La skill no tiene `arch`, y la suya de comentarios
# anteriores pide `gh`, que solo tiene el CLI (098 D11).
OWNED_GUIDE_ROLES: tuple[str, ...] = ("arch", "previous_comments")
# Documentos nuestros. El nombre del fichero es el rol.
OWNED_PERSONA_ROLES: tuple[str, ...] = ("verifier", "fixer", "cli")
# Pasos del orquestador con guía propia (088 D13). Su texto inicial es el
# extracto de la skill que armaba `orchestrator.step_guide`; desde ADR-0080 el
# fichero es la fábrica y la copia de la skill ya no se lee para ellos.
ORCHESTRATOR_GUIDE_ROLES: tuple[str, ...] = ("depth", "intent", "select")

_OWNED_DIR = Path(__file__).resolve().parent / "personas"
_IMAGE_REFERENCES = Path("/app/ce-code-review/references/personas")
_IMAGE_SKILL = Path("/app/ce-personas")
_RUNNER_SKILL = Path("/opt/claude-skills/ce-code-review/references/personas")


def persona_texts() -> dict[str, str]:
    """Texto de fábrica de cada rol, leído de su fichero."""
    skill = _skill_dir()
    texts = {role: _read(skill / filename) for role, filename in SKILL_PERSONA_FILES.items()}
    for role in OWNED_GUIDE_ROLES:
        texts[role] = _read(_owned_path(role))
    for role in OWNED_PERSONA_ROLES:
        texts[role] = _read(_owned_path(role))
    return texts


def orchestrator_guides() -> dict[str, str]:
    """Guía de fábrica de cada paso del orquestador, leída de su fichero."""
    return {role: _read(_owned_path(role)) for role in ORCHESTRATOR_GUIDE_ROLES}


def _owned_path(
    role: str,
    *,
    bundled: Path | None = None,
    image: Path | None = None,
) -> Path:
    bundled = _OWNED_DIR / f"{role}.md" if bundled is None else bundled
    if bundled.is_file():
        return bundled
    image = Path("/app/src/agent_review/personas") / f"{role}.md" if image is None else image
    if image.is_file():
        return image
    raise FileNotFoundError(f"no está el documento de {role}")


def _skill_dir(candidates: tuple[Path, ...] | None = None) -> Path:
    if candidates is None:
        repo = Path(__file__).resolve().parents[2] / (
            "image/claude/skills/ce-code-review/references/personas"
        )
        candidates = (repo, _IMAGE_REFERENCES, _IMAGE_SKILL, _RUNNER_SKILL)
    for candidate in candidates:
        if (candidate / "correctness-reviewer.md").is_file():
            return candidate
    raise FileNotFoundError("no están los documentos de persona de la skill")


def _read(path: Path) -> str:
    if not path.is_file():
        raise FileNotFoundError(path)
    return path.read_text(encoding="utf-8")
