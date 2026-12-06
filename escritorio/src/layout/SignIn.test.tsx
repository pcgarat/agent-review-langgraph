import { ConfigProvider } from 'antd'
import { fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { SessionProvider } from '@/session/session'
import { SignIn } from './SignIn'

function renderSignIn() {
  return render(
    <ConfigProvider>
      <SessionProvider example={false} onLeaveExample={() => undefined}>
        <SignIn onExample={() => undefined} />
      </SessionProvider>
    </ConfigProvider>,
  )
}

describe('SignIn', () => {
  beforeEach(() => {
    vi.stubGlobal('fetch', vi.fn())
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
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('un 409 en el alta pasa a entrar', async () => {
    vi.mocked(fetch).mockImplementation(async (input, init) => {
      const url = String(input)
      const method = init?.method ?? 'GET'
      if (url.endsWith('/api/session') && method === 'GET') {
        return new Response(JSON.stringify({ detail: 'Falta la sesion del panel' }), {
          status: 401,
          headers: { 'Content-Type': 'application/json' },
        })
      }
      if (url.endsWith('/api/setup') && method === 'POST') {
        return new Response(JSON.stringify({ detail: 'Ya hay un usuario' }), {
          status: 409,
          headers: { 'Content-Type': 'application/json' },
        })
      }
      if (url.endsWith('/api/setup')) {
        return new Response(JSON.stringify({ required: true }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        })
      }
      return new Response(null, { status: 500 })
    })

    renderSignIn()
    fireEvent.change(await screen.findByLabelText('Usuario'), { target: { value: 'ana' } })
    fireEvent.change(screen.getByLabelText('Contraseña'), { target: { value: 'contrasena-ok' } })
    fireEvent.change(screen.getByLabelText('Repetir contraseña'), { target: { value: 'contrasena-ok' } })
    fireEvent.click(screen.getByRole('button', { name: 'Crear y entrar' }))

    expect(await screen.findByText('Ya hay un usuario. Entra con esa cuenta.')).toBeInTheDocument()
    expect(screen.getByText('Nombre y contraseña. La sesión queda en una cookie y no vuelve a mostrarse.')).toBeInTheDocument()
    expect(screen.queryByText('No se pudo entrar. Revisa que el servicio esté levantado.')).not.toBeInTheDocument()
  })
})
