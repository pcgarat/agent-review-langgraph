"""Puerta de entrada de las personas (048 D2).

Decide, antes del fan-out y sin leer el diff con un modelo, qué personas con
modelo tienen superficie en el cambio. La superficie es un dato del rol (clase
de fichero, patrón de ruta o churn), no una frase del prompt. No enciende a
nadie: solo elige entre las personas que ya tienen modelo.

La tabla sigue el catálogo de personas de la skill `ce-code-review`, reducido a
lo que se decide sin leer el diff. El perfil del repo amplía los patrones de un
rol con `scope.surfaces`; nunca los sustituye.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from agent_review.domain.models import FileClass, ReviewCoverage
from agent_review.scope import churn, class_matches, split_diff

# Entran siempre que el diff tenga al menos un fichero.
ALWAYS_ON: tuple[str, ...] = ("correctness", "security", "arch")

# Umbrales de churn de la skill (líneas añadidas más quitadas en ficheros `code`).
MAINTAINABILITY_CHURN = 200
ADVERSARIAL_CHURN = 50

# Patrones de ruta por rol. Un `**/x` casa también `x` en la raíz.
SURFACE_PATTERNS: Mapping[str, tuple[str, ...]] = {
    "data_migration": (
        "**/migrations/**",
        "**/db/migrate/**",
        "**/alembic/**",
        "**/flyway/**",
        "**/liquibase/**",
        "**/*.sql",
        "**/schema.rb",
        "**/*backfill*",
    ),
    "swift_ios": (
        "**/*.swift",
        "**/*.m",
        "**/*.mm",
        "**/*.entitlements",
        "**/*.xcprivacy",
        "**/*.xcdatamodeld/**",
        "**/Package.swift",
        "**/Package.resolved",
        "**/*.storyboard",
        "**/*.xib",
        "**/*.pbxproj",
    ),
    "julik_frontend_races": (
        "**/*.js",
        "**/*.jsx",
        "**/*.ts",
        "**/*.tsx",
        "**/*.vue",
        "**/*.svelte",
    ),
    "agent_native": (
        "**/.claude/**",
        "**/.cursor/**",
        "**/.agents/**",
        "**/skills/**",
        "**/AGENTS.md",
        "**/CLAUDE.md",
        "**/.mcp.json",
        "**/*prompt*",
    ),
}

# Ficheros de criterios que hacen entrar a `project_standards`. `VcsPort` no lista
# directorios: `CODING_STANDARDS*` se comprueba con estos nombres.
STANDARDS_FILES: tuple[str, ...] = (
    "CLAUDE.md",
    "AGENTS.md",
    "CODING_STANDARDS.md",
    "CODING_STANDARDS",
    "CODING_STANDARDS.txt",
)

# Directorios que se sondean como mucho: la raíz y los más someros. Sin tope, un
# repo sin criterios costaba `5 × (directorios + 1)` `get_file` en cada review.
STANDARDS_MAX_DIRS = 8

_RISKY_DDL = re.compile(r"\bDROP\b|\bRENAME\b|NOT NULL", re.IGNORECASE)
_RENAME = re.compile(r"^rename (?:from|to) ", re.MULTILINE)
_DIFF_GIT = re.compile(r"^diff --git a/(?P<old>\S+) b/(?P<new>\S+)", re.MULTILINE)

# ¿Existe la ruta en `head`? `None` si el VCS no pudo responder.
StandardsProbe = Callable[[str], bool | None]


@dataclass(frozen=True)
class GateResult:
    """Personas admitidas (rol → motivo, en el orden recibido) y las que no.

    `declined_reasons` dice por qué no entró cada una de `declined` (077 D2), para
    que `select` no proponga lo que la puerta ya descartó sin saber por qué.
    """

    admitted: dict[str, str] = field(default_factory=dict)
    declined: list[str] = field(default_factory=list)
    declined_reasons: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class _Change:
    path: str
    file_class: FileClass
    block: str


def admit(
    roles: Sequence[str],
    diff: str,
    coverage: ReviewCoverage | None = None,
    *,
    context_docs: Mapping[str, object] | None = None,
    surfaces: Mapping[str, Sequence[str]] | None = None,
    standards_probe: StandardsProbe | None = None,
) -> GateResult:
    """Aplica la tabla de 048 D2 a `roles` sobre el diff ya filtrado.

    `coverage` da la clase de cada fichero (la de `scope`). `context_docs` es el
    bloque del perfil. `surfaces` son los patrones que el perfil añade por rol.
    `standards_probe` comprueba en `head` los ficheros de criterios; solo se
    llama si `project_standards` está en `roles` y el perfil no basta.
    """
    changes = [
        _Change(path, coverage.class_of(path) if coverage else FileClass.CODE, block)
        for path, block in split_diff(diff)
    ]
    docs = dict(context_docs or {})
    extra = {role: tuple(patterns) for role, patterns in (surfaces or {}).items()}
    admitted: dict[str, str] = {}
    declined: list[str] = []
    declined_reasons: dict[str, str] = {}
    for role in roles:
        reason = _reason(role, changes, docs, standards_probe) if changes else None
        if reason is None and changes:
            reason = _pattern_reason(changes, extra.get(role, ()), suffix=" (perfil)")
        if reason is None:
            declined.append(role)
            declined_reasons[role] = _decline_reason(
                role, changes, standards_probe, profile=bool(extra.get(role))
            )
        else:
            admitted[role] = reason
    return GateResult(admitted=admitted, declined=declined, declined_reasons=declined_reasons)


def _reason(
    role: str,
    changes: list[_Change],
    docs: Mapping[str, object],
    probe: StandardsProbe | None,
) -> str | None:
    classes = {change.file_class for change in changes}
    code_churn = sum(churn(c.block) for c in changes if c.file_class is FileClass.CODE)
    if role in ALWAYS_ON:
        return "entra siempre"
    if role == "testing":
        return _class_reason(classes, (FileClass.CODE, FileClass.TEST))
    if role in ("performance", "reliability", "api_contract"):
        return _class_reason(classes, (FileClass.CODE, FileClass.CONFIG))
    if role == "maintainability":
        if code_churn >= MAINTAINABILITY_CHURN:
            return f"churn de {code_churn} líneas en código"
        moved = _moved_code(changes)
        return f"renombra o mueve `{moved}`" if moved else None
    if role == "adversarial":
        if code_churn < ADVERSARIAL_CHURN:
            return None
        return f"churn de {code_churn} líneas en código"
    if role == "project_standards":
        return _standards_reason(changes, docs, probe)
    if role == "learnings":
        declared = [key for key in ("decisions", "extra") if docs.get(key)]
        return f"el perfil declara context_docs.{declared[0]}" if declared else None
    if role == "deployment_verification":
        if _pattern_reason(changes, SURFACE_PATTERNS["data_migration"]) is None:
            return None
        return _risky_ddl_reason(changes)
    if role == "julik_frontend_races":
        code = [c for c in changes if c.file_class is FileClass.CODE]
        return _pattern_reason(code, SURFACE_PATTERNS[role])
    if role in SURFACE_PATTERNS:
        return _pattern_reason(changes, SURFACE_PATTERNS[role])
    # `previous_comments` no entra por la puerta: la puerta no lee los hilos del PR.
    # Sin orquestador no hay quien los lea; con él, los lee `select` y `roster` la
    # deja entrar si hay comentarios ajenos, sin pasar por aquí (077 D6).
    return None


def _decline_reason(
    role: str,
    changes: list[_Change],
    probe: StandardsProbe | None,
    *,
    profile: bool,
) -> str:
    """Por qué `role` no entró (077 D2). Solo se llama si `_reason` dijo que no.

    Lee los mismos datos que `_reason` y no vuelve a preguntar al VCS: si
    `project_standards` llega aquí, la sonda ya respondió «no está» en todos los
    candidatos, o no había sonda.
    """
    if not changes:
        return "el diff no tiene ficheros"
    code_churn = sum(churn(c.block) for c in changes if c.file_class is FileClass.CODE)
    if role == "testing":
        reason = "no hay ficheros de código ni de tests"
    elif role in ("performance", "reliability", "api_contract"):
        reason = "no hay ficheros de código ni de configuración"
    elif role == "maintainability":
        reason = (
            f"churn de {code_churn} líneas en código, menos de {MAINTAINABILITY_CHURN},"
            " y no mueve código"
        )
    elif role == "adversarial":
        reason = f"churn de {code_churn} líneas en código, menos de {ADVERSARIAL_CHURN}"
    elif role == "project_standards":
        reason = (
            "el perfil no declara context_docs y no hay VCS al que preguntar"
            if probe is None
            else "sin ficheros de criterios en `head`"
        )
    elif role == "learnings":
        reason = "el perfil no declara context_docs.decisions ni context_docs.extra"
    elif role == "deployment_verification":
        if _pattern_reason(changes, SURFACE_PATTERNS["data_migration"]) is None:
            reason = "ningún fichero es una migración"
        else:
            reason = "la migración no tiene DDL arriesgado (DROP, RENAME, NOT NULL)"
    elif role == "julik_frontend_races":
        reason = "ningún fichero de código casa con sus patrones"
    elif role in SURFACE_PATTERNS:
        reason = "ningún fichero casa con sus patrones"
    elif role == "previous_comments":
        reason = "la puerta no lee los hilos del PR"
    else:
        reason = "la puerta no tiene regla para este rol"
    return f"{reason}; tampoco casan los patrones del perfil" if profile else reason


_CLASS_LABEL = {
    FileClass.CODE: "código",
    FileClass.TEST: "tests",
    FileClass.CONFIG: "configuración",
    FileClass.DOCS: "documentación",
}


def _class_reason(present: set[FileClass], wanted: tuple[FileClass, ...]) -> str | None:
    hit = [_CLASS_LABEL[cls] for cls in wanted if cls in present]
    return f"hay ficheros de {' y de '.join(hit)}" if hit else None


def _pattern_reason(
    changes: Sequence[_Change], patterns: Sequence[str], *, suffix: str = ""
) -> str | None:
    for change in changes:
        for pattern in patterns:
            if class_matches(change.path, pattern):
                return f"`{change.path}` casa `{pattern}`{suffix}"
    return None


def _moved_code(changes: list[_Change]) -> str | None:
    for change in changes:
        if change.file_class is not FileClass.CODE:
            continue
        header = _DIFF_GIT.search(change.block)
        if _RENAME.search(change.block) or (header and header["old"] != header["new"]):
            return change.path
    return None


def _risky_ddl_reason(changes: list[_Change]) -> str | None:
    for change in changes:
        for line in change.block.splitlines():
            if line.startswith("+") and not line.startswith("+++"):
                match = _RISKY_DDL.search(line)
                if match:
                    return f"migración con `{match.group(0).upper()}` en `{change.path}`"
    return None


def _standards_reason(
    changes: list[_Change],
    docs: Mapping[str, object],
    probe: StandardsProbe | None,
) -> str | None:
    if docs:
        return "el perfil declara context_docs"
    if probe is None:
        return None
    candidates = standards_candidates([change.path for change in changes])
    width = len(STANDARDS_FILES)
    # Un directorio por tanda, sus nombres en paralelo; se decide en el orden de
    # los candidatos, como si se hubieran preguntado uno a uno.
    with ThreadPoolExecutor(max_workers=width) as pool:
        for start in range(0, len(candidates), width):
            group = candidates[start : start + width]
            for path, found in zip(group, pool.map(probe, group), strict=True):
                if found is None:
                    return "el VCS no pudo comprobar los ficheros de criterios"
                if found:
                    return f"existe `{path}` en head"
    return None


def standards_candidates(paths: Sequence[str]) -> list[str]:
    """Rutas de criterios en la raíz y en los directorios ancestro, sin repetir.

    La raíz primero y, después, de menos a más profundo: el fichero más general
    es el más probable y corta la búsqueda antes. Solo los `STANDARDS_MAX_DIRS`
    primeros directorios: un criterio más hondo no hace entrar a la persona.
    """
    directories: dict[str, None] = {"": None}
    for path in paths:
        parts = path.removeprefix("./").split("/")[:-1]
        for depth in range(1, len(parts) + 1):
            directories.setdefault("/".join(parts[:depth]), None)
    ordered = sorted(directories, key=lambda item: (item.count("/") + bool(item), item))
    return [
        f"{directory}/{name}" if directory else name
        for directory in ordered[:STANDARDS_MAX_DIRS]
        for name in STANDARDS_FILES
    ]


def admitted_line(admitted: Mapping[str, str] | None) -> str:
    """«Entraron: …» del comentario del PR: solo los nombres (071 D3).

    Recibe las personas que corrieron (el roster del orquestador o, sin él, las
    que admitió la puerta). Sin motivos y sin las personas con modelo y sin
    superficie: ese detalle es el de `persona_lines`, que sigue en el Log del
    panel. Sin personas no hay línea.
    """
    if not admitted:
        return ""
    return f"Entraron: {', '.join(admitted)}."


def persona_lines(admitted: Mapping[str, str] | None, declined: Sequence[str] | None) -> list[str]:
    """Quién entró, por qué y quién no, para el Log del panel.

    Las personas que entran siempre no se listan: su línea no diría nada. «Sin
    hallazgos» y «no entró» no se pueden leer igual.
    """
    lines = [
        f"Entró {role}: {reason}."
        for role, reason in (admitted or {}).items()
        if role not in ALWAYS_ON
    ]
    if declined:
        lines.append(f"Con modelo y sin superficie en este cambio: {', '.join(declined)}.")
    return lines
