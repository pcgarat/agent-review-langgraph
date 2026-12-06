import { fireEvent, render, screen } from '@testing-library/react'
import { App, ConfigProvider } from 'antd'
import type { IDockviewPanelHeaderProps } from 'dockview-react'

import { SECTION_STORAGE_KEY } from '@/config/sectionMemory'
import { useWorkspace, WorkspaceProvider } from '@/config/workspace'
import { WorkspaceTab } from '@/layout/WorkspaceTab'
import { SessionProvider } from '@/session/session'

function tabApi(id: string, title: string) {
  return {
    id,
    title,
    isActive: true,
    onDidTitleChange: () => ({ dispose() {} }),
    onDidActiveChange: () => ({ dispose() {} }),
    close() {},
  }
}

function Jump() {
  const { setSection } = useWorkspace()
  return (
    <button type="button" onClick={() => setSection('nodos')}>
      Ir a Nodos
    </button>
  )
}

function renderTabs() {
  return render(
    <ConfigProvider>
      <App>
        <SessionProvider example onLeaveExample={() => undefined}>
          <WorkspaceProvider mode="example">
            <Jump />
            <WorkspaceTab
              {...({ api: tabApi('settings', 'Configuración') } as unknown as IDockviewPanelHeaderProps)}
            />
            <WorkspaceTab
              {...({ api: tabApi('settings-vida', 'Vida de una revisión') } as unknown as IDockviewPanelHeaderProps)}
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

  it('la ficha que sigue al menú cambia de nombre y la pestaña fija no', () => {
    renderTabs()
    expect(screen.getByRole('button', { name: 'Cerrar Motor' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Cerrar Vida de una revisión' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Ir a Nodos' }))
    expect(screen.getByRole('button', { name: 'Cerrar Nodos' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Cerrar Vida de una revisión' })).toBeInTheDocument()
  })
})
