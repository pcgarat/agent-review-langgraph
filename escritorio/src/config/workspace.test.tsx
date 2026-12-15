import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { App, ConfigProvider } from 'antd'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { exampleDocument } from '@/config/fixture'
import { chooseProvider, getStackDraft, resetStackDraft, setProviderToken, setStackEnv } from '@/config/stackDraft'
import { EXAMPLE_STACK_ENV } from '@/panels/StackSection'
import { useWorkspace, WorkspaceProvider } from '@/config/workspace'
import { SessionProvider } from '@/session/session'

/** Expone lo que interesa del espacio de trabajo y deja tocarlo con botones. */
function Harness() {
  const workspace = useWorkspace()
  const profile = workspace.rows.find((row) => row.name === 'repo_profile')
  return (
    <>
      <div data-testid="status">{workspace.status}</div>
      <div data-testid="changes">{workspace.changes.join(',')}</div>
      <div data-testid="pending">{workspace.pendingCount}</div>
      <div data-testid="section">{workspace.section}</div>
      <div data-testid="failure">{workspace.failure?.title ?? ''}</div>
      <div data-testid="failure-body">{workspace.failure?.body ?? ''}</div>
      <div data-testid="failure-reload">{workspace.failure?.reload ? 'si' : ''}</div>
      <div data-testid="profile-issue">{profile === undefined ? '' : (workspace.issue(profile) ?? '')}</div>
      <div data-testid="profile-value">{String(workspace.values.repo_profile ?? '')}</div>
      <div data-testid="findings">{String(workspace.values.llm_max_findings ?? '')}</div>
      <button type="button" onClick={() => workspace.update('repo_profile', 'checks: [lint]')}>
        Perfil YAML
      </button>
      <button type="button" onClick={() => workspace.update('repo_profile', '{"checks":["lint"]}')}>
        Perfil JSON
      </button>
      <button type="button" onClick={() => workspace.update('llm_max_findings', '3')}>
        Cambiar hallazgos
      </button>
      <button type="button" onClick={() => workspace.setSection('lotes')}>
        Ir a lotes
      </button>
      <button type="button" onClick={workspace.publish}>
        Publicar
      </button>
    </>
  )
}

function renderWorkspace(mode: 'live' | 'example') {
  return render(
    <ConfigProvider>
      <App>
        <SessionProvider example={mode === 'example'} onLeaveExample={() => undefined}>
          <WorkspaceProvider mode={mode}>
            <Harness />
          </WorkspaceProvider>
        </SessionProvider>
      </App>
    </ConfigProvider>,
  )
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

const pretty = (value: unknown) => JSON.stringify(value, null, 2)

describe('espacio de trabajo: diales documento', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('tras publicar se pinta lo publicado y el documento no queda pendiente', () => {
    renderWorkspace('example')
    fireEvent.click(screen.getByRole('button', { name: 'Perfil JSON' }))
    expect(screen.getByTestId('changes')).toHaveTextContent('repo_profile')

    fireEvent.click(screen.getByRole('button', { name: 'Publicar' }))
    expect(screen.getByTestId('changes')).toHaveTextContent(/^$/)
    expect(screen.getByTestId('profile-value').textContent).toBe(pretty({ checks: ['lint'] }))

    // Tocar otro dial no arrastra el documento: su texto ya es el publicado.
    fireEvent.click(screen.getByRole('button', { name: 'Cambiar hallazgos' }))
    expect(screen.getByTestId('changes').textContent).toBe('llm_max_findings')
  })

  it('el ejemplo no publica YAML: no hay servidor que lo lea', () => {
    renderWorkspace('example')
    fireEvent.click(screen.getByRole('button', { name: 'Ir a lotes' }))
    fireEvent.click(screen.getByRole('button', { name: 'Perfil YAML' }))
    fireEvent.click(screen.getByRole('button', { name: 'Publicar' }))

    expect(screen.getByTestId('failure')).toHaveTextContent('El ejemplo solo publica JSON')
    expect(screen.getByTestId('section')).toHaveTextContent('parches')
    // Sigue pendiente y con su texto: nada se ha guardado como cadena.
    expect(screen.getByTestId('changes')).toHaveTextContent('repo_profile')
    expect(screen.getByTestId('profile-value')).toHaveTextContent('checks: [lint]')
  })

  it('el 400 lleva a la fila culpada y solo se borra al editar ese dial', async () => {
    const message = 'repo_profile: YAML inválido (línea 1): se esperaba un mapa'
    vi.stubGlobal(
      'fetch',
      vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input)
        if (url === '/api/session') return Promise.resolve(json({ user: 'ana', role: 'operador' }))
        if (url === '/config' && init?.method === 'POST') {
          return Promise.resolve(json({ detail: { detail: message, field: 'repo_profile' } }, 400))
        }
        return Promise.resolve(json(exampleDocument))
      }),
    )
    renderWorkspace('live')
    await waitFor(() => expect(screen.getByTestId('status')).toHaveTextContent('ready'))

    fireEvent.click(screen.getByRole('button', { name: 'Ir a lotes' }))
    fireEvent.click(screen.getByRole('button', { name: 'Perfil YAML' }))
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Publicar' }))
    })

    await waitFor(() => expect(screen.getByTestId('profile-issue')).toHaveTextContent(message))
    expect(screen.getByTestId('section')).toHaveTextContent('parches')

    fireEvent.click(screen.getByRole('button', { name: 'Cambiar hallazgos' }))
    expect(screen.getByTestId('profile-issue')).toHaveTextContent(message)

    fireEvent.click(screen.getByRole('button', { name: 'Perfil JSON' }))
    expect(screen.getByTestId('profile-issue')).toHaveTextContent(/^$/)
  })

  it('un 409 sustituye el borrador por lo publicado', async () => {
    const published = {
      ...exampleDocument,
      revision: 9,
      initial: { ...exampleDocument.initial, llm_max_findings: 7 },
      values: { ...exampleDocument.values, llm_max_findings: 7 },
    }
    let posted = false
    vi.stubGlobal(
      'fetch',
      vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input)
        if (url === '/api/session') return Promise.resolve(json({ user: 'ana', role: 'operador' }))
        if (url === '/config' && init?.method === 'POST') {
          posted = true
          return Promise.resolve(json({ detail: { detail: 'otra versión', revision: 9 } }, 409))
        }
        if (posted) return Promise.resolve(json(published))
        return Promise.resolve(json(exampleDocument))
      }),
    )
    renderWorkspace('live')
    await waitFor(() => expect(screen.getByTestId('status')).toHaveTextContent('ready'))
    fireEvent.click(screen.getByRole('button', { name: 'Cambiar hallazgos' }))
    expect(screen.getByTestId('findings')).toHaveTextContent('3')

    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Publicar' }))
    })

    await waitFor(() => expect(screen.getByTestId('findings')).toHaveTextContent('7'))
    expect(screen.getByTestId('failure')).toHaveTextContent('Alguien publicó antes')
    expect(screen.getByTestId('failure-body')).toHaveTextContent('muestra lo publicado')
    expect(screen.getByTestId('failure-reload')).toHaveTextContent(/^$/)
    expect(screen.getByTestId('changes')).toHaveTextContent(/^$/)
  })
})

describe('espacio de trabajo: el proveedor de data/stack.env', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
    resetStackDraft()
  })

  /** Servidor falso: apunta cada POST y deja elegir la respuesta de `data/stack.env`. */
  function stubServer(stackStatus = 200, configStatus = 200) {
    const posts: Array<{ url: string; body: unknown }> = []
    const githubEnv = {
      fields: EXAMPLE_STACK_ENV.fields.map((field) =>
        field.name === 'VCS_PROVIDER' ? { ...field, value: 'github' } : field,
      ),
    }
    vi.stubGlobal(
      'fetch',
      vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input)
        if (url === '/api/session') return Promise.resolve(json({ user: 'ana', role: 'operador' }))
        if (url === '/api/stack/pending') return Promise.resolve(json({ available: true, services: [] }))
        if (init?.method === 'POST') {
          posts.push({ url, body: JSON.parse(String(init.body)) })
          if (url === '/api/stack/env') {
            return Promise.resolve(stackStatus === 200 ? json(githubEnv) : json({ detail: 'no' }, stackStatus))
          }
          if (configStatus !== 200) return Promise.resolve(json({ detail: 'no' }, configStatus))
          return Promise.resolve(json({ revision: exampleDocument.revision + 1 }))
        }
        return Promise.resolve(json(exampleDocument))
      }),
    )
    return posts
  }

  async function ready() {
    renderWorkspace('live')
    await waitFor(() => expect(screen.getByTestId('status')).toHaveTextContent('ready'))
    act(() => {
      setStackEnv(EXAMPLE_STACK_ENV)
      chooseProvider('github')
    })
  }

  it('publicar solo el proveedor escribe data/stack.env y no toca los diales', async () => {
    const posts = stubServer()
    await ready()
    expect(screen.getByTestId('pending')).toHaveTextContent('1')
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Publicar' }))
    })
    await waitFor(() => expect(screen.getByTestId('pending')).toHaveTextContent('0'))
    expect(posts).toEqual([{ url: '/api/stack/env', body: { values: { VCS_PROVIDER: 'github' } } }])
    expect(getStackDraft().choice).toBeNull()
  })

  it('con un dial, primero data/stack.env y después la configuración', async () => {
    const posts = stubServer()
    await ready()
    fireEvent.click(screen.getByRole('button', { name: 'Cambiar hallazgos' }))
    expect(screen.getByTestId('pending')).toHaveTextContent('2')
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Publicar' }))
    })
    await waitFor(() => expect(posts.map((post) => post.url)).toEqual(['/api/stack/env', '/config']))
  })

  it('si data/stack.env no se puede escribir, no se publica nada y el borrador sigue', async () => {
    const posts = stubServer(500)
    await ready()
    fireEvent.click(screen.getByRole('button', { name: 'Cambiar hallazgos' }))
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Publicar' }))
    })
    await waitFor(() => expect(screen.getByTestId('failure')).toHaveTextContent('No se pudo guardar el proveedor'))
    expect(posts.map((post) => post.url)).toEqual(['/api/stack/env'])
    expect(screen.getByTestId('pending')).toHaveTextContent('2')
    expect(getStackDraft().choice).toBe('github')
  })

  it('el token viaja con la clave del proveedor elegido', async () => {
    const posts = stubServer()
    await ready()
    act(() => setProviderToken(' ghp-nuevo '))
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Publicar' }))
    })
    await waitFor(() => expect(screen.getByTestId('pending')).toHaveTextContent('0'))
    expect(posts).toEqual([
      { url: '/api/stack/env', body: { values: { VCS_PROVIDER: 'github', GITHUB_TOKEN: 'ghp-nuevo' } } },
    ])
  })

  it('publicar solo un token escribe data/stack.env y no toca los diales', async () => {
    const posts = stubServer()
    renderWorkspace('live')
    await waitFor(() => expect(screen.getByTestId('status')).toHaveTextContent('ready'))
    act(() => {
      setStackEnv(EXAMPLE_STACK_ENV)
      setProviderToken('de-bitbucket')
    })
    expect(screen.getByTestId('pending')).toHaveTextContent('1')
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Publicar' }))
    })
    await waitFor(() => expect(screen.getByTestId('pending')).toHaveTextContent('0'))
    expect(posts).toEqual([{ url: '/api/stack/env', body: { values: { TWG_BBC_TOKEN: 'de-bitbucket' } } }])
    expect(screen.getByTestId('failure')).toHaveTextContent(/^$/)
  })

  it('si fallan los diales después de data/stack.env, el aviso dice que el fichero sí se guardó', async () => {
    const posts = stubServer(200, 503)
    await ready()
    fireEvent.click(screen.getByRole('button', { name: 'Cambiar hallazgos' }))
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Publicar' }))
    })
    await waitFor(() => expect(screen.getByTestId('failure')).toHaveTextContent('No se pudo guardar'))
    expect(posts.map((post) => post.url)).toEqual(['/api/stack/env', '/config'])
    const body = screen.getByTestId('failure-body')
    expect(body).toHaveTextContent('data/stack.env sí se guardó')
    expect(body).not.toHaveTextContent('No se escribió nada')
    // El proveedor ya está escrito; el dial sigue pendiente.
    expect(screen.getByTestId('pending')).toHaveTextContent('1')
    expect(screen.getByTestId('changes')).toHaveTextContent('llm_max_findings')
  })

  it('si data/stack.env se escribió y los diales dan 400, el aviso también lo dice', async () => {
    const posts = stubServer(200, 400)
    await ready()
    fireEvent.click(screen.getByRole('button', { name: 'Cambiar hallazgos' }))
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Publicar' }))
    })
    await waitFor(() => expect(screen.getByTestId('failure')).toHaveTextContent('Hay un valor que no encaja'))
    expect(posts.map((post) => post.url)).toEqual(['/api/stack/env', '/config'])
    expect(screen.getByTestId('failure-body')).toHaveTextContent('data/stack.env sí se guardó')
  })

  it('si data/stack.env se escribió y los diales dan 409, el aviso lo dice sin repetir la coletilla', async () => {
    const posts = stubServer(200, 409)
    await ready()
    fireEvent.click(screen.getByRole('button', { name: 'Cambiar hallazgos' }))
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Publicar' }))
    })
    await waitFor(() => expect(screen.getByTestId('failure')).toHaveTextContent('La revisión cambió'))
    expect(posts.map((post) => post.url)).toEqual(['/api/stack/env', '/config'])
    const body = screen.getByTestId('failure-body').textContent ?? ''
    expect(body).toContain('data/stack.env sí se guardó')
    expect(body).not.toContain('No se escribió nada')
  })

  it('sin borrador de data/stack.env, un fallo de los diales no lo menciona', async () => {
    stubServer(200, 503)
    renderWorkspace('live')
    await waitFor(() => expect(screen.getByTestId('status')).toHaveTextContent('ready'))
    fireEvent.click(screen.getByRole('button', { name: 'Cambiar hallazgos' }))
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Publicar' }))
    })
    await waitFor(() => expect(screen.getByTestId('failure-body')).toHaveTextContent('No se escribió nada'))
    expect(screen.getByTestId('failure-body')).not.toHaveTextContent('data/stack.env')
  })

  it('salir del espacio de trabajo olvida el borrador', async () => {
    stubServer()
    const { unmount } = renderWorkspace('live')
    await waitFor(() => expect(screen.getByTestId('status')).toHaveTextContent('ready'))
    act(() => {
      setStackEnv(EXAMPLE_STACK_ENV)
      chooseProvider('github')
      setProviderToken('secreto')
    })
    unmount()
    expect(getStackDraft()).toEqual({ env: null, choice: null, token: '' })
  })

  it('en el ejemplo, con diales y proveedor, se publican los diales y el borrador se descarta', async () => {
    renderWorkspace('example')
    act(() => {
      setStackEnv(EXAMPLE_STACK_ENV)
      chooseProvider('github')
    })
    fireEvent.click(screen.getByRole('button', { name: 'Cambiar hallazgos' }))
    expect(screen.getByTestId('pending')).toHaveTextContent('2')
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Publicar' }))
    })
    expect(screen.getByTestId('pending')).toHaveTextContent('0')
    expect(screen.getByTestId('findings')).toHaveTextContent('3')
    expect(getStackDraft().choice).toBeNull()
  })
})
