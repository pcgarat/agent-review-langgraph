import { useRef, useState, type FormEvent } from 'react'
import { App, Button, Input } from 'antd'

import { api, ApiError } from '@/api/client'
import { useWorkspace } from '@/config/workspace'
import { GraphCanvas, type Engine } from '@/graph'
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

export function LaunchCard() {
  const { notification } = App.useApp()
  const { isOperador } = useSession()
  const motor = publishedEngine(useWorkspace().document?.initial.review_engine)
  const [url, setUrl] = useState('')
  const [pending, setPending] = useState(false)
  // El submit y un segundo clic pueden llegar antes de que el botón se deshabilite.
  const busy = useRef(false)

  async function send() {
    if (busy.current) return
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
        </form>
      ) : null}
      <div style={{ flex: '1 1 auto', minHeight: 0, height: '100%', overflow: 'hidden' }}>
        <GraphCanvas motor={motor} />
      </div>
    </div>
  )
}
