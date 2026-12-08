import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import { Segmented } from 'antd'

import { nodeLogText, reasoningNode } from '@/panels/desk/nodeLog'
import { useReviewSession } from '@/panels/desk/reviewSession'

type SegmentId = 'diario' | 'consola' | 'razonamiento' | 'transcripcion'

export interface ClaudeChannel {
  available?: boolean
  events_available?: boolean
  download_available?: boolean
}

export interface ReviewLogProps {
  notes?: readonly string[]
  journal?: readonly string[]
  console_available?: boolean
  reasoning_available?: boolean
  /** Objeto `claude` del detalle. El segmento existe si hay canal de transcripción. */
  claude?: ClaudeChannel | null
  reviewKey?: string
  /** Nodo elegido en el grafo. Razonamiento enseña solo el suyo. */
  nodeId?: string | null
}

interface SessionFields {
  reviewKey?: string
  notes: readonly string[]
  journal: readonly string[]
  console: boolean
  reasoning: boolean
  claude: ClaudeChannel | null
}

interface LogModel {
  notes: readonly string[]
  journal: readonly string[]
  console: boolean
  reasoning: boolean
  claudeEvents: boolean
  claudeDownload: boolean
  base: string | null
}

interface SegmentOption {
  label: string
  value: SegmentId
}

const preStyle = {
  margin: 0,
  whiteSpace: 'pre-wrap',
  overflowWrap: 'anywhere',
} as const

/**
 * Diario de la review, y los canales que el detalle dice que existen.
 * Al abrir se ve el diario. Consola, razonamiento y transcripción son
 * segmentos de este mismo panel: uno ausente no se pinta.
 */
export function ReviewLog(props: ReviewLogProps) {
  const session = useReviewSession()
  return <ReviewLogView {...props} published={session} />
}

function ReviewLogView({ published, ...props }: ReviewLogProps & { published: unknown }) {
  const model = modelOf(props, published)
  const options = segmentOptions(model)
  const [segment, setSegment] = useState<SegmentId>('diario')
  const active = options.some((option) => option.value === segment) ? segment : 'diario'
  if (active !== segment) setSegment(active)

  return (
    <div style={{ minHeight: 0 }}>
      {options.length > 1 ? (
        <div
          style={{
            position: 'sticky',
            top: 0,
            zIndex: 1,
            padding: '8px 12px 0',
            background: 'var(--ant-color-bg-container)',
          }}
        >
          <Segmented
            block
            size="small"
            aria-label="Segmentos del log"
            value={active}
            options={options}
            onChange={(value) => {
              if (isSegment(value)) setSegment(value)
            }}
          />
        </div>
      ) : null}
      {active === 'diario' ? <Diary notes={model.notes} journal={model.journal} /> : null}
      {active === 'consola' ? <ConsoleChannel endpoint={endpoint(model.base, 'console')} /> : null}
      {active === 'razonamiento' ? (
        <ReasoningChannel endpoint={endpoint(model.base, 'reasoning')} nodeId={props.nodeId ?? null} />
      ) : null}
      {active === 'transcripcion' ? (
        <ClaudeChannel
          endpoint={endpoint(model.base, 'claude/events')}
          download={model.claudeDownload ? endpoint(model.base, 'claude/download') : null}
        />
      ) : null}
    </div>
  )
}

function Diary({ notes, journal }: { notes: readonly string[]; journal: readonly string[] }) {
  const session = useReviewSession()
  const trace = session?.detail.trace
  const steps = nodeLogText(trace?.nodes ?? [], session?.detail.running ?? [])
  const notesText = diaryText(notes, journal)
  const text = [steps, notesText].filter((part) => part !== '').join('\n\n')
  return (
    <section aria-label="Diario" style={{ minHeight: 0, padding: '8px 12px' }}>
      <pre style={preStyle}>{text === '' ? 'No hay anotaciones de esta review.' : text}</pre>
    </section>
  )
}

function ConsoleChannel({ endpoint: url }: { endpoint: string | null }) {
  const [lines, setLines] = useState<string[]>([])
  const onEvent = useCallback((_name: string, data: string) => {
    const line = consoleLine(data)
    if (line !== null) setLines((previous) => [...previous, line])
  }, [])
  const onReset = useCallback(() => setLines([]), [])
  const status = useServerStream(url, {
    events: ['line'],
    endEvent: 'end',
    onEvent,
    // La consola no emite `id:`: cada conexión repite el buffer, también tras un corte.
    resetOnOpen: 'always',
    onReset,
  })

  return (
    <Channel label="Consola" status={streamStatusText(status, CONSOLE_SUBJECT)}>
      <pre data-testid="review-console" style={preStyle}>
        {lines.join('\n')}
      </pre>
    </Channel>
  )
}

interface ReasoningBlock {
  key: string
  node: string
  role: string
  batch: number
  total: number
  files: string[]
  text: string
  footer: string | null
  failed: boolean
}

function ReasoningChannel({ endpoint: url, nodeId }: { endpoint: string | null; nodeId: string | null }) {
  const [blocks, setBlocks] = useState<ReasoningBlock[]>([])
  const onEvent = useCallback((name: string, data: string) => {
    const event = asRecord(parseJson(data))
    if (event === null) return
    const role = textOf(event.role)
    const node = reasoningNode(role, asRecord(event.meta)?.node)
    const batch = typeof event.batch === 'number' ? event.batch : 0
    const total = typeof event.total === 'number' ? event.total : 0
    const key = `${role}/${batch}`
    const upsert = (update: (block: ReasoningBlock) => ReasoningBlock) => {
      setBlocks((previous) => {
        const index = previous.findIndex((block) => block.key === key)
        if (index === -1) {
          const fresh: ReasoningBlock = {
            key,
            node,
            role,
            batch,
            total,
            files: filesOf(event.meta),
            text: '',
            footer: null,
            failed: false,
          }
          return [...previous, update(fresh)]
        }
        return previous.map((block) => (block.key === key ? update(block) : block))
      })
    }
    if (name === 'start') {
      upsert((block) => ({ ...block, files: filesOf(event.meta), footer: null }))
      return
    }
    if (name === 'reasoning') {
      upsert((block) => ({ ...block, text: block.text + textOf(event.text) }))
      return
    }
    if (name === 'end') {
      const meta = asRecord(event.meta) ?? {}
      const findings = typeof meta.findings === 'number' ? meta.findings : 0
      const tokens = typeof meta.reasoning_tokens === 'number' ? meta.reasoning_tokens : 0
      upsert((block) => ({
        ...block,
        footer: `${findings} hallazgos · ${tokens} tokens de razonamiento`,
      }))
      return
    }
    if (name === 'fallo') {
      upsert((block) => ({
        ...block,
        failed: true,
        footer: textOf(event.text) || 'el lote falló',
      }))
    }
  }, [])
  const onReset = useCallback(() => setBlocks([]), [])
  const status = useServerStream(url, {
    events: ['start', 'reasoning', 'end', 'fallo'],
    endEvent: 'fin',
    onEvent,
    // El servidor reanuda con `Last-Event-ID`: solo se vacía en una apertura limpia.
    resetOnOpen: 'clean',
    onReset,
  })

  const visible =
    nodeId === null || nodeId === ''
      ? blocks
      : blocks.filter((block) => block.node === nodeId || block.role === nodeId)

  return (
    <Channel label="Razonamiento" status={streamStatusText(status, REASONING_SUBJECT)}>
      {blocks.length === 0 ? (
        <p style={{ margin: 0, color: 'var(--ant-color-text-secondary)' }}>
          Todavía no hay razonamiento de los revisores.
        </p>
      ) : visible.length === 0 ? (
        <p style={{ margin: 0, color: 'var(--ant-color-text-secondary)' }}>
          Este nodo no dejó razonamiento.
        </p>
      ) : (
        <div data-testid="review-reasoning">
          {visible.map((block) => (
            <section key={block.key} style={{ marginBottom: 12 }}>
              <p style={{ margin: '0 0 4px' }}>
                <strong>
                  {block.role} · lote {block.batch}
                  {block.total > 0 ? `/${block.total}` : ''}
                </strong>
                {block.files.length > 0 ? ` ${block.files.join(', ')}` : ''}
              </p>
              <pre style={preStyle}>{block.text}</pre>
              {block.footer !== null ? (
                <p
                  style={{
                    margin: '4px 0 0',
                    color: block.failed
                      ? 'var(--ant-color-error)'
                      : 'var(--ant-color-text-secondary)',
                  }}
                >
                  {block.footer}
                </p>
              ) : null}
            </section>
          ))}
        </div>
      )}
    </Channel>
  )
}

function ClaudeChannel({
  endpoint: url,
  download,
}: {
  endpoint: string | null
  download: string | null
}) {
  const [lines, setLines] = useState<string[]>([])
  const onEvent = useCallback((_name: string, data: string) => {
    const line = claudeLine(data)
    if (line !== null) setLines((previous) => [...previous, line])
  }, [])
  const onReset = useCallback(() => setLines([]), [])
  const status = useServerStream(url, {
    events: ['line'],
    endEvent: 'end',
    onEvent,
    resetOnOpen: 'clean',
    onReset,
  })

  return (
    <Channel label="Transcripción de Claude" status={streamStatusText(status, CLAUDE_SUBJECT)}>
      <pre data-testid="claude-events" style={preStyle}>
        {lines.join('\n\n')}
      </pre>
      {download !== null ? (
        <p style={{ margin: '8px 0 0' }}>
          <a href={download} download>
            Descargar la conversación
          </a>
        </p>
      ) : null}
    </Channel>
  )
}

function Channel({ label, status, children }: { label: string; status: string; children: ReactNode }) {
  return (
    <section aria-label={label} style={{ minHeight: 0, padding: '8px 12px' }}>
      {status === '' ? null : (
        <p role="status" style={{ margin: '0 0 8px', color: 'var(--ant-color-text-secondary)' }}>
          {status}
        </p>
      )}
      {children}
    </section>
  )
}

function modelOf(props: ReviewLogProps, published: unknown): LogModel {
  const session = sessionFields(published)
  // La ficha pasa notas y journal en el render. Los canales no van en esas
  // props: salen de la sesión, que es el GET. Una prop explícita manda.
  const claude = props.claude !== undefined ? props.claude : (session?.claude ?? null)
  return {
    notes: props.notes ?? session?.notes ?? [],
    journal: props.journal ?? session?.journal ?? [],
    console: props.console_available ?? session?.console ?? false,
    reasoning: props.reasoning_available ?? session?.reasoning ?? false,
    claudeEvents: claude?.events_available === true,
    claudeDownload: claude?.download_available === true,
    base: reviewBase(props.reviewKey ?? session?.reviewKey),
  }
}

function sessionFields(published: unknown): SessionFields | null {
  if (published === null || typeof published !== 'object') return null
  const record = published as Record<string, unknown>
  const wrapped = 'detail' in record || 'reviewKey' in record
  const detailValue = wrapped ? record.detail : record
  const detail =
    detailValue !== null && typeof detailValue === 'object'
      ? (detailValue as Record<string, unknown>)
      : null
  const reviewKey = firstString(record.reviewKey, detail?.review_key, record.review_key)
  if (detail === null) {
    return {
      reviewKey,
      notes: [],
      journal: [],
      console: false,
      reasoning: false,
      claude: null,
    }
  }
  return {
    reviewKey,
    notes: stringList(detail.notes),
    journal: stringList(detail.journal),
    console: detail.console_available === true,
    reasoning: detail.reasoning_available === true,
    claude: claudeOf(detail.claude),
  }
}

function claudeOf(value: unknown): ClaudeChannel | null {
  if (value === null || typeof value !== 'object') return null
  const record = value as Record<string, unknown>
  return {
    available: record.available === true,
    events_available: record.events_available === true,
    download_available: record.download_available === true,
  }
}

function stringList(value: unknown): string[] {
  if (!Array.isArray(value)) return []
  return value.filter((item): item is string => typeof item === 'string')
}

function firstString(...values: unknown[]): string | undefined {
  for (const value of values) {
    if (typeof value === 'string' && value !== '') return value
  }
  return undefined
}

function segmentOptions(model: LogModel): SegmentOption[] {
  const options: SegmentOption[] = [{ label: 'Diario', value: 'diario' }]
  if (model.console) options.push({ label: 'Consola', value: 'consola' })
  if (model.reasoning) options.push({ label: 'Razonamiento', value: 'razonamiento' })
  if (model.claudeEvents) options.push({ label: 'Transcripción', value: 'transcripcion' })
  return options
}

function isSegment(value: unknown): value is SegmentId {
  return value === 'diario' || value === 'consola' || value === 'razonamiento' || value === 'transcripcion'
}

function diaryText(notes: readonly string[], journal: readonly string[]): string {
  return [...notes, ...journal]
    .map((line) => line.trim())
    .filter((line) => line !== '')
    .join('\n\n')
}

function reviewBase(reviewKey: string | undefined): string | null {
  if (reviewKey === undefined || reviewKey === '') return null
  return `/api/reviews/${reviewKey.split('/').map((part) => encodeURIComponent(part)).join('/')}`
}

function endpoint(base: string | null, suffix: string): string | null {
  return base === null ? null : `${base}/${suffix}`
}

type StreamStatus = 'idle' | 'connecting' | 'live' | 'done' | 'closed' | 'unavailable' | 'error'

const EVENT_SOURCE_CLOSED = 2

interface StreamSubject {
  article: 'el' | 'la'
  noun: string
}

const CONSOLE_SUBJECT: StreamSubject = { article: 'la', noun: 'consola' }
const REASONING_SUBJECT: StreamSubject = { article: 'el', noun: 'razonamiento' }
const CLAUDE_SUBJECT: StreamSubject = { article: 'la', noun: 'conversación' }

interface StreamOptions {
  events: readonly string[]
  endEvent: string
  onEvent: (name: string, data: string) => void
  resetOnOpen?: false | 'clean' | 'always'
  onReset?: () => void
}

interface Progress {
  url: string | null
  status: StreamStatus
}

function initialStatus(url: string | null): StreamStatus {
  return url === null ? 'idle' : 'connecting'
}

function useServerStream(url: string | null, options: StreamOptions): StreamStatus {
  const [progress, setProgress] = useState<Progress>({ url, status: initialStatus(url) })
  const status = progress.url === url ? progress.status : initialStatus(url)
  const optionsRef = useRef(options)
  useEffect(() => {
    optionsRef.current = options
  }, [options])

  useEffect(() => {
    if (url === null) return
    let received = false
    let ended = false
    let canReset = true
    const source = new EventSource(url)
    const update = (next: StreamStatus) => setProgress({ url, status: next })

    source.onopen = () => {
      const mode = optionsRef.current.resetOnOpen
      if (!mode) return
      if (mode === 'clean' && !canReset) return
      canReset = false
      received = false
      optionsRef.current.onReset?.()
    }

    const listen = (name: string, handler: (data: string) => void) => {
      source.addEventListener(name, (event) => {
        const data = (event as MessageEvent<string>).data
        received = true
        update('live')
        handler(typeof data === 'string' ? data : '')
      })
    }

    for (const name of optionsRef.current.events) {
      listen(name, (data) => optionsRef.current.onEvent(name, data))
    }
    listen(optionsRef.current.endEvent, () => {
      ended = true
      update('done')
      source.close()
    })

    source.onerror = () => {
      if (ended) return
      if (source.readyState !== EVENT_SOURCE_CLOSED) {
        canReset = false
        update('error')
        return
      }
      source.close()
      update(received ? 'closed' : 'unavailable')
    }

    return () => {
      source.close()
    }
  }, [url])

  return status
}

function streamStatusText(status: StreamStatus, subject: StreamSubject): string {
  switch (status) {
    case 'idle':
      return ''
    case 'connecting':
      return `Conectando con ${subject.article} ${subject.noun}…`
    case 'live':
      return 'En vivo'
    case 'done':
      return 'Transmisión terminada'
    case 'closed':
      return `Se cerró la conexión con ${subject.article} ${subject.noun}.`
    case 'unavailable':
      return `No hay ${subject.noun} disponible para esta review.`
    case 'error':
      return `No se pudo seguir ${subject.article} ${subject.noun}.`
  }
}

function parseJson(data: string): unknown {
  try {
    return JSON.parse(data) as unknown
  } catch {
    return null
  }
}

function asRecord(value: unknown): Record<string, unknown> | null {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null
}

function textOf(value: unknown): string {
  return typeof value === 'string' ? value : ''
}

function filesOf(meta: unknown): string[] {
  const files = asRecord(meta)?.files
  if (!Array.isArray(files)) return []
  return files.filter((file): file is string => typeof file === 'string')
}

function consoleLine(data: string): string | null {
  const text = asRecord(parseJson(data))?.text
  return typeof text === 'string' ? text : null
}

function claudeLine(data: string): string | null {
  const event = unwrapClaude(data)
  if (typeof event === 'string') return event === '' ? null : event
  if (event === null) return data.trim() === '' ? null : data
  const message = asRecord(asRecord(event)?.message)
  const content = message?.content
  if (!Array.isArray(content)) return null
  const parts: string[] = []
  for (const block of content) {
    const item = asRecord(block)
    if (item === null) continue
    if (item.type === 'text' && typeof item.text === 'string' && item.text !== '') parts.push(item.text)
    else if (item.type === 'tool_use' && typeof item.name === 'string') parts.push(item.name)
  }
  return parts.length > 0 ? parts.join('\n') : null
}

function unwrapClaude(data: string): unknown {
  let event: unknown
  try {
    event = JSON.parse(data) as unknown
  } catch {
    return null
  }
  if (typeof event !== 'string') return event
  try {
    return JSON.parse(event) as unknown
  } catch {
    return event
  }
}
