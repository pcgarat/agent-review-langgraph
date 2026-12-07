"""CM1: una sola estimación de tokens, y solo sobre texto."""

from __future__ import annotations

import inspect
import re
import typing
from pathlib import Path

from agent_review.tokens import CHARS_PER_TOKEN, estimate_tokens

_ROOT = Path(__file__).resolve().parents[1]
_SRC = _ROOT / "src"
_ADAPTERS = _SRC / "agent_review" / "adapters"
_ESTIMATE_DEF = re.compile(r"^def _estimate_tokens\b", re.MULTILINE)


def test_estimate_tokens_suma_caracteres_entre_cuatro() -> None:
    partes = ("abcd", "efghij", "abc", "")
    assert CHARS_PER_TOKEN == 4
    assert estimate_tokens("") == 0
    assert estimate_tokens(*partes) == sum(len(parte) // 4 for parte in partes)


def test_la_firma_solo_anota_str() -> None:
    parametros = list(inspect.signature(estimate_tokens).parameters.values())
    assert parametros
    for parametro in parametros:
        anotacion = parametro.annotation
        assert anotacion is str
        assert anotacion is not int
        assert int not in typing.get_args(anotacion)
        assert "int" not in getattr(anotacion, "__name__", str(anotacion))


def test_los_adaptadores_no_definen_la_estimacion() -> None:
    for ruta in sorted(_ADAPTERS.glob("*.py")):
        texto = ruta.read_text(encoding="utf-8")
        assert "_CHARS_PER_TOKEN" not in texto, ruta.name
        assert _ESTIMATE_DEF.search(texto) is None, ruta.name


def test_chars_per_token_solo_vive_en_tokens() -> None:
    hits = sorted(
        ruta for ruta in _SRC.rglob("*.py") if "CHARS_PER_TOKEN" in ruta.read_text(encoding="utf-8")
    )
    assert hits == [_SRC / "agent_review" / "tokens.py"]
