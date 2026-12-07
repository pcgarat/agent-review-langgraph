import { useCallback, useEffect, useRef, useState, type CSSProperties, type ReactNode } from 'react'
import { Alert, Button, Flex, Skeleton, Splitter, Typography } from 'antd'
import type { IDockviewPanelProps } from 'dockview-react'

import { api, ApiError } from '@/api/client'
import { selectedProvider } from '@/config/deployment'
import { NODE_SPECS } from '@/config/nodes'
import { useWorkspace } from '@/config/workspace'
import { GraphCanvas, type Engine, type GraphTrace } from '@/graph'
import { Photo, type LaunchSnapshot } from '@/panels/desk/Photo'
import { ReviewCommands } from '@/panels/desk/ReviewCommands'
import { ReviewLog } from '@/panels/desk/ReviewLog'
import { ReviewPauseLink } from '@/panels/desk/ReviewPauseLink'
import { clearReviewSession, getReviewSession, publishReviewSession } from '@/panels/desk/reviewSession'
import { ReviewSide } from '@/panels/desk/ReviewSide'
import type { PanelParams } from '@/workspace/registry'

/** La clave lleva `/` y `:`; se codifica por segmento, igual que la SPA. */
function reviewPath(reviewKey: string): string {
  return `/api/reviews/${reviewKey.split('/').map(encodeURIComponent).join('/')}`
}

const POLL_MS = 2000

const WHEN = new Intl.DateTimeFormat('es-ES', { dateStyle: 'short', timeStyle: 'medium' })

interface ReviewTracePayload {
  state: string
  nodes: { name: string }[]
  next: string[]
  updated_at: string | null
}

interface ReviewDetail {
  review_key: string
  trace: ReviewTracePayload | null
  in_dead?: boolean
  notes: string[]
  journal: string[]
  engine?: string
  models?: Record<string, string | null>
  pinned_drift?: string | null
  running?: { node: string }[]
  launch: LaunchSnapshot | null
  dial_segments?: unknown[]
}

const column: CSSProperties = {
  display: 'flex',
  flexDirection: 'column',
  height: '100%',
  minHeight: 0,
  overflow: 'hidden',
}

export function ReviewCard({ params }: IDockviewPanelProps<PanelParams>) {
  const reviewKey = params.panel === 'review' ? params.reviewKey : undefined
  const document = useWorkspace().document
  const factory = document?.factory ?? {}
  const provider = selectedProvider(document?.deployment?.items ?? [])
  const { data, error, pending, retry } = useReviewDetail(reviewKey)
  const [nodeId, setNodeId] = useState<string | null>(null)
  const nodeKey = useRef(reviewKey)
  if (nodeKey.current !== reviewKey) {
    nodeKey.current = reviewKey
    setNodeId(null)
  }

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
            <Typography.Text>Estado {stateText(data.trace?.state)}</Typography.Text>
            {data.trace ? (
              <Typography.Text>{traceClock(data.trace.updated_at) ?? 'sin hora'}</Typography.Text>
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
          <div style={{ flex: '1 1 auto', minHeight: 0, overflow: 'hidden' }}>
            <Splitter orientation="horizontal" style={{ height: '100%', minHeight: 0 }}>
              <Splitter.Panel defaultSize="62%" min="20%" style={{ minHeight: 0, overflow: 'hidden' }}>
                <div style={{ height: '100%', minHeight: 0, overflow: 'hidden' }}>
                  <GraphCanvas
                    motor={canvasEngine(data.engine)}
                    traza={graphTrace(data)}
                    onNodeClick={setNodeId}
                    personas={reviewerPersonas(data.engine, data.models)}
                  />
                </div>
              </Splitter.Panel>
              <Splitter.Panel min="16%" style={{ minHeight: 0, overflow: 'hidden' }}>
                <div style={{ height: '100%', minHeight: 0, overflow: 'auto', padding: '8px 12px' }}>
                  {nodeId === null ? (
                    <Photo
                      key={reviewKey}
                      launch={data.launch ?? null}
                      factory={factory}
                      dial_segments={data.dial_segments}
                      engine={data.engine}
                      provider={provider}
                    />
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
          </div>
          <div
            style={{
              flex: '0 1 auto',
              maxHeight: '40%',
              minHeight: 0,
              overflow: 'auto',
              borderTop: '1px solid var(--ant-color-border-secondary)',
            }}
          >
            <ReviewLog notes={data.notes ?? []} journal={data.journal ?? []} />
          </div>
        </>
      ) : null}
      <ReviewCommands />
      <ReviewPauseLink />
    </div>
  )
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
    held.current = null
    setData(null)
    setError(null)
    setLoading(hasKey(reviewKey))
  }

  const load = useCallback(async (key: string) => {
    const mine = ++ticket.current
    try {
      const next = await api.get<ReviewDetail>(reviewPath(key))
      if (ticket.current !== mine) return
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
      const state = held.current?.trace?.state
      if (state === 'in_progress' || state === 'paused') void load(reviewKey)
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

  return { data, error, pending: loading && data === null && error === null, retry }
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

function graphTrace(detail: ReviewDetail): GraphTrace | null {
  const trace = detail.trace
  if (trace === null) return null
  if (trace.state !== 'completed' && trace.state !== 'paused' && trace.state !== 'in_progress') return null
  return {
    state: trace.state,
    nodes: trace.nodes.map((node) => ({ name: node.name })),
    next: trace.next,
    running: (detail.running ?? []).map((item) => item.node),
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

function stateText(state: string | undefined): string {
  if (state === 'completed') return 'terminada'
  if (state === 'paused') return 'en pausa'
  if (state === 'in_progress') return 'en curso'
  return 'sin recorrido'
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
