import { act, fireEvent, render, screen } from '@testing-library/react'
import { ConfigProvider } from 'antd'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { ReviewLog, type ReviewLogProps } from '@/panels/desk/ReviewLog'
import { clearReviewSession, publishReviewSession, type ReviewSession } from '@/panels/desk/reviewSession'

const KEY = 'cqm/emotivoo-v2:42:abc123:panel'

class FakeEventSource {
  static instances: FakeEventSource[] = []

  readonly url: string
  readyState = 0
  onopen: (() => void) | null = null
  onerror: (() => void) | null = null
  private readonly listeners = new Map<string, Array<(event: MessageEvent<string>) => void>>()

  constructor(url: string) {
    this.url = url
    FakeEventSource.instances.push(this)
  }

  addEventListener(name: string, handler: (event: MessageEvent<string>) => void): void {
    const current = this.listeners.get(name) ?? []
    current.push(handler)
    this.listeners.set(name, current)
  }

  open(): void {
    this.readyState = 1
    this.onopen?.()
  }

  emit(name: string, data: unknown): void {
    const payload = typeof data === 'string' ? data : JSON.stringify(data)
    const event = new MessageEvent(name, { data: payload })
    for (const handler of this.listeners.get(name) ?? []) handler(event)
  }

  close(): void {
    this.readyState = 2
  }
}

function renderLog(props: ReviewLogProps = {}) {
  return render(
    <ConfigProvider>
      <ReviewLog {...props} />
    </ConfigProvider>,
  )
}

function choose(name: string) {
  fireEvent.click(screen.getByRole('radio', { name }))
}

describe('panel del log', () => {
  beforeEach(() => {
    clearReviewSession()
    FakeEventSource.instances = []
    vi.stubGlobal('EventSource', FakeEventSource)
  })

  afterEach(() => {
    clearReviewSession()
    vi.unstubAllGlobals()
  })

  it('sin flags solo está el diario', () => {
    renderLog({ notes: ['  nota  ', ''], journal: ['', 'línea del worker'] })

    const diary = screen.getByRole('region', { name: 'Diario' })
    expect(diary.querySelector('pre')?.textContent).toBe('nota\n\nlínea del worker')
    expect(screen.queryByRole('radiogroup')).not.toBeInTheDocument()
    expect(screen.queryByRole('radio', { name: 'Consola' })).not.toBeInTheDocument()
    expect(screen.queryByRole('radio', { name: 'Razonamiento' })).not.toBeInTheDocument()
    expect(screen.queryByRole('radio', { name: 'Transcripción' })).not.toBeInTheDocument()
    expect(screen.queryByTestId('review-console')).not.toBeInTheDocument()
    expect(FakeEventSource.instances).toHaveLength(0)
  })

  it('sin anotaciones lo dice', () => {
    renderLog()
    expect(screen.getByRole('region', { name: 'Diario' })).toHaveTextContent(
      'No hay anotaciones de esta review.',
    )
  })

  it('con console_available aparece el segmento y sin él no', () => {
    const { rerender } = renderLog({
      notes: ['nota de la review'],
      journal: [],
      console_available: true,
    })

    expect(screen.getByRole('radio', { name: 'Diario' })).toBeChecked()
    expect(screen.getByRole('radio', { name: 'Consola' })).toBeInTheDocument()
    expect(screen.getByRole('region', { name: 'Diario' })).toHaveTextContent('nota de la review')
    expect(screen.queryByTestId('review-console')).not.toBeInTheDocument()
    expect(FakeEventSource.instances).toHaveLength(0)

    rerender(
      <ConfigProvider>
        <ReviewLog notes={['nota de la review']} journal={[]} console_available={false} />
      </ConfigProvider>,
    )

    expect(screen.queryByRole('radio', { name: 'Consola' })).not.toBeInTheDocument()
    expect(screen.queryByRole('radiogroup')).not.toBeInTheDocument()
    expect(screen.getByRole('region', { name: 'Diario' })).toHaveTextContent('nota de la review')
  })

  it('el razonamiento y la transcripción solo aparecen si el detalle los tiene', () => {
    const { rerender } = renderLog({
      reasoning_available: false,
      claude: { available: true, events_available: false, download_available: true },
    })
    expect(screen.queryByRole('radio', { name: 'Razonamiento' })).not.toBeInTheDocument()
    expect(screen.queryByRole('radio', { name: 'Transcripción' })).not.toBeInTheDocument()

    rerender(
      <ConfigProvider>
        <ReviewLog
          reasoning_available
          claude={{ available: true, events_available: true, download_available: true }}
        />
      </ConfigProvider>,
    )
    expect(screen.getByRole('radio', { name: 'Razonamiento' })).toBeInTheDocument()
    expect(screen.getByRole('radio', { name: 'Transcripción' })).toBeInTheDocument()
    expect(screen.queryByTestId('review-reasoning')).not.toBeInTheDocument()
    expect(screen.queryByTestId('claude-events')).not.toBeInTheDocument()
  })

  it('lee los canales de la sesión cuando el detalle los trae', () => {
    publishReviewSession({
      reviewKey: KEY,
      detail: {
        notes: ['nota de la sesión'],
        journal: ['journal de la sesión'],
        console_available: true,
        reasoning_available: false,
        claude: { available: true, events_available: false, download_available: false },
      } as ReviewSession['detail'],
    })
    renderLog()

    expect(screen.getByRole('region', { name: 'Diario' })).toHaveTextContent('nota de la sesión')
    expect(screen.getByRole('region', { name: 'Diario' })).toHaveTextContent('journal de la sesión')
    expect(screen.getByRole('radio', { name: 'Consola' })).toBeInTheDocument()
    expect(screen.queryByRole('radio', { name: 'Razonamiento' })).not.toBeInTheDocument()
    expect(screen.queryByRole('radio', { name: 'Transcripción' })).not.toBeInTheDocument()

    choose('Consola')
    expect(FakeEventSource.instances[0]?.url).toBe(
      '/api/reviews/cqm/emotivoo-v2%3A42%3Aabc123%3Apanel/console',
    )
  })

  it('el diario antepone la entrada de cada nodo', () => {
    publishReviewSession({
      reviewKey: KEY,
      detail: {
        trace: {
          nodes: [
            {
              name: 'scope',
              entered_at: '2026-12-07T10:00:00.000Z',
              started_at: '2026-12-07T10:00:04.000Z',
              tokens: 0,
              output: '2 ficheros',
            },
          ],
        },
        running: [],
      },
    })
    renderLog({ notes: ['nota de la sesión'], journal: [] })
    const diary = screen.getByRole('region', { name: 'Diario' })
    expect(diary).toHaveTextContent('Alcance')
    expect(diary).toHaveTextContent('4 s')
    expect(diary).toHaveTextContent('0 tokens')
    expect(diary).toHaveTextContent('2 ficheros')
    expect(diary).toHaveTextContent('nota de la sesión')
  })

  it('razonamiento enseña todos los nodos y, con uno elegido, solo el suyo', () => {
    const { rerender } = renderLog({ reasoning_available: true, reviewKey: KEY, nodeId: null })
    choose('Razonamiento')
    const source = FakeEventSource.instances[0]
    act(() => {
      source?.open()
      source?.emit('start', { role: 'correctness', batch: 1, total: 1, meta: { node: 'reviewer' } })
      source?.emit('reasoning', { role: 'correctness', batch: 1, total: 1, text: 'piensa el revisor' })
      source?.emit('start', { role: 'security', batch: 1, total: 1, meta: { node: 'reviewer' } })
      source?.emit('reasoning', { role: 'security', batch: 1, total: 1, text: 'mira la seguridad' })
      source?.emit('start', { role: 'verifier', batch: 1, total: 1, meta: {} })
      source?.emit('reasoning', { role: 'verifier', batch: 1, total: 1, text: 'duda el verificador' })
    })
    expect(screen.getByTestId('review-reasoning')).toHaveTextContent('piensa el revisor')
    expect(screen.getByTestId('review-reasoning')).toHaveTextContent('mira la seguridad')
    expect(screen.getByTestId('review-reasoning')).toHaveTextContent('duda el verificador')

    rerender(
      <ConfigProvider>
        <ReviewLog reasoning_available reviewKey={KEY} nodeId="reviewer" />
      </ConfigProvider>,
    )
    expect(screen.getByTestId('review-reasoning')).toHaveTextContent('piensa el revisor')
    expect(screen.getByTestId('review-reasoning')).toHaveTextContent('mira la seguridad')
    expect(screen.getByTestId('review-reasoning')).not.toHaveTextContent('duda el verificador')

    rerender(
      <ConfigProvider>
        <ReviewLog reasoning_available reviewKey={KEY} nodeId="scope" />
      </ConfigProvider>,
    )
    expect(screen.getByRole('region', { name: 'Razonamiento' })).toHaveTextContent(
      'Este nodo no dejó razonamiento.',
    )

    rerender(
      <ConfigProvider>
        <ReviewLog reasoning_available reviewKey={KEY} nodeId="correctness" />
      </ConfigProvider>,
    )
    expect(screen.getByTestId('review-reasoning')).toHaveTextContent('piensa el revisor')
    expect(screen.getByTestId('review-reasoning')).not.toHaveTextContent('mira la seguridad')
    expect(screen.getByTestId('review-reasoning')).not.toHaveTextContent('duda el verificador')
  })

  it('la consola abre el SSE codificado y lo cierra al volver al diario', () => {
    renderLog({ notes: ['nota'], console_available: true, reviewKey: KEY })
    expect(FakeEventSource.instances).toHaveLength(0)

    choose('Consola')
    const source = FakeEventSource.instances[0]
    expect(source?.url).toBe(`/api/reviews/cqm/emotivoo-v2%3A42%3Aabc123%3Apanel/console`)
    expect(screen.getByRole('status')).toHaveTextContent('Conectando con la consola…')

    act(() => {
      source?.open()
      source?.emit('line', { seq: 1, stream: 'stdout', text: 'npm test' })
    })
    expect(screen.getByTestId('review-console')).toHaveTextContent('npm test')
    expect(screen.getByRole('status')).toHaveTextContent('En vivo')

    choose('Diario')
    expect(source?.readyState).toBe(2)
    expect(screen.queryByTestId('review-console')).not.toBeInTheDocument()
    expect(screen.getByRole('region', { name: 'Diario' })).toHaveTextContent('nota')
    expect(FakeEventSource.instances).toHaveLength(1)
  })
})
