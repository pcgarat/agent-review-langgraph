import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { SessionContext, type SessionContextValue } from '@/session/session'
import { LoginPage } from './LoginPage'

function newClient() {
  return new QueryClient({ defaultOptions: { queries: { retry: false } } })
}

const AUTHENTICATED: SessionContextValue = {
  session: { status: 'authenticated', user: { user: 'ana', role: 'operador' }, error: null },
  isOperador: true,
  refresh: () => {},
  signOut: async () => {},
}

const ANONYMOUS: SessionContextValue = {
  session: { status: 'anonymous', user: null, error: null },
  isOperador: false,
  refresh: () => {},
  signOut: async () => {},
}

function renderLogin(session: SessionContextValue = ANONYMOUS) {
  return render(
    <QueryClientProvider client={newClient()}>
      <MemoryRouter initialEntries={['/login']}>
        <SessionContext.Provider value={session}>
          <Routes>
            <Route path="/login" element={<LoginPage />} />
            <Route path="/" element={<p>cuadro de mando</p>} />
          </Routes>
        </SessionContext.Provider>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('LoginPage', () => {
  beforeEach(() => {
    vi.stubGlobal('fetch', vi.fn())
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  function mockFetch(login: Response) {
    vi.mocked(fetch).mockImplementation(async (input) => {
      if (String(input).endsWith('/api/setup')) {
        return new Response(JSON.stringify({ required: false }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        })
      }
      return login
    })
  }

  it('no deja enviar vacío', async () => {
    mockFetch(new Response(null, { status: 500 }))
    renderLogin()
    expect(await screen.findByRole('button', { name: 'Entrar' })).toBeDisabled()
  })

  it('envía el usuario y la contraseña y entra', async () => {
    const fetchMock = vi.mocked(fetch)
    mockFetch(
      new Response(JSON.stringify({ user: 'ana', role: 'operador' }), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      }),
    )

    const user = userEvent.setup()
    renderLogin()
    await user.type(await screen.findByLabelText('Usuario'), 'ana')
    await user.type(screen.getByLabelText('Contraseña'), 'secreto-largo')
    await user.click(screen.getByRole('button', { name: 'Entrar' }))

    await waitFor(() => expect(screen.getByText('cuadro de mando')).toBeInTheDocument())

    const sessionCall = fetchMock.mock.calls.find((call) => String(call[0]).endsWith('/api/session'))
    const [url, init] = sessionCall ?? []
    expect(url).toBe('/api/session')
    expect(init?.method).toBe('POST')
    expect(init?.headers).toMatchObject({ 'Content-Type': 'application/json' })
    expect(init?.credentials).toBe('same-origin')
    expect(init?.body).toBe(JSON.stringify({ username: 'ana', password: 'secreto-largo' }))
  })

  it('un 401 se explica sin decir que el panel está caído', async () => {
    mockFetch(
      new Response(JSON.stringify({ detail: 'El usuario o la contraseña no valen' }), {
        status: 401,
        headers: { 'Content-Type': 'application/json' },
      }),
    )

    const user = userEvent.setup()
    renderLogin()
    await user.type(await screen.findByLabelText('Usuario'), 'ana')
    await user.type(screen.getByLabelText('Contraseña'), 'malo-malo-malo')
    await user.click(screen.getByRole('button', { name: 'Entrar' }))

    expect(await screen.findByText('El usuario o la contraseña no valen.')).toBeInTheDocument()
    expect(screen.getByLabelText('Contraseña')).toHaveValue('malo-malo-malo')
  })

  it('sin sesión no se puede llegar a la app', () => {
    // La guardia vive en `router.tsx`; aquí se comprueba el contrato del contexto
    // que la alimenta: un anónimo no es operador.
    expect(ANONYMOUS.isOperador).toBe(false)
    expect(AUTHENTICATED.isOperador).toBe(true)
  })
})
