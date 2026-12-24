class ResizeObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
}
globalThis.ResizeObserver ??= ResizeObserverStub as unknown as typeof ResizeObserver

import { act, fireEvent, render, screen } from '@testing-library/react'
import { App, ConfigProvider } from 'antd'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError } from '@/api/client'
import { LaunchCard } from '@/panels/desk/LaunchCard'

const harness = vi.hoisted(() => ({
  isOperador: true,
  engine: 'llm' as 'llm' | 'claude',
  mode: 'live' as 'live' | 'example',
  post: vi.fn(),
}))

vi.mock('@/api/client', async () => {
  const actual = await vi.importActual<typeof import('@/api/client')>('@/api/client')
  return {
    ...actual,
    api: {
      get: vi.fn(),
      del: vi.fn(),
      post: (...args: unknown[]) => harness.post(...args),
    },
  }
})

vi.mock('@/session/session', () => ({
  useSession: () => ({ isOperador: harness.isOperador }),
}))

vi.mock('@/config/workspace', () => ({
  useWorkspace: () => ({
    mode: harness.mode,
    document: { initial: { review_engine: harness.engine } },
  }),
}))

vi.mock('@/graph', () => ({
  GraphCanvas: ({
    motor,
    traza,
    onNodeClick,
  }: {
    motor: string
    traza?: unknown
    onNodeClick?: (id: string) => void
  }) => (
    <div data-testid="graph-canvas" data-motor={motor} data-traza={traza == null ? 'absent' : 'present'}>
      <button type="button" onClick={() => onNodeClick?.('scope')}>
        nodo alcance
      </button>
    </div>
  ),
}))

function renderCard() {
  return render(
    <ConfigProvider>
      <App>
        <LaunchCard />
      </App>
    </ConfigProvider>,
  )
}

function fillUrl(value = 'https://github.com/acme/widget/pull/42') {
  fireEvent.change(screen.getByRole('textbox', { name: 'URL del pull request' }), {
    target: { value },
  })
}

describe('ficha de Lanzar', () => {
  beforeEach(() => {
    harness.isOperador = true
    harness.engine = 'llm'
    harness.mode = 'live'
    harness.post.mockReset()
  })

  it('el lector no ve el campo ni el botón, y sí el grafo', () => {
    harness.isOperador = false
    harness.engine = 'claude'
    renderCard()
    expect(screen.queryByRole('button', { name: 'Lanzar review' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Lanzar los casos de referencia' })).not.toBeInTheDocument()
    expect(screen.queryByRole('textbox', { name: 'URL del pull request' })).not.toBeInTheDocument()
    expect(screen.getByTestId('graph-canvas')).toHaveAttribute('data-motor', 'claude')
  })

  it('el operador no lanza dos veces mientras el envío está en curso', () => {
    harness.post.mockImplementation(() => new Promise(() => undefined))
    renderCard()
    fillUrl()
    const button = screen.getByRole('button', { name: 'Lanzar review' })
    expect(button).toHaveClass('ant-btn-primary')
    fireEvent.click(button)
    fireEvent.click(button)
    expect(harness.post).toHaveBeenCalledTimes(1)
    expect(harness.post).toHaveBeenCalledWith('/api/launch', {
      url: 'https://github.com/acme/widget/pull/42',
    })
    const sending = screen.getByRole('button', { name: /Lanzar review/ })
    expect(sending).toBeDisabled()
    expect(sending).toHaveClass('ant-btn-loading')
  })

  it('el grafo recibe el motor publicado y no lleva traza', () => {
    harness.engine = 'claude'
    const view = renderCard()
    const canvas = screen.getByTestId('graph-canvas')
    expect(canvas).toHaveAttribute('data-motor', 'claude')
    expect(canvas).toHaveAttribute('data-traza', 'absent')
    expect(canvas.parentElement).toHaveStyle({ minHeight: '0', height: '100%' })
    expect(canvas.parentElement?.parentElement).toHaveStyle({
      display: 'flex',
      minHeight: '0',
      height: '100%',
    })
    view.unmount()

    harness.engine = 'llm'
    renderCard()
    expect(screen.getByTestId('graph-canvas')).toHaveAttribute('data-motor', 'llm')
    expect(screen.getByTestId('graph-canvas')).toHaveAttribute('data-traza', 'absent')
  })

  it('elegir un nodo enseña su plan', () => {
    renderCard()
    fireEvent.click(screen.getByRole('button', { name: 'nodo alcance' }))
    expect(screen.getByText('Alcance')).toBeInTheDocument()
    expect(screen.getByText('Ninguna.')).toBeInTheDocument()
    expect(screen.getByText('No.')).toBeInTheDocument()
  })

  it('en el ejemplo no llama al API', () => {
    harness.mode = 'example'
    renderCard()
    fillUrl()
    fireEvent.click(screen.getByRole('button', { name: 'Lanzar review' }))
    expect(harness.post).not.toHaveBeenCalled()
    expect(screen.getByText('En el ejemplo no se arranca.')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Lanzar los casos de referencia' }))
    expect(harness.post).not.toHaveBeenCalled()
  })

  it('al encolar, el aviso dice el repositorio y el número', async () => {
    harness.post.mockResolvedValue({
      status: 'encolada',
      repo: 'acme/widget',
      pr_id: 42,
      pipeline_id: 'pipe-1',
      engine: 'llm',
      actor: 'ana',
    })
    renderCard()
    fillUrl()
    fireEvent.click(screen.getByRole('button', { name: 'Lanzar review' }))
    expect(await screen.findByText('acme/widget#42')).toBeInTheDocument()
    expect(screen.getByText('Review encolada')).toBeInTheDocument()
  })

  it('si falla, el aviso dice el motivo y no se cierra solo', async () => {
    vi.useFakeTimers()
    try {
      harness.post.mockRejectedValue(new ApiError(400, { detail: 'La URL no es un pull request' }))
      renderCard()
      fillUrl()
      fireEvent.click(screen.getByRole('button', { name: 'Lanzar review' }))
      await act(async () => {
        await Promise.resolve()
      })
      expect(screen.getByText('La URL no es un pull request')).toBeInTheDocument()
      expect(screen.getByText('No se pudo lanzar')).toBeInTheDocument()
      await act(async () => {
        await vi.advanceTimersByTimeAsync(10_000)
      })
      expect(screen.getByText('La URL no es un pull request')).toBeInTheDocument()
    } finally {
      vi.useRealTimers()
    }
  })

  it('lanza los casos de referencia, abre las fichas y avisa con los casos', async () => {
    const updateParameters = vi.fn()
    const setActive = vi.fn()
    const addPanel = vi.fn()
    const containerApi = {
      addPanel,
      getPanel: (id: string) => {
        if (id === 'review') return { id, api: { updateParameters, setActive } }
        if (id === 'launch') return { id: 'launch' }
        return undefined
      },
    }
    harness.post.mockResolvedValue({
      runs: [
        { case: 'pr_3', review_key: 'goldset/pr_3:3:abc:gold-1' },
        { case: 'otro', review_key: 'goldset/otro:1:def:gold-2' },
      ],
    })
    render(
      <ConfigProvider>
        <App>
          <LaunchCard containerApi={containerApi as never} />
        </App>
      </ConfigProvider>,
    )
    fireEvent.click(screen.getByRole('button', { name: 'Lanzar los casos de referencia' }))
    fireEvent.click(await screen.findByRole('button', { name: 'Lanzar' }))
    expect(await screen.findByText('pr_3, otro')).toBeInTheDocument()
    expect(harness.post).toHaveBeenCalledTimes(1)
    expect(harness.post).toHaveBeenCalledWith('/api/goldset/launch', { confirm: true })
    expect(updateParameters).toHaveBeenCalledWith({
      panel: 'review',
      reviewKey: 'goldset/pr_3:3:abc:gold-1',
    })
    expect(setActive).toHaveBeenCalled()
    expect(addPanel).toHaveBeenCalledWith(
      expect.objectContaining({
        id: 'review:goldset/otro:1:def:gold-2',
        params: { panel: 'review', reviewKey: 'goldset/otro:1:def:gold-2' },
      }),
    )
  })
})
