/**
 * Nombres y explicaciones de los diales que el servidor ya publica.
 *
 * La clave técnica sigue siendo la del contrato (`review_engine`). La pantalla
 * enseña el nombre. Un dial que el servidor añada y aquí no esté se pinta igual:
 * ocultarlo dejaría el formulario incompleto y el guardado respondería 400.
 */

export type SectionId =
  | 'motor'
  | 'claude'
  | 'presupuesto'
  | 'verificador'
  | 'lectura'
  | 'politica'
  | 'otros'

export interface SectionSpec {
  id: SectionId
  title: string
  summary: string
}

export const SECTIONS: readonly SectionSpec[] = [
  {
    id: 'motor',
    title: 'Motor y modelos',
    summary: 'Quién revisa las próximas peticiones y con qué modelo.',
  },
  {
    id: 'claude',
    title: 'Límites de Claude',
    summary: 'Topes del motor Claude. Si se agotan, el trabajo espera y no se reintenta.',
  },
  {
    id: 'presupuesto',
    title: 'Presupuesto',
    summary: 'Cuánto puede gastar una revisión hecha con personas.',
  },
  {
    id: 'verificador',
    title: 'Verificación',
    summary: 'Qué hallazgos se comprueban antes de aceptarlos.',
  },
  {
    id: 'lectura',
    title: 'Lectura del código',
    summary: 'Cómo leen el repositorio las personas mientras revisan.',
  },
  {
    id: 'politica',
    title: 'Alcance y autonomía',
    summary: 'Qué ficheros entran y hasta dónde llega la revisión sin una persona.',
  },
  {
    id: 'otros',
    title: 'Otros parámetros',
    summary: 'Parámetros que esta versión aún no nombra. Siguen en el formulario.',
  },
]

export interface Choice {
  value: string
  label: string
  disabled?: boolean
}

export interface Bounds {
  min: number
  max: number
}

export interface ParameterSpec {
  label: string
  help: string
  section: Exclude<SectionId, 'otros'>
  options?: readonly Choice[]
  tokens?: readonly Choice[]
  bounds?: Bounds
  /** `0` apaga el tope. El número solo se edita con el interruptor activo. */
  canDisable?: boolean
  integer?: boolean
  engine?: 'llm' | 'claude'
  /** Las opciones salen del anuncio del worker, no de esta lista. */
  dynamic?: boolean
}

const MODEL_TAIL = ' Vacío: el del fichero de modelos. No corre: ese rol no participa.'

export const PARAMETERS: Readonly<Record<string, ParameterSpec>> = {
  review_engine: {
    label: 'Motor de las próximas revisiones',
    section: 'motor',
    dynamic: true,
    help:
      'Decide cómo se hacen las próximas revisiones. Personas: cada rol usa su modelo. ' +
      'Claude: la skill del runner. Una revisión ya empezada o en pausa sigue como empezó.',
  },
  claude_model: {
    label: 'Modelo de Claude',
    section: 'motor',
    engine: 'claude',
    dynamic: true,
    help:
      'Modelo del motor Claude. Claude llama a Anthropic con la sesión guardada. ' +
      'Los demás modelos pasan por el clúster. No se usa cuando el motor es Personas.',
  },
  llm_model_correctness: {
    label: 'Modelo de corrección',
    section: 'motor',
    engine: 'llm',
    dynamic: true,
    help: 'Modelo de la persona que busca fallos de comportamiento.' + MODEL_TAIL,
  },
  llm_model_security: {
    label: 'Modelo de seguridad',
    section: 'motor',
    engine: 'llm',
    dynamic: true,
    help: 'Modelo de la persona que busca fallos de seguridad.' + MODEL_TAIL,
  },
  llm_model_arch: {
    label: 'Modelo de arquitectura',
    section: 'motor',
    engine: 'llm',
    dynamic: true,
    help: 'Modelo de la persona que mira la estructura del cambio.' + MODEL_TAIL,
  },
  llm_model_verifier: {
    label: 'Modelo del verificador',
    section: 'motor',
    engine: 'llm',
    dynamic: true,
    help:
      'Modelo que comprueba los hallazgos. No puede ser el mismo que el de una persona encendida.' +
      MODEL_TAIL,
  },
  llm_model_fixer: {
    label: 'Modelo del corrector',
    section: 'motor',
    engine: 'llm',
    dynamic: true,
    help: 'Modelo que propone el parche.' + MODEL_TAIL,
  },
  claude_timeout_s: {
    label: 'Tiempo máximo',
    section: 'claude',
    bounds: { min: 1, max: 21600 },
    help:
      'Segundos de pared del proceso de Claude y de la descarga del código. Entre 1 y 21600. ' +
      'Si se agota, el trabajo queda en espera y no se reintenta.',
  },
  claude_max_turns: {
    label: 'Turnos máximos',
    section: 'claude',
    integer: true,
    canDisable: true,
    bounds: { min: 1, max: 2000 },
    help:
      'Cuántos turnos puede usar Claude. Sin tope, solo corta el tiempo. Con tope, entre 1 y 2000. ' +
      'Si se agotan, el trabajo queda en espera y no se reintenta.',
  },
  max_autonomy_override: {
    label: 'Techo de autonomía',
    section: 'politica',
    options: [
      { value: '', label: 'El de la política' },
      { value: 'report', label: 'Solo informar' },
      { value: 'escalate', label: 'Escalar a una persona' },
      { value: 'fix_with_approval', label: 'Corregir con aprobación' },
      { value: 'fix_auto', label: 'Corregir sin preguntar' },
      { value: 'publish', label: 'Publicar el hallazgo' },
    ],
    help:
      'Hasta dónde puede llegar la revisión sin una persona. Vacío: manda el fichero de política. ' +
      'Puede bajar ese techo, no subirlo.',
  },
  scope_ignore: {
    label: 'Ficheros que no se revisan',
    section: 'politica',
    help:
      'Patrones extra, separados por comas, de ficheros que quedan fuera. ' +
      'Se suman a los que ya se ignoran: lockfiles, generados y vendor.',
  },
  llm_max_findings: {
    label: 'Hallazgos por persona',
    section: 'presupuesto',
    integer: true,
    help: 'Cuántos hallazgos puede emitir como máximo cada persona en una revisión.',
  },
  llm_budget_tokens_per_pr: {
    label: 'Presupuesto de tokens',
    section: 'presupuesto',
    integer: true,
    help:
      'Tokens que pueden gastar, en total, las personas, el verificador y quien propone el parche. ' +
      'Al llegar al tope, lo que falte queda sin hacer por presupuesto.',
  },
  llm_batch_max_chars: {
    label: 'Tamaño de cada lote',
    section: 'presupuesto',
    integer: true,
    help: 'Caracteres de diff de un lote. Un fichero que no cabe se parte por bloques.',
  },
  llm_batch_retries: {
    label: 'Reintentos de un lote',
    section: 'presupuesto',
    integer: true,
    help:
      'Veces que se repite un lote si el proveedor corta la respuesta, la deja vacía o no devuelve JSON. ' +
      'Agotados, ese lote falla y la revisión sigue.',
  },
  llm_context_max_chars: {
    label: 'Contexto por lote',
    section: 'presupuesto',
    integer: true,
    help:
      'Tamaño máximo del contexto que acompaña a un lote: el fichero completo y los documentos del perfil. ' +
      'El diff no se recorta.',
  },
  verifier_max_findings: {
    label: 'Hallazgos que se verifican',
    section: 'verificador',
    integer: true,
    help: 'Cuántos hallazgos pasan por el verificador, los más graves primero. El resto queda sin verificar.',
  },
  verifier_max_tool_calls: {
    label: 'Consultas por hallazgo',
    section: 'verificador',
    integer: true,
    help: 'Cuántas veces puede consultar herramientas el verificador por cada hallazgo.',
  },
  verifier_max_context_bytes: {
    label: 'Contexto por hallazgo',
    section: 'verificador',
    integer: true,
    help: 'Bytes de contexto que puede pedir el verificador por cada hallazgo.',
  },
  verifier_require_verified_for: {
    label: 'Severidades que exigen verificación',
    section: 'verificador',
    tokens: [
      { value: 'P0', label: 'P0 · bloqueante' },
      { value: 'P1', label: 'P1 · alta' },
      { value: 'P2', label: 'P2 · media' },
      { value: 'P3', label: 'P3 · baja' },
    ],
    help:
      'Qué severidades exigen un veredicto positivo para publicarse. ' +
      'Si el fichero de política ya lo declara, manda ese fichero.',
  },
  review_tools_roles: {
    label: 'Quién puede leer el repositorio',
    section: 'lectura',
    tokens: [
      { value: 'correctness', label: 'Corrección' },
      { value: 'security', label: 'Seguridad' },
      { value: 'arch', label: 'Arquitectura' },
    ],
    help:
      'Qué personas pueden leer ficheros y buscar mientras revisan. ' +
      'Si no hay ninguna, cada lote es una sola llamada, sin herramientas.',
  },
  review_tools_max_turns: {
    label: 'Turnos de lectura',
    section: 'lectura',
    integer: true,
    help: 'Turnos de lectura por lote. No cuenta el turno final, que cierra la respuesta.',
  },
  review_tools_max_calls: {
    label: 'Lecturas por lote',
    section: 'lectura',
    integer: true,
    help: 'Cuántas lecturas o búsquedas se atienden por lote.',
  },
  review_tools_max_bytes: {
    label: 'Volumen de lectura',
    section: 'lectura',
    integer: true,
    help: 'Cuántos bytes de fichero se sirven en un lote. Al llegar al tope, esa revisión no lee más en el lote.',
  },
  review_tools_grep_mode: {
    label: 'Tipo de búsqueda',
    section: 'lectura',
    options: [
      { value: 'literal', label: 'Texto literal' },
      { value: 'regex', label: 'Expresión regular' },
    ],
    help:
      'Cómo se interpreta la búsqueda por defecto. Una expresión pedida de forma explícita ' +
      'se atiende aunque el defecto sea texto literal.',
  },
  review_tools_read_outline: {
    label: 'Esquema del fichero',
    section: 'lectura',
    help:
      'Permite pedir el esquema de un fichero en lugar del texto completo. ' +
      'Apagado, esa petición se sirve completa y se avisa.',
  },
  review_tools_read_state: {
    label: 'Recordar lo ya leído',
    section: 'lectura',
    help: 'Incluye en el encargo la lista de lo que ya se leyó en esta revisión.',
  },
  review_tools_truncation_notice: {
    label: 'Avisar si el fichero se corta',
    section: 'lectura',
    help: 'Si un fichero se corta por tamaño, el aviso dice cuánto ocupa de verdad.',
  },
  review_tools_strict_calls: {
    label: 'El exceso es un error',
    section: 'lectura',
    help: 'Una petición que no se atiende es un error. Apagado, se descarta y se avisa.',
  },
  review_tools_calls_per_turn: {
    label: 'Lecturas por turno',
    section: 'lectura',
    integer: true,
    help: 'Cuántas peticiones se atienden en un mismo turno.',
  },
  review_tools_precache_context: {
    label: 'Precargar el contexto',
    section: 'lectura',
    help: 'Carga el contexto antes del bucle. Apagado, el modelo tiene que leerlo y gasta turnos.',
  },
  review_tools_io_cache: {
    label: 'Reutilizar lecturas',
    section: 'lectura',
    help: 'Reutiliza en la misma revisión una lectura ya hecha. Ahorra accesos al repositorio, no tokens.',
  },
}

export function sectionSpec(id: SectionId): SectionSpec {
  return SECTIONS.find((section) => section.id === id) ?? SECTIONS[SECTIONS.length - 1]!
}

/** `document`: un dial cuyo valor es un objeto (040 D7). Por ahora, solo lectura. */
export type ControlKind = 'bool' | 'number' | 'text' | 'enum' | 'tokens' | 'document'

export interface ParameterRow {
  name: string
  label: string
  help: string
  section: SectionId
  sectionTitle: string
  kind: ControlKind
  options?: readonly Choice[]
  tokens?: readonly Choice[]
  bounds?: Bounds
  canDisable: boolean
  integer: boolean
  engine?: 'llm' | 'claude'
  dynamic: boolean
}

const UNKNOWN_HELP =
  'Esta versión no explica este parámetro. Sigue en el formulario para poder publicarlo.'

export function rowsFrom(initial: Readonly<Record<string, unknown>>): ParameterRow[] {
  return Object.keys(initial).map((name) => {
    const spec = PARAMETERS[name]
    const section = spec?.section ?? 'otros'
    const initialValue = initial[name]
    const kind = controlKind(initialValue, spec)
    return {
      name,
      label: spec?.label ?? name,
      help: spec?.help ?? UNKNOWN_HELP,
      section,
      sectionTitle: sectionSpec(section).title,
      kind,
      options: spec?.options,
      tokens: spec?.tokens,
      bounds: spec?.bounds,
      canDisable: spec?.canDisable === true,
      integer: spec?.integer === true || (kind === 'number' && spec?.bounds === undefined),
      engine: spec?.engine,
      dynamic: spec?.dynamic === true,
    }
  })
}

function controlKind(initial: unknown, spec: ParameterSpec | undefined): ControlKind {
  if (initial !== null && typeof initial === 'object') return 'document'
  if (spec?.tokens !== undefined) return 'tokens'
  if (spec?.options !== undefined || spec?.dynamic === true) return 'enum'
  if (typeof initial === 'boolean') return 'bool'
  if (typeof initial === 'number') return 'number'
  return 'text'
}

/** El motor elegido en el borrador. Sin valor, se asume personas. */
export function selectedEngine(values: Readonly<Record<string, string | boolean>>): 'llm' | 'claude' {
  return values.review_engine === 'claude' ? 'claude' : 'llm'
}

export function belongsToEngine(row: ParameterRow, engine: 'llm' | 'claude'): boolean {
  return row.engine === undefined || row.engine === engine
}
