"""Destino del CLI: Anthropic, o un modelo del clúster a través del gateway.

El modelo lo elige el panel en `/config` (`claude_model`, 036 D15) y el worker lo
manda en cada `POST /run`. Sin él, el valor inicial de `Settings`.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse
from urllib.request import urlopen

from agent_review.settings import CLAUDE_MODELS, CLUSTER_MODELS, Settings

logger = logging.getLogger(__name__)

_TRAFFIC = "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC"

# Fichero donde `/claude` guardaba el destino antes de 036. Se borra al arrancar
# el `web` (D17): el modelo vive ahora en la configuración publicada.
LEGACY_BACKEND_FILE = "backend.json"


@dataclass(frozen=True)
class ResolvedBackend:
    """A quién llama el hijo en esta pasada."""

    kind: Literal["anthropic", "gateway"]
    model: str


def resolve_backend(model: str | None, settings: Settings) -> ResolvedBackend:
    """`claude` es Anthropic; un modelo del clúster, el gateway. Sin modelo, `Settings`."""
    chosen = (model or "").strip() or settings.claude_model
    if chosen not in CLAUDE_MODELS:
        raise ValueError(f"modelo del CLI desconocido: {chosen!r}")
    if chosen in CLUSTER_MODELS:
        return ResolvedBackend("gateway", chosen)
    return ResolvedBackend("anthropic", "")


def remove_legacy_choice(session_path: Path) -> bool:
    """Borra el `backend.json` de antes de 036, si queda. `True` si había uno."""
    path = session_path.with_name(LEGACY_BACKEND_FILE)
    try:
        path.unlink()
    except FileNotFoundError:
        return False
    except OSError:
        logger.warning("No se pudo borrar %s", path)
        return False
    logger.info("Destino de Claude de /claude retirado: el modelo se elige en /config")
    return True


def load_gateway_token(settings: Settings) -> str:
    """El valor explícito gana. Si no hay, el fichero que crea el arranque."""
    explicit = settings.claude_gateway_token.strip()
    if explicit:
        return explicit
    path = settings.claude_gateway_token_file.strip()
    if not path:
        return ""
    try:
        return Path(path).read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def gateway_domain(url: str) -> str:
    """Host de la jaula. Un `localhost` del host no se resuelve dentro de bwrap."""
    host = urlparse(url.strip()).hostname
    if not host:
        raise ValueError("CLAUDE_GATEWAY_URL no tiene host")
    return host


def child_gateway_env(*, url: str, token: str, model: str) -> dict[str, str]:
    """Lo que Claude Code lee. El token es el del gateway, no el de Anthropic."""
    return {
        "ANTHROPIC_BASE_URL": url,
        "ANTHROPIC_AUTH_TOKEN": token,
        "ANTHROPIC_MODEL": model,
        "ANTHROPIC_DEFAULT_SONNET_MODEL": model,
        "ANTHROPIC_DEFAULT_OPUS_MODEL": model,
        "ANTHROPIC_DEFAULT_HAIKU_MODEL": model,
        "ANTHROPIC_SMALL_FAST_MODEL": model,
        "CLAUDE_CODE_SUBAGENT_MODEL": model,
        _TRAFFIC: "1",
    }


def gateway_healthy(url: str, *, timeout_s: float = 2.0) -> bool:
    """El gateway responde. Sin URL no hay destino que marcar como listo."""
    base = url.strip().rstrip("/")
    if not base:
        return False
    try:
        with urlopen(f"{base}/health/liveliness", timeout=timeout_s) as response:
            return 200 <= getattr(response, "status", 0) < 300
    except OSError:
        return False
