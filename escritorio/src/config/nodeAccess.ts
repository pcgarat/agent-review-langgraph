import { NODE_SPECS, type NodeId } from '@/config/nodes'

/** Lectura del bucle LLM. `read_diff` se añade solo si el cupo por lote es mayor que 0. */
const READ_TOOLS = ['read_file', 'grep', 'list_dir'] as const

/** `--allowedTools` del CLI. La red y la escritura las cierra el runner, no esta lista. */
const CLAUDE_TOOLS = ['Read', 'Grep', 'Glob', 'Bash'] as const

const PERSONA_IDS: readonly string[] = NODE_SPECS.filter(
  (spec) => spec.node === 'reviewer' && spec.engine === 'llm',
).map((spec) => spec.id)

export interface PersonaTools {
  id: string
  title: string
  tools: readonly string[]
}

export interface NodeAccess {
  /** Falso si la review ya arrancó y no hay documento de arranque: no se rellena con lo publicado ahora. */
  known: boolean
  tools: readonly string[]
  /** Relleno solo cuando las personas del revisor no comparten la misma lista. */
  byPersona: readonly PersonaTools[]
  sandbox: 'si' | 'no' | 'desconocido'
  /** Frase corta cuando hay sandbox, para no mezclar el del runner con el del parche. */
  sandboxNote?: string
}

const NONE: NodeAccess = { known: true, tools: [], byPersona: [], sandbox: 'no' }

const UNKNOWN: NodeAccess = {
  known: false,
  tools: [],
  byPersona: [],
  sandbox: 'desconocido',
}

export interface GraphAccessInput {
  nodeId: string
  engine: 'llm' | 'claude'
  /** null: la ejecución ya empezó y no quedó el documento de arranque. */
  dials: Readonly<Record<string, unknown>> | null
  /** Personas que el grafo ya resolvió para el revisor. */
  personas?: readonly string[]
  /** Modelos fijados en la review. Mandan sobre el dial del modelo. */
  models?: Readonly<Record<string, string | null | undefined>> | null
}

/**
 * Acceso de un nodo del grafo en una ejecución.
 * El sandbox es el de ejecución: el runner de Claude, o la comprobación del parche.
 * El workspace de lectura no cuenta: el modelo no ejecuta ahí.
 */
export function graphNodeAccess(input: GraphAccessInput): NodeAccess {
  if (input.engine === 'claude') {
    return input.nodeId === 'reviewer' ? claudeAccess() : NONE
  }
  if (PERSONA_IDS.includes(input.nodeId)) {
    if (input.dials == null) return UNKNOWN
    return reviewerAccess(input.dials, [input.nodeId], input.models)
  }
  if (input.nodeId !== 'reviewer' && input.nodeId !== 'verify' && input.nodeId !== 'fix_dispatch') {
    return NONE
  }
  if (input.dials == null) return UNKNOWN
  if (input.nodeId === 'verify') return verifyAccess(input.dials, input.models)
  if (input.nodeId === 'fix_dispatch') return fixAccess(input.dials, input.models)
  return reviewerAccess(input.dials, input.personas, input.models)
}

/**
 * Acceso que la ficha de configuración enseña para un rol.
 * Es el cableado de los diales, no una ejecución: el modelo vacío no lo apaga.
 * `llm_reviewer_enabled` en falso sí: sin él esas llamadas no se montan.
 */
export function roleAccess(id: NodeId, dials: Readonly<Record<string, unknown>>): NodeAccess {
  if (id === 'cli') return claudeAccess()
  if (dials.llm_reviewer_enabled === false) return NONE
  if (id === 'verifier') {
    return { known: true, tools: [...READ_TOOLS], byPersona: [], sandbox: 'no' }
  }
  if (id === 'fixer') return fixerGrant(dials)
  if (!rolesOf(dials).includes(id)) return NONE
  return { known: true, tools: readTools(dials), byPersona: [], sandbox: 'no' }
}

function claudeAccess(): NodeAccess {
  return {
    known: true,
    tools: [...CLAUDE_TOOLS],
    byPersona: [],
    sandbox: 'si',
    sandboxNote: 'Corre dentro del sandbox del runner.',
  }
}

function fixerGrant(dials: Readonly<Record<string, unknown>>): NodeAccess {
  if (!flag(dials.sandbox_enabled)) return NONE
  return {
    known: true,
    tools: [],
    byPersona: [],
    sandbox: 'si',
    sandboxNote: 'El parche se comprueba ahí.',
  }
}

function verifyAccess(
  dials: Readonly<Record<string, unknown>>,
  models: GraphAccessInput['models'],
): NodeAccess {
  const runs = runsRole('verifier', 'llm_model_verifier', dials, models)
  if (runs === null) return { ...UNKNOWN, sandbox: 'no' }
  if (!runs) return NONE
  return { known: true, tools: [...READ_TOOLS], byPersona: [], sandbox: 'no' }
}

function fixAccess(
  dials: Readonly<Record<string, unknown>>,
  models: GraphAccessInput['models'],
): NodeAccess {
  const runs = runsRole('fixer', 'llm_model_fixer', dials, models)
  if (!flag(dials.sandbox_enabled)) return NONE
  if (runs === null) return { ...UNKNOWN, tools: [] }
  if (!runs) return NONE
  return fixerGrant(dials)
}

function reviewerAccess(
  dials: Readonly<Record<string, unknown>>,
  personas: readonly string[] | undefined,
  models: GraphAccessInput['models'],
): NodeAccess {
  const roles = rolesOf(dials)
  const tools = readTools(dials)
  const names = personas ?? inferredPersonas(dials, models)
  if (names == null) {
    if (roles.length === 0 || dials.llm_reviewer_enabled === false) return NONE
    return { known: true, tools, byPersona: [], sandbox: 'no' }
  }
  if (names.length === 0 || dials.llm_reviewer_enabled === false) return NONE
  const byPersona = names.map((id) => ({
    id,
    title: titleOf(id),
    tools: roles.includes(id) && personaRuns(id, dials, models) ? tools : [],
  }))
  const distinct = new Set(byPersona.map((item) => item.tools.join('\0')))
  if (distinct.size <= 1) {
    return { known: true, tools: byPersona[0]?.tools ?? [], byPersona: [], sandbox: 'no' }
  }
  return { known: true, tools: [], byPersona, sandbox: 'no' }
}

/** null: el documento no dice qué personas había. */
function inferredPersonas(
  dials: Readonly<Record<string, unknown>>,
  models: GraphAccessInput['models'],
): string[] | null {
  if (models != null) return PERSONA_IDS.filter((id) => modelBound(models[id]))
  const keys = PERSONA_IDS.map((id) => `llm_model_${id}`)
  if (!keys.some((key) => key in dials)) return null
  return PERSONA_IDS.filter((id) => dialOn(dials, `llm_model_${id}`) === true)
}

function personaRuns(
  id: string,
  dials: Readonly<Record<string, unknown>>,
  models: GraphAccessInput['models'],
): boolean {
  if (models != null) return modelBound(models[id])
  const dial = dialOn(dials, `llm_model_${id}`)
  if (dial === null) return true
  return dial
}

/**
 * true corre, false no, null si el documento no trae el modelo ni la review lo fijó.
 * Un interruptor ausente no apaga: un arranque parcial solo trae los diales del bucle.
 */
function runsRole(
  role: string,
  dialKey: string,
  dials: Readonly<Record<string, unknown>>,
  models: GraphAccessInput['models'],
): boolean | null {
  if (models != null) return modelBound(models[role])
  if (dials.llm_reviewer_enabled === false) return false
  return dialOn(dials, dialKey)
}

function readTools(dials: Readonly<Record<string, unknown>>): string[] {
  const tools: string[] = [...READ_TOOLS]
  const pages = asNumber(dials.review_tools_diff_pages_per_batch)
  if (pages !== null && pages > 0) tools.push('read_diff')
  return tools
}

function rolesOf(dials: Readonly<Record<string, unknown>>): string[] {
  const raw = dials.review_tools_roles
  if (typeof raw === 'string') {
    return raw
      .split(',')
      .map((item) => item.trim())
      .filter((item) => item !== '')
  }
  if (!Array.isArray(raw)) return []
  return raw
    .filter((item): item is string => typeof item === 'string')
    .map((item) => item.trim())
    .filter((item) => item !== '')
}

function dialOn(dials: Readonly<Record<string, unknown>>, key: string): boolean | null {
  if (!(key in dials)) return null
  return modelBound(dials[key])
}

function modelBound(value: unknown): boolean {
  return typeof value === 'string' && value.trim() !== '' && value.trim() !== 'off'
}

function flag(value: unknown): boolean {
  return value === true || value === 'true'
}

function titleOf(id: string): string {
  return NODE_SPECS.find((spec) => spec.id === id)?.title ?? id
}

function asNumber(value: unknown): number | null {
  if (typeof value === 'number' && Number.isFinite(value)) return value
  if (typeof value === 'string' && value.trim() !== '') {
    const parsed = Number(value)
    if (Number.isFinite(parsed)) return parsed
  }
  return null
}
