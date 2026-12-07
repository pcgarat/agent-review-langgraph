import { vi } from 'vitest'
import type { DockviewApi } from 'dockview-react'

import { openStackLog, STACK_LOG_ID } from '@/workspace/stackLog'

function fakeApi(panels: Record<string, { id?: string; api: { setActive: () => void } }>) {
  return {
    getPanel: (id: string) => panels[id],
    addPanel: vi.fn(),
    hasMaximizedGroup: () => false,
    exitMaximizedGroup: vi.fn(),
  }
}

describe('abrir el log del arranque', () => {
  it('lo pone debajo de la ficha desde la que se pide', () => {
    const api = fakeApi({ 'settings-arranque': { id: 'settings-arranque', api: { setActive: vi.fn() } } })
    openStackLog(api as unknown as DockviewApi, 'settings-arranque')
    expect(api.addPanel).toHaveBeenCalledWith(
      expect.objectContaining({
        id: STACK_LOG_ID,
        component: 'stackLog',
        position: { referencePanel: 'settings-arranque', direction: 'below' },
      }),
    )
  })

  it('si ya está abierto, lo trae al frente sin duplicarlo', () => {
    const setActive = vi.fn()
    const api = fakeApi({ [STACK_LOG_ID]: { api: { setActive } } })
    openStackLog(api as unknown as DockviewApi, 'settings')
    expect(setActive).toHaveBeenCalled()
    expect(api.addPanel).not.toHaveBeenCalled()
  })
})
