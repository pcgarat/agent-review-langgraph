import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { App, ConfigProvider } from 'antd'
import type { IDockviewPanelProps } from 'dockview-react'
import { beforeEach, vi } from 'vitest'

vi.stubGlobal('matchMedia', (query: string) => ({
  matches: false,
  media: query,
  onchange: null,
  addListener: () => undefined,
  removeListener: () => undefined,
  addEventListener: () => undefined,
  removeEventListener: () => undefined,
  dispatchEvent: () => false,
}))

import { fitMenu, ReviewCard } from '@/panels/desk/ReviewCard'
import { clearReviewSession, getReviewSession, publishReviewSession } from '@/panels/desk/reviewSession'
import type { PanelParams } from '@/workspace/registry'

class ResizeObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
}
globalThis.ResizeObserver ??= ResizeObserverStub as unknown as typeof ResizeObserver

const harness = vi.hoisted(() => ({
  get: vi.fn(),
}))

vi.mock('@/api/client', async () => {
  const actual = await vi.importActual<typeof import('@/api/client')>('@/api/client')
  return {
    ...actual,
    api: {
      ...actual.api,
      get: (...args: unknown[]) => harness.get(...args),
    },
  }
})

vi.mock('@/config/workspace', () => ({
  useWorkspace: () => ({ document: null }),
}))

vi.mock('@/graph', () => ({
  GraphCanvas: (props: {
    onNodeContextMenu?: (id: string, point: { x: number; y: number }) => void
  }) => (
    <div data-testid="graph-canvas">
      <button
        type="button"
        aria-label="Nodo Alcance"
        onContextMenu={(event) => {
          event.preventDefault()
          props.onNodeContextMenu?.('scope', { x: event.clientX, y: event.clientY })
        }}
      >
        Alcance
      </button>
    </div>
  ),
}))

function renderCard(params: PanelParams) {
  return render(
    <ConfigProvider>
      <App>
        <ReviewCard {...({ params } as IDockviewPanelProps<PanelParams>)} />
      </App>
    </ConfigProvider>,
  )
}

describe('ficha de una review', () => {
  beforeEach(() => {
    clearReviewSession()
    harness.get.mockReset()
  })

  it('sin clave solo dice que elijas una review', () => {
    renderCard({ panel: 'review' })
    expect(screen.getByText('Elige una review')).toBeInTheDocument()
    expect(screen.queryByTestId('graph-canvas')).not.toBeInTheDocument()
    expect(harness.get).not.toHaveBeenCalled()
  })

  it('con clave pide el detalle', async () => {
    harness.get.mockResolvedValue({
      review_key: 'acme/widget:428:abc123',
      trace: {
        state: 'completed',
        nodes: [{ name: 'scope' }],
        next: [],
        updated_at: '2026-12-04T09:00:00.000Z',
      },
      notes: ['nota de la review'],
      journal: ['anotación del worker'],
      engine: 'llm',
      models: {},
      pinned_drift: null,
      running: [],
      launch: null,
      dial_segments: [
        { revision: 1 },
        { revision: 2 },
      ],
    })
    renderCard({ panel: 'review', reviewKey: 'acme/widget:428:abc123' })
    await waitFor(() => {
      expect(harness.get).toHaveBeenCalledWith('/api/reviews/acme/widget%3A428%3Aabc123')
    })
    expect(await screen.findByText('acme/widget:428:abc123')).toBeInTheDocument()
    expect(await screen.findByRole('heading', { name: 'La review' })).toBeInTheDocument()
    expect(screen.getByText('Sin gasto registrado')).toBeInTheDocument()
    expect(screen.queryByText('No hay foto del arranque.')).not.toBeInTheDocument()
    expect(document.querySelector('.ant-splitter-vertical')).toBeTruthy()
    expect(screen.getByRole('region', { name: 'Diario' })).toHaveTextContent('nota de la review')
    expect(screen.getByRole('region', { name: 'Diario' })).toHaveTextContent('anotación del worker')
    expect(screen.getByTestId('review-bottom')).toHaveAttribute('data-open', 'true')
    fireEvent.click(screen.getByRole('button', { name: 'Cerrar Diario' }))
    expect(screen.getByTestId('review-bottom')).toHaveAttribute('data-open', 'false')
    expect(screen.getByTestId('review-bottom')).toHaveStyle({ height: 'auto' })
    fireEvent.contextMenu(screen.getByRole('button', { name: 'Nodo Alcance' }))
    fireEvent.click(await screen.findByRole('menuitem', { name: 'Ver log' }))
    expect(screen.getByTestId('review-bottom')).toHaveAttribute('data-open', 'true')
  })

  it('enlaza al hilo de LangSmith solo si la ficha trae la URL', async () => {
    const detail = {
      review_key: 'acme/widget:428:abc123',
      trace: null,
      tracked: true,
      notes: [],
      journal: [],
      engine: 'llm',
      models: {},
      running: [],
      launch: null,
    }
    const url = 'https://eu.smith.langchain.com/o/1/projects/p/2/t/acme%2Fwidget%3A428%3Aabc123'
    harness.get.mockResolvedValue({ ...detail, langsmith_url: url })
    const { unmount } = renderCard({ panel: 'review', reviewKey: 'acme/widget:428:abc123' })
    const link = await screen.findByRole('link', { name: 'Abrir en LangSmith' })
    expect(link).toHaveAttribute('href', url)
    expect(link).toHaveAttribute('target', '_blank')
    expect(link).toHaveAttribute('rel', 'noreferrer noopener')
    unmount()

    harness.get.mockResolvedValue({ ...detail, langsmith_url: null })
    renderCard({ panel: 'review', reviewKey: 'acme/widget:428:abc123' })
    // «Motor …» solo sale con el detalle cargado: la ausencia no es una carga a medias.
    expect(await screen.findByText(/^Motor /)).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Abrir en LangSmith' })).not.toBeInTheDocument()
  })

  it('publica la sesión al terminar el GET', async () => {
    harness.get.mockResolvedValue({
      review_key: 'acme/widget:428:abc123',
      trace: {
        state: 'completed',
        nodes: [{ name: 'scope', summary: { files: 2, ignored: 1 } }],
        next: [],
        updated_at: null,
      },
      notes: [],
      journal: [],
      engine: 'llm',
      models: {},
      launch: null,
    })
    renderCard({ panel: 'review', reviewKey: 'acme/widget:428:abc123' })
    await waitFor(() => {
      expect(getReviewSession()?.reviewKey).toBe('acme/widget:428:abc123')
    })
    expect(getReviewSession()?.detail.trace?.nodes?.[0]?.summary).toEqual({ files: 2, ignored: 1 })
  })

  it('sin clave no deja sesión', () => {
    publishReviewSession({ reviewKey: 'vieja', detail: { trace: null } })
    renderCard({ panel: 'review' })
    expect(screen.getByText('Elige una review')).toBeInTheDocument()
    expect(getReviewSession()).toBeNull()
  })

  it('el botón derecho abre el log del nodo en una pestaña del panel inferior', async () => {
    harness.get.mockResolvedValue({
      review_key: 'acme/widget:428:abc123',
      trace: {
        state: 'completed',
        nodes: [
          {
            name: 'scope',
            entered_at: '2026-12-12T10:00:00.000Z',
            started_at: '2026-12-12T10:00:04.000Z',
            summary: { files: 2, ignored: 0 },
            output: 'Listo el alcance.',
          },
        ],
        next: [],
        updated_at: '2026-12-12T10:00:04.000Z',
      },
      notes: [],
      journal: [],
      engine: 'llm',
      models: {},
      launch: null,
    })
    renderCard({ panel: 'review', reviewKey: 'acme/widget:428:abc123' })
    fireEvent.contextMenu(await screen.findByRole('button', { name: 'Nodo Alcance' }))
    fireEvent.click(await screen.findByRole('menuitem', { name: 'Ver log' }))
    expect(screen.getByRole('tab', { name: 'Log de Alcance' })).toHaveAttribute('aria-selected', 'true')
    expect(screen.getByRole('tab', { name: 'Diario' })).toBeInTheDocument()
    const log = screen.getByRole('region', { name: 'Log de Alcance' })
    expect(log).toHaveTextContent('Hecho')
    expect(screen.queryByText('Listo el alcance.')).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /Salida/ }))
    expect(screen.getByText('Listo el alcance.')).toBeVisible()
  })

  it('el menú del nodo cerca de la esquina inferior derecha cabe entero en la ventana', async () => {
    vi.spyOn(Element.prototype, 'getBoundingClientRect').mockReturnValue({
      x: 0,
      y: 0,
      top: 0,
      left: 0,
      right: 160,
      bottom: 40,
      width: 160,
      height: 40,
      toJSON: () => ({}),
    })
    harness.get.mockResolvedValue({
      review_key: 'acme/widget:428:abc123',
      trace: { state: 'completed', nodes: [{ name: 'scope' }], next: [], updated_at: null },
      notes: [],
      journal: [],
      engine: 'llm',
      models: {},
      launch: null,
    })
    renderCard({ panel: 'review', reviewKey: 'acme/widget:428:abc123' })
    const node = await screen.findByRole('button', { name: 'Nodo Alcance' })
    fireEvent.contextMenu(node, { clientX: window.innerWidth - 10, clientY: window.innerHeight - 10 })

    const item = await screen.findByRole('menuitem', { name: 'Ver log' })
    const frame = item.closest<HTMLElement>('div[style*="position: fixed"]')
    expect(frame).not.toBeNull()
    expect(frame).toHaveStyle({ left: `${window.innerWidth - 170}px`, top: `${window.innerHeight - 50}px` })
    vi.restoreAllMocks()
  })

  it('al desmontar quita la sesión', async () => {
    harness.get.mockResolvedValue({
      review_key: 'acme/widget:428:abc123',
      trace: { state: 'in_progress', nodes: [], next: ['scope'], updated_at: null },
      notes: [],
      journal: [],
      launch: null,
    })
    const view = renderCard({ panel: 'review', reviewKey: 'acme/widget:428:abc123' })
    await waitFor(() => {
      expect(getReviewSession()?.reviewKey).toBe('acme/widget:428:abc123')
    })
    view.unmount()
    expect(getReviewSession()).toBeNull()
  })
})

describe('posición del menú del nodo', () => {
  const viewport = { width: 800, height: 600 }
  const size = { width: 160, height: 40 }

  it('si cabe, sale en el punto', () => {
    expect(fitMenu({ x: 100, y: 100 }, size, viewport)).toEqual({ left: 100, top: 100 })
  })

  it('si se sale por la derecha o por abajo, va a la izquierda o encima', () => {
    expect(fitMenu({ x: 700, y: 100 }, size, viewport)).toEqual({ left: 540, top: 100 })
    expect(fitMenu({ x: 100, y: 590 }, size, viewport)).toEqual({ left: 100, top: 550 })
    expect(fitMenu({ x: 790, y: 590 }, size, viewport)).toEqual({ left: 630, top: 550 })
  })

  it('en una ventana más pequeña que el menú no se sale por arriba ni por la izquierda', () => {
    expect(fitMenu({ x: 50, y: 20 }, size, { width: 100, height: 30 })).toEqual({ left: 0, top: 0 })
  })
})
