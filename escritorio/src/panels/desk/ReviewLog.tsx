import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import {
  BulbOutlined,
  CloseOutlined,
  CodeOutlined,
  CommentOutlined,
  FileTextOutlined,
  ReadOutlined,
} from '@ant-design/icons'
import { Button, Tooltip } from 'antd'

import { PanelErrorBoundary } from '@/layout/PanelErrorBoundary'
import { nodeLogText, reasoningNode } from '@/panels/desk/nodeLog'
import { useReviewSession } from '@/panels/desk/reviewSession'

type SegmentId = 'diario' | 'consola' | 'razonamiento' | 'transcripcion'

const CHANNELS: Record<SegmentId, { title: string; icon: ReactNode }> = {
  diario: { title: 'Diario', icon: <ReadOutlined /> },
  razonamiento: { title: 'Razonamiento', icon: <BulbOutlined /> },
  consola: { title: 'Consola', icon: <CodeOutlined /> },
  transcripcion: { title: 'Transcripción', icon: <CommentOutlined /> },
}

export interface ClaudeChannel {
  available?: boolean
  events_available?: boolean
  download_available?: boolean
}

export interface ReviewLogTab {
  id: string
  title: string
  content: ReactNode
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
  /** Pestañas que abre la ficha, además de los canales. El log de un nodo. */
  tabs?: readonly ReviewLogTab[]
  /** Pide mostrar una de esas pestañas. `token` cambia en cada petición. */
  reveal?: { id: string; token: number } | null
  onCloseTab?: (id: string) => void
  /** `false` cuando no queda ninguna pestaña abierta: la ficha encoge la barra. */
  onExpandedChange?: (expanded: boolean) => void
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

interface Strip {
  open: string[]
  active: string | null
}

function logKey(id: string): string {
  return `log:${id}`
}

function isChannel(id: string): id is SegmentId {
  return id === 'diario' || id === 'consola' || id === 'razonamiento' || id === 'transcripcion'
}

function sourceOf(tabId: string): string | null {
  return tabId.startsWith('log:') ? tabId.slice(4) : null
}

const INITIAL_STRIP: Strip = { open: ['diario'], active: 'diario' }

const preStyle = {
  margin: 0,
  whiteSpace: 'pre-wrap',
  overflowWrap: 'anywhere',
} as const

/**
 * Barra inferior de la ficha. Las clases `dv-*` son las de la barra principal:
 * así hereda los mismos tokens y no hace falta un dock anidado, que dejaría
 * arrastrar estas pestañas fuera de la review.
 * El diario entra abierto. Los iconos de la derecha lo reabren, abren el
 * razonamiento y, si el detalle los anuncia, la consola y la transcripción.
 */
export function ReviewLog(props: ReviewLogProps) {
  const session = useReviewSession()
  return <ReviewLogView {...props} published={session} />
}

function ReviewLogView({ published, ...props }: ReviewLogProps & { published: unknown }) {
  const model = modelOf(props, published)
  const tabs = props.tabs ?? []
  const [strip, setStrip] = useState<Strip>(INITIAL_STRIP)
  const tabNodes = useRef(new Map<string, HTMLDivElement>())
  const reviewKey = useRef(props.reviewKey)
  if (reviewKey.current !== props.reviewKey) {
    reviewKey.current = props.reviewKey
    setStrip(INITIAL_STRIP)
  }
  const known = new Set(tabs.map((tab) => logKey(tab.id)))
  const open = strip.open.filter((id) => isChannel(id) || known.has(id))
  const active = open.includes(strip.active ?? '') ? strip.active : (open.at(-1) ?? null)
  if (open.length !== strip.open.length || active !== strip.active) {
    setStrip({ open, active })
  }
  const reveal = props.reveal
  const onExpandedChange = props.onExpandedChange
  const expanded = active !== null
  const told = useRef<boolean | null>(null)
  useEffect(() => {
    if (told.current === expanded) return
    told.current = expanded
    onExpandedChange?.(expanded)
  }, [expanded, onExpandedChange])
  useEffect(() => {
    if (reveal == null || reveal.id === '') return
    setStrip((current) => openChannel(current, logKey(reveal.id)))
  }, [reveal])
  const actions = actionIds(model)

  const focusLater = (id: string | null) => {
    if (id === null) return
    queueMicrotask(() => tabNodes.current.get(id)?.focus())
  }

  const closeTab = (id: string) => {
    const source = sourceOf(id)
    setStrip((current) => {
      const next = closeChannel(current, id)
      if (current.active === id) focusLater(next.active)
      return next
    })
    if (source !== null) props.onCloseTab?.(source)
  }

  return (
    <div className={active === null ? 'review-log review-log--closed' : 'review-log review-log--open'}>
      <div className="dv-groupview dv-active-group">
        <div className="dv-tabs-and-actions-container">
          <div className="dv-tabs-container" role="tablist" aria-label="Canales de la review">
            {open.map((id) => {
              const look = tabLook(id, tabs)
              return (
              <LogTab
                key={id}
                id={id}
                title={look.title}
                icon={look.icon}
                reviewKey={props.reviewKey}
                selected={active === id}
                tabRef={(node) => {
                  if (node) tabNodes.current.set(id, node)
                  else tabNodes.current.delete(id)
                }}
                onSelect={() => setStrip((current) => ({ ...current, active: id }))}
                onClose={() => closeTab(id)}
                onMove={(delta) =>
                  setStrip((current) => {
                    const next = moveActive(current, delta)
                    focusLater(next.active)
                    return next
                  })
                }
                onJump={(edge) =>
                  setStrip((current) => {
                    const next = jumpActive(current, edge)
                    focusLater(next.active)
                    return next
                  })
                }
              />
              )
            })}
          </div>
          <div className="dv-void-container" />
          <div className="dv-right-actions-container">
            <div className="review-log-actions" role="toolbar" aria-label="Abrir un canal">
              {actions.map((id) => (
                <Tooltip key={id} title={CHANNELS[id].title}>
                  <Button
                    type="text"
                    size="small"
                    icon={CHANNELS[id].icon}
                    aria-label={`Abrir ${CHANNELS[id].title.toLocaleLowerCase('es')}`}
                    aria-pressed={strip.open.includes(id)}
                    onClick={() => setStrip((current) => openChannel(current, id))}
                  />
                </Tooltip>
              ))}
            </div>
          </div>
        </div>
        {active !== null ? (
          <div
            className="dv-content-container"
            role="tabpanel"
            id={channelDomId(props.reviewKey, active, 'panel')}
            aria-labelledby={channelDomId(props.reviewKey, active, 'tab')}
          >
            <PanelErrorBoundary panelId={active} onClose={() => closeTab(active)}>
              {isChannel(active) ? (
                <LogBody id={active} model={model} nodeId={props.nodeId ?? null} />
              ) : (
                tabs.find((tab) => logKey(tab.id) === active)?.content
              )}
            </PanelErrorBoundary>
          </div>
        ) : null}
      </div>
    </div>
  )
}

function LogTab({
  id,
  title,
  icon,
  reviewKey,
  selected,
  tabRef,
  onSelect,
  onClose,
  onMove,
  onJump,
}: {
  id: string
  title: string
  icon: ReactNode
  reviewKey: string | undefined
  selected: boolean
  tabRef: (node: HTMLDivElement | null) => void
  onSelect: () => void
  onClose: () => void
  onMove: (delta: number) => void
  onJump: (edge: 'start' | 'end') => void
}) {
  return (
    <div
      ref={tabRef}
      id={channelDomId(reviewKey, id, 'tab')}
      role="tab"
      aria-selected={selected}
      aria-labelledby={channelDomId(reviewKey, id, 'label')}
      aria-controls={channelDomId(reviewKey, id, 'panel')}
      tabIndex={selected ? 0 : -1}
      className={selected ? 'dv-tab dv-active-tab' : 'dv-tab dv-inactive-tab'}
      onClick={onSelect}
      onKeyDown={(event) => {
        if (event.key === 'ArrowRight') {
          event.preventDefault()
          onMove(1)
        } else if (event.key === 'ArrowLeft') {
          event.preventDefault()
          onMove(-1)
        } else if (event.key === 'Home') {
          event.preventDefault()
          onJump('start')
        } else if (event.key === 'End') {
          event.preventDefault()
          onJump('end')
        } else if (event.key === 'Delete' || event.key === 'Backspace') {
          event.preventDefault()
          onClose()
        }
      }}
    >
      <div className="dv-default-tab" data-active={selected}>
        <span id={channelDomId(reviewKey, id, 'label')} className="dv-default-tab-content tab-title">
          <span aria-hidden>{icon}</span>
          {title}
        </span>
        <button
          type="button"
          className="dv-default-tab-action"
          aria-label={`Cerrar ${title}`}
          onPointerDown={(event) => event.preventDefault()}
          onClick={(event) => {
            event.preventDefault()
            event.stopPropagation()
            onClose()
          }}
        >
          <CloseOutlined />
        </button>
      </div>
    </div>
  )
}

function LogBody({ id, model, nodeId }: { id: SegmentId; model: LogModel; nodeId: string | null }) {
  if (id === 'diario') return <Diary notes={model.notes} journal={model.journal} />
  if (id === 'consola') {
    if (!model.console) return <Unavailable label="Consola" text="No hay consola disponible para esta review." />
    return <ConsoleChannel endpoint={endpoint(model.base, 'console')} />
  }
  if (id === 'razonamiento') {
    if (!model.reasoning) {
      return <Unavailable label="Razonamiento" text="No hay razonamiento disponible para esta review." />
    }
    return <ReasoningChannel endpoint={endpoint(model.base, 'reasoning')} nodeId={nodeId} />
  }
  if (!model.claudeEvents) {
    return <Unavailable label="Transcripción de Claude" text="No hay transcripción disponible para esta review." />
  }
  return (
    <ClaudeChannel
      endpoint={endpoint(model.base, 'claude/events')}
      download={model.claudeDownload ? endpoint(model.base, 'claude/download') : null}
    />
  )
}

function Unavailable({ label, text }: { label: string; text: string }) {
  return (
    <section aria-label={label} style={{ minHeight: 0, padding: '8px 12px' }}>
      <p style={{ margin: 0, color: 'var(--ant-color-text-secondary)' }}>{text}</p>
    </section>
  )
}

function actionIds(model: LogModel): SegmentId[] {
  const ids: SegmentId[] = ['diario', 'razonamiento']
  if (model.console) ids.push('consola')
  if (model.claudeEvents) ids.push('transcripcion')
  return ids
}

function tabLook(id: string, tabs: readonly ReviewLogTab[]): { title: string; icon: ReactNode } {
  if (isChannel(id)) return CHANNELS[id]
  const source = sourceOf(id)
  const tab = tabs.find((item) => item.id === source)
  return { title: tab?.title ?? id, icon: <FileTextOutlined /> }
}

function openChannel(strip: Strip, id: string): Strip {
  if (strip.open.includes(id)) return { open: strip.open, active: id }
  return { open: [...strip.open, id], active: id }
}

function closeChannel(strip: Strip, id: string): Strip {
  const index = strip.open.indexOf(id)
  if (index === -1) return strip
  const open = strip.open.filter((tab) => tab !== id)
  if (strip.active !== id) return { open, active: strip.active }
  return { open, active: open[index] ?? open[index - 1] ?? null }
}

function moveActive(strip: Strip, delta: number): Strip {
  if (strip.active === null || strip.open.length === 0) return strip
  const index = strip.open.indexOf(strip.active)
  const next = strip.open[(index + delta + strip.open.length) % strip.open.length]
  return next === undefined ? strip : { open: strip.open, active: next }
}

function jumpActive(strip: Strip, edge: 'start' | 'end'): Strip {
  if (strip.open.length === 0) return strip
  const active = edge === 'start' ? strip.open[0] : strip.open[strip.open.length - 1]
  return active === undefined ? strip : { open: strip.open, active }
}

function channelDomId(reviewKey: string | undefined, id: string, part: 'tab' | 'panel' | 'label'): string {
  const key = (reviewKey ?? 'sin-clave').replace(/[^a-zA-Z0-9_-]/g, '-')
  const tab = id.replace(/[^a-zA-Z0-9_-]/g, '-')
  return `review-log-${key}-${tab}-${part}`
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

  const streamExplains = status === 'connecting' || status === 'unavailable' || status === 'error'
  return (
    <Channel label="Razonamiento" status={streamStatusText(status, REASONING_SUBJECT)}>
      {blocks.length === 0 ? (
        streamExplains ? null : (
          <p style={{ margin: 0, color: 'var(--ant-color-text-secondary)' }}>
            Todavía no hay razonamiento de los revisores.
          </p>
        )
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
