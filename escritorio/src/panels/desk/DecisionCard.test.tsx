class ResizeObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
}
globalThis.ResizeObserver ??= ResizeObserverStub as unknown as typeof ResizeObserver

import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { App, ConfigProvider } from 'antd'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import type { BandejaView } from '@/panels/desk/bandeja'
import { resetBandejaState } from '@/panels/desk/bandejaStore'
import { DecisionCard } from '@/panels/desk/DecisionCard'
import { selectDecision } from '@/panels/desk/decisionSelection'

const client = vi.hoisted(() => {
  class ApiError extends Error {
    readonly status: number
    readonly detail: unknown
    constructor(status: number, detail: unknown) {
      super(typeof detail === 'string' ? detail : `HTTP ${status}`)
      this.name = 'ApiError'
      this.status = status
      this.detail = detail
    }
  }
  return {
    ApiError,
    api: { get: vi.fn(), post: vi.fn(), del: vi.fn() },
  }
})

const session = vi.hoisted(() => ({ isOperador: true }))

vi.mock('@/api/client', () => ({ api: client.api, ApiError: client.ApiError }))

vi.mock('@/session/session', () => ({
  useSession: () => ({
    status: 'authenticated',
    user: { user: 'ana', role: session.isOperador ? 'operador' : 'lector' },
    error: null,
    isOperador: session.isOperador,
    signIn: async () => undefined,
    signUp: async () => undefined,
    signOut: async () => undefined,
  }),
}))

const KEY = 'acme/demo:7:abc:panel'

function view(): BandejaView {
  return {
    teams_enabled: false,
    items: [
      {
        review_key: KEY,
        pause_id: 'p1',
        repo: 'acme/demo',
        pr_id: 7,
        pause_kind: null,
        created_at: '2026-12-07T10:00:00+00:00',
        pending: [
          {
            finding_id: 'f3',
            title: 'Falta un test',
            severity: 'P1',
            file: 'tests/test_a.py',
            line: 1,
            why_it_matters: 'El cambio no está cubierto.',
            proposed_action: 'fix_with_approval',
            reason: 'test',
          },
        ],
      },
    ],
  }
}

function renderCard() {
  return render(
    <ConfigProvider>
      <App>
        <DecisionCard />
      </App>
    </ConfigProvider>,
  )
}

describe('ficha de decisión', () => {
  beforeEach(() => {
    session.isOperador = true
    client.api.get.mockReset()
    client.api.post.mockReset()
    resetBandejaState()
    client.api.get.mockResolvedValue(view())
    selectDecision({ reviewKey: KEY, pauseId: 'p1' })
  })

  it('un lector ve la pausa y no los botones de decisión', async () => {
    session.isOperador = false
    renderCard()

    expect(await screen.findByText('Falta un test')).toBeInTheDocument()
    expect(screen.getByText('El cambio no está cubierto.')).toBeInTheDocument()
    expect(screen.getByText(/Acción propuesta: arreglar con aprobación/)).toBeInTheDocument()
    expect(screen.getByText('Solo el rol operador responde.')).toBeInTheDocument()
    expect(screen.queryByRole('button')).not.toBeInTheDocument()
  })

  it('el operador envía la decisión y la lista se vuelve a leer', async () => {
    client.api.post.mockResolvedValue({ review_key: KEY, effect: 'enqueued', actor: 'ana' })
    renderCard()
    await screen.findByText('Falta un test')
    const reads = client.api.get.mock.calls.length

    fireEvent.click(screen.getByRole('button', { name: 'Aprobar' }))
    fireEvent.click(screen.getByRole('button', { name: 'Enviar' }))

    await waitFor(() => expect(client.api.post).toHaveBeenCalledTimes(1))
    expect(client.api.post).toHaveBeenCalledWith('/api/bandeja/acme/demo%3A7%3Aabc%3Apanel/decision', {
      items: [{ finding_id: 'f3', outcome: 'approved' }],
      pause_id: 'p1',
    })
    await waitFor(() => expect(client.api.get.mock.calls.length).toBeGreaterThan(reads))
  })

  it('el aviso de una decisión fallida no se cierra al volver a leer', async () => {
    client.api.post.mockRejectedValue(new client.ApiError(409, { detail: 'La decision ya la tomo marta' }))
    renderCard()
    await screen.findByText('Falta un test')

    fireEvent.click(screen.getByRole('button', { name: 'Aprobar' }))
    fireEvent.click(screen.getByRole('button', { name: 'Enviar' }))

    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('Ya lo decidió otra persona')
    expect(alert).toHaveTextContent('La decision ya la tomo marta')
    await waitFor(() => expect(client.api.get.mock.calls.length).toBeGreaterThan(1))
    expect(screen.getByRole('alert')).toHaveTextContent('Ya lo decidió otra persona')
    expect(screen.getByRole('alert')).toHaveTextContent('La decision ya la tomo marta')
  })
})
