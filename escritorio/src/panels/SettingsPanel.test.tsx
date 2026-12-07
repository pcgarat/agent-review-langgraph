class ResizeObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
}
globalThis.ResizeObserver ??= ResizeObserverStub as unknown as typeof ResizeObserver

import { fireEvent, render, screen } from '@testing-library/react'
import { App, ConfigProvider } from 'antd'
import type { IDockviewPanelProps } from 'dockview-react'
import { vi } from 'vitest'

import { SECTION_STORAGE_KEY } from '@/config/sectionMemory'
import { useWorkspace, WorkspaceProvider } from '@/config/workspace'
import { SettingsPanel } from '@/panels/SettingsPanel'
import { SessionProvider } from '@/session/session'
import type { PanelParams } from '@/workspace/registry'
import { openStackLog } from '@/workspace/stackLog'

vi.mock('@/workspace/nodeHelp', () => ({ openNodeHelp: vi.fn() }))
vi.mock('@/workspace/stackLog', () => ({ openStackLog: vi.fn() }))

function Jump() {
  const { setSection } = useWorkspace()
  return (
    <button type="button" onClick={() => setSection('nodos')}>
      Ir a Nodos
    </button>
  )
}

function renderSheet(params: PanelParams, setTitle: (title: string) => void, title: string) {
  const api = { id: 'settings', title, setTitle }
  return render(
    <ConfigProvider>
      <App>
        <SessionProvider example onLeaveExample={() => undefined}>
          <WorkspaceProvider mode="example">
            <Jump />
            <SettingsPanel
              {...({
                api,
                containerApi: { getPanel: () => undefined },
                params,
              } as unknown as IDockviewPanelProps<PanelParams>)}
            />
          </WorkspaceProvider>
        </SessionProvider>
      </App>
    </ConfigProvider>,
  )
}

describe('título de la ficha', () => {
  beforeEach(() => {
    localStorage.removeItem(SECTION_STORAGE_KEY)
  })

  it('usa el nombre de la sección y lo cambia al elegir otra', () => {
    const setTitle = vi.fn()
    renderSheet({ panel: 'settings' }, setTitle, 'Configuración')
    expect(setTitle).toHaveBeenCalledWith('Motor')
    fireEvent.click(screen.getByRole('button', { name: 'Ir a Nodos' }))
    expect(setTitle).toHaveBeenCalledWith('Nodos')
  })

  it('el buscador no es un campo de usuario para el gestor de contraseñas', () => {
    renderSheet({ panel: 'settings' }, vi.fn(), 'Configuración')
    expect(screen.getByLabelText('Buscar parámetro')).toHaveAttribute('autocomplete', 'off')
  })

  it('el botón Log, en la fila del buscador, abre el log debajo de esta ficha', () => {
    renderSheet({ panel: 'settings' }, vi.fn(), 'Configuración')
    const button = screen.getByRole('button', { name: /Log/ })
    expect(button.closest('.setting-sheet__toolbar')).toBe(
      screen.getByLabelText('Buscar parámetro').closest('.setting-sheet__toolbar'),
    )
    fireEvent.click(button)
    expect(openStackLog).toHaveBeenCalledWith(expect.anything(), 'settings')
  })

  it('no renombra una sección abierta en su propia pestaña', () => {
    const setTitle = vi.fn()
    renderSheet({ panel: 'settings', section: 'vida' }, setTitle, 'Vida de una revisión')
    expect(screen.getByRole('heading', { name: 'Vida de una revisión' })).toBeInTheDocument()
    expect(setTitle).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: 'Ir a Nodos' }))
    expect(setTitle).not.toHaveBeenCalled()
  })
})
