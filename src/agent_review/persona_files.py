"""Markdown de fábrica de cada rol (044).

Los dieciséis de la skill se leen del árbol que la imagen vuelca. Desde 048 la
ficha de una persona edita su lente, y estos documentos solo se enseñan en la
ayuda del nodo; la migración `0011` los sigue leyendo. Los tres roles que la
skill no tiene y cuya ficha edita un documento (`verifier`, `fixer`, `cli`)
viven en este paquete. `arch` no tiene documento. El worker no recibe la skill
entera: en la imagen están copiados en `/app/ce-personas`.
"""

from __future__ import annotations

from pathlib import Path

# Rol del grafo → fichero de `references/personas/`. `arch` no está.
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
    "previous_comments": "previous-comments-reviewer.md",
    "julik_frontend_races": "julik-frontend-races-reviewer.md",
    "swift_ios": "swift-ios-reviewer.md",
    "agent_native": "agent-native-reviewer.md",
    "learnings": "learnings-researcher.md",
    "deployment_verification": "deployment-verification-agent.md",
}

# Documentos nuestros. El nombre del fichero es el rol.
OWNED_PERSONA_ROLES: tuple[str, ...] = ("verifier", "fixer", "cli")

_OWNED_DIR = Path(__file__).resolve().parent / "personas"
_IMAGE_SKILL = Path("/app/ce-personas")
_RUNNER_SKILL = Path("/opt/claude-skills/ce-code-review/references/personas")


def persona_texts() -> dict[str, str]:
    """Texto de fábrica de cada rol, leído de su fichero."""
    skill = _skill_dir()
    texts = {role: _read(skill / filename) for role, filename in SKILL_PERSONA_FILES.items()}
    for role in OWNED_PERSONA_ROLES:
        texts[role] = _read(_owned_path(role))
    return texts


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
        candidates = (repo, _IMAGE_SKILL, _RUNNER_SKILL)
    for candidate in candidates:
        if (candidate / "correctness-reviewer.md").is_file():
            return candidate
    raise FileNotFoundError("no están los documentos de persona de la skill")


def _read(path: Path) -> str:
    if not path.is_file():
        raise FileNotFoundError(path)
    return path.read_text(encoding="utf-8")
