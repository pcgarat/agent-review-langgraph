"""Textos que cada rol manda al modelo (041).

De fábrica son los que estaban escritos en los adaptadores. El dial
`node_prompts` los publica; el código sigue añadiendo el payload (diff,
hallazgo, fichero) y el protocolo de herramientas.

Una persona tiene `system`, `lens` e `instructions` (048 D5): el sistema que
recibe el modelo es `system` + lente, y las instrucciones son solo el contrato
JSON. El verificador, el corrector y `cli` siguen con `persona`, el documento
que enseña su ficha y que el modelo no recibe (044).
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

from agent_review.persona_files import persona_texts
from agent_review.reviewer_prompts import PERSONA_ROLES, persona_bodies

logger = logging.getLogger(__name__)

ROLES = (*PERSONA_ROLES, "verifier", "fixer", "cli")
# Roles cuya ficha edita un documento que el modelo no recibe (044).
DOCUMENT_ROLES = ("verifier", "fixer", "cli")

MAX_SYSTEM_CHARS = 8_000
MAX_INSTRUCTIONS_CHARS = 12_000
MAX_LENS_CHARS = 12_000
# El más largo de los documentos ronda los 19 000. El tope deja margen.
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

# Contrato de fábrica anterior a `0018`. Congelado: `upgrade_persona_body` sigue
# reconociendo este sufijo para partir la lente de `0009`. `0018` guarda su
# propia copia y no lee este constante.
REVIEWER_INSTRUCTIONS_BEFORE_0018 = """\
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
La primera evidencia cita una linea anadida de este lote. Si has recibido una
pagina de otro fichero del cambio o has leido un fichero, una evidencia
adicional puede citar esa linea. Lo que no has visto no lo inventes: declara
`context_scope: outside_diff`.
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
    "hallazgo y una ventana del fichero en su version revisada, con el numero de "
    "linea delante de cada linea. Respondes SOLO con JSON valido, sin texto "
    "alrededor."
)

FIXER_INSTRUCTIONS = """\
Devuelve:
{
  "start_line": <entero, primera linea a reemplazar, 1-indexada en el fichero>,
  "end_line": <entero, ultima linea a reemplazar, inclusive>,
  "replacement": "el texto nuevo de esas lineas (puede ser multilinea)"
}
Reglas: cambia lo minimo para resolver el hallazgo; no reescribas el fichero; el
rango debe ser un fragmento contiguo pequeno dentro de la VENTANA; usa los numeros
que llevan delante las lineas, no los cuentes; `replacement` no lleva esos numeros
y usa la indentacion del fichero. Si no hay un cambio defendible, devuelve
{"start_line": 0}.
"""

CLI_INSTRUCTIONS = "/ce-code-review mode:agent base:{base_sha}"

# Nombres que el parser lee. Un prompt que conserva la palabra `findings` pero
# cambia `why_it_matters` o `file` publica una review limpia: el lote se descarta
# entero y el fichero queda como revisado.
_PERSONA_MARKERS = (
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
            "lens": lens,
            "instructions": REVIEWER_INSTRUCTIONS,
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
    revisor y el que «Restaurar valores» vuelve a poner. Una persona de antes de
    `0015` (por ejemplo, restaurada del historial) pasa por
    `upgrade_persona_body`: su lente sale de `instructions`.
    """
    seed = factory_document()
    completed: dict[str, Any] = {}
    for role, body in seed.items():
        current = document.get(role)
        if isinstance(current, Mapping):
            if role in PERSONA_ROLES:
                current, _ = upgrade_persona_body(role, current)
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

    En el verificador, el corrector y `cli`, `persona` no entra en la llamada. Si
    falta o está en blanco —un documento de antes de `0011`, o uno restaurado del
    historial— se rellena con el fichero. En una persona, un documento de antes de
    `0015` se convierte con `upgrade_persona_body`. El montaje no puede caer por
    eso; publicar sigue rechazando una lente o una persona vacías.
    """
    body = document.get(role)
    if not isinstance(body, Mapping):
        return dict(_FACTORY_BODIES[role])
    if role in PERSONA_ROLES:
        body, _ = upgrade_persona_body(role, body)
    return _role(role, body, fill_missing_persona=True)


def assemble_persona_system(system: str, lens: str) -> str:
    """Sistema de una persona: `system` publicado y, detrás, su lente (048 D5).

    El protocolo de herramientas lo añade el bucle detrás de esto.
    """
    lens = lens.strip()
    return f"{system}\n\n{lens}" if lens else system


def upgrade_persona_body(role: str, body: Mapping[str, Any]) -> tuple[dict[str, Any], bool]:
    """Persona de antes de `0015` a la forma de 048 D5. Devuelve `(cuerpo, limpio)`.

    `persona` se quita: nunca se envió, y no se convierte en lente. Si ya hay
    `lens`, no se toca nada más. Si no, y `instructions` termina con el contrato
    de fábrica (el de hoy o el de antes de `0018`), lo de delante pasa a `lens`
    e `instructions` se queda con el contrato de hoy; la lente de fábrica de
    `0009` se sustituye por la de hoy. Si no termina con el contrato, `lens`
    toma la fábrica e `instructions` se conserva: `limpio` es `False` para que
    quien migra lo registre.
    """
    upgraded = {key: value for key, value in body.items() if key != "persona"}
    lens = upgraded.get("lens")
    if isinstance(lens, str) and lens.strip():
        return upgraded, True
    factory = _FACTORY_BODIES[role]["lens"]
    instructions = upgraded.get("instructions")
    suffix = _instruction_suffix(instructions)
    if suffix is None or not isinstance(instructions, str):
        upgraded["lens"] = factory
        return upgraded, not isinstance(instructions, str)
    prefix = instructions[: -len(suffix)].rstrip("\n")
    if not prefix.strip() or prefix == _legacy_lens(role):
        upgraded["lens"] = factory
    else:
        upgraded["lens"] = prefix
    upgraded["instructions"] = REVIEWER_INSTRUCTIONS
    return upgraded, True


def _legacy_lens(role: str) -> str | None:
    """Lente de fábrica que `0009` sembró delante del contrato, o `None`."""
    from agent_review.migrations import NODE_PROMPTS_SEED

    seed = NODE_PROMPTS_SEED.get(role)
    if not isinstance(seed, Mapping):
        return None
    instructions = seed.get("instructions")
    old = REVIEWER_INSTRUCTIONS_BEFORE_0018
    if not isinstance(instructions, str) or not instructions.endswith(old):
        return None
    return instructions[: -len(old)].rstrip("\n")


def _instruction_suffix(instructions: object) -> str | None:
    """Contrato de fábrica con el que termina `instructions`, el nuevo primero."""
    if not isinstance(instructions, str):
        return None
    for suffix in (REVIEWER_INSTRUCTIONS, REVIEWER_INSTRUCTIONS_BEFORE_0018):
        if instructions.endswith(suffix):
            return suffix
    return None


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
    persona = (
        "" if role in PERSONA_ROLES else _persona(role, body, fill_missing=fill_missing_persona)
    )
    if role == "cli":
        extra = sorted(set(body) - {"instructions", "persona"})
        if extra:
            raise NodePromptError(f"cli: no tiene sistema ({extra[0]})")
        instructions = _text(role, body, "instructions")
        _markers(role, instructions)
        return {"instructions": instructions, "persona": persona}
    if role in PERSONA_ROLES:
        extra = sorted(set(body) - {"system", "lens", "instructions"})
        if extra:
            raise NodePromptError(f"{role}: clave desconocida {extra[0]}")
        system = _text(role, body, "system")
        lens = _lens(role, body, fill_missing=fill_missing_persona)
        instructions = _text(role, body, "instructions")
        _markers(role, instructions)
        return {"system": system, "lens": lens, "instructions": instructions}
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


def _lens(role: str, body: Mapping[str, Any], *, fill_missing: bool = False) -> str:
    value = body.get("lens")
    if not isinstance(value, str) or not value.strip():
        if fill_missing:
            return _FACTORY_BODIES[role]["lens"]
        raise NodePromptError(f"{role}: lens está vacío")
    if len(value) > MAX_LENS_CHARS:
        raise NodePromptError(f"{role}: lens supera los {MAX_LENS_CHARS} caracteres")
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
