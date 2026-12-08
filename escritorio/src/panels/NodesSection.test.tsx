import { act, fireEvent, render, screen, within } from '@testing-library/react'

class ResizeObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
}
globalThis.ResizeObserver ??= ResizeObserverStub as unknown as typeof ResizeObserver
import { App, ConfigProvider } from 'antd'

import { rowsFrom } from '@/config/catalog'
import { exampleDocument } from '@/config/fixture'
import { listRows } from '@/config/listing'
import { api } from '@/api/client'
import { nodeRows, NodesSection } from '@/panels/NodesSection'
import { SessionProvider } from '@/session/session'
import { WorkspaceProvider } from '@/config/workspace'

const nodes = nodeRows(
  listRows(rowsFrom(exampleDocument.initial), { section: 'nodos', query: '', engine: 'llm' }).items,
)

function renderNodes(onHelp = () => undefined) {
  return render(
    <ConfigProvider>
      <App>
        <SessionProvider example onLeaveExample={() => undefined}>
          <WorkspaceProvider mode="example">
            <NodesSection rows={nodes} onHelp={onHelp} />
          </WorkspaceProvider>
        </SessionProvider>
      </App>
    </ConfigProvider>,
  )
}

describe('fichas de nodo', () => {
  it('enciende la ficha que ya tiene modelo y colapsa la que no', () => {
    renderNodes()
    const security = screen.getByTestId('node-security')
    const arch = screen.getByTestId('node-arch')

    expect(security).toHaveAttribute('data-open', 'true')
    expect(security).toHaveTextContent('deepseek-v4-flash')
    expect(security).toHaveTextContent('Guía')
    expect(within(security).getByLabelText('Guía')).toHaveValue('Caza lo que toca a seguridad.')
    expect(security).not.toHaveTextContent('Publicado')
    expect(screen.getByRole('switch', { name: 'Participación de Seguridad' })).toBeChecked()
    expect(screen.getByRole('switch', { name: 'Participación de Seguridad' })).toBeEnabled()

    expect(arch).toHaveAttribute('data-open', 'false')
    expect(arch).toHaveTextContent('Elige un modelo')
    expect(arch).not.toHaveTextContent('Guía')
    expect(arch).not.toHaveTextContent('nodo')
    expect(screen.getByRole('switch', { name: 'Participación de Arquitectura' })).toBeDisabled()
    expect(screen.queryByText(/El del fichero/)).toBeNull()
    expect(screen.queryByText(/Publicado:/)).toBeNull()
  })

  it('el selector de una ficha apagada ofrece una sola forma de no correr', () => {
    renderNodes()
    fireEvent.mouseDown(screen.getByLabelText('Modelo de Arquitectura'))
    expect(screen.getByRole('option', { name: 'No corre' })).toBeInTheDocument()
    expect(screen.queryByRole('option', { name: 'Sin modelo' })).not.toBeInTheDocument()
  })

  it('apagar el switch colapsa el nodo y deja el cambio pendiente en la ficha', () => {
    renderNodes()
    fireEvent.click(screen.getByRole('switch', { name: 'Participación de Seguridad' }))
    const security = screen.getByTestId('node-security')
    expect(security).toHaveAttribute('data-open', 'false')
    expect(security).toHaveAttribute('data-changed', 'true')
    expect(security).toHaveTextContent('Elige un modelo')
    expect(screen.getByRole('switch', { name: 'Participación de Seguridad' })).toBeDisabled()
  })

  it('editar la guía deja el cambio en la clave guide', () => {
    renderNodes()
    const security = within(screen.getByTestId('node-security'))
    expect(security.getByRole('button', { name: 'Restaurar valores' })).toBeDisabled()
    fireEvent.change(security.getByLabelText('Guía'), { target: { value: 'Caza solo SQL.' } })
    expect(security.getByLabelText('Guía')).toHaveValue('Caza solo SQL.')
    expect(security.getByRole('button', { name: 'Restaurar valores' })).toBeEnabled()
  })

  it('una respuesta tardía no pisa la guía que se está editando', async () => {
    vi.useFakeTimers()
    const pending: Array<{
      path: string
      resolve: (value: {
        sections: { name: string; owner: string; channel: string; chars: number; text: string }[]
      }) => void
    }> = []
    const post = vi.spyOn(api, 'post').mockImplementation((path: string) => {
      return new Promise((resolve) => {
        pending.push({ path, resolve })
      })
    })
    const ofSecurity = () => pending.filter((item) => item.path.endsWith('/security/preview'))
    try {
      renderNodes()
      await act(async () => {
        await vi.advanceTimersByTimeAsync(400)
      })
      expect(ofSecurity()).toHaveLength(1)

      const security = within(screen.getByTestId('node-security'))
      fireEvent.change(security.getByLabelText('Guía'), { target: { value: 'Caza solo SQL.' } })
      await act(async () => {
        await vi.advanceTimersByTimeAsync(400)
      })
      const calls = ofSecurity()
      expect(calls).toHaveLength(2)
      const first = calls[0]
      const second = calls[1]
      if (first === undefined || second === undefined) {
        throw new Error('la ficha no pidió las dos vistas')
      }

      const late = {
        sections: [{ name: 'guia', owner: 'dial', channel: 'system', chars: 5, text: 'VIEJA' }],
      }
      const current = {
        sections: [{ name: 'guia', owner: 'dial', channel: 'system', chars: 5, text: 'NUEVA' }],
      }
      await act(async () => {
        first.resolve(late)
        await Promise.resolve()
      })
      expect(screen.queryByDisplayValue('VIEJA')).toBeNull()

      await act(async () => {
        second.resolve(current)
        await Promise.resolve()
      })
      expect(screen.getByDisplayValue('NUEVA')).toBeInTheDocument()

      fireEvent.change(security.getByLabelText('Guía'), { target: { value: 'Caza el cero.' } })
      expect(screen.queryByDisplayValue('NUEVA')).toBeNull()
    } finally {
      post.mockRestore()
      vi.useRealTimers()
    }
  })

  it('cada ficha dice las herramientas y el sandbox de ese rol', () => {
    renderNodes()
    const security = within(screen.getByTestId('node-security'))
    expect(security.getByTestId('node-access')).toHaveTextContent('Herramientas: ninguna')
    expect(security.getByTestId('node-access')).toHaveTextContent('Sandbox: no')

    const verifier = within(screen.getByTestId('node-verifier'))
    expect(verifier.getByText('read_file')).toBeInTheDocument()
    expect(verifier.getByText('grep')).toBeInTheDocument()
    expect(verifier.getByText('list_dir')).toBeInTheDocument()
    expect(verifier.queryByText('read_diff')).not.toBeInTheDocument()
    expect(verifier.getByTestId('node-access')).toHaveTextContent('Sandbox: no')

    const fixer = within(screen.getByTestId('node-fixer'))
    expect(fixer.getByTestId('node-access')).toHaveTextContent('Herramientas: ninguna')
    expect(fixer.getByTestId('node-access')).toHaveTextContent('Sandbox: sí')
    expect(fixer.getByTestId('node-access')).toHaveTextContent('El parche se comprueba ahí.')
  })

  it('pide la ayuda de ese nodo', () => {
    const onHelp = vi.fn()
    renderNodes(onHelp)
    fireEvent.click(screen.getByRole('button', { name: 'Cómo funciona Arquitectura' }))
    expect(onHelp).toHaveBeenCalledWith('arch')
  })
})
