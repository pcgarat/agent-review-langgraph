/**
 * La transcripción del CLI de Claude, reducida a bloques (033).
 *
 * El SSE manda el `stream-json` del CLI línea a línea, tal cual. Aquí se reduce a
 * lo que Claude Code enseña: prosa, una herramienta por titular que se completa
 * con su resultado, subagentes que agrupan su trabajo y un pie. Lo que no aporta
 * (eventos de servicio, ids, uso) se tira; la descarga lo conserva.
 *
 * El reducer es puro, pero copia por lote y no por línea (TC1): una ficha vieja
 * manda miles de líneas al abrirse, casi todas de servicio, y copiar el estado
 * por cada una es cuadrático. Las líneas que no cambian nada devuelven el mismo
 * objeto.
 */

import { unwrap } from './claude'
import { formatDuration } from './trace'

export type ToolStatus = 'running' | 'done' | 'error'

export interface ProseBlock {
  kind: 'prose'
  key: string
  text: string
}

/** Un texto que entero es JSON: la respuesta final de `mode:agent` (TC14). */
export interface JsonBlock {
  kind: 'json'
  key: string
  text: string
  pretty: string
}

export interface ThinkingBlock {
  kind: 'thinking'
  key: string
  text: string
}

/** Líneas de stderr seguidas, o un resultado que no casa con ninguna herramienta. */
export interface NoticeBlock {
  kind: 'notice'
  key: string
  lines: readonly string[]
}

/** Una llamada a herramienta. Un `Agent` es la herramienta que tiene hijos. */
export interface ToolBlock {
  kind: 'tool'
  /** El id del `tool_use`: los resultados y los hijos lo buscan por él. */
  key: string
  name: string
  input: Readonly<Record<string, unknown>>
  status: ToolStatus
  body: string | null
  /** Lo que dice el titular cuando falla, sin abrirlo. */
  failure: string | null
  /** Un `Agent` en segundo plano no termina con su `tool_result` (R9). */
  background: boolean
}

export type Block = ProseBlock | JsonBlock | ThinkingBlock | NoticeBlock | ToolBlock

export interface RootResult {
  subtype: string
  isError: boolean
  text: string
}

export interface Transcript {
  root: readonly string[]
  blocks: ReadonlyMap<string, Block>
  /** Hijos por id del `Agent`. El padre puede no existir todavía (TC5). */
  children: ReadonlyMap<string, readonly string[]>
  /** `uuid` ya aplicados: reanudar el SSE repite una línea (TC13). */
  seen: ReadonlySet<string>
  cwd: string | null
  firstAt: number | null
  lastAt: number | null
  /** Suma de `num_turns` de los `result` de la raíz. */
  turns: number
  lastResult: RootResult | null
}

export const EMPTY_TRANSCRIPT: Transcript = {
  root: [],
  blocks: new Map(),
  children: new Map(),
  seen: new Set(),
  cwd: null,
  firstAt: null,
  lastAt: null,
  turns: 0,
  lastResult: null,
}

interface Draft {
  root: string[]
  blocks: Map<string, Block>
  children: Map<string, string[]>
  seen: Set<string>
  cwd: string | null
  firstAt: number | null
  lastAt: number | null
  turns: number
  lastResult: RootResult | null
  /** Listas de hijos ya copiadas en este lote: se mutan sin volver a copiar. */
  ownChildren: Set<string>
}

/** El lote en curso: lee del borrador si ya existe y lo abre al primer cambio. */
class Batch {
  private draft: Draft | null = null

  constructor(private readonly base: Transcript) {}

  get current(): Transcript {
    return this.draft ?? this.base
  }

  edit(): Draft {
    if (this.draft === null) {
      const base = this.base
      this.draft = {
        ...base,
        root: [...base.root],
        blocks: new Map(base.blocks),
        children: new Map(base.children as Map<string, string[]>),
        seen: new Set(base.seen),
        ownChildren: new Set(),
      }
    }
    return this.draft
  }

  result(): Transcript {
    const draft = this.draft
    if (draft === null) return this.base
    // `ownChildren` es del lote, no del estado.
    return {
      root: draft.root,
      blocks: draft.blocks,
      children: draft.children,
      seen: draft.seen,
      cwd: draft.cwd,
      firstAt: draft.firstAt,
      lastAt: draft.lastAt,
      turns: draft.turns,
      lastResult: draft.lastResult,
    }
  }
}

/** Aplica un lote de líneas del SSE. Sin cambios, devuelve el mismo objeto. */
export function applyLines(state: Transcript, lines: readonly string[]): Transcript {
  const batch = new Batch(state)
  for (const line of lines) applyLine(batch, line)
  return batch.result()
}

export function applyEvent(state: Transcript, line: string): Transcript {
  return applyLines(state, [line])
}

function asRecord(value: unknown): Record<string, unknown> | null {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null
}

function asString(value: unknown): string | null {
  return typeof value === 'string' ? value : null
}

function applyLine(batch: Batch, line: string): void {
  const event = unwrap(line)
  const record = asRecord(event)
  // Lo que no es un evento es stderr: un aviso del proceso, sin deduplicar.
  if (record === null) {
    addNotice(batch, typeof event === 'string' ? event : line)
    return
  }
  const type = asString(record.type)
  if (type === null) return
  const uuid = asString(record.uuid)
  if (uuid !== null && batch.current.seen.has(uuid)) return
  if (!dispatch(batch, type, record)) return
  if (uuid !== null) batch.edit().seen.add(uuid)
}

/** `true` si el evento cambió algo; los que se tiran no abren el borrador. */
function dispatch(batch: Batch, type: string, record: Record<string, unknown>): boolean {
  switch (type) {
    case 'system':
      return applySystem(batch, record)
    case 'assistant':
      return applyAssistant(batch, record)
    case 'user':
      return applyUser(batch, record)
    case 'result':
      return applyResult(batch, record)
    default:
      // `tool_progress`, `rate_limit_event`, `stream_event` y lo que venga: la
      // descarga lo conserva.
      return false
  }
}

function applySystem(batch: Batch, record: Record<string, unknown>): boolean {
  switch (record.subtype) {
    case 'init': {
      const cwd = asString(record.cwd)
      if (cwd === null || batch.current.cwd !== null) return false
      batch.edit().cwd = cwd
      return true
    }
    case 'task_started': {
      const tool = toolById(batch.current, record.tool_use_id)
      if (tool === null || tool.background || record.is_backgrounded !== true) return false
      replace(batch, { ...tool, background: true })
      return true
    }
    case 'task_notification': {
      const tool = toolById(batch.current, record.tool_use_id)
      if (tool === null || tool.status !== 'running') return false
      const status = asString(record.status) ?? 'completed'
      const ok = status === 'completed'
      replace(batch, {
        ...tool,
        status: ok ? 'done' : 'error',
        body: asString(record.summary),
        failure: ok ? null : status,
      })
      return true
    }
    default:
      return false
  }
}

function applyAssistant(batch: Batch, record: Record<string, unknown>): boolean {
  const content = asRecord(record.message)?.content
  if (!Array.isArray(content)) return false
  const parent = asString(record.parent_tool_use_id)
  let changed = false
  for (const item of content) {
    const block = blockFrom(batch, asRecord(item))
    if (block === null) continue
    place(batch, parent, block)
    changed = true
  }
  if (changed) stamp(batch, record)
  return changed
}

function blockFrom(batch: Batch, item: Record<string, unknown> | null): Block | null {
  if (item === null) return null
  const key = `#${batch.current.blocks.size}`
  if (item.type === 'text') {
    const text = asString(item.text)
    if (text === null || text.trim() === '') return null
    const pretty = prettyJson(text)
    return pretty === null ? { kind: 'prose', key, text } : { kind: 'json', key, text, pretty }
  }
  if (item.type === 'thinking') {
    const text = asString(item.thinking)
    if (text === null || text.trim() === '') return null
    return { kind: 'thinking', key, text }
  }
  if (item.type === 'tool_use') {
    const id = asString(item.id)
    if (id === null || batch.current.blocks.has(id)) return null
    const input = asRecord(item.input) ?? {}
    return {
      kind: 'tool',
      key: id,
      name: asString(item.name) ?? 'herramienta',
      input,
      status: 'running',
      body: null,
      failure: null,
      background: input.run_in_background === true,
    }
  }
  return null
}

function applyUser(batch: Batch, record: Record<string, unknown>): boolean {
  const content = asRecord(record.message)?.content
  let changed = false
  // El texto de `user` es el prompt o un recordatorio del CLI: no se enseña.
  if (Array.isArray(content)) {
    for (const item of content) {
      const result = asRecord(item)
      if (result?.type !== 'tool_result') continue
      changed = completeTool(batch, result) || changed
    }
  }
  return stamp(batch, record) || changed
}

function completeTool(batch: Batch, result: Record<string, unknown>): boolean {
  const body = resultText(result.content)
  const tool = toolById(batch.current, result.tool_use_id)
  if (tool === null) {
    addNotice(batch, body)
    return true
  }
  // En segundo plano, el resultado solo dice que se lanzó: termina con
  // `task_notification`.
  if (tool.status !== 'running' || (tool.name === 'Agent' && tool.background)) return false
  const failed = result.is_error === true
  replace(batch, {
    ...tool,
    status: failed ? 'error' : 'done',
    body,
    failure: failed ? failureLine(body) : null,
  })
  return true
}

function applyResult(batch: Batch, record: Record<string, unknown>): boolean {
  // Solo cuentan los de la raíz.
  if (asString(record.parent_tool_use_id) !== null) return false
  const draft = batch.edit()
  draft.turns += typeof record.num_turns === 'number' ? record.num_turns : 0
  draft.lastResult = {
    subtype: asString(record.subtype) ?? '',
    isError: record.is_error === true,
    text: asString(record.result) ?? '',
  }
  return true
}

const NON_TEXT = 'contenido no textual omitido'

/** El cuerpo de un `tool_result`: string, o lista de bloques `text`. */
function resultText(content: unknown): string {
  if (typeof content === 'string') return content
  if (!Array.isArray(content)) return ''
  return content
    .map((item) => {
      const block = asRecord(item)
      return block?.type === 'text' && typeof block.text === 'string' ? block.text : NON_TEXT
    })
    .join('\n')
}

function toolById(state: Transcript, id: unknown): ToolBlock | null {
  if (typeof id !== 'string') return null
  const block = state.blocks.get(id)
  return block?.kind === 'tool' ? block : null
}

function replace(batch: Batch, block: Block): void {
  batch.edit().blocks.set(block.key, block)
}

function place(batch: Batch, parent: string | null, block: Block): void {
  const draft = batch.edit()
  draft.blocks.set(block.key, block)
  if (parent === null) {
    draft.root.push(block.key)
    return
  }
  if (!draft.ownChildren.has(parent)) {
    draft.children.set(parent, [...(draft.children.get(parent) ?? [])])
    draft.ownChildren.add(parent)
  }
  draft.children.get(parent)?.push(block.key)
}

/** Las líneas de stderr seguidas se juntan en un aviso. */
function addNotice(batch: Batch, text: string): void {
  const draft = batch.edit()
  const lastKey = draft.root[draft.root.length - 1]
  const last = lastKey === undefined ? undefined : draft.blocks.get(lastKey)
  if (last?.kind === 'notice') {
    draft.blocks.set(last.key, { ...last, lines: [...last.lines, text] })
    return
  }
  place(batch, null, { kind: 'notice', key: `#${draft.blocks.size}`, lines: [text] })
}

function stamp(batch: Batch, record: Record<string, unknown>): boolean {
  const raw = asString(record.timestamp)
  const at = raw === null ? Number.NaN : Date.parse(raw)
  if (Number.isNaN(at)) return false
  const { firstAt, lastAt } = batch.current
  if (firstAt !== null && lastAt !== null && at >= firstAt && at <= lastAt) return false
  const draft = batch.edit()
  draft.firstAt = firstAt === null ? at : Math.min(firstAt, at)
  draft.lastAt = lastAt === null ? at : Math.max(lastAt, at)
  return true
}

/** El JSON de TC14, formateado; `null` si el texto no es JSON entero. */
export function prettyJson(text: string): string | null {
  const trimmed = text.trim()
  if (!trimmed.startsWith('{') && !trimmed.startsWith('[')) return null
  try {
    return JSON.stringify(JSON.parse(trimmed), null, 2)
  } catch {
    return null
  }
}

// --- Lecturas del estado -----------------------------------------------------

/** Bloques de la raíz. Al acabar el stream, los hijos sin padre suben (TC5). */
export function rootBlocks(state: Transcript, ended: boolean): Block[] {
  const keys = [...state.root]
  if (ended) {
    for (const [parent, children] of state.children) {
      if (!state.blocks.has(parent)) keys.push(...children)
    }
  }
  return blocksOf(state, keys)
}

export function childBlocks(state: Transcript, parent: string): Block[] {
  return blocksOf(state, state.children.get(parent) ?? [])
}

function blocksOf(state: Transcript, keys: readonly string[]): Block[] {
  const blocks: Block[] = []
  for (const key of keys) {
    const block = state.blocks.get(key)
    if (block !== undefined) blocks.push(block)
  }
  return blocks
}

/**
 * El texto del último `result`, si no repite la última prosa de la raíz. Los
 * `result` intermedios llegan juntos al final y fuera de su sitio: no se enseñan.
 */
export function finalAnswer(state: Transcript): string | null {
  const text = state.lastResult?.text.trim() ?? ''
  if (text === '') return null
  for (let i = state.root.length - 1; i >= 0; i -= 1) {
    const block = state.blocks.get(state.root[i] ?? '')
    if (block?.kind === 'prose' || block?.kind === 'json') {
      return block.text.trim() === text ? null : text
    }
  }
  return text
}

export type FooterTone = 'ok' | 'stopped' | 'neutral'

const STOP_REASON: Record<string, string> = {
  error_max_turns: 'tope de turnos',
  error_during_execution: 'error durante la ejecución',
}

/** El pie de la transcripción (§5.4), o `null` si todavía no hay nada que decir. */
export function footer(state: Transcript, ended: boolean): { text: string; tone: FooterTone } | null {
  const duration = formatDuration(
    state.firstAt === null || state.lastAt === null ? null : state.lastAt - state.firstAt,
  )
  const last = state.lastResult
  if (last === null) {
    return ended ? { text: `El CLI no cerró la sesión · ${duration}`, tone: 'neutral' } : null
  }
  const tail = `${plural(state.turns, 'turno', 'turnos')} · ${duration}`
  if (last.isError) {
    const reason = firstLine(last.text) || (STOP_REASON[last.subtype] ?? last.subtype)
    return { text: `Se detuvo · ${reason} · ${tail}`, tone: 'stopped' }
  }
  if (last.subtype === 'success') return { text: `Terminó · ${tail}`, tone: 'ok' }
  return {
    text: `Se detuvo · ${STOP_REASON[last.subtype] ?? last.subtype} · ${tail}`,
    tone: 'stopped',
  }
}

/** Lo que mueve el autoscroll: bloques nuevos al fondo, no lo de dentro (TC10). */
export function rootCount(state: Transcript, ended: boolean): number {
  return (
    rootBlocks(state, ended).length +
    (finalAnswer(state) === null ? 0 : 1) +
    (footer(state, ended) === null ? 0 : 1)
  )
}

// --- Titulares ---------------------------------------------------------------

export interface Headline {
  verb: string
  /** Ruta, patrón, comando o descripción; vacío si el `input` no tiene la forma. */
  arg: string
  notes: string[]
  tone: 'running' | 'done' | 'error' | 'missing'
}

const BASH_MAX = 80
const FAILURE_MAX = 100

/** El titular de una herramienta (§5.2). `ended`: el SSE cerró sin su resultado. */
export function toolHeadline(tool: ToolBlock, cwd: string | null, ended: boolean): Headline {
  const input = tool.input
  const notes: string[] = []
  let arg = ''
  switch (tool.name) {
    case 'Read': {
      arg = relative(asString(input.file_path) ?? '', cwd)
      const range = readRange(input.offset, input.limit)
      if (arg !== '' && range !== null) notes.push(range)
      break
    }
    case 'Grep': {
      const pattern = asString(input.pattern)
      const path = asString(input.path)
      if (pattern !== null) arg = `"${pattern}"${path === null ? '' : ` ${relative(path, cwd)}`}`
      break
    }
    case 'Glob':
      arg = asString(input.pattern) ?? ''
      break
    case 'Bash':
      arg = clip(oneLine(asString(input.command) ?? ''), BASH_MAX)
      break
    case 'Agent': {
      arg = asString(input.description) ?? ''
      const type = asString(input.subagent_type)
      if (type !== null && type !== 'general-purpose') notes.push(type)
      if (tool.background) notes.push('en segundo plano')
      break
    }
  }

  if (tool.status === 'error') {
    if (tool.failure) notes.push(tool.failure)
    return { verb: tool.name, arg, notes, tone: 'error' }
  }
  if (tool.status === 'running') {
    notes.push(ended ? 'sin resultado' : 'en curso')
    return { verb: tool.name, arg, notes, tone: ended ? 'missing' : 'running' }
  }
  const count = resultCount(tool)
  if (count !== null) notes.push(count)
  return { verb: tool.name, arg, notes, tone: 'done' }
}

function readRange(offset: unknown, limit: unknown): string | null {
  const from = typeof offset === 'number' && offset > 0 ? offset : null
  const size = typeof limit === 'number' && limit > 0 ? limit : null
  if (from === null && size === null) return null
  const start = from ?? 1
  return size === null ? `desde la línea ${start}` : `líneas ${start}–${start + size - 1}`
}

function resultCount(tool: ToolBlock): string | null {
  const body = tool.body ?? ''
  switch (tool.name) {
    case 'Read':
      return plural(readLines(body).length, 'línea', 'líneas')
    case 'Glob':
      return plural(listed(body).length, 'fichero', 'ficheros')
    case 'Grep': {
      const lines = listed(body)
      const mode = asString(tool.input.output_mode) ?? 'files_with_matches'
      if (mode === 'content') return plural(lines.length, 'coincidencia', 'coincidencias')
      if (mode === 'count') {
        const total = lines.reduce((sum, line) => sum + Number(/:(\d+)$/.exec(line)?.[1] ?? 0), 0)
        return plural(total, 'coincidencia', 'coincidencias')
      }
      return plural(lines.length, 'fichero', 'ficheros')
    }
    default:
      return null
  }
}

/**
 * Las líneas no vacías de una lista de `Grep` o `Glob`. La cabecera «Found N
 * files» y el «No files found» del CLI no son entradas de la lista.
 */
export function listed(body: string): string[] {
  return body
    .split('\n')
    .map((line) => line.trimEnd())
    .filter((line) => line.trim() !== '' && !/^(Found \d+ |No (files|matches) found)/.test(line))
}

/** Ruta relativa si cuelga del cwd del `system/init`; si no, como llegó. */
function relative(path: string, cwd: string | null): string {
  if (cwd === null || path === '') return path
  const base = cwd.endsWith('/') ? cwd : `${cwd}/`
  return path.startsWith(base) ? path.slice(base.length) : path
}

function oneLine(text: string): string {
  return text.replace(/\s+/g, ' ').trim()
}

function clip(text: string, max: number): string {
  return text.length <= max ? text : `${text.slice(0, max - 1)}…`
}

function firstLine(text: string): string {
  return clip((text.trim().split('\n')[0] ?? '').trim(), FAILURE_MAX)
}

/** La primera línea de un error, sin las etiquetas de `<tool_use_error>`. */
function failureLine(body: string): string {
  return firstLine(body.replace(/<\/?tool_use_error>/g, ''))
}

function plural(n: number, one: string, many: string): string {
  return `${n} ${n === 1 ? one : many}`
}

// --- Código ------------------------------------------------------------------

export interface NumberedLine {
  /** El número del canal; vacío en una línea que no lo traía. */
  number: string
  text: string
}

const LINE_PREFIX = /^\s*(\d+)(?:\t|→|\|)/

/**
 * Las líneas de un `Read` con su canal (TC8). El número sale del prefijo, que se
 * quita del texto. Si menos de la mitad de las líneas lo traen, se numera desde 1.
 */
export function readLines(body: string): NumberedLine[] {
  const lines = body.split('\n')
  if (lines[lines.length - 1] === '') lines.pop()
  const filled = lines.filter((line) => line.trim() !== '')
  const prefixed = filled.filter((line) => LINE_PREFIX.test(line)).length
  if (filled.length > 0 && prefixed * 2 >= filled.length) {
    return lines.map((line) => {
      const match = LINE_PREFIX.exec(line)
      return match === null
        ? { number: '', text: line }
        : { number: match[1] ?? '', text: line.slice(match[0].length) }
    })
  }
  return lines.map((text, index) => ({ number: String(index + 1), text }))
}

/** Un diff unificado: una línea `diff --git` o un hunk `@@`. */
export function isDiff(text: string): boolean {
  return /^(diff --git |@@ )/m.test(text)
}

export type DiffLineKind = 'add' | 'del' | 'hunk' | 'meta' | 'context'

export function diffLineKind(line: string): DiffLineKind {
  if (line.startsWith('@@')) return 'hunk'
  if (/^(diff --git |index |\+\+\+ |--- )/.test(line)) return 'meta'
  if (line.startsWith('+')) return 'add'
  if (line.startsWith('-')) return 'del'
  return 'context'
}
