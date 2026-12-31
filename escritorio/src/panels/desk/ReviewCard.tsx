import { useCallback, useEffect, useLayoutEffect, useRef, useState, type CSSProperties, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { Alert, Button, Flex, Menu, Skeleton, Splitter, Typography } from 'antd'
import type { IDockviewPanelProps } from 'dockview-react'

import { api, ApiError } from '@/api/client'
import { NODE_SPECS } from '@/config/nodes'
import { GraphCanvas, type Engine, type GraphShape, type GraphTrace } from '@/graph'
import { NODE_LABELS, PERSONA_LABELS } from '@/graph/maps'
import { measuresWithPersonas, tuneOf } from '@/graph/nodeMeasures'
import type { LaunchSnapshot } from '@/panels/desk/Photo'
import { ReviewCommands, type ReviewCommandDetail } from '@/panels/desk/ReviewCommands'
import { ReviewFacts } from '@/panels/desk/ReviewFacts'
import type { ReviewAccount } from '@/panels/desk/reviewFacts'
import { NodeActivityLog } from '@/panels/desk/NodeActivityLog'
import { ReviewLog, type ClaudeChannel } from '@/panels/desk/ReviewLog'
import { ReviewPauseLink } from '@/panels/desk/ReviewPauseLink'
import { clearReviewSession, getReviewSession, publishReviewSession } from '@/panels/desk/reviewSession'
import { ReviewSide } from '@/panels/desk/ReviewSide'
import type { PanelParams } from '@/workspace/registry'

import './nodeActivity.css'

/** La clave lleva `/` y `:`; se codifica por segmento, igual que la SPA. */
function reviewPath(reviewKey: string): string {
  return `/api/reviews/${reviewKey.split('/').map(encodeURIComponent).join('/')}`
}

const POLL_MS = 2000

const WHEN = new Intl.DateTimeFormat('es-ES', { dateStyle: 'short', timeStyle: 'medium' })

interface ReviewTracePayload {
  state: string
  nodes: {
    name: string
    entered_at?: string | null
    closed_at?: string | null
    waited?: boolean
    summary?: Record<string, number> | null
    tokens?: number
    cached_tokens?: number | null
    stream_cuts?: number
    output?: string
    readings?: unknown
    tool_usage?: unknown
    tokens_spent?: unknown
    discarded?: { stage?: string; id?: string | null; title?: string | null; reason?: string }[]
  }[]
  next: string[]
  updated_at: string | null
  started_at?: string | null
  pause_kind?: string | null
  pr_url?: string
  source_branch?: string
  tokens?: number
  token_limit?: number | null
  findings?: number
  tally?: ReviewAccount['tally']
  retries?: number
  reads?: ReviewAccount['reads']
  shape?: GraphShape | null
  reviewers?: {
    name: string
    executed?: boolean | null
    tokens?: number
    cached_tokens?: number | null
  }[]
}

interface ReviewDetail {
  review_key: string
  trace: ReviewTracePayload | null
  in_dead?: boolean
  tracked?: boolean
  paused?: { kind?: string | null; pause_kind?: string | null; pause_id?: string } | null
  notes: string[]
  journal: string[]
  engine?: string
  models?: Record<string, string | null>
  pinned_drift?: string | null
  running?: { node: string }[]
  launch: LaunchSnapshot | null
  dial_segments?: unknown[]
  console_available?: boolean
  reasoning_available?: boolean
  claude?: ClaudeChannel | null
  /** Hilo de la review en LangSmith (079 D9). Nulo sin dial o sin URL publicada. */
  langsmith_url?: string | null
}

const OPEN_LOG = '36%'
const BAR_HEIGHT = 48

const column: CSSProperties = {
  display: 'flex',
  flexDirection: 'column',
  height: '100%',
  minHeight: 0,
  overflow: 'hidden',
}

export function ReviewCard({ params, containerApi }: IDockviewPanelProps<PanelParams>) {
  const reviewKey = params.panel === 'review' ? params.reviewKey : undefined
  const { data, error, pending, retry, reload } = useReviewDetail(reviewKey)
  const [nodeId, setNodeId] = useState<string | null>(null)
  const [logs, setLogs] = useState<NodeLogTab[]>([])
  const [reveal, setReveal] = useState<{ id: string; token: number } | null>(null)
  const [menu, setMenu] = useState<{ nodeId: string; x: number; y: number } | null>(null)
  const [logOpen, setLogOpen] = useState(true)
  const [bottomSize, setBottomSize] = useState<number | string>(OPEN_LOG)
  const [barHeight, setBarHeight] = useState(BAR_HEIGHT)
  const openSize = useRef<number | string>(OPEN_LOG)
  const logSlot = useRef<HTMLDivElement>(null)
  const nodeKey = useRef(reviewKey)
  if (nodeKey.current !== reviewKey) {
    nodeKey.current = reviewKey
    setNodeId(null)
    setLogs([])
    setReveal(null)
    setMenu(null)
    setLogOpen(true)
    setBottomSize(OPEN_LOG)
    openSize.current = OPEN_LOG
  }

  const onLogExpanded = useCallback((expanded: boolean) => {
    setLogOpen(expanded)
    setBottomSize(expanded ? openSize.current : barHeight)
  }, [barHeight])

  const onSplit = useCallback((sizes: number[]) => {
    const bottom = sizes[1]
    if (bottom === undefined || bottom < 120) return
    openSize.current = bottom
    setBottomSize(bottom)
  }, [])

  useEffect(() => {
    const slot = logSlot.current
    if (slot === null || logOpen) return
    const read = () => {
      const next = Math.ceil(slot.scrollHeight)
      if (next > 0 && next < 120) setBarHeight(next)
    }
    read()
    const observer = new ResizeObserver(read)
    observer.observe(slot)
    return () => observer.disconnect()
  }, [logOpen])

  useEffect(() => {
    if (!logOpen) setBottomSize(barHeight)
  }, [barHeight, logOpen])

  useEffect(() => {
    if (!hasKey(reviewKey)) {
      clearReviewSession()
      return
    }
    if (data === null) return
    publishReviewSession({ reviewKey, detail: data })
  }, [data, reviewKey])

  useEffect(() => {
    const key = reviewKey
    return () => {
      if (!hasKey(key) || getReviewSession()?.reviewKey === key) clearReviewSession()
    }
  }, [reviewKey])

  if (reviewKey === undefined || reviewKey === '') {
    return (
      <div className="panel-scroll">
        <Typography.Text>Elige una review</Typography.Text>
      </div>
    )
  }

  const drift = data?.pinned_drift

  return (
    <div style={column}>
      <Flex gap={12} wrap align="baseline" style={{ flex: '0 0 auto', padding: '8px 12px' }}>
        <Typography.Text code>{reviewKey}</Typography.Text>
        {data ? (
          <>
            <Typography.Text>Motor {engineText(data.engine, data.models)}</Typography.Text>
            <Typography.Text>Estado {stateText(data)}</Typography.Text>
            {data.trace ? (
              <Typography.Text>{traceClock(data.trace.updated_at) ?? 'sin hora'}</Typography.Text>
            ) : null}
            {typeof data.langsmith_url === 'string' && data.langsmith_url !== '' ? (
              <Typography.Link href={data.langsmith_url} target="_blank" rel="noreferrer noopener">
                Abrir en LangSmith
              </Typography.Link>
            ) : null}
          </>
        ) : null}
      </Flex>
      {typeof drift === 'string' && drift !== '' ? (
        <div style={{ flex: '0 0 auto', padding: '0 12px 8px' }}>
          <Alert type="warning" showIcon title={withCode(drift)} />
        </div>
      ) : null}
      {error !== null && data !== null ? (
        <div style={{ flex: '0 0 auto', padding: '0 12px 8px' }}>
          <ReadError message={error} onRetry={retry} />
        </div>
      ) : null}
      {pending ? <LoadingBody /> : null}
      {data === null && error !== null && !pending ? (
        <div style={{ flex: '0 0 auto', padding: '0 12px 8px' }}>
          <ReadError message={error} onRetry={retry} />
        </div>
      ) : null}
      {data !== null ? (
        <>
          {/* El lienzo queda encima del diario: sin minHeight 0 crece y lo empuja. */}
          <Splitter orientation="vertical" style={{ flex: '1 1 auto', minHeight: 0 }} onResize={onSplit}>
            <Splitter.Panel defaultSize="64%" min="24%" style={{ minHeight: 0, overflow: 'hidden' }}>
              <Splitter orientation="horizontal" style={{ height: '100%', minHeight: 0 }}>
                <Splitter.Panel defaultSize="62%" min="20%" style={{ minHeight: 0, overflow: 'hidden' }}>
                  <div style={{ height: '100%', minHeight: 0, overflow: 'hidden' }}>
                    <GraphCanvas
                      motor={canvasEngine(data.engine)}
                      traza={graphTrace(data)}
                      forma={graphShape(data.trace)}
                      elegido={nodeId}
                      medidas={measuresWithPersonas(data.trace?.nodes ?? [], data.trace?.reviewers ?? [])}
                      centerKey={reviewKey}
                      onNodeClick={setNodeId}
                      onNodeContextMenu={(id, point) => setMenu({ nodeId: id, ...point })}
                      personas={reviewerPersonas(data.engine, data.models)}
                    />
                  </div>
                </Splitter.Panel>
                <Splitter.Panel min="16%" style={{ minHeight: 0, overflow: 'hidden' }}>
                  <div style={{ height: '100%', minHeight: 0, overflow: 'auto', padding: '8px 12px' }}>
                    {nodeId === null ? (
                      <ReviewFacts account={accountOf(data)} />
                    ) : (
                      <ReviewSide
                        nodeId={nodeId}
                        reviewKey={reviewKey}
                        personas={reviewerPersonas(data.engine, data.models)}
                        onPhoto={() => setNodeId(null)}
                      />
                    )}
                  </div>
                </Splitter.Panel>
              </Splitter>
            </Splitter.Panel>
            <Splitter.Panel
              size={logOpen ? bottomSize : barHeight}
              min={logOpen ? 120 : barHeight}
              max={logOpen ? '70%' : barHeight}
              resizable={logOpen}
              style={{ minHeight: 0, overflow: 'hidden' }}
            >
              <div
                ref={logSlot}
                data-testid="review-bottom"
                data-open={logOpen ? 'true' : 'false'}
                style={{ height: logOpen ? '100%' : 'auto', minHeight: 0 }}
              >
                <ReviewLog
                  key={reviewKey}
                  reviewKey={reviewKey}
                  nodeId={nodeId}
                  notes={data.notes ?? []}
                  journal={data.journal ?? []}
                  console_available={data.console_available === true}
                  reasoning_available={data.reasoning_available === true}
                  claude={data.claude ?? null}
                  tabs={logs.map((log) => ({
                    id: log.id,
                    title: `Log de ${log.title}`,
                    content: (
                      <NodeActivityLog
                        nodeId={log.id}
                        reviewKey={reviewKey}
                        reasoningAvailable={data.reasoning_available === true}
                      />
                    ),
                  }))}
                  reveal={reveal}
                  onCloseTab={(id) => setLogs((current) => current.filter((item) => item.id !== id))}
                  onExpandedChange={onLogExpanded}
                />
              </div>
            </Splitter.Panel>
          </Splitter>
          <NodeContextMenu
            menu={menu}
            onClose={() => setMenu(null)}
            onOpen={(id) => {
              const title = PERSONA_LABELS[id] ?? NODE_LABELS[id] ?? id
              setLogs((current) => (current.some((item) => item.id === id) ? current : [...current, { id, title }]))
              setLogOpen(true)
              setBottomSize(openSize.current)
              setReveal({ id, token: Date.now() })
              setMenu(null)
            }}
          />
        </>
      ) : null}
      <ReviewCommands
        reviewKey={reviewKey}
        detail={data === null ? null : commandDetail(data)}
        onSettled={reload}
      />
      <ReviewPauseLink
        reviewKey={reviewKey}
        detail={data === null ? null : pauseDetail(data)}
        api={containerApi}
      />
    </div>
  )
}

interface NodeLogTab {
  id: string
  title: string
}

function NodeContextMenu({
  menu,
  onClose,
  onOpen,
}: {
  menu: { nodeId: string; x: number; y: number } | null
  onClose: () => void
  onOpen: (nodeId: string) => void
}) {
  const frame = useRef<HTMLDivElement>(null)
  const closeRef = useRef(onClose)
  closeRef.current = onClose
  const [place, setPlace] = useState<{ menu: NonNullable<typeof menu>; left: number; top: number } | null>(null)

  useLayoutEffect(() => {
    const node = frame.current
    if (menu === null || node === null) return
    const rect = node.getBoundingClientRect()
    const size = { width: rect.width, height: rect.height }
    const viewport = { width: window.innerWidth, height: window.innerHeight }
    setPlace({ menu, ...fitMenu(menu, size, viewport) })
  }, [menu])

  useEffect(() => {
    if (menu === null) return
    frame.current?.querySelector<HTMLElement>('[role="menuitem"]')?.focus()
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') closeRef.current()
    }
    const onPointer = (event: PointerEvent) => {
      const target = event.target
      if (target instanceof Node && frame.current?.contains(target)) return
      closeRef.current()
    }
    window.addEventListener('keydown', onKey)
    window.addEventListener('pointerdown', onPointer)
    return () => {
      window.removeEventListener('keydown', onKey)
      window.removeEventListener('pointerdown', onPointer)
    }
  }, [menu])

  if (menu === null) return null
  const fitted = place?.menu === menu ? place : { left: menu.x, top: menu.y }
  return createPortal(
    <div
      ref={frame}
      role="presentation"
      style={{ position: 'fixed', left: fitted.left, top: fitted.top, zIndex: 80 }}
    >
      <Menu
        selectable={false}
        items={[{ key: 'ver-log', label: 'Ver log' }]}
        onClick={() => onOpen(menu.nodeId)}
      />
    </div>,
    document.body,
  )
}

/** Esquina del menú: si no cabe a la derecha o debajo del punto, va a la izquierda o encima. */
export function fitMenu(
  point: { x: number; y: number },
  size: { width: number; height: number },
  viewport: { width: number; height: number },
): { left: number; top: number } {
  const left = point.x + size.width > viewport.width ? point.x - size.width : point.x
  const top = point.y + size.height > viewport.height ? point.y - size.height : point.y
  return { left: Math.max(0, left), top: Math.max(0, top) }
}

function LoadingBody() {
  return (
    <div
      aria-busy="true"
      aria-label="Cargando la review"
      style={{
        flex: '1 1 auto',
        minHeight: 0,
        display: 'flex',
        gap: 8,
        padding: '0 12px 8px',
      }}
    >
      <Skeleton.Node active style={{ width: '62%', height: '100%', minHeight: 120 }} />
      <div style={{ flex: '1 1 auto', minWidth: 0, minHeight: 0 }}>
        <Skeleton active title paragraph={{ rows: 8 }} />
      </div>
    </div>
  )
}

function ReadError({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <Alert
      type="error"
      showIcon
      title={message}
      action={
        <Button size="small" onClick={onRetry}>
          Reintentar
        </Button>
      }
    />
  )
}

function useReviewDetail(reviewKey: string | undefined) {
  const [data, setData] = useState<ReviewDetail | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(hasKey(reviewKey))
  const held = useRef<ReviewDetail | null>(null)
  const ticket = useRef(0)
  const keyRef = useRef(reviewKey)

  if (keyRef.current !== reviewKey) {
    keyRef.current = reviewKey
    ticket.current += 1
    held.current = null
    setData(null)
    setError(null)
    setLoading(hasKey(reviewKey))
  }

  const load = useCallback(async (key: string) => {
    const mine = ++ticket.current
    try {
      const next = await api.get<ReviewDetail>(reviewPath(key))
      if (ticket.current !== mine || next.review_key !== key) return
      held.current = next
      setData(next)
      setError(null)
    } catch (caught) {
      if (ticket.current !== mine) return
      setError(failureText(caught))
    } finally {
      if (ticket.current === mine) setLoading(false)
    }
  }, [])

  useEffect(() => {
    if (!hasKey(reviewKey)) return
    void load(reviewKey)
    const timer = window.setInterval(() => {
      if (held.current?.trace?.state === 'completed') return
      void load(reviewKey)
    }, POLL_MS)
    return () => {
      ticket.current += 1
      window.clearInterval(timer)
    }
  }, [load, reviewKey])

  const retry = useCallback(() => {
    if (!hasKey(reviewKey)) return
    if (held.current === null) setLoading(true)
    void load(reviewKey)
  }, [load, reviewKey])

  const reload = useCallback(() => {
    if (!hasKey(reviewKey)) return
    void load(reviewKey)
  }, [load, reviewKey])

  return { data, error, pending: loading && data === null && error === null, retry, reload }
}

function pauseDetail(detail: ReviewDetail) {
  return {
    review_key: detail.review_key,
    trace: detail.trace == null ? null : { pause_kind: detail.trace.pause_kind ?? null },
    paused: detail.paused ?? null,
  }
}

function commandDetail(detail: ReviewDetail): ReviewCommandDetail {
  return {
    review_key: detail.review_key,
    trace: detail.trace,
    paused: detail.paused ?? null,
    in_dead: detail.in_dead,
    tracked: detail.tracked,
  }
}

function hasKey(reviewKey: string | undefined): reviewKey is string {
  return reviewKey !== undefined && reviewKey !== ''
}

function failureText(caught: unknown): string {
  if (caught instanceof ApiError) {
    const body = caught.detail
    if (typeof body === 'string' && body.trim() !== '') return body
    if (typeof body === 'object' && body !== null && 'detail' in body) {
      const detail = body.detail
      if (typeof detail === 'string' && detail.trim() !== '') return detail
    }
    if (caught.message.trim() !== '' && !caught.message.startsWith('HTTP ')) return caught.message
  }
  if (caught instanceof Error && caught.message.trim() !== '') return caught.message
  return 'No se pudo leer la review.'
}

function canvasEngine(engine: string | undefined): Engine {
  return engine === 'claude' ? 'claude' : 'llm'
}

function accountOf(detail: ReviewDetail): ReviewAccount | null {
  const trace = detail.trace
  if (trace == null) return null
  return {
    state: trace.state,
    started_at: trace.started_at,
    updated_at: trace.updated_at,
    pr_url: trace.pr_url,
    source_branch: trace.source_branch,
    tokens: trace.tokens,
    token_limit: trace.token_limit,
    findings: trace.findings,
    tally: trace.tally,
    retries: trace.retries,
    reads: trace.reads,
    tune: tuneOf(trace.nodes),
    batchChars: batchChars(detail.launch),
  }
}

function batchChars(launch: LaunchSnapshot | null): number | null {
  const value = launch?.overrides.llm_batch_max_chars
  return typeof value === 'number' && Number.isFinite(value) ? value : null
}

function graphShape(trace: ReviewTracePayload | null): GraphShape | null {
  const shape = trace?.shape
  if (shape == null || shape.nodes.length === 0) return null
  return shape
}

function graphTrace(detail: ReviewDetail): GraphTrace | null {
  const trace = detail.trace
  if (trace === null) return null
  if (trace.state !== 'completed' && trace.state !== 'paused' && trace.state !== 'in_progress') return null
  return {
    state: trace.state,
    nodes: trace.nodes.map((node) => ({ name: node.name })),
    next: trace.next,
    running: (detail.running ?? []).map((item) => item.node),
    reviewers: trace.reviewers,
  }
}

function reviewerPersonas(
  engine: string | undefined,
  models: Record<string, string | null> | undefined,
): string[] | undefined {
  if (engine === 'claude' || models === undefined) return undefined
  const names = NODE_SPECS.filter((spec) => spec.node === 'reviewer' && spec.engine === 'llm')
    .map((spec) => spec.id)
    .filter((id) => {
      const model = models[id]
      return typeof model === 'string' && model !== '' && model !== 'off'
    })
  return names.length > 0 ? names : undefined
}

function engineText(engine: string | undefined, models: Record<string, string | null> | undefined): string {
  if (engine === 'claude') {
    const cli = models?.cli
    return cli ? `Claude · ${cli}` : 'Claude'
  }
  if (engine === 'llm') return 'Revisores'
  if (engine) return engine
  return 'sin motor'
}

function stateText(detail: ReviewDetail): string {
  const state = detail.trace?.state
  if (state === 'completed') return 'terminada'
  if (state === 'paused') return 'en pausa'
  if (state === 'in_progress') return 'en curso'
  if (detail.in_dead) return 'descarte'
  return 'en cola'
}

function traceClock(value: string | null | undefined): string | null {
  if (value == null || value === '') return null
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : WHEN.format(date)
}

function withCode(text: string): ReactNode[] {
  return text.split(/`([^`]+)`/).map((part, index) =>
    index % 2 === 1 ? (
      <Typography.Text code key={index}>
        {part}
      </Typography.Text>
    ) : (
      <span key={index}>{part}</span>
    ),
  )
}
