"""Textos que cada rol publica en `node_prompts` (041, 059, 088).

Una persona solo tiene `guide`: el modelo recibe la hoja que ensambla
`prompt_assembly`. Los pasos del orquestador (`depth`, `intent`, `select`)
también tienen solo `guide`; su contrato de salida sigue en el código
(`orchestrator._CONTRACTS`). El verificador y el corrector tienen `system` e
`instructions`; `cli`, solo `instructions`. Ningún rol tiene `persona`. El
código añade el payload y el protocolo de herramientas.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

from agent_review.persona_files import ORCHESTRATOR_GUIDE_ROLES, orchestrator_guides, persona_texts
from agent_review.reviewer_prompts import PERSONA_ROLES, persona_bodies

logger = logging.getLogger(__name__)

# Pasos del orquestador con guía editable (088 D13, ADR-0080).
ORCHESTRATOR_ROLES = ORCHESTRATOR_GUIDE_ROLES
ROLES = (*PERSONA_ROLES, *ORCHESTRATOR_ROLES, "verifier", "fixer", "cli")
# Roles sin ficha en el escritorio: se editan en el JSON del dial. Los pasos del
# orquestador guardan `guide`, que viaja; verificador, corrector y cli guardan
# system e instructions, y su markdown no viaja.
DOCUMENT_ROLES = (*ORCHESTRATOR_ROLES, "verifier", "fixer", "cli")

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
Recibes hallazgos que pueden describir el mismo fallo: los de un mismo sitio del
codigo y los que otro lector cree repetidos, quiza en otro fichero. Junta en un
defecto los que describen el mismo fallo, aunque lo cuenten con otras palabras.
Dos fallos distintos son dos defectos. Si dudas, separalos. Cada id va en un solo defecto y
no puede faltar ninguno.
Objeto final (cuando tengas el veredicto de todos):
{
  "defects": [
    {
      "ids": ["id de cada hallazgo que describe este defecto"],
      "verdict": "confirmed|refuted|unproven",
      "impact": "obligatorio si confirmed: failure|upkeep|intended|preexisting",
      "trigger": "obligatorio si failure: code|contract|outside|assumed",
      "failure_scenario": "obligatorio si failure: entrada/estado -> file:line -> resultado",
      "title": "solo si confirmas y el titulo del hallazgo cuenta mal el fallo: el correcto",
      "evidence": ["file:line cita textual del codigo leido"],
      "reason": "breve justificacion"
    }
  ]
}
verdict dice si el hecho es verdad. impact dice que consecuencia tiene:
- failure: una entrada o un estado concretos dan un resultado incorrecto, pierden
  datos, abren un agujero de seguridad o impiden usar algo.
- upkeep: es cierto, pero habla de duplicacion, estilo, complejidad, documentacion
  o falta de tests.
- intended: el codigo, su contrato o un test dicen que se hace asi a proposito.
- preexisting: la base ya lo hacia y este cambio no lo empeora.
intended y preexisting no valen si otro fichero de este cambio es lo que provoca el
fallo o lo hace mas frecuente: es failure. Mira tambien los diffs de los ficheros que leas.
Si dudas entre failure y otro, es failure.
trigger dice quien da la entrada o el estado del failure_scenario:
- code: un llamador o un flujo del repo que has leido.
- contract: un uso normal de lo que el codigo ofrece, segun su docstring, sus tipos, su
  documentacion o un test. Vale para una funcion nueva que aun no llama nadie.
- outside: llega de fuera sin validar: un usuario, una peticion, la red, un fichero.
- assumed: lo supones tu. Nadie lo da y ningun contrato lo ofrece: un valor extremo, un
  dato vacio o invalido que nadie pasa, un uso para el que no esta hecho. Tambien lo es un
  consumidor que no has encontrado: cambiar un nombre, un formato o una ruta solo rompe algo
  si lees quien usaba lo anterior o el contrato publicado que lo promete.
Busca los llamadores y los consumidores con grep antes de elegir. Con assumed el hallazgo no
se publica.
Antes de confirmar, recorre el codigo con valores concretos y compara lo que da con lo que
promete. En un limite, prueba el valor justo, el anterior y el siguiente. Si coinciden, refuta.
Un rechazo claro ante una entrada que no vale, o ante un estado que cambio entretanto, no es
un resultado incorrecto.
Juzga el defecto, no la frase: si el titulo exagera o falla en un detalle y el fallo de fondo
existe en ese sitio, confirma, escribe el title correcto y cuenta en failure_scenario y reason
lo que pasa de verdad. El fallo de fondo es el que cuentan el title, el why_it_matters o la
evidence del hallazgo. Si lo que afirma no pasa y lo cierto es otro problema, refuta.
No afirmes sobre codigo que no hayas leido con read_file o grep.
git_blame dice si una linea es de este cambio: «anterior a este cambio»
no lleva autor ni fecha y refuta que el PR la haya introducido.
Para pedir herramientas responde {"tools": [
  {"tool": "read_file", "path": "..."},
  {"tool": "git_blame", "path": "...", "start": 1, "end": 20}
]}.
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
    "verifier": (
        '"defects"',
        '"ids"',
        '"verdict"',
        "confirmed",
        "refuted",
        "unproven",
        '"impact"',
    ),
    "fixer": ('"start_line"',),
    "cli": ("{base_sha}", "/ce-code-review"),
}


def _lens_factory() -> dict[str, dict[str, str]]:
    """Fábrica de antes de la guía (0015). Solo para reconocer una lente editada."""
    return {
        role: {"system": system, "lens": lens, "instructions": REVIEWER_INSTRUCTIONS}
        for role, (system, lens) in persona_bodies().items()
    }


_LENS_FACTORY: dict[str, dict[str, str]] = _lens_factory()


def _factory_bodies() -> dict[str, dict[str, str]]:
    texts = persona_texts()
    bodies: dict[str, dict[str, str]] = {}
    for role in persona_bodies():
        bodies[role] = {"guide": texts[role]}
    for role, guide in orchestrator_guides().items():
        bodies[role] = {"guide": guide}
    bodies["verifier"] = {
        "system": VERIFIER_SYSTEM,
        "instructions": VERIFIER_INSTRUCTIONS,
    }
    bodies["fixer"] = {
        "system": FIXER_SYSTEM,
        "instructions": FIXER_INSTRUCTIONS,
    }
    bodies["cli"] = {"instructions": CLI_INSTRUCTIONS}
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
    `upgrade_to_guide`: la guía sale del fichero.
    """
    seed = factory_document()
    completed: dict[str, Any] = {}
    for role, body in seed.items():
        current = document.get(role)
        if isinstance(current, Mapping):
            if role in PERSONA_ROLES:
                current, _ = upgrade_to_guide(role, current)
            elif role in ORCHESTRATOR_ROLES:
                guide = current.get("guide")
                current = {"guide": guide} if isinstance(guide, str) and guide.strip() else {}
            else:
                current = {key: value for key, value in current.items() if key != "persona"}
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

    Una persona de antes de la guía se convierte con `upgrade_to_guide`: el
    modelo recibe el fichero hasta que haya un `guide` publicado. Un paso del
    orquestador sin `guide` recibe el de fábrica. En el verificador, el
    corrector y `cli`, una `persona` vieja se quita al cargar: el modelo no la
    recibía. Publicar sigue rechazando esas claves.
    """
    body = document.get(role)
    if not isinstance(body, Mapping):
        return dict(_FACTORY_BODIES[role])
    if role in PERSONA_ROLES:
        body, _ = upgrade_to_guide(role, body)
    elif role in ORCHESTRATOR_ROLES:
        guide = body.get("guide")
        if not isinstance(guide, str) or not guide.strip():
            return dict(_FACTORY_BODIES[role])
        body = {"guide": guide}
    else:
        body = {key: value for key, value in body.items() if key != "persona"}
    return _role(role, body, fill_missing_persona=True)


def orchestrator_guide_texts(document: Mapping[str, Any]) -> dict[str, str]:
    """Guía de cada paso del orquestador que recibe `build_graph` (088 AF27)."""
    return {role: role_body(document, role)["guide"] for role in ORCHESTRATOR_ROLES}


_LENS_FIELDS = ("system", "lens", "instructions")


def lens_fields_off_factory(role: str, body: Mapping[str, Any]) -> tuple[str, ...]:
    """Campos de la lente que no son los de fábrica. En la 0019 dejan de viajar."""
    previous = _LENS_FACTORY[role]
    return tuple(field for field in _LENS_FIELDS if body.get(field) != previous[field])


def upgrade_to_guide(role: str, body: Mapping[str, Any]) -> tuple[dict[str, Any], bool]:
    """Persona con `system` y `lens` a la forma de una sola `guide`.

    Si `guide` ya tiene texto, se queda y el resto se quita. Si no, la guía es
    el fichero. `limpio` es falso cuando `system`, `lens` o `instructions` no
    son los de la fábrica de la lente: alguien los editó y dejan de viajar.
    """
    guide = body.get("guide")
    if isinstance(guide, str) and guide.strip():
        return {"guide": guide}, True
    return {"guide": persona_texts()[role]}, not lens_fields_off_factory(role, body)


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
    factory = _LENS_FACTORY[role]["lens"]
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
    if role == "cli":
        extra = sorted(set(body) - {"instructions"})
        if extra:
            raise NodePromptError(f"cli: no tiene sistema ({extra[0]})")
        instructions = _text(role, body, "instructions")
        _markers(role, instructions)
        return {"instructions": instructions}
    if role in PERSONA_ROLES or role in ORCHESTRATOR_ROLES:
        extra = sorted(set(body) - {"guide"})
        if extra:
            raise NodePromptError(f"{role}: clave desconocida {extra[0]}")
        return {"guide": _guide(role, body)}
    extra = sorted(set(body) - {"system", "instructions"})
    if extra:
        raise NodePromptError(f"{role}: clave desconocida {extra[0]}")
    system = _text(role, body, "system")
    instructions = _text(role, body, "instructions")
    _markers(role, instructions)
    return {"system": system, "instructions": instructions}


def _guide(role: str, body: Mapping[str, Any]) -> str:
    value = body.get("guide")
    if not isinstance(value, str) or not value.strip():
        raise NodePromptError(f"{role}: guide está vacío")
    if len(value) > MAX_PERSONA_CHARS:
        raise NodePromptError(f"{role}: guide supera los {MAX_PERSONA_CHARS} caracteres")
    return value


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
