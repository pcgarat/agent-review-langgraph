import { vi } from 'vitest'
import type { DockviewApi } from 'dockview-react'

import { openContainerLog } from '@/workspace/containerLog'
import { STACK_LOG_ID } from '@/workspace/stackLog'

function panel(id: string, nonce = 0) {
  return {
    id,
    params: { panel: 'containerLog', service: id.replace('container-log:', ''), nonce },
    api: { setActive: vi.fn(), updateParameters: vi.fn() },
  }
}

function fakeApi(panels: Record<string, ReturnType<typeof panel> | { id: string; api: { setActive: () => void } }>) {
  const list = Object.values(panels)
  return {
    getPanel: (id: string) => panels[id],
    addPanel: vi.fn(),
    hasMaximizedGroup: () => false,
    exitMaximizedGroup: vi.fn(),
    activePanel: undefined,
    panels: list,
  }
}

describe('abrir el log de un contenedor', () => {
  it('lo pone dentro del grupo del log del arranque', () => {
    const api = fakeApi({ [STACK_LOG_ID]: { id: STACK_LOG_ID, api: { setActive: vi.fn() } } })
    openContainerLog(api as unknown as DockviewApi, 'worker', 'settings')
    expect(api.addPanel).toHaveBeenCalledWith(
      expect.objectContaining({
        id: 'container-log:worker',
        component: 'containerLog',
        title: 'Log de worker',
        position: { referencePanel: STACK_LOG_ID, direction: 'within' },
      }),
    )
  })

  it('sin el log del arranque, lo abre debajo de la ficha', () => {
    const api = fakeApi({ settings: { id: 'settings', api: { setActive: vi.fn() } } })
    openContainerLog(api as unknown as DockviewApi, 'api', 'settings')
    expect(api.addPanel).toHaveBeenCalledWith(
      expect.objectContaining({
        id: 'container-log:api',
        position: { referencePanel: 'settings', direction: 'below' },
      }),
    )
  })

  it('si ya está abierto, sube nonce y no duplica', () => {
    const existing = panel('container-log:worker', 2)
    const api = fakeApi({ 'container-log:worker': existing })
    openContainerLog(api as unknown as DockviewApi, 'worker', 'settings')
    expect(existing.api.setActive).toHaveBeenCalled()
    expect(existing.api.updateParameters).toHaveBeenCalledWith({
      panel: 'containerLog',
      service: 'worker',
      nonce: 3,
    })
    expect(api.addPanel).not.toHaveBeenCalled()
  })
})
