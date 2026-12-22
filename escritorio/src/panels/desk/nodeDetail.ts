import { graphNodeAccess, type NodeAccess } from '@/config/nodeAccess'
import { projectGraph } from '@/graph/project'
import type { Engine, GraphTrace, Phase, ProjectedNode } from '@/graph/types'
import type { PersonaSlice, ReviewSessionDetail, ReviewSessionNode } from '@/panels/desk/reviewSession'

const NUMBER = new Intl.NumberFormat('es-ES')

const READING_LIMITS: readonly { key: string; label: string }[] = [
  { key: 'review_tools_max_turns', label: 'Turnos de lectura' },
  { key: 'review_tools_max_calls', label: 'Lecturas por lote' },
  { key: 'review_tools_max_bytes', label: 'Volumen de lectura' },
  { key: 'review_tools_calls_per_turn', label: 'Lecturas por turno' },
]

const NO_ACCESS: NodeAccess = { known: true, tools: [], byPersona: [], sandbox: 'no' }

export interface NodeDetailInput {
  nodeId: string
  detail: ReviewSessionDetail | null
  /** Configuración publicada. Si hay `launch`, manda ese documento. */
  published: Readonly<Record<string, unknown>> | null
  /** Nombres que el grafo ya resolvió para el revisor. */
  personas?: readonly string[]
}

export interface DiscardLine {
  key: string
  text: string
}

export interface ReadingLimit {
  label: string
  value: string
}

export type NodeDetail =
  | { kind: 'empty' }
  | { kind: 'missing'; title: string }
  | { kind: 'skipped'; title: string; phase: Phase; access: NodeAccess }
  | {
      kind: 'done'
      title: string
      phase: Phase
      personas: readonly string[]
      access: NodeAccess
      cifras: string
      discarded: readonly DiscardLine[]
      lecturas: string
      gasto: string
      output: string
      ajuste: readonly string[]
    }
  | {
      kind: 'plan'
      title: string
      phase: Phase
      personas: readonly string[]
      access: NodeAccess
      reads: false
      /** El arranque ya ocurrió y no hay documento: no se rellena con lo publicado. */
      unavailable?: boolean
    }
  | {
      kind: 'plan'
      title: string
      phase: Phase
      personas: readonly string[]
      access: NodeAccess
      reads: true
      tools: readonly string[]
      limits: readonly ReadingLimit[]
    }

/**
 * Hecho: acceso de aquella ejecución, cifras, lecturas y gasto.
 * Pendiente: el acceso que tendrá, y los topes si el revisor lee.
 * Sin documento de arranque no se rellena con lo publicado ahora.
 */
export function nodeDetail(input: NodeDetailInput): NodeDetail {
  const detail = input.detail
  if (detail == null) return { kind: 'empty' }

  const engine = detail.engine === 'claude' ? 'claude' : 'llm'
  const projected = projectGraph(engine, graphTrace(detail), input.personas ?? [])
  const node = projected.nodes.find((item) => item.id === input.nodeId)
  if (node === undefined) return { kind: 'missing', title: input.nodeId }
  if (node.phase === 'saltado' || node.phase === 'apagado') {
    return { kind: 'skipped', title: node.label, phase: node.phase, access: NO_ACCESS }
  }
  const dials = dialsOf(detail, input.published)
  if (node.phase === 'hecho') {
    const ran = node.kind === 'persona' ? sliceNode(personaSlice(detail, node.id)) : lastNode(detail, node.id)
    return doneOf(node, ran, accessFor(node, engine, input, dials))
  }
  return planOf(node, engine, dials, input)
}

function personaSlice(detail: ReviewSessionDetail, id: string): PersonaSlice | null {
  return detail.trace?.reviewers?.find((item) => item.name === id) ?? null
}

function sliceNode(slice: PersonaSlice | null): ReviewSessionNode | null {
  if (slice == null) return null
  return {
    name: slice.name,
    summary: slice.summary,
    readings: slice.readings,
    tokens: slice.tokens,
    cached_tokens: slice.cached_tokens,
    stream_cuts: slice.stream_cuts,
    output: slice.output,
  }
}

function doneOf(node: ProjectedNode, ran: ReviewSessionNode | null, access: NodeAccess): NodeDetail {
  return {
    kind: 'done',
    title: node.label,
    phase: node.phase,
    personas: [],
    access,
    cifras: cifrasOf(node.kind === 'persona' ? 'reviewer' : node.id, ran?.summary),
    discarded: discardedOf(ran),
    lecturas: lecturasText(collectReadings(ran)),
    gasto: gastoText(collectSpend(ran)),
    output: typeof ran?.output === 'string' ? ran.output : '',
    ajuste: ajusteOf(ran),
  }
}

function ajusteOf(ran: ReviewSessionNode | null): string[] {
  if (ran == null) return []
  const lines: string[] = []
  if (typeof ran.cached_tokens === 'number') {
    lines.push(`Caché ${NUMBER.format(ran.cached_tokens)} tokens`)
  } else if ((ran.tokens ?? 0) > 0) {
    lines.push('Caché no medida')
  }
  const cuts = ran.stream_cuts ?? 0
  if (cuts > 0) {
    lines.push(`${NUMBER.format(cuts)} ${cuts === 1 ? 'corte de stream' : 'cortes de stream'}`)
  }
  return lines
}

function planOf(
  node: ProjectedNode,
  engine: Engine,
  dials: Readonly<Record<string, unknown>> | null,
  input: NodeDetailInput,
): NodeDetail {
  const access = accessFor(node, engine, input, dials)
  const base = {
    kind: 'plan' as const,
    title: node.label,
    phase: node.phase,
    personas: [],
    access,
  }
  if (!access.known) return { ...base, reads: false as const, unavailable: true }
  const any = access.tools.length > 0 || access.byPersona.some((item) => item.tools.length > 0)
  if ((node.id === 'reviewer' || node.kind === 'persona') && engine === 'llm' && any) {
    return { ...base, reads: true as const, tools: access.tools, limits: limitsOf(dials ?? {}) }
  }
  return { ...base, reads: false as const }
}

function accessFor(
  node: ProjectedNode,
  engine: Engine,
  input: NodeDetailInput,
  dials: Readonly<Record<string, unknown>> | null,
): NodeAccess {
  const detail = input.detail
  return graphNodeAccess({
    nodeId: node.id,
    engine,
    dials,
    personas: node.kind === 'persona' ? [node.id] : input.personas,
    models: detail?.models ?? null,
  })
}

function graphTrace(detail: ReviewSessionDetail): GraphTrace | null {
  const trace = detail.trace
  if (trace == null) return null
  const state = trace.state
  if (state !== 'completed' && state !== 'paused' && state !== 'in_progress') return null
  return {
    state,
    nodes: (trace.nodes ?? []).map((node) => ({ name: node.name })),
    next: trace.next ?? [],
    running: (detail.running ?? []).map((item) => item.node),
    reviewers: trace.reviewers,
  }
}

function lastNode(detail: ReviewSessionDetail, nodeId: string): ReviewSessionNode | null {
  let found: ReviewSessionNode | null = null
  for (const node of detail.trace?.nodes ?? []) {
    if (node.name === nodeId) found = node
  }
  return found
}

function dialsOf(
  detail: ReviewSessionDetail,
  published: Readonly<Record<string, unknown>> | null,
): Readonly<Record<string, unknown>> | null {
  const overrides = detail.launch?.overrides
  if (overrides != null) return overrides
  if (alreadyStarted(detail)) return null
  return published
}

function alreadyStarted(detail: ReviewSessionDetail): boolean {
  const state = detail.trace?.state
  if (state === 'in_progress' || state === 'paused' || state === 'completed') return true
  return (detail.dial_segments?.length ?? 0) > 0
}

function limitsOf(dials: Readonly<Record<string, unknown>>): ReadingLimit[] {
  const limits: ReadingLimit[] = []
  for (const spec of READING_LIMITS) {
    const value = asNumber(dials[spec.key])
    if (value === null) continue
    limits.push({ label: spec.label, value: NUMBER.format(value) })
  }
  return limits
}

/** Cifras del paso, con el mismo texto que la ficha de la SPA. */
function cifrasOf(name: string, summary: Readonly<Record<string, number>> | null | undefined): string {
  if (summary == null) return 'Sin cifras de este paso.'
  const caption = summaryCaption(name, summary)
  const capped = summary.capped ?? 0
  const cap =
    capped > 0
      ? count(capped, 'llamada recortada por el techo de salida', 'llamadas recortadas por el techo de salida')
      : null
  if (caption !== null) return cap === null ? caption : `${caption} · ${cap}`
  const parts = Object.entries(summary)
    .filter(([key]) => key !== 'capped')
    .map(([key, value]) => `${key}: ${NUMBER.format(value)}`)
  if (cap !== null) parts.push(cap)
  return parts.length > 0 ? parts.join(' · ') : 'Sin cifras de este paso.'
}

function summaryCaption(name: string, summary: Readonly<Record<string, number>>): string | null {
  const n = (key: string) => summary[key] ?? 0
  switch (name) {
    case 'scope': {
      const parts = [`${count(n('files'), 'fichero', 'ficheros')} en el diff`]
      if (n('ignored') > 0) parts.push(count(n('ignored'), 'ignorado', 'ignorados'))
      return parts.join(' · ')
    }
    case 'reviewer': {
      if (!('returned' in summary)) return null
      if (n('returned') === 0) return 'La skill no devolvió hallazgos'
      const parts = [`La skill devolvió ${NUMBER.format(n('returned'))}`]
      if (n('contract') > 0) parts.push(`${count(n('contract'), 'descartado', 'descartados')} por contrato`)
      if (n('l0') > 0) parts.push(`${count(n('l0'), 'descartado', 'descartados')} por L0`)
      if (n('kept') > 0) parts.push(`${NUMBER.format(n('kept'))} ${n('kept') === 1 ? 'entra' : 'entran'}`)
      return parts.join(' · ')
    }
    case 'merge': {
      const parts = [`${NUMBER.format(n('after'))} tras juntar`]
      const duplicates = n('before') - n('after')
      if (duplicates > 0) parts.push(count(duplicates, 'duplicado', 'duplicados'))
      return parts.join(' · ')
    }
    case 'stamp':
      return `${NUMBER.format(n('publish'))} para publicar`
    case 'publish': {
      if (n('published') === 0) return 'No se escribió en el PR'
      const parts = ['Comentario en el PR']
      if (n('inline') > 0) parts.push(`${NUMBER.format(n('inline'))} en línea`)
      // 076: un inline que el VCS rechazó va al resumen; la ficha lo cuenta.
      if (n('failed') > 0) parts.push(`${NUMBER.format(n('failed'))} rechazados por el VCS`)
      return parts.join(' · ')
    }
    default:
      return null
  }
}

function discardedOf(node: ReviewSessionNode | null): DiscardLine[] {
  const lines: DiscardLine[] = []
  for (const [index, item] of (node?.discarded ?? []).entries()) {
    const stage = item.stage === 'l0' ? 'L0' : item.stage === 'contract' ? 'contrato' : (item.stage ?? '')
    const title = item.title?.trim() || 'Sin título'
    const id = typeof item.id === 'string' && item.id !== '' ? `#${item.id} · ` : ''
    const reason = item.reason?.trim() ?? ''
    const head = `${id}${title}`
    const tail = stage !== '' && reason !== '' ? `${stage}: ${reason}` : reason || stage
    lines.push({
      key: `${item.stage ?? 'x'}-${item.id ?? index}`,
      text: tail === '' ? head : `${head} — ${tail}`,
    })
  }
  return lines
}

interface ReadingTotals {
  turns: number
  calls: number
  bytes: number
  files: string[]
}

function lecturasText(reading: ReadingTotals | null): string {
  if (reading === null) return 'La traza no trae lecturas.'
  const parts = [
    count(reading.turns, 'turno', 'turnos'),
    count(reading.calls, 'lectura', 'lecturas'),
    `${NUMBER.format(reading.bytes)} bytes`,
  ]
  if (reading.files.length > 0) parts.push(reading.files.join(', '))
  return parts.join(' · ')
}

function collectReadings(node: ReviewSessionNode | null): ReadingTotals | null {
  if (node == null) return null
  const source = node.readings != null ? node.readings : node.tool_usage
  const items = readingItems(source)
  if (items.length === 0) return null
  const files: string[] = []
  let turns = 0
  let calls = 0
  let bytes = 0
  for (const item of items) {
    turns += asNumber(item.turns) ?? 0
    calls += asNumber(item.tool_calls) ?? 0
    bytes += asNumber(item.bytes_served) ?? 0
    pushFiles(files, item.files_read)
  }
  return { turns, calls, bytes, files }
}

function readingItems(value: unknown): Record<string, unknown>[] {
  if (isReading(value)) return [value]
  if (value == null || typeof value !== 'object' || Array.isArray(value)) return []
  return Object.values(value).filter(isReading)
}

function isReading(value: unknown): value is Record<string, unknown> {
  if (value == null || typeof value !== 'object' || Array.isArray(value)) return false
  return 'turns' in value || 'tool_calls' in value || 'bytes_served' in value || 'files_read' in value
}

function pushFiles(target: string[], files: unknown): void {
  if (!Array.isArray(files)) return
  for (const file of files) {
    if (typeof file === 'string' && file !== '' && !target.includes(file)) target.push(file)
  }
}

function gastoText(spend: { tokens: number; limit: number | null } | null): string {
  if (spend === null) return 'La traza no trae el gasto.'
  const noun = spend.tokens === 1 ? 'token' : 'tokens'
  const spent = `${NUMBER.format(spend.tokens)} ${noun}`
  if (spend.limit === null) return spent
  return `${spent} de ${NUMBER.format(spend.limit)}`
}

function collectSpend(node: ReviewSessionNode | null): { tokens: number; limit: number | null } | null {
  if (node == null) return null
  if (typeof node.tokens === 'number' && Number.isFinite(node.tokens)) {
    return { tokens: node.tokens, limit: null }
  }
  const spend = node.spend
  if (spend != null && typeof spend === 'object' && !Array.isArray(spend)) {
    const record = spend as Record<string, unknown>
    const tokens = asNumber(record.tokens)
    if (tokens !== null) return { tokens, limit: asNumber(record.limit) }
  }
  const spent = node.tokens_spent
  if (typeof spent === 'number' && Number.isFinite(spent)) return { tokens: spent, limit: null }
  if (spent != null && typeof spent === 'object' && !Array.isArray(spent)) {
    let tokens = 0
    let any = false
    for (const value of Object.values(spent as Record<string, unknown>)) {
      const parsed = asNumber(value)
      if (parsed === null) continue
      tokens += parsed
      any = true
    }
    if (any) return { tokens, limit: null }
  }
  return null
}

function asNumber(value: unknown): number | null {
  if (typeof value === 'number' && Number.isFinite(value)) return value
  if (typeof value === 'string' && value.trim() !== '') {
    const parsed = Number(value)
    if (Number.isFinite(parsed)) return parsed
  }
  return null
}

function count(n: number, one: string, many: string): string {
  return `${NUMBER.format(n)} ${n === 1 ? one : many}`
}
