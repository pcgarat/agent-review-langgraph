import { StrictMode } from 'react'
import { cleanup, render } from '@testing-library/react'
import type { DockviewApi, SerializedDockview } from 'dockview-react'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'

import { usePersistentLayout } from '@/layout/usePersistentLayout'
import { LAYOUT_STORAGE_KEY, flushSaveLayout, resetLayoutState } from '@/workspace/layout'

const dock = {
  panels: { settings: { id: 'settings', contentComponent: 'settings' } },
} as unknown as SerializedDockview

function listen() {
  const layout: Array<() => void> = []
  const active: Array<() => void> = []
  const api = {
    panels: [{ id: 'settings' }],
    activePanel: { id: 'settings' },
    toJSON: () => dock,
    onDidLayoutChange(cb: () => void) {
      layout.push(cb)
      return {
        dispose() {
          const index = layout.indexOf(cb)
          if (index >= 0) layout.splice(index, 1)
        },
      }
    },
    onDidActivePanelChange(cb: () => void) {
      active.push(cb)
      return {
        dispose() {
          const index = active.indexOf(cb)
          if (index >= 0) active.splice(index, 1)
        },
      }
    },
  }
  return { api: api as unknown as DockviewApi, layout, active }
}

function Host({ api }: { api: DockviewApi }) {
  usePersistentLayout(api, () => undefined)
  return null
}

beforeEach(() => {
  resetLayoutState()
  localStorage.clear()
})

afterEach(() => {
  cleanup()
  flushSaveLayout()
  resetLayoutState()
  localStorage.clear()
})

describe('suscripción de la disposición', () => {
  it('sigue escuchando después del doble efecto de StrictMode y vuelca al salir', () => {
    const { api, layout } = listen()
    const view = render(
      <StrictMode>
        <Host api={api} />
      </StrictMode>,
    )
    expect(layout).toHaveLength(1)
    layout[0]!()
    expect(localStorage.getItem(LAYOUT_STORAGE_KEY)).toBeNull()
    view.unmount()
    expect(JSON.parse(localStorage.getItem(LAYOUT_STORAGE_KEY) ?? '{}').layouts.config).toEqual(dock)
    expect(layout).toHaveLength(0)
  })

  it('vuelca la foto pendiente al ocultar la pestaña', () => {
    const { api, layout } = listen()
    render(<Host api={api} />)
    layout[0]!()
    window.dispatchEvent(new Event('pagehide'))
    expect(JSON.parse(localStorage.getItem(LAYOUT_STORAGE_KEY) ?? '{}').layouts.config).toEqual(dock)
  })
})
