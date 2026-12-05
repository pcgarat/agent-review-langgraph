"""Diales documento en las pruebas (040 D7).

El perfil del repo y el registro de modelos ya no se leen de un fichero: son
diales de `Settings`. Las pruebas siguen escribiendo el YAML en `tmp_path`; esto lo
convierte en el documento que espera el dial.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml


def yaml_document(path: Path) -> dict[str, Any]:
    """El YAML de `path` como documento; `{}` si no existe, no parsea o no es un mapa."""
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        return {}
    return data if isinstance(data, dict) else {}
