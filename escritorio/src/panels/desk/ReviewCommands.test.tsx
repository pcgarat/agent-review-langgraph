import { act, fireEvent, render, screen, within } from '@testing-library/react'
import { App, ConfigProvider } from 'antd'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError } from '@/api/client'
import { ReviewCommands, type ReviewCommandDetail } from '@/panels/desk/ReviewCommands'
import { clearReviewSession, publishReviewSession } from '@/panels/desk/reviewSession'

const KEY = 'cqm/emotivoo-v2:41:aaa111:ci'

const harness = vi.hoisted(() => ({
  isOperador: true,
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

function detail(partial: Partial<ReviewCommandDetail> = {}): ReviewCommandDetail {
  return { review_key: KEY, trace: null, paused: null, in_dead: false, ...partial }
}

function withTrace(state: string, pauseKind: string | null = null): ReviewCommandDetail {
  return detail({ trace: { state, pause_kind: pauseKind } })
}

function paused(kind: string): ReviewCommandDetail {
  return detail({ trace: { state: 'paused', pause_kind: kind }, paused: { kind } })
}

function renderCommands(value?: ReviewCommandDetail, reviewKey = KEY) {
  return render(
    <ConfigProvider>
      <App>
        <ReviewCommands reviewKey={value === undefined ? undefined : reviewKey} detail={value} />
      </App>
    </ConfigProvider>,
  )
}

describe('comandos de la review', () => {
  beforeEach(() => {
    harness.isOperador = true
    harness.post.mockReset()
    clearReviewSession()
  })

  afterEach(() => {
    clearReviewSession()
  })

  it('el lector no tiene botones', () => {
    harness.isOperador = false
    renderCommands(detail({ trace: { state: 'in_progress', pause_kind: null }, in_dead: true }))
    expect(screen.queryByRole('button')).not.toBeInTheDocument()
    expect(screen.queryByRole('group', { name: 'Comandos de la review' })).not.toBeInTheDocument()
  })

  it('sin ficha el operador tampoco ve botones', () => {
    render(
      <ConfigProvider>
        <App>
          <ReviewCommands />
        </App>
      </ConfigProvider>,
    )
    expect(screen.queryByRole('button')).not.toBeInTheDocument()
  })

  it('sin props, la sesión publicada muestra cancelar al operador', () => {
    publishReviewSession({
      reviewKey: KEY,
      detail: { trace: { state: 'in_progress' } },
    })
    render(
      <ConfigProvider>
        <App>
          <ReviewCommands />
        </App>
      </ConfigProvider>,
    )
    expect(screen.getByRole('button', { name: 'Cancelar' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Reintentar' })).not.toBeInTheDocument()
  })

  it('sin props, la sesión con in_dead muestra reintentar', () => {
    publishReviewSession({
      reviewKey: KEY,
      detail: { in_dead: true, trace: null },
    })
    render(
      <ConfigProvider>
        <App>
          <ReviewCommands />
        </App>
      </ConfigProvider>,
    )
    expect(screen.getByRole('button', { name: 'Reintentar' })).toBeInTheDocument()
  })

  it('en curso cancela y deja eliminar y relanzar inactivos', () => {
    const running = renderCommands(withTrace('in_progress'))
    expect(screen.getByRole('button', { name: 'Cancelar' })).toBeEnabled()
    expect(screen.getByRole('button', { name: 'Eliminar' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Relanzar' })).toBeDisabled()
    expect(screen.queryByRole('button', { name: 'Reintentar' })).not.toBeInTheDocument()
    running.unmount()

    const queued = renderCommands(detail({ tracked: true }))
    expect(screen.getByRole('button', { name: 'Cancelar' })).toBeEnabled()
    expect(screen.getByRole('button', { name: 'Eliminar' })).toBeDisabled()
    queued.unmount()
  })

  it('terminada permite eliminar y relanzar, y no cancelar', () => {
    const done = renderCommands(withTrace('completed'))
    expect(screen.queryByRole('button', { name: /^Cancelar/ })).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Eliminar' })).toBeEnabled()
    expect(screen.getByRole('button', { name: 'Relanzar' })).toBeEnabled()
    done.unmount()

    renderCommands(detail())
    expect(screen.queryByRole('button', { name: /^Cancelar/ })).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Eliminar' })).toBeEnabled()
  })

  it('en pausa ofrece cancelar según haya publicado, además de eliminar y relanzar', () => {
    const human = renderCommands(paused('human'))
    expect(screen.getByRole('button', { name: 'Cancelar la review' })).toBeEnabled()
    expect(screen.getByRole('button', { name: 'Eliminar' })).toBeEnabled()
    expect(screen.getByRole('button', { name: 'Relanzar' })).toBeEnabled()
    human.unmount()

    const fix = renderCommands(paused('fix'))
    expect(screen.getByRole('button', { name: 'Cancelar lo pendiente' })).toBeEnabled()
    expect(screen.getByRole('button', { name: 'Eliminar' })).toBeEnabled()
    fix.unmount()

    renderCommands(detail({ paused: { kind: 'fix' } }))
    expect(screen.getByRole('button', { name: 'Cancelar lo pendiente' })).toBeInTheDocument()
  })

  it('una traza en pausa sin la pausa guardada no ofrece cancelar', () => {
    renderCommands(withTrace('paused', 'human'))
    expect(screen.queryByRole('button', { name: /^Cancelar/ })).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Eliminar' })).toBeEnabled()
    expect(screen.getByRole('button', { name: 'Relanzar' })).toBeEnabled()
  })

  it('cancelar lo pendiente en una pausa de fix llama a cancel', async () => {
    harness.post.mockResolvedValue({ effect: 'cancelled_pending', review_key: KEY, actor: 'ana' })
    renderCommands(paused('fix'))
    fireEvent.click(screen.getByRole('button', { name: 'Cancelar lo pendiente' }))
    expect(await screen.findByText('Cancelado lo pendiente')).toBeInTheDocument()
    expect(harness.post).toHaveBeenCalledWith('/api/reviews/cqm/emotivoo-v2%3A41%3Aaaa111%3Aci/cancel')
  })

  it('si la review se pone en marcha con el modal abierto, confirmar no envía', async () => {
    const view = render(
      <ConfigProvider>
        <App>
          <ReviewCommands reviewKey={KEY} detail={withTrace('paused', 'human')} />
        </App>
      </ConfigProvider>,
    )
    fireEvent.click(screen.getByRole('button', { name: 'Eliminar' }))
    const dialog = screen.getByRole('dialog')
    view.rerender(
      <ConfigProvider>
        <App>
          <ReviewCommands reviewKey={KEY} detail={withTrace('in_progress')} />
        </App>
      </ConfigProvider>,
    )
    fireEvent.click(within(dialog).getByRole('button', { name: 'Eliminar' }))
    expect(await screen.findByText('No se ha enviado: la review se ha puesto en marcha')).toBeInTheDocument()
    expect(harness.post).not.toHaveBeenCalled()
  })

  it('reintentar si la review está en la DLQ, tenga o no recorrido', () => {
    const dead = renderCommands(detail({ in_dead: true }))
    expect(screen.getByRole('button', { name: 'Reintentar' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Cancelar' })).not.toBeInTheDocument()
    dead.unmount()

    const traced = renderCommands(detail({ in_dead: true, trace: { state: 'in_progress', pause_kind: null } }))
    expect(screen.getByRole('button', { name: 'Reintentar' })).toBeInTheDocument()
    traced.unmount()

    const queued = renderCommands(detail({ in_dead: false }))
    expect(screen.queryByRole('button', { name: 'Reintentar' })).not.toBeInTheDocument()
    queued.unmount()

    renderCommands(detail({ in_dead: true, paused: { kind: 'human' } }))
    expect(screen.queryByRole('button', { name: 'Reintentar' })).not.toBeInTheDocument()
  })

  it('cancelar codifica la clave y no se envía dos veces', () => {
    harness.post.mockImplementation(() => new Promise(() => undefined))
    renderCommands(withTrace('in_progress'))
    const button = screen.getByRole('button', { name: 'Cancelar' })
    fireEvent.click(button)
    fireEvent.click(button)
    expect(harness.post).toHaveBeenCalledTimes(1)
    expect(harness.post).toHaveBeenCalledWith('/api/reviews/cqm/emotivoo-v2%3A41%3Aaaa111%3Aci/cancel')
    expect(button).toBeDisabled()
  })

  it('reintentar llama a su endpoint', async () => {
    harness.post.mockResolvedValue({ effect: 'retried', review_key: KEY, actor: 'ana' })
    renderCommands(detail({ in_dead: true }))
    fireEvent.click(screen.getByRole('button', { name: 'Reintentar' }))
    expect(await screen.findByText('Review reencolada')).toBeInTheDocument()
    expect(harness.post).toHaveBeenCalledWith('/api/reviews/cqm/emotivoo-v2%3A41%3Aaaa111%3Aci/retry')
  })

  it('eliminar pide confirmación antes de borrar', async () => {
    harness.post.mockResolvedValue({ effect: 'forgotten', review_key: KEY, actor: 'ana' })
    renderCommands(withTrace('completed'))
    fireEvent.click(screen.getByRole('button', { name: 'Eliminar' }))
    const dialog = screen.getByRole('dialog')
    expect(dialog).toHaveTextContent('Eliminar esta review')
    expect(dialog).toHaveTextContent(KEY)
    expect(dialog).toHaveTextContent('Los comentarios ya publicados')
    expect(harness.post).not.toHaveBeenCalled()
    fireEvent.click(within(dialog).getByRole('button', { name: 'Eliminar' }))
    expect(await screen.findByText('Eliminación encolada')).toBeInTheDocument()
    expect(harness.post).toHaveBeenCalledTimes(1)
    expect(harness.post).toHaveBeenCalledWith('/api/reviews/cqm/emotivoo-v2%3A41%3Aaaa111%3Aci/forget')
  })

  it('relanzar confirma y pide el borrado seguido de un lanzamiento', async () => {
    harness.post.mockResolvedValue({ effect: 'relaunched', review_key: KEY, actor: 'ana' })
    renderCommands(withTrace('completed'))
    fireEvent.click(screen.getByRole('button', { name: 'Relanzar' }))
    const dialog = screen.getByRole('dialog')
    expect(dialog).toHaveTextContent('Relanzar esta review')
    expect(harness.post).not.toHaveBeenCalled()
    fireEvent.click(within(dialog).getByRole('button', { name: 'Relanzar' }))
    expect(await screen.findByText('Relanzamiento encolado')).toBeInTheDocument()
    expect(harness.post).toHaveBeenCalledWith('/api/reviews/cqm/emotivoo-v2%3A41%3Aaaa111%3Aci/relaunch')
  })

  it('si falla, el aviso dice el motivo y no se cierra solo', async () => {
    vi.useFakeTimers()
    try {
      harness.post.mockRejectedValue(new ApiError(409, { detail: 'Ya no se puede cancelar' }))
      renderCommands(withTrace('in_progress'))
      fireEvent.click(screen.getByRole('button', { name: 'Cancelar' }))
      await act(async () => {
        await Promise.resolve()
      })
      expect(screen.getByText(/Ya no se puede cancelar/)).toBeInTheDocument()
      expect(screen.getByText('No se pudo cancelar')).toBeInTheDocument()
      await act(async () => {
        await vi.advanceTimersByTimeAsync(10_000)
      })
      expect(screen.getByText(/Ya no se puede cancelar/)).toBeInTheDocument()
    } finally {
      vi.useRealTimers()
    }
  })

  it('un acierto avisa con el efecto que devolvió el servidor', async () => {
    harness.post.mockResolvedValue({ effect: 'cancelled_pending', review_key: KEY, actor: 'ana' })
    renderCommands(withTrace('in_progress'))
    fireEvent.click(screen.getByRole('button', { name: 'Cancelar' }))
    expect(await screen.findByText('Cancelado lo pendiente')).toBeInTheDocument()
    expect(screen.getByText(/los comentarios del pull request se quedan/)).toBeInTheDocument()
  })
})
