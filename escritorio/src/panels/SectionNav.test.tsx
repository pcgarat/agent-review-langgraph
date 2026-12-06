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

import { WorkspaceProvider } from '@/config/workspace'
import { SectionNav } from '@/panels/SectionNav'
import { SessionProvider } from '@/session/session'

const openSectionTab = vi.fn()

vi.mock('@/workspace/layout', async () => {
  const actual = await vi.importActual<typeof import('@/workspace/layout')>('@/workspace/layout')
  return { ...actual, openSectionTab: (...args: unknown[]) => openSectionTab(...args) }
})

function renderNav() {
  const api = {
    isVisible: true,
    onDidVisibilityChange: () => ({ dispose() {} }),
  }
  const containerApi = {
    getPanel: () => undefined,
  }
  return render(
    <ConfigProvider>
      <App>
        <SessionProvider example onLeaveExample={() => undefined}>
          <WorkspaceProvider mode="example">
            <SectionNav
              {...({
                api,
                containerApi,
                params: { menu: 'general', panel: 'general' },
              } as unknown as IDockviewPanelProps<{ menu: 'general' }>)}
            />
          </WorkspaceProvider>
        </SessionProvider>
      </App>
    </ConfigProvider>,
  )
}

describe('menú de una sección', () => {
  it('abre la sección en otra pestaña sin sustituir la ficha', async () => {
    openSectionTab.mockClear()
    renderNav()
    fireEvent.contextMenu(screen.getByRole('button', { name: /^Motor/ }))
    fireEvent.click(await screen.findByRole('menuitem', { name: 'Abrir en pestaña nueva' }))
    expect(openSectionTab).toHaveBeenCalledTimes(1)
    expect(openSectionTab.mock.calls[0]?.[1]).toBe('motor')
    expect(openSectionTab.mock.calls[0]?.[0]).toEqual(expect.objectContaining({ getPanel: expect.any(Function) }))
  })
})
