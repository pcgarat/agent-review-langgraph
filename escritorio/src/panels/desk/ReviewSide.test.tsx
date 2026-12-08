import { fireEvent, render, screen } from '@testing-library/react'
import { ConfigProvider } from 'antd'
import { afterEach, vi } from 'vitest'

import { ReviewSide } from '@/panels/desk/ReviewSide'
import { clearReviewSession, publishReviewSession, type ReviewSessionDetail } from '@/panels/desk/reviewSession'

vi.mock('@/config/workspace', () => ({
  useWorkspace: () => ({
    document: {
      initial: {
        review_tools_roles: 'correctness',
        review_tools_max_turns: 4,
        review_tools_max_calls: 8,
        review_tools_max_bytes: 60_000,
        review_tools_calls_per_turn: 3,
        review_tools_diff_pages_per_batch: 1,
      },
    },
  }),
}))

afterEach(() => {
  clearReviewSession()
})

function renderSide(nodeId: string, reviewKey = 'acme/widget:1:abc') {
  const onPhoto = vi.fn()
  render(
    <ConfigProvider>
      <ReviewSide nodeId={nodeId} reviewKey={reviewKey} onPhoto={onPhoto} personas={['correctness']} />
    </ConfigProvider>,
  )
  return onPhoto
}

describe('lateral de la review', () => {
  it('un nodo hecho pinta cifras, lecturas y gasto', () => {
    const detail: ReviewSessionDetail = {
      engine: 'llm',
      launch: null,
      trace: {
        state: 'completed',
        next: [],
        nodes: [
          {
            name: 'scope',
            summary: { files: 2, ignored: 0 },
          },
        ],
      },
    }
    publishReviewSession({ reviewKey: 'acme/widget:1:abc', detail })
    renderSide('scope')
    expect(screen.getByRole('heading', { name: 'Alcance' })).toBeInTheDocument()
    expect(screen.getByText('2 ficheros en el diff')).toBeInTheDocument()
    expect(screen.getByText('La traza no trae lecturas.')).toBeInTheDocument()
    expect(screen.getByText('La traza no trae el gasto.')).toBeInTheDocument()
    expect(screen.getByText('Este paso no dejó salida.')).toBeInTheDocument()
    expect(screen.getByText('Ninguna.')).toBeInTheDocument()
    expect(screen.getByText('No.')).toBeInTheDocument()
    expect(screen.queryByText('correctness')).not.toBeInTheDocument()
  })

  it('un nodo pendiente que no lee lo dice y no inventa herramientas', () => {
    const detail: ReviewSessionDetail = {
      engine: 'llm',
      launch: null,
      trace: { state: 'in_progress', nodes: [], next: ['reviewer'] },
    }
    publishReviewSession({ reviewKey: 'acme/widget:1:abc', detail })
    const onPhoto = renderSide('scope')
    expect(screen.getByText('No se ejecutó.')).toBeInTheDocument()
    expect(screen.getByText('Ninguna.')).toBeInTheDocument()
    expect(screen.getByText('No.')).toBeInTheDocument()
    expect(screen.queryByText('read_file')).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Ver la review' }))
    expect(onPhoto).toHaveBeenCalledOnce()
  })

  it('el revisor en cola, sin foto, enseña las herramientas publicadas', () => {
    const detail: ReviewSessionDetail = {
      engine: 'llm',
      launch: null,
      trace: null,
    }
    publishReviewSession({ reviewKey: 'acme/widget:1:abc', detail })
    renderSide('correctness')
    expect(screen.getByRole('heading', { name: 'Corrección' })).toBeInTheDocument()
    expect(screen.getAllByRole('heading')).toHaveLength(1)
    expect(screen.queryByText('correctness')).not.toBeInTheDocument()
    expect(screen.getByText('read_file')).toBeInTheDocument()
    expect(screen.getByText('read_diff')).toBeInTheDocument()
    expect(screen.getByText('No.')).toBeInTheDocument()
    expect(screen.getByText('Aún no hay salida.')).toBeInTheDocument()
    expect(screen.getByText('Turnos de lectura')).toBeInTheDocument()
  })
})
