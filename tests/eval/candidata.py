"""Configuración candidata del evaluador (088 AF19).

Un fichero `tests/eval/candidatas/<nombre>.yaml` declara solo las claves que
cambian: `guias`, `modelos` y `diales`. Se aplica encima de la fábrica; no
publica diales ni toca `main`.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from agent_review.goldset import goldset_root
from agent_review.models_config import ROLES as MODEL_ROLES
from agent_review.models_config import ModelsConfigError
from agent_review.models_registry import ModelRegistry
from agent_review.node_prompts import (
    ORCHESTRATOR_ROLES,
    NodePromptError,
    factory_document,
    validate_node_prompts,
)
from agent_review.node_prompts import ROLES as PROMPT_ROLES
from agent_review.panel_config import ConfigError, publishable_value
from agent_review.reviewer_prompts import PERSONA_ROLES
from agent_review.scope import changed_files
from agent_review.settings import Settings, _secret_of

CANDIDATAS = Path(__file__).resolve().parent / "candidatas"
_GUIDE_ROLES = frozenset((*PERSONA_ROLES, *ORCHESTRATOR_ROLES))
_VERIFIER_KEYS = frozenset({"system", "instructions"})
_FORBIDDEN_ROLES = frozenset({"fixer", "cli"})
_TOP_KEYS = frozenset({"guias", "modelos", "diales"})
_MODEL_OK = frozenset(MODEL_ROLES) - _FORBIDDEN_ROLES


class CandidataError(ValueError):
    """La candidata no se puede aplicar: el motivo va en el mensaje."""


@dataclass(frozen=True)
class Candidata:
    """Lo que cambia respecto de la fábrica. Vacío es no cambiar nada."""

    name: str
    guias: dict[str, dict[str, str]]
    modelos: dict[str, str]
    diales: dict[str, Any]


def load_candidata(path: str | Path, *, gold: Path | None = None) -> Candidata:
    """Lee y valida un YAML. Rechaza lo que la spec no admite."""
    target = Path(path)
    if not target.is_file():
        raise CandidataError(f"no existe la candidata {target}")
    raw = yaml.safe_load(target.read_text(encoding="utf-8"))
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise CandidataError("la candidata tiene que ser un mapa YAML")
    extra = sorted(set(raw) - _TOP_KEYS)
    if extra:
        raise CandidataError(f"clave desconocida: {extra[0]}")
    guias = _guias(raw.get("guias"))
    modelos = _modelos(raw.get("modelos"))
    diales = _diales(raw.get("diales"))
    _reject_gold_leak(guias, gold if gold is not None else goldset_root())
    _reject_bad_texts(guias)
    return Candidata(name=target.stem, guias=guias, modelos=modelos, diales=diales)


def apply_candidata(settings: Settings, candidata: Candidata) -> Settings:
    """Overlay encima de unos `Settings` (fábrica o ya recortados por el caso).

    El reparto de modelos que resulta tiene que valer en el registro, con las
    reglas de una review: declarado, de tipo `chat` y sin que el verificador
    comparta modelo con una persona. Se dice aquí, antes de gastar.
    """
    update: dict[str, Any] = {}
    if candidata.guias:
        prompts = {role: dict(body) for role, body in settings.node_prompts.items()}
        for role, body in candidata.guias.items():
            current = dict(prompts.get(role) or {})
            current.update(body)
            prompts[role] = current
        update["node_prompts"] = prompts
    for role, model in candidata.modelos.items():
        update[f"llm_model_{role}"] = model
    update.update(candidata.diales)
    overlay = settings.model_copy(update=update) if update else settings
    try:
        registry = ModelRegistry.from_settings(overlay, gated=False)
        registry.for_review(registry.roles)
    except ModelsConfigError as exc:
        raise CandidataError(str(exc)) from exc
    return overlay


def _guias(raw: object) -> dict[str, dict[str, str]]:
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise CandidataError("guias tiene que ser un mapa")
    out: dict[str, dict[str, str]] = {}
    for role, body in raw.items():
        name = str(role)
        if name in _FORBIDDEN_ROLES:
            raise CandidataError(f"{name} no entra en una candidata")
        if name not in PROMPT_ROLES:
            raise CandidataError(f"rol desconocido: {name}")
        if not isinstance(body, dict):
            raise CandidataError(f"{name}: la guía tiene que ser un mapa")
        if name in _GUIDE_ROLES:
            extra = sorted(set(body) - {"guide"})
            if extra:
                raise CandidataError(f"{name}: clave desconocida {extra[0]}")
            guide = body.get("guide")
            if not isinstance(guide, str) or not guide.strip():
                raise CandidataError(f"{name}: guía vacía")
            out[name] = {"guide": guide}
            continue
        if name == "verifier":
            extra = sorted(set(body) - _VERIFIER_KEYS)
            if extra:
                raise CandidataError(f"{name}: clave desconocida {extra[0]}")
            cleaned: dict[str, str] = {}
            for key in _VERIFIER_KEYS:
                if key not in body:
                    continue
                value = body[key]
                if not isinstance(value, str) or not value.strip():
                    raise CandidataError(f"{name}: {key} vacío")
                cleaned[key] = value
            if not cleaned:
                raise CandidataError(f"{name}: guía vacía")
            out[name] = cleaned
            continue
        raise CandidataError(f"rol desconocido: {name}")
    return out


def _modelos(raw: object) -> dict[str, str]:
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise CandidataError("modelos tiene que ser un mapa")
    out: dict[str, str] = {}
    for role, model in raw.items():
        name = str(role)
        if name in _FORBIDDEN_ROLES:
            raise CandidataError(f"{name} no entra en una candidata")
        if name not in _MODEL_OK:
            raise CandidataError(f"rol desconocido: {name}")
        if not isinstance(model, str) or not model.strip():
            raise CandidataError(f"{name}: modelo vacío")
        out[name] = model.strip()
    return out


def _diales(raw: object) -> dict[str, Any]:
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise CandidataError("diales tiene que ser un mapa")
    out: dict[str, Any] = {}
    fields = Settings.model_fields
    for key, value in raw.items():
        name = str(key)
        if name not in fields:
            raise CandidataError(f"dial desconocido: {name}")
        if _secret_of(fields[name]) is not None:
            raise CandidataError(f"{name} es un secreto: no entra en una candidata")
        if name in {"node_prompts", "models_registry"}:
            raise CandidataError(f"{name} se declara en guias o modelos, no en diales")
        try:
            out[name] = publishable_value(name, value)
        except ConfigError as exc:
            raise CandidataError(f"dial {exc}") from exc
    return out


def _reject_bad_texts(guias: Mapping[str, Mapping[str, str]]) -> None:
    """Los textos pasan el cargador del dial `node_prompts`, como al publicarlos."""
    document = factory_document()
    for role, body in guias.items():
        document[role].update(body)
    try:
        validate_node_prompts(document)
    except NodePromptError as exc:
        raise CandidataError(str(exc)) from exc


def _reject_gold_leak(guias: Mapping[str, Mapping[str, str]], gold: Path) -> None:
    """Una guía no lleva las respuestas del gold set.

    El fragmento se busca como palabra o frase entera (`fin` no está en
    «findings») y no cuenta si la guía de fábrica de ese rol ya lo trae: hay
    fragmentos que son palabras corrientes (`token`, `version`) y ahí no filtran
    nada.
    """
    fragments, paths = _gold_needles(gold)
    factory = factory_document()
    for role, body in guias.items():
        text = "\n".join(body.values())
        known = "\n".join(factory[role].values())
        for fragment in fragments:
            if _has_phrase(text, fragment) and not _has_phrase(known, fragment):
                raise CandidataError(
                    f"{role}: la guía contiene un fragmento match de una etiqueta: «{fragment}»"
                )
        for path in paths:
            if path and path in text:
                raise CandidataError(f"{role}: la guía contiene una ruta de un caso")


def _has_phrase(text: str, phrase: str) -> bool:
    return re.search(rf"(?<!\w){re.escape(phrase)}(?!\w)", text, re.IGNORECASE) is not None


def _gold_needles(gold: Path) -> tuple[tuple[str, ...], tuple[str, ...]]:
    fragments: list[str] = []
    paths: list[str] = []
    if not gold.is_dir():
        return (), ()
    for labels in sorted(gold.glob("*/labels.yaml")):
        case_dir = labels.parent
        paths.append(case_dir.name)
        paths.append(f"tests/eval/gold/{case_dir.name}")
        data = yaml.safe_load(labels.read_text(encoding="utf-8")) or {}
        if not isinstance(data, dict):
            continue
        for key in ("expected", "must_not_report", "acceptable"):
            for item in data.get(key) or ():
                if not isinstance(item, dict):
                    continue
                for fragment in item.get("match") or ():
                    text = str(fragment).strip().lower()
                    if text:
                        fragments.append(text)
                for field in ("file", "evidence_file", "anchor"):
                    value = item.get(field)
                    if isinstance(value, str) and "/" in value:
                        paths.append(value)
        diff = case_dir / "diff.patch"
        if diff.is_file():
            paths.extend(changed_files(diff.read_text(encoding="utf-8")))
    # Las rutas cortas (`x.py`) dispararían falsos positivos; se exige el nombre
    # del caso, una ruta con directorio o un fichero que el diff nombra.
    unique_paths = tuple(dict.fromkeys(path for path in paths if path))
    unique_fragments = tuple(dict.fromkeys(fragments))
    return unique_fragments, unique_paths
