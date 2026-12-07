"""Markdown de fábrica de cada rol (044, 059).

Las personas de la skill se leen de `references/personas/`. En una persona ese
texto es la guía de fábrica. `arch` y los tres que la skill no tiene
(`verifier`, `fixer`, `cli`) viven en este paquete: en esos tres, la ayuda lo
enseña y el modelo no lo recibe. En la imagen, `references/` está en
`/app/ce-code-review/references`.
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
_IMAGE_REFERENCES = Path("/app/ce-code-review/references/personas")
_IMAGE_SKILL = Path("/app/ce-personas")
_RUNNER_SKILL = Path("/opt/claude-skills/ce-code-review/references/personas")


def persona_texts() -> dict[str, str]:
    """Texto de fábrica de cada rol, leído de su fichero."""
    skill = _skill_dir()
    texts = {role: _read(skill / filename) for role, filename in SKILL_PERSONA_FILES.items()}
    texts["arch"] = _read(_owned_path("arch"))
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
        candidates = (repo, _IMAGE_REFERENCES, _IMAGE_SKILL, _RUNNER_SKILL)
    for candidate in candidates:
        if (candidate / "correctness-reviewer.md").is_file():
            return candidate
    raise FileNotFoundError("no están los documentos de persona de la skill")


def _read(path: Path) -> str:
    if not path.is_file():
        raise FileNotFoundError(path)
    return path.read_text(encoding="utf-8")
