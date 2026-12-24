import { useRef, useState, type FormEvent } from 'react'
import { App, Button, Input, Splitter } from 'antd'
import type { DockviewApi } from 'dockview-react'

import { api, ApiError } from '@/api/client'
import { NODE_SPECS } from '@/config/nodes'
import { useWorkspace } from '@/config/workspace'
import { GraphCanvas, type Engine } from '@/graph'
import { nodeDetail } from '@/panels/desk/nodeDetail'
import { openGoldsetCards } from '@/panels/desk/reviewTabs'
import { requestReviewsRefresh } from '@/panels/desk/reviews'
import { NodeDetailView } from '@/panels/desk/ReviewSide'
import { useSession } from '@/session/session'

/** Respuesta de `POST /api/launch`. Aún no hay `review_key`: el worker lee el commit. */
interface LaunchResult {
  status: string
  repo: string
  pr_id: number
  pipeline_id: string
  engine: string
  actor: string
}

function publishedEngine(value: unknown): Engine {
  return value === 'claude' ? 'claude' : 'llm'
}

function publishedPersonas(
  published: Readonly<Record<string, unknown>> | null,
): string[] | undefined {
  if (published == null || published.review_engine === 'claude') return undefined
  const names = NODE_SPECS.filter((spec) => spec.node === 'reviewer' && spec.engine === 'llm')
    .filter((spec) => {
      const model = published[spec.model]
      return typeof model === 'string' && model !== '' && model !== 'off'
    })
    .map((spec) => spec.id)
  return names.length > 0 ? names : undefined
}

interface GoldsetRun {
  case: string
  review_key: string
}

interface GoldsetLaunch {
  runs: GoldsetRun[]
}

function failureReason(caught: unknown): string {
  if (caught instanceof ApiError) {
    const body = caught.detail
    if (typeof body === 'string' && body.trim() !== '') return body
    if (typeof body === 'object' && body !== null && 'detail' in body) {
      const detail = body.detail
      if (typeof detail === 'string' && detail.trim() !== '') return detail
    }
  }
  if (caught instanceof Error && caught.message.trim() !== '' && !caught.message.startsWith('HTTP ')) {
    return caught.message
  }
  return 'No se pudo lanzar la review.'
}

export function LaunchCard({ containerApi }: { containerApi?: DockviewApi } = {}) {
  const { notification, modal } = App.useApp()
  const { isOperador } = useSession()
  const workspace = useWorkspace()
  const example = workspace.mode === 'example'
  const published = workspace.document?.initial ?? null
  const motor = publishedEngine(published?.review_engine)
  const personas = publishedPersonas(published)
  const [url, setUrl] = useState('')
  const [pending, setPending] = useState(false)
  const [nodeId, setNodeId] = useState<string | null>(null)
  // El submit y un segundo clic pueden llegar antes de que el botón se deshabilite.
  const busy = useRef(false)
  const confirming = useRef(false)

  async function send() {
    if (busy.current) return
    if (example) {
      notification.info({ title: 'En el ejemplo no se arranca.' })
      return
    }
    const trimmed = url.trim()
    if (trimmed === '') return
    busy.current = true
    setPending(true)
    try {
      const result = await api.post<LaunchResult>('/api/launch', { url: trimmed })
      setUrl('')
      notification.success({
        title: 'Review encolada',
        description: `${result.repo}#${result.pr_id}`,
      })
      requestReviewsRefresh()
    } catch (caught) {
      notification.error({
        title: 'No se pudo lanzar',
        description: failureReason(caught),
        duration: 0,
      })
    } finally {
      busy.current = false
      setPending(false)
    }
  }

  async function sendGoldset() {
    if (busy.current) return
    busy.current = true
    setPending(true)
    try {
      const result = await api.post<GoldsetLaunch>('/api/goldset/launch', { confirm: true })
      const runs = Array.isArray(result.runs) ? result.runs : []
      const keys = runs.map((run) => run.review_key).filter((key) => key !== '')
      if (containerApi !== undefined && keys.length > 0) openGoldsetCards(containerApi, keys)
      requestReviewsRefresh()
      const names = runs
        .map((run) => run.case)
        .filter((name) => name !== '')
        .join(', ')
      notification.success({
        title: 'Casos de referencia encolados',
        description: names === '' ? 'Cada caso tiene su ficha.' : names,
      })
    } catch (caught) {
      notification.error({
        title: 'No se pudieron lanzar los casos de referencia',
        description: failureReason(caught),
        duration: 0,
      })
    } finally {
      busy.current = false
      setPending(false)
    }
  }

  function askGoldset() {
    if (busy.current || confirming.current) return
    if (example) {
      notification.info({ title: 'En el ejemplo no se arranca.' })
      return
    }
    confirming.current = true
    modal.confirm({
      title: 'Lanzar los casos de referencia',
      content:
        'Cada caso entra en la cola como una review, con los modelos publicados, y gasta tokens. No se escribe en el repositorio.',
      okText: 'Lanzar',
      cancelText: 'Cancelar',
      onOk: () => {
        confirming.current = false
        void sendGoldset()
      },
      onCancel: () => {
        confirming.current = false
      },
    })
  }

  function submit(event: FormEvent) {
    event.preventDefault()
    void send()
  }

  return (
    <div
      style={{
        display: 'flex',
        flexDirection: 'column',
        height: '100%',
        minHeight: 0,
        overflow: 'hidden',
      }}
    >
      {isOperador ? (
        <form
          onSubmit={submit}
          style={{
            flex: '0 0 auto',
            display: 'flex',
            flexWrap: 'wrap',
            gap: 8,
            alignItems: 'center',
            padding: '8px 12px',
          }}
        >
          <Input
            aria-label="URL del pull request"
            type="url"
            autoComplete="off"
            placeholder="https://github.com/org/repo/pull/123"
            value={url}
            disabled={pending}
            onChange={(event) => setUrl(event.target.value)}
            style={{ flex: '1 1 auto', minWidth: 0 }}
          />
          <Button
            type="primary"
            htmlType="submit"
            loading={pending}
            disabled={pending || url.trim() === ''}
            style={{ flex: '0 0 auto' }}
          >
            Lanzar review
          </Button>
          <Button htmlType="button" disabled={pending} onClick={askGoldset} style={{ flex: '0 0 auto' }}>
            Lanzar los casos de referencia
          </Button>
        </form>
      ) : null}
      <div style={{ flex: '1 1 auto', minHeight: 0, height: '100%', overflow: 'hidden' }}>
        {nodeId === null ? (
          <GraphCanvas motor={motor} personas={personas} onNodeClick={setNodeId} />
        ) : (
          <Splitter orientation="horizontal" style={{ height: '100%', minHeight: 0 }}>
            <Splitter.Panel defaultSize="62%" min="20%" style={{ minHeight: 0, overflow: 'hidden' }}>
              <div style={{ height: '100%', minHeight: 0, overflow: 'hidden' }}>
                <GraphCanvas motor={motor} personas={personas} onNodeClick={setNodeId} />
              </div>
            </Splitter.Panel>
            <Splitter.Panel min="16%" style={{ minHeight: 0, overflow: 'auto', padding: '8px 12px' }}>
              <Button type="link" size="small" style={{ paddingInline: 0 }} onClick={() => setNodeId(null)}>
                Cerrar el plan
              </Button>
              <NodeDetailView
                model={nodeDetail({
                  nodeId,
                  detail: { engine: motor },
                  published,
                  personas,
                })}
              />
            </Splitter.Panel>
          </Splitter>
        )}
      </div>
    </div>
  )
}
