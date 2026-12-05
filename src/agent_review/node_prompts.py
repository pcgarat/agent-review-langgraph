"""Textos que cada rol manda al modelo (041).

De fábrica son los que estaban escritos en los adaptadores. El dial
`node_prompts` los publica; el código sigue añadiendo el payload (diff,
hallazgo, fichero) y el protocolo de herramientas.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from agent_review.persona_files import persona_texts
from agent_review.reviewer_prompts import PERSONA_ROLES, persona_bodies

ROLES = (*PERSONA_ROLES, "verifier", "fixer", "cli")

MAX_SYSTEM_CHARS = 8_000
MAX_INSTRUCTIONS_CHARS = 12_000
# El más largo de la skill ronda los 19 000. El tope deja margen para editarlo.
MAX_PERSONA_CHARS = 32_000

# Frase que el runner añade detrás de lo publicado. No se puede quitar editando
# el prompt: es la prohibición de peer externo de la invocación (ADR-0033).
CLI_GUARD = " No uses un peer externo ni envíes el diff fuera de esta máquina."

REVIEWER_SYSTEM = (
    "Eres un revisor de codigo senior. Analizas un diff unificado y devuelves "
    "hallazgos accionables. Respondes SOLO con JSON valido, sin texto alrededor. "
    "Cada hallazgo razona sobre el cambio, no sobre estilo que una herramienta "
    "estatica ya cubre. Si tu afirmacion depende de codigo que no ves (fuera del "
    "diff y del CONTEXT), declara `context_scope: outside_diff` y no inventes su "
    'semantica. Si no hay hallazgos, devuelve {"findings": []}.'
)

REVIEWER_INSTRUCTIONS = """\
Devuelve {"findings": [ ... ]}. Cada hallazgo:
{
  "title": "<=100 chars, conciso>",
  "severity": "P0|P1|P2|P3",
  "file": "ruta del fichero tal como aparece en el diff",
  "line": <entero: el numero que lleva delante la linea en el diff>,
  "why_it_matters": "impacto y modo de fallo, no 'esta mal'",
  "autofix_class": "gated_auto|manual|advisory",
  "owner": "downstream-resolver|human|release",
  "confidence": 0|25|50|75|100,
  "evidence": ["cita textual de la linea, sin el numero ni el +"],
  "failure_scenario": "obligatorio en P0/P1/P2: input o estado -> ruta file:line -> \
resultado incorrecto",
  "context_scope": "in_diff|outside_diff",
  "suggested_fix": "opcional, cambio de codigo corto",
  "protected_subject": "opcional: memory-safety|concurrency|data-loss|\
authorization-authentication|injection|public-contract|secrets-exposure|cryptography"
}
Cada linea anadida o de contexto del diff lleva delante su numero en el fichero
nuevo; usa ese numero en `line`, no lo cuentes. Las borradas no llevan numero.
Reglas: no inventes ficheros ni lineas que no esten en el diff; `confidence` solo
puede ser 0/25/50/75/100; la primera evidencia cita la linea. Un P0, P1 o P2 sin
`failure_scenario` concreto se descarta: traza el camino del fallo, no opines.
`context_scope` es `outside_diff` si la afirmacion depende de codigo que no esta en
el diff (una firma, una configuracion, otro fichero); `in_diff` si basta el diff.
Como maximo {max_findings} hallazgos.
"""

VERIFIER_SYSTEM = (
    "Eres un verificador adversarial de hallazgos de code review. Tu trabajo es "
    "REFUTAR la hipotesis del revisor, no aprobarla. Intenta construir un escenario "
    "en el que el hallazgo sea falso; si el codigo que lees lo desmiente, refuta. "
    "Si tras leer el codigo la hipotesis se sostiene, confirmala con un "
    "failure_scenario de tres partes (entrada/estado -> file:line -> resultado "
    "incorrecto) y citas file:line de ficheros que hayas leido. "
    "Si no puedes probar ni refutar, marca unproven. "
    "Respondes SOLO con JSON valido, sin texto alrededor."
)

VERIFIER_INSTRUCTIONS = """\
Objeto final (cuando tengas veredicto):
{
  "verdict": "confirmed|refuted|unproven",
  "failure_scenario": "obligatorio si confirmed: entrada/estado -> file:line -> resultado",
  "evidence": ["file:line cita textual del codigo leido"],
  "reason": "breve justificacion"
}
No afirmes sobre codigo que no hayas leido con read_file o grep.
Para pedir herramientas responde {"tools": [{"tool": "read_file", "path": "..."}, ...]}.
"""

FIXER_SYSTEM = (
    "Eres un ingeniero que aplica un arreglo puntual sobre un fichero. Recibes un "
    "hallazgo y el contenido completo del fichero en su version revisada. "
    "Respondes SOLO con JSON valido, sin texto alrededor."
)

FIXER_INSTRUCTIONS = """\
Devuelve:
{
  "start_line": <entero, primera linea a reemplazar, 1-indexada en el fichero>,
  "end_line": <entero, ultima linea a reemplazar, inclusive>,
  "replacement": "el texto nuevo de esas lineas (puede ser multilinea)"
}
Reglas: cambia lo minimo para resolver el hallazgo; no reescribas el fichero; el
rango debe ser un fragmento contiguo pequeno; `replacement` usa la indentacion del
fichero. Si no hay un cambio defendible, devuelve {"start_line": 0}.
"""

CLI_INSTRUCTIONS = "/ce-code-review mode:agent base:{base_sha}"

# Nombres que el parser lee. Un prompt que conserva la palabra `findings` pero
# cambia `why_it_matters` o `file` publica una review limpia: el lote se descarta
# entero y el fichero queda como revisado.
_PERSONA_MARKERS = (
    "{max_findings}",
    '"findings"',
    '"title"',
    '"why_it_matters"',
    '"file"',
)
_MARKERS: dict[str, tuple[str, ...]] = {
    **{role: _PERSONA_MARKERS for role in PERSONA_ROLES},
    "verifier": ('"verdict"', "confirmed", "refuted", "unproven"),
    "fixer": ('"start_line"',),
    "cli": ("{base_sha}", "/ce-code-review"),
}


def _factory_bodies() -> dict[str, dict[str, str]]:
    texts = persona_texts()
    bodies: dict[str, dict[str, str]] = {}
    for role, (system, lens) in persona_bodies().items():
        bodies[role] = {
            "system": system,
            "instructions": f"{lens}\n{REVIEWER_INSTRUCTIONS}",
            "persona": texts[role],
        }
    bodies["verifier"] = {
        "system": VERIFIER_SYSTEM,
        "instructions": VERIFIER_INSTRUCTIONS,
        "persona": texts["verifier"],
    }
    bodies["fixer"] = {
        "system": FIXER_SYSTEM,
        "instructions": FIXER_INSTRUCTIONS,
        "persona": texts["fixer"],
    }
    bodies["cli"] = {"instructions": CLI_INSTRUCTIONS, "persona": texts["cli"]}
    return bodies


_FACTORY_BODIES: dict[str, dict[str, str]] = _factory_bodies()


class NodePromptError(ValueError):
    """El documento no se puede publicar. El mensaje nombra el rol."""


def factory_document() -> dict[str, dict[str, str]]:
    """Copia del texto de fábrica. Quien la reciba puede modificarla."""
    return {role: dict(body) for role, body in _FACTORY_BODIES.items()}


def complete_node_prompts(document: Mapping[str, Any]) -> dict[str, Any]:
    """El documento publicado con los roles que aún no tiene, tomados de fábrica.

    Un rol editado se conserva. Uno que no está (una persona añadida después de
    la última publicación) entra con el texto de fábrica, que es el que usa el
    revisor y el que «Restaurar valores» vuelve a poner.
    """
    seed = factory_document()
    completed: dict[str, Any] = {}
    for role, body in seed.items():
        current = document.get(role)
        if isinstance(current, Mapping):
            merged = dict(body)
            merged.update(current)
            completed[role] = merged
        else:
            completed[role] = dict(body)
    return completed


def validate_node_prompts(document: Mapping[str, Any]) -> dict[str, dict[str, str]]:
    """Cargador del dial. Lanza `NodePromptError` con el rol y el motivo."""
    unknown = sorted(set(document) - set(ROLES))
    if unknown:
        raise NodePromptError(f"rol desconocido: {unknown[0]}")
    missing = [role for role in ROLES if role not in document]
    if missing:
        raise NodePromptError(f"falta el rol {missing[0]}")
    cleaned: dict[str, dict[str, str]] = {}
    for role in ROLES:
        cleaned[role] = _role(role, document[role])
    return cleaned


def role_body(document: Mapping[str, Any], role: str) -> dict[str, str]:
    """Textos de un rol. Si el documento no trae el rol, el de fábrica.

    `persona` no entra en la llamada. Si falta o está en blanco —un documento
    de antes de `0011`, o uno restaurado del historial— se rellena con el
    fichero. El montaje no puede caer por un campo que el modelo no lee.
    Publicar sigue rechazando esa persona vacía.
    """
    body = document.get(role)
    if not isinstance(body, Mapping):
        return dict(_FACTORY_BODIES[role])
    return _role(role, body, fill_missing_persona=True)


def fill_max_findings(instructions: str, max_findings: int) -> str:
    """Sustituye el tope sin interpretar el resto de las llaves del esquema."""
    return instructions.replace("{max_findings}", str(max_findings))


def assemble_cli(base_sha: str, instructions: str | None = None) -> str:
    """Línea del CLI. `instructions` vacío usa la fábrica. La guarda va detrás."""
    sha = base_sha.strip()
    if not sha:
        raise ValueError("sin base_sha el CLI no arranca")
    text = CLI_INSTRUCTIONS if instructions is None or not instructions.strip() else instructions
    if "{base_sha}" not in text:
        raise ValueError("el prompt de claude no contiene {base_sha}")
    return text.replace("{base_sha}", sha) + CLI_GUARD


def _role(role: str, body: object, *, fill_missing_persona: bool = False) -> dict[str, str]:
    if not isinstance(body, Mapping):
        raise NodePromptError(f"{role}: se espera un objeto")
    persona = _persona(role, body, fill_missing=fill_missing_persona)
    if role == "cli":
        extra = sorted(set(body) - {"instructions", "persona"})
        if extra:
            raise NodePromptError(f"cli: no tiene sistema ({extra[0]})")
        instructions = _text(role, body, "instructions")
        _markers(role, instructions)
        return {"instructions": instructions, "persona": persona}
    extra = sorted(set(body) - {"system", "instructions", "persona"})
    if extra:
        raise NodePromptError(f"{role}: clave desconocida {extra[0]}")
    system = _text(role, body, "system")
    instructions = _text(role, body, "instructions")
    _markers(role, instructions)
    return {"system": system, "instructions": instructions, "persona": persona}


def _persona(role: str, body: Mapping[str, Any], *, fill_missing: bool = False) -> str:
    value = body.get("persona")
    if not isinstance(value, str) or not value.strip():
        if fill_missing:
            return _FACTORY_BODIES[role]["persona"]
        raise NodePromptError(f"{role}: persona está vacío")
    if len(value) > MAX_PERSONA_CHARS:
        raise NodePromptError(f"{role}: persona supera los {MAX_PERSONA_CHARS} caracteres")
    return value


def _text(role: str, body: Mapping[str, Any], field: str) -> str:
    value = body.get(field)
    if not isinstance(value, str) or not value.strip():
        raise NodePromptError(f"{role}: {field} está vacío")
    limit = MAX_SYSTEM_CHARS if field == "system" else MAX_INSTRUCTIONS_CHARS
    if len(value) > limit:
        raise NodePromptError(f"{role}: {field} supera los {limit} caracteres")
    return value


def _markers(role: str, instructions: str) -> None:
    for marker in _MARKERS[role]:
        if marker not in instructions:
            raise NodePromptError(f"{role}: las instrucciones no contienen {marker}")
