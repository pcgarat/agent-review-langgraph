import type { DockviewApi, SerializedDockview } from 'dockview-react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { SECTION_STORAGE_KEY } from '@/config/sectionMemory'
import {
  LAYOUT_SCHEMA_VERSION,
  LAYOUT_STORAGE_KEY,
  applyDefaultLayout,
  flushSaveLayout,
  holdNavWidth,
  openSectionTab,
  panelCloses,
  restoreLayout,
  saveLayout,
  scheduleSaveLayout,
  showSection,
} from '@/workspace/layout'

const dock = {
  grid: {
    root: { type: 'branch', data: [] },
    width: 800,
    height: 600,
    orientation: 'HORIZONTAL',
  },
  panels: {
    settings: { id: 'settings', contentComponent: 'settings' },
  },
} as unknown as SerializedDockview

function createApi(options?: { emptyAfterRestore?: boolean; snapshot?: SerializedDockview }) {
  const calls = { clear: 0, fromJSON: 0 }
  const panelApi = {
    setSize: () => undefined,
    setActive: () => undefined,
    setConstraints: () => undefined,
    maximize: () => undefined,
  }
  const snapshot = options?.snapshot ?? dock
  const api = {
    panels: [] as { id: string }[],
    calls,
    clear() {
      calls.clear += 1
      api.panels = []
    },
    addPanel(panel: { id: string }) {
      api.panels.push({ id: panel.id })
    },
    fromJSON() {
      calls.fromJSON += 1
      api.panels = options?.emptyAfterRestore ? [] : [{ id: 'settings' }]
    },
    getPanel(id: string) {
      if (!api.panels.some((panel) => panel.id === id)) return undefined
      return { api: panelApi }
    },
    hasMaximizedGroup: () => false,
    exitMaximizedGroup: () => undefined,
    toJSON: () => snapshot,
  }
  return api
}

function asDock(api: ReturnType<typeof createApi>): DockviewApi {
  return api as unknown as DockviewApi
}

beforeEach(() => {
  flushSaveLayout()
  localStorage.clear()
})

afterEach(() => {
  vi.useRealTimers()
  flushSaveLayout()
  localStorage.clear()
})

describe('pestañas de navegación', () => {
  it('Revisión, Grafo y Despliegue no se cierran', () => {
    expect(panelCloses('general')).toBe(false)
    expect(panelCloses('grafo')).toBe(false)
    expect(panelCloses('parametros')).toBe(false)
    expect(panelCloses('settings')).toBe(true)
    expect(panelCloses('desk')).toBe(true)
  })
})

describe('disposición guardada', () => {
  it('restaura un layout de esta versión con paneles conocidos', () => {
    localStorage.setItem(
      LAYOUT_STORAGE_KEY,
      JSON.stringify({ schemaVersion: LAYOUT_SCHEMA_VERSION, updatedAt: '2026-12-05', dockview: dock }),
    )
    const api = createApi()
    restoreLayout(asDock(api))
    expect(api.calls.fromJSON).toBe(1)
    expect(api.calls.clear).toBe(0)
    expect(api.panels.map((panel) => panel.id)).toEqual(['settings'])
  })

  it('tira una versión vieja, un panel desconocido o un JSON roto', () => {
    const cases = [
      JSON.stringify({ schemaVersion: 1, dockview: dock }),
      JSON.stringify({
        schemaVersion: LAYOUT_SCHEMA_VERSION,
        dockview: { ...dock, panels: { raro: { id: 'raro', contentComponent: 'fantasma' } } },
      }),
      '{',
    ]
    for (const raw of cases) {
      localStorage.setItem(LAYOUT_STORAGE_KEY, raw)
      const api = createApi()
      restoreLayout(asDock(api))
      expect(api.calls.fromJSON).toBe(0)
      expect(api.panels.map((panel) => panel.id)).toEqual(['general', 'grafo', 'parametros', 'settings'])
    }
  })

  it('vuelve al defecto si la foto restaurada no deja paneles', () => {
    localStorage.setItem(
      LAYOUT_STORAGE_KEY,
      JSON.stringify({ schemaVersion: LAYOUT_SCHEMA_VERSION, dockview: dock }),
    )
    const api = createApi({ emptyAfterRestore: true })
    restoreLayout(asDock(api))
    expect(api.calls.fromJSON).toBe(1)
    expect(api.panels.map((panel) => panel.id)).toEqual(['general', 'grafo', 'parametros', 'settings'])
  })

  it('escribe la foto al vencer la espera y también si se sale antes', () => {
    vi.useFakeTimers()
    const api = createApi()
    scheduleSaveLayout(asDock(api), 300)
    expect(localStorage.getItem(LAYOUT_STORAGE_KEY)).toBeNull()
    vi.advanceTimersByTime(300)
    expect(JSON.parse(localStorage.getItem(LAYOUT_STORAGE_KEY) ?? '{}').dockview).toEqual(dock)

    localStorage.clear()
    scheduleSaveLayout(asDock(api), 300)
    flushSaveLayout()
    expect(JSON.parse(localStorage.getItem(LAYOUT_STORAGE_KEY) ?? '{}').dockview).toEqual(dock)
    vi.advanceTimersByTime(300)
    expect(JSON.parse(localStorage.getItem(LAYOUT_STORAGE_KEY) ?? '{}').schemaVersion).toBe(LAYOUT_SCHEMA_VERSION)
  })

  it('un guardado explícito gana a la foto que aún no se había escrito', () => {
    vi.useFakeTimers()
    const first = createApi()
    scheduleSaveLayout(asDock(first), 1000)
    const fresh = { ...dock, activeGroup: 'sections' } as SerializedDockview
    const second = createApi({ snapshot: fresh })
    saveLayout(asDock(second))
    vi.advanceTimersByTime(1000)
    expect(JSON.parse(localStorage.getItem(LAYOUT_STORAGE_KEY) ?? '{}').dockview).toEqual(fresh)
  })
})

describe('ficha principal', () => {
  it('nace con el nombre de la sección guardada', () => {
    localStorage.setItem(SECTION_STORAGE_KEY, 'credenciales')
    const added: { id: string; title?: string }[] = []
    const panelApi = {
      setSize: () => undefined,
      setActive: () => undefined,
      setConstraints: () => undefined,
    }
    const panels = new Map<string, { api: typeof panelApi }>()
    const api = {
      panels: [] as { id: string }[],
      clear() {
        api.panels = []
        panels.clear()
      },
      addPanel(panel: { id: string; title?: string }) {
        added.push(panel)
        api.panels.push({ id: panel.id })
        panels.set(panel.id, { api: panelApi })
      },
      getPanel: (id: string) => panels.get(id),
    }
    applyDefaultLayout(asDock(api as never))
    expect(added.find((panel) => panel.id === 'settings')?.title).toBe('Credenciales')
  })
})

describe('pestaña de una sección', () => {
  it('la abre en el grupo de Configuración y, si ya está, solo la muestra', () => {
    const added: unknown[] = []
    const active: string[] = []
    const panels = new Map<string, { id: string; api: { setActive: () => void; setConstraints: () => void } }>()
    const remember = (id: string) => {
      const panel = {
        id,
        api: {
          setActive: () => active.push(id),
          setConstraints: () => undefined,
        },
      }
      panels.set(id, panel)
      return panel
    }
    for (const id of ['general', 'grafo', 'parametros', 'settings']) remember(id)
    const api = {
      getPanel: (id: string) => panels.get(id),
      addPanel: (options: { id: string }) => {
        added.push(options)
        remember(options.id)
      },
      hasMaximizedGroup: () => false,
      exitMaximizedGroup: () => undefined,
    }
    openSectionTab(asDock(api as never), 'motor')
    expect(added).toEqual([
      expect.objectContaining({
        id: 'settings-motor',
        component: 'settings',
        title: 'Motor',
        params: { panel: 'settings', section: 'motor' },
        position: { referencePanel: 'settings', direction: 'within' },
      }),
    ])
    openSectionTab(asDock(api as never), 'motor')
    expect(added).toHaveLength(1)
    expect(active).toEqual(['settings-motor'])
    expect(showSection(asDock(api as never), 'motor')).toBe('pinned')
    expect(active).toEqual(['settings-motor', 'settings-motor'])
  })

  it('sin ficha abierta, la sección nueva queda a la derecha de la navegación', () => {
    const added: unknown[] = []
    const api = {
      getPanel: () => undefined,
      addPanel: (options: unknown) => added.push(options),
    }
    openSectionTab(asDock(api as never), 'nodos')
    expect(added).toEqual([
      expect.objectContaining({
        id: 'settings-nodos',
        position: { referencePanel: 'general', direction: 'right' },
      }),
    ])
  })

  it('si la navegación se encogió, recupera el ancho de las tres pestañas', () => {
    const sizes: number[] = []
    const api = {
      getPanel: (id: string) => ({
        api: {
          width: id === 'general' ? 200 : 440,
          setConstraints: () => undefined,
          setSize: ({ width }: { width: number }) => sizes.push(width),
        },
      }),
    }
    holdNavWidth(asDock(api as never))
    expect(sizes).toEqual([440])
  })
})
