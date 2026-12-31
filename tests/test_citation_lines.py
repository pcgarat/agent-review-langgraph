"""097 D7: una cita con la ruta y el texto, sin la línea, se completa buscándolo."""

from __future__ import annotations

import pytest

from agent_review.adapters.citation_lines import complete_citations

RUTA = "escritorio/src/nodeLog.ts"
CODIGO = """\
export function uno() {
  return 'reviewer del nodo'
}

export function dos(role: string) {
  if (role === 'verifier') return 'verify'
  return 'reviewer del nodo'
}
"""


def _completa(item: str, **kwargs: object) -> str:
    argumentos: dict[str, object] = {
        "read": [RUTA],
        "ranges": {},
        "text_of": {RUTA: CODIGO}.get,
        "file": RUTA,
        "line": 7,
        **kwargs,
    }
    (salida,) = complete_citations([item], **argumentos)  # type: ignore[arg-type]
    return salida


@pytest.mark.parametrize(
    "item",
    [
        "nodeLog.ts (dos): \"if (role === 'verifier') return 'verify'\"",
        f"{RUTA} -- if (role === 'verifier')   return 'verify'",
        f"{RUTA}: `export function dos(role: string) {{ if (role === 'verifier') return`",
        "Hunk de nodeLog.ts: la linea `if (role === 'verifier') ... return 'reviewer del nodo'`",
    ],
)
def test_el_texto_literal_da_la_linea(item: str) -> None:
    salida = _completa(item)
    assert salida.startswith((f"{RUTA}:6 ", f"{RUTA}:5 "))


def test_un_texto_repetido_toma_la_linea_mas_cercana_al_hallazgo() -> None:
    item = "nodeLog.ts: `return 'reviewer del nodo'`"
    assert _completa(item, line=7).startswith(f"{RUTA}:7 ")
    assert _completa(item, line=1).startswith(f"{RUTA}:2 ")
    # En otro fichero no hay «cerca»: la primera.
    assert _completa(item, file="otro.py", line=7).startswith(f"{RUTA}:2 ")


@pytest.mark.parametrize(
    "item",
    [
        "nodeLog.ts: `if (role === 'fixer') return 'fix_dispatch'`",  # no está
        "nodeLog.ts: `role: string`",  # demasiado corto para probar nada
        "nodeLog.ts: `return 'reviewer del nodo' ... if (role === 'verifier') return 'fixer!'`",
        "otro.ts: `if (role === 'verifier') return 'verify'`",  # nadie leyó ese fichero
        "if (role === 'verifier') return 'verify'",  # sin ruta
        f"{RUTA}:99 una cita que ya trae línea",
    ],
)
def test_lo_que_no_se_encuentra_se_queda_como_vino(item: str) -> None:
    assert _completa(item) == item


def test_dos_ficheros_con_el_mismo_nombre_no_se_adivinan() -> None:
    item = "nodeLog.ts: `if (role === 'verifier') return 'verify'`"
    assert _completa(item, read=[RUTA, "otro/nodeLog.ts"]) == item


def test_de_un_fichero_no_leido_solo_vale_el_hunk() -> None:
    item = "nodeLog.ts: `return 'reviewer del nodo'`"
    assert _completa(item, read=[], ranges={RUTA: [(1, 3)]}).startswith(f"{RUTA}:2 ")
    assert _completa(item, read=[], ranges={RUTA: [(4, 6)]}) == item


def test_si_el_fichero_no_se_puede_leer_ahora_la_cita_no_cambia() -> None:
    item = "nodeLog.ts: `return 'reviewer del nodo'`"
    assert _completa(item, text_of=lambda _path: None) == item


def test_una_ruta_abreviada_con_linea_pasa_a_la_entera() -> None:
    # 097 D12: el verificador leyó el fichero y lo citó solo por el nombre.
    assert _completa("nodeLog.ts:6 return") == f"{RUTA}:6 return"
    assert _completa("./src/nodeLog.ts:6-7: x") == f"{RUTA}:6-7: x"
    # También vale el que solo llegó por el *hunk*.
    assert _completa("nodeLog.ts:6 x", read=[], ranges={RUTA: [(1, 9)]}) == f"{RUTA}:6 x"
    entera = f"{RUTA}:6 return"
    assert _completa(entera) == entera


@pytest.mark.parametrize("item", ["Log.ts:6 x", "otro.ts:6 x", "lib/nodeLog.ts:6 x"])
def test_una_ruta_que_no_es_de_lo_leido_se_queda_como_vino(item: str) -> None:
    assert _completa(item) == item


def test_una_ruta_abreviada_con_dos_candidatos_no_se_elige() -> None:
    item = "nodeLog.ts:6 return"
    assert _completa(item, read=[RUTA, "otro/nodeLog.ts"]) == item
