from __future__ import annotations

import copy
import logging
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import yaml

from agent_review.domain.models import FileClass
from agent_review.ports.context import DEFAULT_CONTEXT_DENYLIST
from agent_review.reviewer_prompts import PERSONA_ROLES
from agent_review.settings import Settings

logger = logging.getLogger(__name__)

# Herramienta estatica por defecto cuando el perfil declara `checks.typecheck`
# pero no una lista explicita de `expected_tools`.
_DEFAULT_TOOL = "phpstan"

# Contrato del perfil: claves conocidas y tipo del valor. Un perfil sin `repo` o
# con una clave desconocida es un error de configuracion, no una variante valida
# (B4: la barrera de ingesta depende de `expected_tools`; su ausencia silenciosa
# degrada la review sin avisar).
_FLAT_KEYS = {
    "repo",
    "language",
    "framework",
    "package_manager",
    "ci_image",
    "ci_image_digest",
    "source",
}
_MAP_KEYS = {"env", "checks", "extra_checks", "caches", "sandbox", "scope", "context_docs"}
_LIST_KEYS = {"setup", "setup_network", "verify", "expected_tools", "context_denylist"}
_LIST_OF_STR_KEYS = {"setup", "setup_network", "verify", "expected_tools", "context_denylist"}
_CONTEXT_DOCS_KEYS = frozenset({"glossary", "decisions", "extra"})


def validate_profile(profile: dict[str, Any]) -> list[str]:
    """Problemas del perfil. Lista vacia = contrato cumplido.

    No lanza: el perfil ausente o invalido degrada a "sin perfil" (§B4). Pero un
    perfil mal escrito deja de fallar en silencio: se registra en el arranque y el
    test de contrato (`tests/test_profile.py`) lo detecta en CI.
    """
    problems: list[str] = []
    known = _FLAT_KEYS | _MAP_KEYS | _LIST_KEYS
    for key, value in profile.items():
        if key not in known:
            problems.append(f"clave desconocida: {key!r}")
            continue
        if key in _FLAT_KEYS and not isinstance(value, str):
            problems.append(f"{key!r} debe ser texto, es {type(value).__name__}")
        elif key in _MAP_KEYS and not isinstance(value, dict):
            problems.append(f"{key!r} debe ser un mapa, es {type(value).__name__}")
        elif key in _LIST_KEYS and not isinstance(value, list):
            problems.append(f"{key!r} debe ser una lista, es {type(value).__name__}")
        elif key in _LIST_OF_STR_KEYS and any(not isinstance(item, str) for item in value):
            problems.append(f"{key!r} debe contener solo texto")
    if not profile.get("repo"):
        problems.append("falta 'repo' (identidad del perfil)")
    problems.extend(_scope_problems(profile.get("scope")))
    problems.extend(_context_docs_problems(profile.get("context_docs")))
    return problems


def _context_docs_problems(docs: object) -> list[str]:
    """`context_docs` (008 D11): glossary texto, decisions/extra listas de rutas."""
    if docs is None:
        return []
    if not isinstance(docs, dict):
        return ["context_docs debe ser un mapa"]
    problems = [
        f"context_docs: clave desconocida {key!r}" for key in docs if key not in _CONTEXT_DOCS_KEYS
    ]
    glossary = docs.get("glossary")
    if glossary is not None and not isinstance(glossary, str):
        problems.append("context_docs.glossary debe ser texto")
    for name in ("decisions", "extra"):
        value = docs.get(name)
        if value is None:
            continue
        if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
            problems.append(f"context_docs.{name} debe ser una lista de textos")
    return problems


def context_docs(profile: dict[str, Any] | None) -> dict[str, Any]:
    """Documento de contexto del perfil, o `{}` si falta o es invalido (008 CX7)."""
    if not profile:
        return {}
    raw = profile.get("context_docs")
    if not isinstance(raw, dict) or _context_docs_problems(raw):
        return {}
    return {
        key: raw[key]
        for key in ("glossary", "decisions", "extra")
        if key in raw and raw[key] is not None
    }


def context_doc_paths(docs: dict[str, Any] | None) -> list[str]:
    """Rutas a leer en `scope` (008 CX6), en orden y sin duplicar."""
    if not docs:
        return []
    out: list[str] = []
    glossary = docs.get("glossary")
    if isinstance(glossary, str) and glossary.strip():
        out.append(glossary.strip())
    for key in ("decisions", "extra"):
        for item in docs.get(key) or []:
            if isinstance(item, str) and item.strip():
                out.append(item.strip())
    return list(dict.fromkeys(out))


def _scope_problems(scope: object) -> list[str]:
    """`scope.classes` (012 C5) y `scope.surfaces` (048 D2): nombre -> lista de globs."""
    if not isinstance(scope, dict):
        return []
    problems = [
        f"scope: clave desconocida {key!r}" for key in scope if key not in ("classes", "surfaces")
    ]
    classes = scope.get("classes", {})
    if not isinstance(classes, dict):
        problems.append("scope.classes debe ser un mapa")
    else:
        known = {item.value for item in FileClass}
        for name, patterns in classes.items():
            if name not in known:
                problems.append(
                    f"scope.classes: clase desconocida {name!r} (validas: {sorted(known)})"
                )
            elif not _is_globs(patterns):
                problems.append(f"scope.classes.{name} debe ser una lista de globs")
    surfaces = scope.get("surfaces", {})
    if not isinstance(surfaces, dict):
        problems.append("scope.surfaces debe ser un mapa")
    else:
        for role, patterns in surfaces.items():
            if role not in PERSONA_ROLES:
                problems.append(f"scope.surfaces: persona desconocida {role!r}")
            elif not _is_globs(patterns):
                problems.append(f"scope.surfaces.{role} debe ser una lista de globs")
    return problems


def _is_globs(value: object) -> bool:
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


class ProfileError(ValueError):
    """Un perfil que no se puede publicar (040 D7)."""


def parse_profile(source: str | Path | Mapping[str, Any]) -> dict[str, Any]:
    """Perfil validado, desde un documento ya cargado o la ruta de un YAML.

    Es el cargador del dial `repo_profile`: al publicar, cualquier problema de
    contrato (`validate_profile`) se rechaza en vez de degradar.
    """
    raw: object
    if isinstance(source, Mapping):
        raw = dict(source)
    elif not isinstance(source, (str, Path)):
        raw = source
    else:
        try:
            raw = yaml.safe_load(Path(source).read_text(encoding="utf-8")) or {}
        except OSError as exc:
            raise ProfileError(f"no se pudo leer el perfil en {source}: {exc}") from exc
        except yaml.YAMLError as exc:
            raise ProfileError(f"el perfil en {source} no es YAML valido: {exc}") from exc
    if not isinstance(raw, dict):
        raise ProfileError("el perfil debe ser un mapa")
    problems = validate_profile(raw)
    if problems:
        raise ProfileError("; ".join(problems))
    return raw


def load_profile(settings: Settings) -> dict[str, Any]:
    """Perfil del repo revisado (dial `repo_profile`), o `{}` si no es un mapa.

    Con los `Settings` efectivos es lo publicado (040 D7); con los base, el de
    fábrica. Nunca lanza: un perfil invalido degrada a "sin perfil" en vez de
    tumbar el montaje. Los problemas de contrato se registran.
    """
    profile = settings.repo_profile
    if not isinstance(profile, Mapping):
        logger.warning("El perfil de repo no es un mapa; se omite la persona estatica")
        return {}
    for problem in validate_profile(dict(profile)):
        logger.warning("Perfil de repo: %s", problem)
    return copy.deepcopy(dict(profile))


def expected_tools(settings: Settings, profile: dict[str, Any] | None = None) -> list[str]:
    """Herramientas cuya salida espera la review antes de dispararse.

    Fuente unica (B4): manda el perfil del repo (`expected_tools`, o la clave de
    `checks.typecheck` como respaldo); `EXPECTED_TOOLS` solo actua como override
    explicito cuando difiere del valor por defecto. Asi el perfil y el `.env` no
    pueden declarar conjuntos distintos sin que sea intencional, y la barrera de
    la API y la del worker usan exactamente el mismo conjunto.
    """
    from_env = [tool.strip() for tool in settings.expected_tools.split(",") if tool.strip()]
    default_tools = type(settings).model_fields["expected_tools"].default
    if from_env and from_env != str(default_tools).split(","):
        return from_env
    if profile is None:
        profile = load_profile(settings)
    declared = profile.get("expected_tools")
    if isinstance(declared, list) and declared:
        return [str(tool) for tool in declared]
    checks = profile.get("checks") or {}
    if isinstance(checks, dict) and checks.get("typecheck"):
        return [_DEFAULT_TOOL]
    return from_env


def fix_recipes(
    settings: Settings,
    profile: dict[str, Any] | None = None,
    *,
    names: list[str] | None = None,
) -> list[str]:
    """Nombres de recipe que el sandbox verifica, en orden (fuente unica).

    Manda el parametro explicito (inyeccion/tests), luego el `verify` del perfil
    (versionado, con la procedencia en `source`) y, si no hay perfil, `FIX_RECIPES`
    del entorno. El orden vive en el perfil: el `fix_recipes` de settings solo es
    fallback para entornos sin perfil, no una segunda fuente de verdad.
    """
    if names is not None:
        return list(names)
    if profile is None:
        profile = load_profile(settings)
    declared = profile.get("verify")
    if isinstance(declared, list) and declared:
        return [str(item) for item in declared]
    return settings.fix_recipes_list


def sandbox_timeout_s(settings: Settings, profile: dict[str, Any] | None = None) -> float:
    """Techo de una verificacion en el sandbox, del perfil (`sandbox.timeout_s`).

    Vive en el perfil porque el coste del CI varia por repo (aqui ~20 min). El
    cliente HTTP lo usa como deadline del `POST /verify` bloqueante; el fake de
    settings es el fallback si no hay perfil.
    """
    if profile is None:
        profile = load_profile(settings)
    sandbox = profile.get("sandbox")
    if isinstance(sandbox, dict):
        declared = sandbox.get("timeout_s")
        if isinstance(declared, (int, float)) and declared > 0:
            return float(declared)
    return settings.sandbox_timeout_s


def scope_classes(profile: dict[str, Any] | None) -> dict[str, list[str]]:
    """Clases de fichero que el perfil anade a las de por defecto (012 C5).

    Un perfil invalido ya se avisa al cargarlo; aqui se ignora lo que no encaja en
    vez de tumbar el `scope`.
    """
    scope = (profile or {}).get("scope")
    classes = scope.get("classes") if isinstance(scope, dict) else None
    if not isinstance(classes, dict) or _scope_problems(scope):
        return {}
    return {str(name): [str(p) for p in patterns] for name, patterns in classes.items()}


def scope_surfaces(profile: dict[str, Any] | None) -> dict[str, list[str]]:
    """Patrones que el perfil añade a la superficie de cada persona (048 D2).

    Amplían la tabla de la puerta; nunca la sustituyen. Lo que no encaja se
    ignora, como en `scope_classes`.
    """
    scope = (profile or {}).get("scope")
    surfaces = scope.get("surfaces") if isinstance(scope, dict) else None
    if not isinstance(surfaces, dict) or _scope_problems(scope):
        return {}
    return {str(role): [str(p) for p in patterns] for role, patterns in surfaces.items()}


def context_denylist(profile: dict[str, Any] | None) -> tuple[str, ...]:
    """Rutas que el runner nunca sirve a un lector de contexto (016 W7).

    Las declara `context_denylist:` del perfil; sin perfil o sin declarar, el
    default cubre ficheros de entorno, claves y directorios de secretos. El veto lo
    aplica el runner, no el adaptador: el modelo no puede saltarselo pidiendo otra
    ruta.
    """
    if profile:
        declared = profile.get("context_denylist")
        if isinstance(declared, list) and declared:
            return tuple(str(item) for item in declared)
    return DEFAULT_CONTEXT_DENYLIST


def ci_image_digest(profile: dict[str, Any]) -> str:
    """Digest inmutable de la imagen del CI, o cadena vacia si no es valido.

    Solo se acepta un `sha256:...`. Un tag mutable (`:latest`) permitiria que la
    verificacion corriera con una imagen distinta de la que el perfil declara, que
    es justo lo que `ci_image_digest` existe para evitar (spec §5.4, riesgo R3).
    """
    digest = str(profile.get("ci_image_digest", "")).strip()
    if digest.startswith("sha256:") and len(digest) > len("sha256:"):
        return digest
    return ""


def resolve_ci_image(profile: dict[str, Any]) -> str | None:
    """Referencia `repo@sha256:...` para el runner, o `None` si falta el digest.

    El perfil declara `ci_image` (con tag) y `ci_image_digest` (solo el sha256);
    el runner necesita la referencia pinada, que se compone quitando el tag
    mutable a `ci_image` y anclando el digest.
    """
    digest = ci_image_digest(profile)
    if not digest:
        return None
    reference = str(profile.get("ci_image", "")).strip()
    if not reference:
        return None
    # Se quita el tag solo si lo lleva el ultimo segmento (el de la imagen): un
    # `host:puerto/...` tiene dos puntos y el primero no es un tag.
    last_segment = reference.rsplit("/", 1)[-1]
    repo = reference.rsplit(":", 1)[0] if ":" in last_segment else reference
    return f"{repo}@{digest}"
