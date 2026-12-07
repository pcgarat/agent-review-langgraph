import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { App, ConfigProvider } from 'antd'
import type { IDockviewPanelProps } from 'dockview-react'
import { vi } from 'vitest'

import { api } from '@/api/client'
import { WorkspaceProvider } from '@/config/workspace'
import { ContainerLogPanel } from '@/panels/ContainerLogPanel'
import { SessionProvider } from '@/session/session'
import type { PanelParams } from '@/workspace/registry'

function renderPanel(params: PanelParams, mode: 'example' | 'live' = 'example') {
  return render(
    <ConfigProvider>
      <App>
        <SessionProvider example={mode === 'example'} onLeaveExample={() => undefined}>
          <WorkspaceProvider mode={mode}>
            <ContainerLogPanel {...({ params } as unknown as IDockviewPanelProps<PanelParams>)} />
          </WorkspaceProvider>
        </SessionProvider>
      </App>
    </ConfigProvider>,
  )
}

describe('panel del log de un contenedor', () => {
  it('en el ejemplo pinta hora, texto y stderr sin llamar al API', () => {
    const get = vi.spyOn(api, 'get')
    renderPanel({ panel: 'containerLog', service: 'worker', nonce: 0 })
    const stderr = screen.getByText('WARNING la cola tardó en contestar').closest('.stack-log__line')
    expect(stderr).toHaveClass('stack-log__line--stderr')
    expect(screen.getByText('INFO worker listo, cola reviews:jobs')).toBeInTheDocument()
    expect(screen.getAllByText(/\d{2}:\d{2}:\d{2}\.\d{3}/).length).toBeGreaterThan(0)
    expect(get).not.toHaveBeenCalled()
    get.mockRestore()
  })

  it('un servicio fuera de la lista lo dice y no llama', () => {
    const get = vi.spyOn(api, 'get')
    renderPanel({ panel: 'containerLog', service: 'postgres', nonce: 0 })
    expect(screen.getByText('Este servicio no tiene log desde aquí.')).toBeInTheDocument()
    expect(get).not.toHaveBeenCalled()
    get.mockRestore()
  })

  it('avisa cuando el volcado viene cortado', async () => {
    vi.spyOn(api, 'get').mockImplementation(async (path: string) => {
      if (path === '/api/session') return { user: 'ana', role: 'operador' }
      if (path === '/api/config') throw new Error('sin ficha')
      return {
        service: 'worker',
        container: 'reviews-worker-1',
        at: '2026-12-07T09:12:03.410Z',
        truncated: true,
        lines: [{ at: '2026-12-07T09:12:01.230Z', stream: 'stdout', text: 'última' }],
      }
    })
    renderPanel({ panel: 'containerLog', service: 'worker', nonce: 1 }, 'live')
    expect(await screen.findByText('Faltan las primeras líneas')).toBeInTheDocument()
    expect(screen.getByText('última')).toBeInTheDocument()
    vi.restoreAllMocks()
  })

  it('un fallo de lectura no dice que el contenedor está en silencio', async () => {
    vi.spyOn(api, 'get').mockImplementation(async (path: string) => {
      if (path === '/api/session') return { user: 'ana', role: 'operador' }
      if (path === '/api/config') throw new Error('sin ficha')
      throw new Error('caido')
    })
    renderPanel({ panel: 'containerLog', service: 'worker', nonce: 0 }, 'live')
    expect(await screen.findByText('No se pudo leer el log.')).toBeInTheDocument()
    expect(screen.queryByText('El contenedor no ha escrito nada.')).not.toBeInTheDocument()
    vi.restoreAllMocks()
  })

  it('un recargar que falla conserva las líneas', async () => {
    let fail = false
    const get = vi.spyOn(api, 'get').mockImplementation(async (path: string) => {
      if (path === '/api/session') return { user: 'ana', role: 'operador' }
      if (path === '/api/config') throw new Error('sin ficha')
      if (fail) throw new Error('caido')
      return {
        service: 'worker',
        container: 'reviews-worker-1',
        at: '2026-12-07T09:12:03.410Z',
        truncated: false,
        lines: [{ at: '2026-12-07T09:12:01.230Z', stream: 'stdout', text: 'sigue ahí' }],
      }
    })
    renderPanel({ panel: 'containerLog', service: 'worker', nonce: 0 }, 'live')
    expect(await screen.findByText('sigue ahí')).toBeInTheDocument()
    fail = true
    fireEvent.click(screen.getByRole('button', { name: /Recargar/ }))
    expect(await screen.findByText('No se pudo leer el log.')).toBeInTheDocument()
    expect(screen.getByText('sigue ahí')).toBeInTheDocument()
    expect(get.mock.calls.filter(([path]) => path === '/api/stack/worker/logs').length).toBeGreaterThan(1)
    vi.restoreAllMocks()
  })

  it('recargar vuelve a pedir', async () => {
    const get = vi.spyOn(api, 'get').mockImplementation(async (path: string) => {
      if (path === '/api/session') return { user: 'ana', role: 'operador' }
      if (path === '/api/config') throw new Error('sin ficha')
      return {
        service: 'worker',
        container: 'reviews-worker-1',
        at: '2026-12-07T09:12:03.410Z',
        truncated: false,
        lines: [],
      }
    })
    renderPanel({ panel: 'containerLog', service: 'worker', nonce: 0 }, 'live')
    await waitFor(() => expect(get.mock.calls.filter(([path]) => path === '/api/stack/worker/logs')).toHaveLength(1))
    fireEvent.click(screen.getByRole('button', { name: /Recargar/ }))
    await waitFor(() => expect(get.mock.calls.filter(([path]) => path === '/api/stack/worker/logs')).toHaveLength(2))
    vi.restoreAllMocks()
  })
})
