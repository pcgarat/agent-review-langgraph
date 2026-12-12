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

function openChannel(name: string) {
  fireEvent.click(screen.getByRole('button', { name: `Abrir ${name}` }))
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
    vi.restoreAllMocks()
  })

  it('sin flags solo está el diario', () => {
    renderLog({ notes: ['  nota  ', ''], journal: ['', 'línea del worker'] })

    const diary = screen.getByRole('region', { name: 'Diario' })
    expect(diary.querySelector('pre')?.textContent).toBe('nota\n\nlínea del worker')
    expect(screen.getByRole('tab', { name: 'Diario', selected: true })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Abrir diario' })).not.toHaveAttribute('aria-pressed')
    expect(screen.getByRole('button', { name: 'Abrir razonamiento' })).not.toHaveAttribute('aria-pressed')
    expect(screen.queryByRole('button', { name: 'Abrir consola' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Abrir transcripción' })).not.toBeInTheDocument()
    expect(screen.queryByRole('radiogroup')).not.toBeInTheDocument()
    expect(screen.queryByTestId('review-console')).not.toBeInTheDocument()
    expect(FakeEventSource.instances).toHaveLength(0)
  })

  it('sin anotaciones lo dice', () => {
    renderLog()
    expect(screen.getByRole('region', { name: 'Diario' })).toHaveTextContent(
      'No hay anotaciones de esta review.',
    )
  })

  it('con console_available aparece el icono y sin él no', () => {
    const { rerender } = renderLog({
      notes: ['nota de la review'],
      journal: [],
      console_available: true,
    })

    expect(screen.getByRole('tab', { name: 'Diario', selected: true })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Abrir consola' })).toBeInTheDocument()
    expect(screen.getByRole('region', { name: 'Diario' })).toHaveTextContent('nota de la review')
    expect(screen.queryByTestId('review-console')).not.toBeInTheDocument()
    expect(FakeEventSource.instances).toHaveLength(0)

    rerender(
      <ConfigProvider>
        <ReviewLog notes={['nota de la review']} journal={[]} console_available={false} />
      </ConfigProvider>,
    )

    expect(screen.queryByRole('button', { name: 'Abrir consola' })).not.toBeInTheDocument()
    expect(screen.getByRole('region', { name: 'Diario' })).toHaveTextContent('nota de la review')
  })

  it('el icono de razonamiento abre la pestaña y la transcripción solo si el detalle la tiene', () => {
    const { rerender } = renderLog({
      reasoning_available: false,
      claude: { available: true, events_available: false, download_available: true },
    })
    expect(screen.getByRole('button', { name: 'Abrir razonamiento' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Abrir transcripción' })).not.toBeInTheDocument()

    openChannel('razonamiento')
    expect(screen.getByRole('tab', { name: 'Razonamiento', selected: true })).toBeInTheDocument()
    expect(screen.getByRole('region', { name: 'Razonamiento' })).toHaveTextContent(
      'No hay razonamiento disponible para esta review.',
    )
    expect(FakeEventSource.instances).toHaveLength(0)

    rerender(
      <ConfigProvider>
        <ReviewLog
          reasoning_available
          claude={{ available: true, events_available: true, download_available: true }}
        />
      </ConfigProvider>,
    )
    expect(screen.getByRole('button', { name: 'Abrir transcripción' })).toBeInTheDocument()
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
    expect(screen.getByRole('button', { name: 'Abrir consola' })).toBeInTheDocument()
    expect(screen.queryByRole('tab', { name: 'Razonamiento' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Abrir transcripción' })).not.toBeInTheDocument()

    openChannel('consola')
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
    openChannel('razonamiento')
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

    openChannel('consola')
    const source = FakeEventSource.instances[0]
    expect(source?.url).toBe(`/api/reviews/cqm/emotivoo-v2%3A42%3Aabc123%3Apanel/console`)
    expect(screen.getByRole('status')).toHaveTextContent('Conectando con la consola…')

    act(() => {
      source?.open()
      source?.emit('line', { seq: 1, stream: 'stdout', text: 'npm test' })
    })
    expect(screen.getByTestId('review-console')).toHaveTextContent('npm test')
    expect(screen.getByRole('status')).toHaveTextContent('En vivo')

    openChannel('diario')
    expect(source?.readyState).toBe(2)
    expect(screen.queryByTestId('review-console')).not.toBeInTheDocument()
    expect(screen.getByRole('region', { name: 'Diario' })).toHaveTextContent('nota')
    expect(FakeEventSource.instances).toHaveLength(1)
  })

  it('cerrar el diario lo quita y el icono lo vuelve a abrir', () => {
    const onExpandedChange = vi.fn()
    renderLog({
      notes: ['nota de la review'],
      journal: [],
      reasoning_available: true,
      reviewKey: KEY,
      onExpandedChange,
    })
    expect(onExpandedChange).toHaveBeenCalledWith(true)
    fireEvent.click(screen.getByRole('button', { name: 'Cerrar Diario' }))
    expect(onExpandedChange).toHaveBeenLastCalledWith(false)

    expect(screen.queryByRole('tab', { name: 'Diario' })).not.toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Diario' })).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Abrir diario' })).not.toHaveAttribute('aria-pressed')
    expect(screen.getByRole('tablist', { name: 'Canales de la review' })).toBeInTheDocument()

    openChannel('razonamiento')
    expect(screen.getByRole('tab', { name: 'Razonamiento' })).toBeInTheDocument()
    expect(FakeEventSource.instances).toHaveLength(1)

    fireEvent.click(screen.getByRole('button', { name: 'Cerrar Razonamiento' }))
    expect(sourceClosed(FakeEventSource.instances[0])).toBe(true)
    expect(screen.queryByRole('tab')).not.toBeInTheDocument()

    openChannel('diario')
    expect(screen.getByRole('tab', { name: 'Diario', selected: true })).toBeInTheDocument()
    expect(screen.getByRole('region', { name: 'Diario' })).toHaveTextContent('nota de la review')
  })

  it('ningún icono de canal se anuncia como alternancia', () => {
    renderLog({ console_available: true, claude: { events_available: true } })
    openChannel('razonamiento')
    const toolbar = screen.getByRole('toolbar', { name: 'Abrir un canal' })
    for (const button of toolbar.querySelectorAll('button')) {
      expect(button).not.toHaveAttribute('aria-pressed')
    }
  })

  it('el fallo de una pestaña no tapa las demás y cerrar cierra la que falló', () => {
    vi.spyOn(console, 'error').mockImplementation(() => undefined)
    const onCloseTab = vi.fn()
    const tabs = [{ id: 'verify', title: 'Log de verify', content: <Broken /> }]
    renderLog({ notes: ['nota sana'], reviewKey: KEY, tabs, reveal: { id: 'verify', token: 1 }, onCloseTab })

    expect(screen.getByText('Este panel ha fallado')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('tab', { name: 'Diario' }))
    expect(screen.queryByText('Este panel ha fallado')).not.toBeInTheDocument()
    expect(screen.getByRole('region', { name: 'Diario' })).toHaveTextContent('nota sana')

    fireEvent.click(screen.getByRole('tab', { name: 'Log de verify' }))
    fireEvent.click(screen.getByRole('button', { name: 'Cerrar panel' }))
    expect(onCloseTab).toHaveBeenCalledWith('verify')
    expect(screen.queryByRole('tab', { name: 'Log de verify' })).not.toBeInTheDocument()
    expect(screen.getByRole('tab', { name: 'Diario', selected: true })).toBeInTheDocument()
  })
})

function Broken(): never {
  throw new Error('pestaña rota')
}

function sourceClosed(source: FakeEventSource | undefined): boolean {
  return source?.readyState === 2
}
