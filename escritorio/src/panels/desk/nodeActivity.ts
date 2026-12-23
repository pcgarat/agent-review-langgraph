import { PERSONA_LABELS } from '@/graph/maps'
import { durationText, reasoningNode, whenText } from '@/panels/desk/nodeLog'
import type { PersonaSlice, ReviewSessionDetail, ReviewSessionNode } from '@/panels/desk/reviewSession'

const NUMBER = new Intl.NumberFormat('es-ES')

export type ActivityTone =
  | 'invoke'
  | 'system'
  | 'guide'
  | 'lens'
  | 'persona'
  | 'instructions'
  | 'steps'
  | 'reasoning'
  | 'output'

export interface ReasoningSlice {
  role: string
  node: string
  batch: number
  total: number
  files: string[]
  text: string
  at: string | null
  footer: string | null
  failed: boolean
  /** `reasoning_tokens` del `end` del lote. `undefined`: el lote no cerró. */
  reasoningTokens?: number
}

export interface LogSection {
  id: string
  tone: ActivityTone
  /** Matiz junto a la etiqueta: «visita 2», «lote 1/3». */
  detail: string
  at: string | null
  atLabel: string
  body: string
  failed: boolean
}

export interface NodeActivity {
  /** Frase visible sin abrir ninguna sección. */
  status: string
  sections: readonly LogSection[]
}

const TONE_LABEL: Record<ActivityTone, string> = {
  invoke: 'Invocación',
  system: 'Sistema',
  guide: 'Guía',
  lens: 'Lente',
  persona: 'Instrucciones de la persona',
  instructions: 'Instrucciones',
  steps: 'Pasos',
  reasoning: 'Razonamiento',
  output: 'Salida',
}

export function toneLabel(tone: ActivityTone): string {
  return TONE_LABEL[tone]
}

/**
 * El id de Redis es `<milisegundos>-<secuencia>`. Un id de prueba corto no es una hora.
 */
export function timeOfStreamId(id: string): string | null {
  const head = Number(id.split('-')[0])
  if (!Number.isFinite(head) || head < 1_000_000_000_000) return null
  return new Date(head).toISOString()
}

export function nodeActivity(
  nodeId: string,
  detail: ReviewSessionDetail | null,
  reasoning: readonly ReasoningSlice[] = [],
  now = Date.now(),
  reasoningChannel = true,
  reasoningDone = false,
): NodeActivity {
  if (detail == null) {
    return { status: 'Sin el detalle de la review.', sections: [] }
  }
  const engine = detail.engine === 'claude' ? 'claude' : 'llm'
  // Un nombre que ya es un nodo del recorrido (seams) no es una persona: su
  // pestaña es la del nodo, con lo que separó su tarea (075 D11).
  const isNode = (detail.trace?.nodes ?? []).some((node) => node.name === nodeId)
  const persona = isNode ? null : (detail.trace?.reviewers?.find((item) => item.name === nodeId) ?? null)
  const visits = persona === null ? graphVisits(detail, nodeId) : personaVisits(detail, nodeId, persona)
  const ownReasoning = reasoning.filter((slice) => slice.node === nodeId || slice.role === nodeId)
  if (visits.length === 0) {
    return {
      status: persona?.executed === false ? 'No se ejecutó.' : 'Aún no se ha invocado.',
      sections: [],
    }
  }
  const many = visits.length > 1
  const sections: LogSection[] = []
  const outputs: LogSection[] = []
  visits.forEach((visit, index) => {
    const prefix = many ? `visita ${index + 1}` : ''
    sections.push(invocation(nodeId, engine, visit, prefix, now))
    sections.push(...receivedTexts(nodeId, engine, detail, prefix))
    sections.push(stepsSection(nodeId, visit, prefix))
    outputs.push(
      section({
        id: `output-${prefix || '1'}`,
        tone: 'output',
        detail: prefix,
        at: visit.live ? null : visit.closedAt,
        body: outputBody(visit),
      }),
    )
  })
  for (const slice of ownReasoning) {
    sections.push(reasoningSection(slice, nodeId))
  }
  if (showsReasoning(nodeId, engine) && ownReasoning.length === 0) {
    sections.push(
      section({
        id: 'reasoning-empty',
        tone: 'reasoning',
        detail: '',
        at: null,
        body: emptyReasoning(reasoningChannel, reasoningDone),
      }),
    )
  }
  sections.push(...outputs)
  return { status: statusOf(visits, now), sections }
}

interface Visit {
  enteredAt: string | null
  closedAt: string | null
  live: boolean
  waited: boolean
  summary: Readonly<Record<string, number>> | null
  output: string
  truncated: number | null
  /** Lo que solo tiene una persona: la puerta, el tope y sus notas. */
  persona: PersonaSlice | null
  readings: unknown
  tokens: number | null
  cachedTokens: number | null
  streamCuts: number
  discarded: ReviewSessionNode['discarded']
}

function graphVisits(detail: ReviewSessionDetail, nodeId: string): Visit[] {
  const running = (detail.running ?? []).find((item) => item.node === nodeId)
  const allowLive = detail.trace?.state === 'in_progress' || running !== undefined
  const matched = (detail.trace?.nodes ?? []).filter((node) => node.name === nodeId)
  const visits = matched.map((node, index) => visitFromNode(node, allowLive && index === matched.length - 1))
  if (running !== undefined && (visits.length === 0 || !visits[visits.length - 1]?.live)) {
    visits.push(emptyVisit(running.started_at ?? null, true))
  }
  return visits
}

function personaVisits(detail: ReviewSessionDetail, nodeId: string, persona: PersonaSlice): Visit[] {
  if (persona.executed === false) return []
  const parent = lastNamed(detail, 'reviewer')
  const reviewerRuns = (detail.running ?? []).some((item) => item.node === 'reviewer' || item.node === nodeId)
  const evidence =
    persona.executed === true || (persona.output ?? '').trim() !== '' || (persona.tokens ?? 0) > 0
  const live = !evidence && (detail.trace?.state === 'in_progress' || reviewerRuns)
  if (!evidence && !live) return []
  const enteredAt = parent?.entered_at ?? null
  return [
    {
      enteredAt,
      closedAt: live ? null : (branchClose(enteredAt, persona.duration_s) ?? parent?.closed_at ?? null),
      live,
      waited: false,
      summary: persona.summary ?? null,
      output: persona.output ?? '',
      truncated: null,
      persona,
      readings: persona.readings,
      tokens: typeof persona.tokens === 'number' ? persona.tokens : null,
      cachedTokens: persona.cached_tokens ?? null,
      streamCuts: persona.stream_cuts ?? 0,
      discarded: [],
    },
  ]
}

function visitFromNode(node: ReviewSessionNode, allowLive: boolean): Visit {
  const entered = node.entered_at ?? null
  const closed = node.closed_at ?? null
  // Sin cierre, el paso no terminó. Solo cuenta como «en curso» si la review sigue
  // o el worker lo marca; si no, está en pausa o falló.
  const live = allowLive && millis(entered) !== null && millis(closed) === null
  return {
    enteredAt: entered,
    closedAt: closed,
    live,
    waited: node.waited === true,
    summary: node.summary ?? null,
    output: node.output ?? '',
    truncated: typeof node.output_truncated === 'number' ? node.output_truncated : null,
    persona: null,
    readings: node.readings ?? node.tool_usage,
    tokens: typeof node.tokens === 'number' ? node.tokens : null,
    cachedTokens: node.cached_tokens ?? null,
    streamCuts: node.stream_cuts ?? 0,
    discarded: node.discarded,
  }
}

function emptyVisit(enteredAt: string | null, live: boolean): Visit {
  return {
    enteredAt,
    closedAt: null,
    live,
    waited: false,
    summary: null,
    output: '',
    truncated: null,
    persona: null,
    readings: null,
    tokens: null,
    cachedTokens: null,
    streamCuts: 0,
    discarded: [],
  }
}

/** Cierre de una rama: el fan-out más lo que tardó (075 D6). Sin dato, `null`. */
function branchClose(entered: string | null, seconds: number | null | undefined): string | null {
  const start = millis(entered)
  if (start === null || typeof seconds !== 'number') return null
  return new Date(start + seconds * 1000).toISOString()
}

function lastNamed(detail: ReviewSessionDetail, name: string): ReviewSessionNode | null {
  let found: ReviewSessionNode | null = null
  for (const node of detail.trace?.nodes ?? []) {
    if (node.name === name) found = node
  }
  return found
}

function invocation(
  nodeId: string,
  engine: 'llm' | 'claude',
  visit: Visit,
  detail: string,
  now: number,
): LogSection {
  const lines = [clockText(visit, now)]
  if (promptRole(nodeId, engine) !== null) {
    lines.push('El diff del lote no se guarda en el recorrido.')
  }
  return section({
    id: `invoke-${detail || '1'}`,
    tone: 'invoke',
    detail,
    at: visit.enteredAt,
    body: lines.join('\n'),
  })
}

function receivedTexts(
  nodeId: string,
  engine: 'llm' | 'claude',
  detail: ReviewSessionDetail,
  prefix: string,
): LogSection[] {
  const role = promptRole(nodeId, engine)
  if (role === null) return []
  const known = hasPromptDocument(detail)
  const texts = known ? textsOf(detail, role) : []
  if (texts.length === 0) {
    return [
      section({
        id: `texts-${prefix || '1'}`,
        tone: 'instructions',
        detail: prefix,
        at: null,
        body: known
          ? 'La foto del arranque no trae texto para este rol.'
          : 'No hay foto del arranque: no quedó la guía ni las instrucciones de esta ejecución.',
      }),
    ]
  }
  return texts.map((item, index) =>
    section({
      id: `${item.tone}-${index}-${prefix || '1'}`,
      tone: item.tone,
      detail: prefix,
      at: null,
      body: item.text,
    }),
  )
}

interface RoleText {
  tone: ActivityTone
  text: string
}

const TEXT_FIELDS: readonly { key: string; tone: ActivityTone }[] = [
  { key: 'system', tone: 'system' },
  { key: 'guide', tone: 'guide' },
  { key: 'lens', tone: 'lens' },
  { key: 'persona', tone: 'persona' },
  { key: 'instructions', tone: 'instructions' },
]

function textsOf(detail: ReviewSessionDetail, role: string): RoleText[] {
  const body = promptBody(detail, role)
  if (body === null) return []
  const texts: RoleText[] = []
  for (const field of TEXT_FIELDS) {
    const value = body[field.key]
    if (typeof value === 'string' && value.trim() !== '') {
      texts.push({ tone: field.tone, text: value.trim() })
    }
  }
  return texts
}

function hasPromptDocument(detail: ReviewSessionDetail): boolean {
  return promptDocument(detail) !== null
}

function promptBody(detail: ReviewSessionDetail, role: string): Record<string, unknown> | null {
  const document = promptDocument(detail)
  if (document === null) return null
  const body = document[role]
  if (body === null || typeof body !== 'object' || Array.isArray(body)) return null
  return body as Record<string, unknown>
}

function promptDocument(detail: ReviewSessionDetail): Record<string, unknown> | null {
  const raw = detail.launch?.overrides?.node_prompts
  let value: unknown = raw
  if (typeof raw === 'string' && raw.trim() !== '') {
    try {
      value = JSON.parse(raw) as unknown
    } catch {
      return null
    }
  }
  if (value === null || typeof value !== 'object' || Array.isArray(value)) return null
  return value as Record<string, unknown>
}

/** Rol cuyos textos viajan al modelo. `null`: este nodo no recibe un prompt. */
export function promptRole(nodeId: string, engine: 'llm' | 'claude'): string | null {
  if (nodeId === 'verify') return 'verifier'
  if (nodeId === 'fix_dispatch') return 'fixer'
  if (nodeId === 'reviewer') return engine === 'claude' ? 'cli' : null
  if (engine === 'llm' && nodeId in PERSONA_LABELS) return nodeId
  return null
}

function showsReasoning(nodeId: string, engine: 'llm' | 'claude'): boolean {
  if (promptRole(nodeId, engine) !== null) return true
  return nodeId === 'reviewer'
}

function stepsSection(nodeId: string, visit: Visit, detail: string): LogSection {
  const lines: string[] = []
  const caption = summaryCaption(nodeId in PERSONA_LABELS ? 'reviewer' : nodeId, visit.summary)
  if (caption !== '') lines.push(caption)
  const readings = readingsText(visit.readings)
  if (readings !== '') lines.push(readings)
  for (const line of discardLines(visit.discarded)) lines.push(line)
  for (const line of personaLines(visit.persona)) lines.push(line)
  if (visit.tokens !== null) {
    lines.push(`${NUMBER.format(visit.tokens)} ${visit.tokens === 1 ? 'token' : 'tokens'}`)
  }
  if (visit.cachedTokens !== null) lines.push(`Caché ${NUMBER.format(visit.cachedTokens)} tokens`)
  if (visit.streamCuts > 0) {
    lines.push(
      `${NUMBER.format(visit.streamCuts)} ${visit.streamCuts === 1 ? 'corte de stream' : 'cortes de stream'}`,
    )
  }
  return section({
    id: `steps-${detail || '1'}`,
    tone: 'steps',
    detail,
    at: visit.enteredAt,
    body: lines.length > 0 ? lines.join('\n') : 'No hay pasos registrados.',
  })
}

/**
 * Por qué no hay razonamiento (075 D1). Sin stream guardado, caducó o no se pidió.
 * Con stream y el SSE ya cerrado sin eventos de este nodo, el nodo no emitió.
 */
function emptyReasoning(channel: boolean, done: boolean): string {
  if (!channel) return 'No hay razonamiento guardado de este nodo: caducó o no se pidió.'
  if (done) return 'Este nodo no emitió razonamiento.'
  return 'Todavía no hay razonamiento de este nodo.'
}

function reasoningSection(slice: ReasoningSlice, nodeId: string): LogSection {
  const lot = `lote ${slice.batch}${slice.total > 0 ? `/${slice.total}` : ''}`
  const who = slice.role !== '' && slice.role !== nodeId ? slice.role : ''
  const files = slice.files.length > 0 ? slice.files.join(', ') : ''
  const head = [who, files].filter((part) => part !== '').join(' · ')
  const silent =
    slice.text.trim() === '' && slice.reasoningTokens === 0
      ? 'Este modelo no emitió razonamiento en este lote.'
      : ''
  const body = [head, slice.text.trim(), silent, slice.footer ?? ''].filter((part) => part !== '').join('\n\n')
  return section({
    id: `reasoning-${slice.role}-${slice.batch}`,
    tone: 'reasoning',
    detail: lot,
    at: slice.at,
    body: body === '' ? 'Sin texto de razonamiento.' : body,
    failed: slice.failed,
  })
}

/** La puerta y el tope de una persona (075 D8 y D9). */
function personaLines(persona: PersonaSlice | null): string[] {
  if (persona === null) return []
  const lines: string[] = []
  if (persona.declined === true) lines.push('Declinada por la puerta; la despachó select.')
  const capped = persona.findings_capped
  if (capped != null && capped.length === 2) {
    const [before = 0, cap = 0] = capped
    lines.push(
      before > cap
        ? `${NUMBER.format(before)} → ${NUMBER.format(cap)}: ${count(before - cap, 'hallazgo fuera', 'hallazgos fuera')} por el tope de ${NUMBER.format(cap)}`
        : `${NUMBER.format(cap)}, el tope: el modelo pudo callarse alguno`,
    )
  }
  return lines
}

function outputBody(visit: Visit): string {
  const notes = visit.persona?.notes ?? []
  const parts = [visit.output.trim()]
  if (notes.length > 0) parts.push(['Notas:', ...notes.map((note) => `- ${note}`)].join('\n'))
  if (visit.truncated !== null && visit.truncated > 0) {
    parts.push(`Recortada: ${count(visit.truncated, 'carácter', 'caracteres')}.`)
  }
  const body = parts.filter((part) => part !== '').join('\n\n')
  if (body !== '') return body
  return visit.live ? 'Aún no hay salida.' : 'Este paso no dejó salida.'
}

/** Cuánto duró el paso. Una pausa espera; un paso sin cierre no terminó. */
function clockText(visit: Visit, now: number): string {
  if (visit.enteredAt === null) return 'Sin duración.'
  if (visit.live) {
    const span = durationText(visit.enteredAt, null, now, true)
    return span === '' ? 'Sin duración.' : `Lleva ${span}.`
  }
  if (visit.closedAt === null) {
    if (visit.waited) return `En pausa desde hace ${durationText(visit.enteredAt, null, now, true)}.`
    return 'Sin cierre: el paso no terminó.'
  }
  const span = durationText(visit.enteredAt, visit.closedAt, now, false)
  if (span === '') return 'Sin duración.'
  return visit.waited ? `Esperó ${span}: la pausa cuenta, no es trabajo del nodo.` : `Duración ${span}.`
}

function statusOf(visits: readonly Visit[], now: number): string {
  const last = visits[visits.length - 1]
  if (last === undefined) return ''
  const when = whenText(last.enteredAt)
  const count = visits.length > 1 ? `${visits.length} visitas · ` : ''
  if (last.live) {
    const span = durationText(last.enteredAt, null, now, true)
    return `${count}En curso desde ${when}${span === '' ? '' : ` · ${span}`}`
  }
  if (last.closedAt === null) {
    return last.waited ? `${count}En pausa desde ${when}` : `${count}Sin cierre · entró ${when}`
  }
  const span = durationText(last.enteredAt, last.closedAt, now, false)
  const verb = last.waited ? 'Esperó' : 'Hecho'
  return `${count}${verb} · ${when} → ${whenText(last.closedAt)}${span === '' ? '' : ` · ${span}`}`
}

function section(input: {
  id: string
  tone: ActivityTone
  detail: string
  at: string | null
  body: string
  failed?: boolean
}): LogSection {
  return {
    id: input.id,
    tone: input.tone,
    detail: input.detail,
    at: input.at,
    atLabel: input.at === null ? 'sin hora' : whenText(input.at),
    body: input.body,
    failed: input.failed === true,
  }
}

function summaryCaption(name: string, summary: Readonly<Record<string, number>> | null): string {
  if (summary == null) return ''
  const n = (key: string) => summary[key] ?? 0
  switch (name) {
    case 'scope': {
      const parts = [`${count(n('files'), 'fichero', 'ficheros')} en el diff`]
      if (n('ignored') > 0) parts.push(count(n('ignored'), 'ignorado', 'ignorados'))
      return parts.join(' · ')
    }
    case 'reviewer': {
      if (!('returned' in summary)) return pairs(summary)
      if (n('returned') === 0) return 'La skill no devolvió hallazgos'
      const parts = [`La skill devolvió ${NUMBER.format(n('returned'))}`]
      if (n('contract') > 0) parts.push(`${count(n('contract'), 'descartado', 'descartados')} por contrato`)
      if (n('l0') > 0) parts.push(`${count(n('l0'), 'descartado', 'descartados')} por L0`)
      if (n('kept') > 0) parts.push(`${NUMBER.format(n('kept'))} ${n('kept') === 1 ? 'entra' : 'entran'}`)
      return parts.join(' · ')
    }
    case 'merge':
      return `${NUMBER.format(n('after'))} tras juntar`
    case 'publish':
      return n('published') === 0 ? 'No se escribió en el PR' : 'Comentario en el PR'
    default:
      return pairs(summary)
  }
}

function pairs(summary: Readonly<Record<string, number>>): string {
  return Object.entries(summary)
    .filter(([, value]) => value !== 0)
    .map(([key, value]) => `${key}: ${NUMBER.format(value)}`)
    .join(' · ')
}

function readingsText(value: unknown): string {
  const items = readingItems(value)
  if (items.length === 0) return ''
  let turns = 0
  let calls = 0
  let bytes = 0
  const files: string[] = []
  for (const item of items) {
    turns += asNumber(item.turns) ?? 0
    calls += asNumber(item.tool_calls) ?? 0
    bytes += asNumber(item.bytes_served) ?? 0
    if (Array.isArray(item.files_read)) {
      for (const file of item.files_read) {
        if (typeof file === 'string' && file !== '' && !files.includes(file)) files.push(file)
      }
    }
  }
  const parts = [
    count(turns, 'turno', 'turnos'),
    count(calls, 'lectura', 'lecturas'),
    `${NUMBER.format(bytes)} bytes`,
  ]
  if (files.length > 0) parts.push(files.join(', '))
  return parts.join(' · ')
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

function discardLines(items: ReviewSessionNode['discarded']): string[] {
  const lines: string[] = []
  for (const item of items ?? []) {
    const stage = item.stage === 'l0' ? 'L0' : item.stage === 'contract' ? 'contrato' : (item.stage ?? '')
    const title = item.title?.trim() || 'Sin título'
    const reason = item.reason?.trim() ?? ''
    const tail = stage !== '' && reason !== '' ? `${stage}: ${reason}` : reason || stage
    lines.push(tail === '' ? `Descartado: ${title}` : `Descartado: ${title} — ${tail}`)
  }
  return lines
}

function asNumber(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null
}

function count(n: number, one: string, many: string): string {
  return `${NUMBER.format(n)} ${n === 1 ? one : many}`
}

function millis(value: string | null): number | null {
  if (value == null || value === '') return null
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? null : date.getTime()
}

/** El razonamiento de otra persona no entra en este nodo. */
export function reasoningBelongs(role: string, metaNode: unknown, nodeId: string): boolean {
  if (role === nodeId) return true
  return reasoningNode(role, metaNode) === nodeId
}
