"""Configuración del servicio `analista` y de su pasarela (090).

No va en `Settings`: la fija Compose, solo la leen estos dos procesos y no es ni un
secreto ni un dial. Los topes sí son diales y llegan dentro de cada sesión.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class AnalystConfig:
    # Volumen con el clon, las mediciones exportadas y la entrega (`layout.py`).
    root: Path = Path("var/analista")
    # Repo que clona y al que abre el PR: este, no el que revisan los diales.
    repo: str = "pcgarat/agent-review-langgraph"
    base_branch: str = "main"
    claude_bin: str = "claude"
    session_path: Path = Path("var/claude-session/session.json")
    gateway_url: str = "http://analista-gateway:4100"
    # Lo crea el arranque, 0600 de root. Abre y cierra sesiones; Claude no lo lee.
    gateway_token_file: Path = Path("var/analista-gateway/token")
    gateway_port: int = 4100
    # Marca del sidecar que cierra la red de Claude. Vacía: no se espera (tests).
    egress_ready_file: str = ""


def load_config(env: Mapping[str, str] | None = None) -> AnalystConfig:
    source = os.environ if env is None else env
    base = AnalystConfig()

    def _get(name: str, default: str) -> str:
        return source.get(name, "").strip() or default

    return AnalystConfig(
        root=Path(_get("ANALYST_ROOT", str(base.root))),
        repo=_get("ANALYST_REPO", base.repo),
        base_branch=_get("ANALYST_BASE_BRANCH", base.base_branch),
        claude_bin=_get("CLAUDE_BIN", base.claude_bin),
        session_path=Path(_get("CLAUDE_SESSION_PATH", str(base.session_path))),
        gateway_url=_get("ANALYST_GATEWAY_URL", base.gateway_url).rstrip("/"),
        gateway_token_file=Path(_get("ANALYST_GATEWAY_TOKEN_FILE", str(base.gateway_token_file))),
        gateway_port=int(_get("ANALYST_GATEWAY_PORT", str(base.gateway_port))),
        egress_ready_file=_get("ANALYST_EGRESS_READY_FILE", base.egress_ready_file),
    )
