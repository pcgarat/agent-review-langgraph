import { render, screen, waitFor } from '@testing-library/react'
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

import { ReviewCard } from '@/panels/desk/ReviewCard'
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
  GraphCanvas: () => <div data-testid="graph-canvas" />,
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
    expect(screen.getByLabelText('Diario')).toHaveTextContent('nota de la review')
    expect(screen.getByLabelText('Diario')).toHaveTextContent('anotación del worker')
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
