import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { App, ConfigProvider } from 'antd'
import { useState } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { VcsProvider } from '@/config/catalog'
import { exampleDocument } from '@/config/fixture'
import {
  chooseProvider,
  getStackDraft,
  resetStackDraft,
  savedProvider,
  setStackEnv,
  stackChanges,
} from '@/config/stackDraft'
import { WorkspaceProvider } from '@/config/workspace'
import { ProviderBlock } from '@/panels/ProviderBlock'
import { EXAMPLE_STACK_ENV } from '@/panels/StackSection'
import { SessionProvider } from '@/session/session'

function Harness({ announced }: { announced: VcsProvider | null }) {
  const [chosen, setChosen] = useState<VcsProvider | null>(null)
  const [shown, setShown] = useState(true)
  return (
    <>
      <div data-testid="chosen">{chosen ?? ''}</div>
      <button type="button" onClick={() => setShown(false)}>
        Ocultar
      </button>
      <button type="button" onClick={() => setShown(true)}>
        Mostrar
      </button>
      {shown ? <ProviderBlock announced={announced} onProvider={setChosen} /> : null}
    </>
  )
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

function renderBlock(announced: VcsProvider | null = null) {
  return render(
    <ConfigProvider>
      <App>
        <SessionProvider example onLeaveExample={() => undefined}>
          <WorkspaceProvider mode="example">
            <Harness announced={announced} />
          </WorkspaceProvider>
        </SessionProvider>
      </App>
    </ConfigProvider>,
  )
}

describe('bloque Proveedor de Repositorio', () => {
  beforeEach(() => resetStackDraft())

  it('lo guardado manda; vacío cuenta como GitHub, el de fábrica', () => {
    const field = { name: 'VCS_PROVIDER', title: '', help: '', generated: false, secret: false, set: true }
    expect(savedProvider(null)).toBeNull()
    expect(savedProvider({ fields: [{ ...field, value: 'github' }] })).toBe('github')
    expect(savedProvider({ fields: [{ ...field, value: '' }] })).toBe('github')
  })

  it('elegir GitHub cambia el token y avisa a la ficha', () => {
    renderBlock()
    expect(screen.getByTestId('chosen')).toHaveTextContent('twg')
    expect(screen.getByLabelText('Token de Bitbucket')).toHaveAttribute('autocomplete', 'new-password')
    fireEvent.click(screen.getByText('GitHub'))
    expect(screen.getByTestId('chosen')).toHaveTextContent('github')
    expect(screen.getByLabelText('Token de GitHub')).toBeInTheDocument()
    expect(screen.queryByLabelText('Token de Bitbucket')).not.toBeInTheDocument()
    expect(screen.getByText('Sin publicar')).toBeInTheDocument()
  })

  it('enseña el final del token guardado', () => {
    const fields = EXAMPLE_STACK_ENV.fields.map((item) =>
      item.name === 'TWG_BBC_TOKEN' ? { ...item, set: true, tail: 'x7Qf' } : item,
    )
    setStackEnv({ fields })
    renderBlock()
    expect(screen.getByTestId('provider-TWG_BBC_TOKEN')).toHaveTextContent('************x7Qf')
  })

  it('cambiar de proveedor vacía el token escrito', () => {
    renderBlock()
    fireEvent.change(screen.getByLabelText('Token de Bitbucket'), { target: { value: 'de-bitbucket' } })
    fireEvent.click(screen.getByText('GitHub'))
    expect(screen.getByLabelText('Token de GitHub')).toHaveValue('')
  })

  it('al desmontarse la ficha vuelve al proveedor anunciado', () => {
    renderBlock()
    fireEvent.click(screen.getByText('GitHub'))
    expect(screen.getByTestId('chosen')).toHaveTextContent('github')
    fireEvent.click(screen.getByText('Ocultar'))
    expect(screen.getByTestId('chosen')).toHaveTextContent('')
  })

  it('dice qué está en marcha si no coincide con lo guardado', () => {
    renderBlock('github')
    expect(screen.getByText('En marcha: GitHub')).toBeInTheDocument()
  })

  it('no tiene botón propio: se aplica con Publicar', () => {
    renderBlock()
    fireEvent.click(screen.getByText('GitHub'))
    expect(screen.queryByRole('button', { name: 'Guardar proveedor' })).not.toBeInTheDocument()
  })

  it('la elección sigue pendiente al volver a la sección', () => {
    renderBlock()
    fireEvent.click(screen.getByText('GitHub'))
    fireEvent.click(screen.getByText('Ocultar'))
    fireEvent.click(screen.getByText('Mostrar'))
    expect(screen.getByTestId('chosen')).toHaveTextContent('github')
    expect(screen.getByText('Sin publicar')).toBeInTheDocument()
  })

  it('salir olvida la elección y el token sin publicar', () => {
    const { unmount } = renderBlock()
    fireEvent.click(screen.getByText('GitHub'))
    fireEvent.change(screen.getByLabelText('Token de GitHub'), { target: { value: 'secreto' } })
    unmount()
    expect(getStackDraft()).toEqual({ env: null, choice: null, token: '' })
    renderBlock()
    expect(screen.getByTestId('chosen')).toHaveTextContent('twg')
    expect(screen.getByLabelText('Token de Bitbucket')).toHaveValue('')
    expect(screen.queryByText('Sin publicar')).not.toBeInTheDocument()
  })

  it('volver a elegir el guardado deshace la elección', () => {
    renderBlock()
    fireEvent.click(screen.getByText('GitHub'))
    fireEvent.click(screen.getByText('Bitbucket'))
    expect(screen.queryByText('Sin publicar')).not.toBeInTheDocument()
  })
})

describe('bloque Proveedor: la lectura de data/stack.env', () => {
  beforeEach(() => resetStackDraft())
  afterEach(() => vi.unstubAllGlobals())

  /** Servidor con la lectura de `data/stack.env` en manos del test. */
  function stubStackRead() {
    let answer: (response: Response) => void = () => undefined
    let fail: (error: Error) => void = () => undefined
    vi.stubGlobal(
      'fetch',
      vi.fn((input: RequestInfo | URL) => {
        const url = String(input)
        if (url === '/api/session') return Promise.resolve(json({ user: 'ana', role: 'operador' }))
        if (url === '/api/stack/env') {
          return new Promise<Response>((resolve, reject) => {
            answer = resolve
            fail = reject
          })
        }
        return Promise.resolve(json(exampleDocument))
      }),
    )
    return {
      answer: (body: unknown) => answer(json(body)),
      fail: () => fail(new Error('caído')),
    }
  }

  function renderLive() {
    return render(
      <ConfigProvider>
        <App>
          <SessionProvider example={false} onLeaveExample={() => undefined}>
            <WorkspaceProvider mode="live">
              <Harness announced={null} />
            </WorkspaceProvider>
          </SessionProvider>
        </App>
      </ConfigProvider>,
    )
  }

  const withProvider = (value: string) => ({
    fields: EXAMPLE_STACK_ENV.fields.map((field) => (field.name === 'VCS_PROVIDER' ? { ...field, value } : field)),
  })

  it('una lectura que llega después de publicar no pisa lo publicado', async () => {
    const server = stubStackRead()
    renderLive()
    await waitFor(() => expect(fetch).toHaveBeenCalledWith('/api/stack/env', expect.anything()))
    // «Publicar» escribe el fichero mientras la lectura sigue en vuelo.
    act(() => setStackEnv(withProvider('github')))
    await act(async () => server.answer(withProvider('twg')))
    expect(savedProvider(getStackDraft().env)).toBe('github')
  })

  it('si la relectura falla, lo pendiente sigue en el panel', async () => {
    act(() => {
      setStackEnv(EXAMPLE_STACK_ENV)
      chooseProvider('github')
    })
    const server = stubStackRead()
    renderLive()
    await waitFor(() => expect(fetch).toHaveBeenCalledWith('/api/stack/env', expect.anything()))
    await act(async () => server.fail())
    expect(getStackDraft().env).toBe(EXAMPLE_STACK_ENV)
    expect(stackChanges(getStackDraft()).map((change) => change.name)).toEqual(['VCS_PROVIDER'])
    expect(screen.getByText('Sin publicar')).toBeInTheDocument()
  })
})
