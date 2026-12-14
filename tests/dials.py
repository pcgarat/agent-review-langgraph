"""Diales de partida en las pruebas.

El valor de fábrica de cada rol del motor llm es un modelo del registro sembrado
y el interruptor del LLM viene encendido. Una prueba que monta su propio registro,
o que cuenta qué personas corren, parte de «ningún rol tiene modelo» y enciende
solo los que mira.
"""

from __future__ import annotations

from agent_review.models_config import ROLES

# Todos los roles sin modelo: ninguno corre.
SIN_MODELOS: dict[str, object] = {f"llm_model_{role}": "" for role in ROLES}


def sin_modelos(**overrides: object) -> dict[str, object]:
    """`SIN_MODELOS` con `overrides` encima, listo para `Settings(**...)`."""
    return {**SIN_MODELOS, **overrides}
