import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { App, ConfigProvider } from 'antd'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { rowsFrom } from '@/config/catalog'
import { exampleDocument } from '@/config/fixture'
import { useWorkspace, WorkspaceProvider } from '@/config/workspace'
import { RegistrySection } from '@/panels/RegistrySection'
import { SessionProvider } from '@/session/session'

const row = rowsFrom(exampleDocument.initial).find((item) => item.name === 'models_registry')!

function renderRegistry(mode: 'example' | 'live' = 'example') {
  return render(
    <ConfigProvider>
      <App>
        <SessionProvider example={mode === 'example'} onLeaveExample={() => undefined}>
          <WorkspaceProvider mode={mode}>
            {mode === 'example' ? <Breaker /> : null}
            <RegistrySection row={{ ...row, otherEngine: false }} />
          </WorkspaceProvider>
        </SessionProvider>
      </App>
    </ConfigProvider>,
  )
}

function Breaker() {
  const workspace = useWorkspace()
  return (
    <button type="button" onClick={() => workspace.update('models_registry', '{"bindings": {}}')}>
      Romper
    </button>
  )
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

const catalogPayload = {
  available: true,
  source: 'models.dev',
  read_at: '2026-12-07T00:00:00Z',
  providers: {
    nan: [
      {
        model: 'deepseek-v4-flash',
        catalog: { context_window: 1000, max_output_tokens: 393216, kind: 'chat' },
      },
      {
        model: 'sin-ventana',
        catalog: { context_window: 1000, max_output_tokens: 200, kind: 'chat' },
      },
    ],
  },
}

describe('registro de modelos', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('pinta un control por campo y marca el chat sin ventana', () => {
    renderRegistry()
    const provider = screen.getByTestId('provider-nan')
    expect(within(provider).getByLabelText('URL base de nan')).toHaveValue('https://api.nan.builders/v1')
    expect(within(provider).getByLabelText('Clave de nan')).toHaveValue('${LLM_API_KEY}')
    expect(screen.queryByDisplayValue(/"providers"/)).toBeNull()

    const model = screen.getByTestId('model-deepseek-v4-flash')
    expect(within(model).getByLabelText('Ventana de deepseek-v4-flash')).toHaveValue('1048576')
    expect(within(model).getByRole('button', { name: /Ver en Nodos/ })).toHaveTextContent('Seguridad')
    expect(screen.getByText('1 modelo de chat sin ventana de contexto')).toBeInTheDocument()
    expect(screen.getByTestId('model-sin-ventana')).toHaveTextContent('Sin ventana de contexto')
    expect(screen.getAllByRole('button', { name: 'Cargar del catálogo' })[0]).toBeDisabled()
    expect(screen.getByText('El ejemplo no consulta el catálogo.')).toBeInTheDocument()
  })

  it('bajar el techo por debajo del pedido lo dice y no impide el formulario', () => {
    renderRegistry()
    const model = screen.getByTestId('model-deepseek-v4-flash')
    const ceiling = within(model).getByLabelText('Salida máxima de deepseek-v4-flash')
    fireEvent.change(ceiling, { target: { value: '100' } })
    fireEvent.blur(ceiling)
    expect(model).toHaveTextContent('Piden más que el techo')
    expect(model).toHaveTextContent('2048')
    expect(screen.getByRole('button', { name: 'Añadir proveedor' })).toBeEnabled()
  })

  it('renombrar un modelo usado pide las dos salidas', () => {
    renderRegistry()
    const model = screen.getByTestId('model-deepseek-v4-flash')
    const key = within(model).getByLabelText('Clave de deepseek-v4-flash')
    fireEvent.change(key, { target: { value: 'flash-nuevo' } })
    fireEvent.blur(key)
    expect(screen.getByRole('button', { name: 'Solo el nombre' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Cambiar también los roles' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Cancelar' }))
    expect(screen.queryByRole('button', { name: 'Solo el nombre' })).toBeNull()
    expect(screen.getByLabelText('Clave de deepseek-v4-flash')).toHaveValue('deepseek-v4-flash')
  })

  it('un renombrado rechazado vuelve a pintar la clave del documento', async () => {
    renderRegistry()
    const key = screen.getByLabelText('Clave de deepseek-v4-flash')
    fireEvent.change(key, { target: { value: 'sin-ventana' } })
    fireEvent.blur(key)
    fireEvent.click(screen.getByRole('button', { name: 'Solo el nombre' }))
    expect(await screen.findByText('Ya hay un modelo sin-ventana.')).toBeInTheDocument()
    expect(screen.getByLabelText('Clave de deepseek-v4-flash')).toHaveValue('deepseek-v4-flash')
  })

  it('cambiar también los roles deja el modelo nuevo en la ficha', () => {
    renderRegistry()
    const key = screen.getByLabelText('Clave de deepseek-v4-flash')
    fireEvent.change(key, { target: { value: 'flash-nuevo' } })
    fireEvent.blur(key)
    fireEvent.click(screen.getByRole('button', { name: 'Cambiar también los roles' }))
    const renamed = screen.getByTestId('model-flash-nuevo')
    expect(within(renamed).getByRole('button', { name: /Ver en Nodos/ })).toHaveTextContent('Seguridad')
  })

  it('quita un par y no publica una fila a medias', () => {
    renderRegistry()
    const provider = screen.getByTestId('provider-nan')
    const key = within(provider).getByLabelText('Valores por defecto de nan clave 1')
    fireEvent.change(key, { target: { value: '' } })
    expect(screen.queryByText('Cada par necesita clave y valor.')).toBeNull()
    expect(key).toHaveValue('')
    fireEvent.blur(key)
    expect(screen.getByText('Cada par necesita clave y valor.')).toBeInTheDocument()
    expect(key).toHaveValue('')

    fireEvent.click(within(provider).getByRole('button', { name: 'Quitar Valores por defecto de nan 1' }))
    expect(within(provider).queryByLabelText('Valores por defecto de nan clave 1')).toBeNull()
  })

  it('borrar un proveedor avisa de los modelos que lo citan', () => {
    renderRegistry()
    fireEvent.click(screen.getByRole('button', { name: 'Borrar proveedor' }))
    const warning = screen.getByText(/elija otro proveedor/)
    expect(warning).toHaveTextContent('deepseek-v4-flash')
    expect(warning).toHaveTextContent('sin-ventana')
  })

  it('un registro ilegible sigue pudiendo volver a la fábrica', () => {
    renderRegistry()
    fireEvent.click(screen.getByRole('button', { name: 'Romper' }))
    expect(screen.getByText('El registro no se puede leer')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Añadir proveedor' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Valor de fábrica' })).toBeEnabled()
    fireEvent.click(screen.getByRole('button', { name: 'Valor de fábrica' }))
    expect(screen.getByTestId('provider-nan')).toBeInTheDocument()
  })

  it('cargar lo que falte no pisa un cambio hecho mientras llega el catálogo', async () => {
    let catalogCalls = 0
    let release = (): void => {
      throw new Error('el catálogo no llegó')
    }
    vi.stubGlobal(
      'fetch',
      vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input)
        if (url === '/api/session') return Promise.resolve(json({ user: 'ana', role: 'operador' }))
        if (url === '/api/config') return Promise.resolve(json(exampleDocument))
        if (url === '/api/models/catalog' && init?.method === 'POST') {
          catalogCalls += 1
          if (catalogCalls === 1) return Promise.resolve(json(catalogPayload))
          return new Promise<Response>((resolve) => {
            release = () => resolve(json(catalogPayload))
          })
        }
        return Promise.resolve(json({}))
      }),
    )
    renderRegistry('live')
    const fill = await screen.findByRole('button', { name: 'Cargar lo que falte' }, { timeout: 2000 })
    await waitFor(() => expect(fill).toBeEnabled())
    fireEvent.click(fill)
    const ceiling = screen.getByLabelText('Salida máxima de deepseek-v4-flash')
    fireEvent.change(ceiling, { target: { value: '100' } })
    fireEvent.blur(ceiling)
    release()
    await waitFor(() => expect(screen.getByLabelText('Ventana de sin-ventana')).toHaveValue('1000'))
    expect(screen.getByLabelText('Salida máxima de deepseek-v4-flash')).toHaveValue('100')
  })

  it('cargar lo que falte no aplica una sugerencia si cambió la URL', async () => {
    let catalogCalls = 0
    let release = (): void => {
      throw new Error('el catálogo no llegó')
    }
    vi.stubGlobal(
      'fetch',
      vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input)
        if (url === '/api/session') return Promise.resolve(json({ user: 'ana', role: 'operador' }))
        if (url === '/api/config') return Promise.resolve(json(exampleDocument))
        if (url === '/api/models/catalog' && init?.method === 'POST') {
          catalogCalls += 1
          if (catalogCalls === 1) return Promise.resolve(json(catalogPayload))
          return new Promise<Response>((resolve) => {
            release = () => resolve(json(catalogPayload))
          })
        }
        return Promise.resolve(json({}))
      }),
    )
    renderRegistry('live')
    const fill = await screen.findByRole('button', { name: 'Cargar lo que falte' }, { timeout: 2000 })
    await waitFor(() => expect(fill).toBeEnabled())
    fireEvent.click(fill)
    const url = screen.getByLabelText('URL base de nan')
    fireEvent.change(url, { target: { value: 'https://otro.example/v1' } })
    release()
    await waitFor(() => expect(screen.getByLabelText('URL base de nan')).toHaveValue('https://otro.example/v1'))
    expect(screen.getByLabelText('Ventana de sin-ventana')).toHaveValue('')
  })

  it('sustituir el valor del catálogo conserva lo editado mientras llegaba', async () => {
    let catalogCalls = 0
    let release = (): void => {
      throw new Error('el catálogo no llegó')
    }
    vi.stubGlobal(
      'fetch',
      vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input)
        if (url === '/api/session') return Promise.resolve(json({ user: 'ana', role: 'operador' }))
        if (url === '/api/config') return Promise.resolve(json(exampleDocument))
        if (url === '/api/models/catalog' && init?.method === 'POST') {
          catalogCalls += 1
          if (catalogCalls === 1) return Promise.resolve(json(catalogPayload))
          return new Promise<Response>((resolve) => {
            release = () => resolve(json(catalogPayload))
          })
        }
        return Promise.resolve(json({}))
      }),
    )
    renderRegistry('live')
    const model = await screen.findByTestId('model-deepseek-v4-flash', undefined, { timeout: 2000 })
    const load = within(model).getByRole('button', { name: 'Cargar del catálogo' })
    await waitFor(() => expect(load).toBeEnabled())
    fireEvent.click(load)
    const timeout = screen.getByLabelText('Espera de nan')
    fireEvent.change(timeout, { target: { value: '15' } })
    fireEvent.blur(timeout)
    release()
    const replace = await screen.findByRole('button', { name: 'Sustituir' }, { timeout: 2000 })
    expect(screen.getByLabelText('Espera de nan')).toHaveValue('15')
    fireEvent.click(replace)
    expect(screen.getByLabelText('Ventana de deepseek-v4-flash')).toHaveValue('1000')
    expect(screen.getByLabelText('Espera de nan')).toHaveValue('15')
  })
})
