import type { DockviewApi, SerializedDockview } from 'dockview-react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { SECTION_STORAGE_KEY } from '@/config/sectionMemory'
import {
  LAYOUT_SCHEMA_VERSION,
  LAYOUT_STORAGE_KEY,
  applyDefaultLayout,
  flushSaveLayout,
  holdNavWidth,
  layoutArea,
  openSectionTab,
  panelCloses,
  resetLayoutState,
  restoreLayout,
  saveLayout,
  scheduleSaveLayout,
  showConfiguration,
  showDesk,
  showSection,
} from '@/workspace/layout'

const CONFIG_IDS = ['general', 'grafo', 'parametros', 'settings']
const DESK_IDS = ['lanzar', 'reviews', 'evaluaciones', 'bandeja', 'launch', 'review', 'decision']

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

function configDock(): SerializedDockview {
  return {
    grid: dock.grid,
    panels: {
      general: { id: 'general', contentComponent: 'sectionNav' },
      grafo: { id: 'grafo', contentComponent: 'sectionNav' },
      parametros: { id: 'parametros', contentComponent: 'sectionNav' },
      settings: { id: 'settings', contentComponent: 'settings' },
    },
  } as unknown as SerializedDockview
}

function createApi(options?: { emptyAfterRestore?: boolean; snapshot?: SerializedDockview }) {
  const calls = { clear: 0, fromJSON: 0 }
  const panelApi = {
    setSize: () => undefined,
    setActive: () => undefined,
    setConstraints: () => undefined,
    width: 440,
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
    fromJSON(state: SerializedDockview) {
      calls.fromJSON += 1
      api.panels = options?.emptyAfterRestore
        ? []
        : Object.values(state.panels).map((panel) => ({ id: panel.id }))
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

function liveDock() {
  const maximize = vi.fn()
  const panelApi = {
    setSize: () => undefined,
    setActive: () => undefined,
    setConstraints: () => undefined,
    width: 440,
    maximize,
  }
  const api = {
    panels: [] as { id: string; component?: string }[],
    clear() {
      api.panels = []
    },
    addPanel(panel: { id: string; component?: string }) {
      api.panels.push({ id: panel.id, component: panel.component })
    },
    getPanel(id: string) {
      if (!api.panels.some((panel) => panel.id === id)) return undefined
      return { id, api: panelApi }
    },
    toJSON(): SerializedDockview {
      return {
        grid: dock.grid,
        panels: Object.fromEntries(
          api.panels.map((panel) => [
            panel.id,
            { id: panel.id, contentComponent: panel.component ?? panel.id },
          ]),
        ),
      } as unknown as SerializedDockview
    },
    fromJSON(state: SerializedDockview) {
      api.panels = Object.values(state.panels).map((panel) => ({
        id: panel.id,
        component: panel.contentComponent,
      }))
    },
    hasMaximizedGroup: () => false,
    exitMaximizedGroup: () => undefined,
  }
  return { api: api as unknown as DockviewApi, panels: api, maximize }
}

function stored() {
  return JSON.parse(localStorage.getItem(LAYOUT_STORAGE_KEY) ?? '{}') as {
    schemaVersion: number
    area: string
    layouts: { config?: { panels: Record<string, unknown> }; desk?: { panels: Record<string, unknown> } }
  }
}

beforeEach(() => {
  flushSaveLayout()
  resetLayoutState()
  localStorage.clear()
})

afterEach(() => {
  vi.useRealTimers()
  flushSaveLayout()
  resetLayoutState()
  localStorage.clear()
})

describe('pestañas de navegación', () => {
  it('Revisión, Grafo y Despliegue no se cierran', () => {
    expect(panelCloses('general')).toBe(false)
    expect(panelCloses('grafo')).toBe(false)
    expect(panelCloses('parametros')).toBe(false)
    expect(panelCloses('settings')).toBe(true)
  })

  it('Lanzar, Reviews y Bandeja no se cierran, y una review en su pestaña sí', () => {
    expect(panelCloses('lanzar')).toBe(false)
    expect(panelCloses('reviews')).toBe(false)
    expect(panelCloses('bandeja')).toBe(false)
    expect(panelCloses('launch')).toBe(false)
    expect(panelCloses('review')).toBe(false)
    expect(panelCloses('decision')).toBe(false)
    expect(panelCloses('review:pr-14')).toBe(true)
  })
})

describe('disposición guardada', () => {
  it('restaura un layout de esta versión con paneles conocidos', () => {
    localStorage.setItem(
      LAYOUT_STORAGE_KEY,
      JSON.stringify({
        schemaVersion: LAYOUT_SCHEMA_VERSION,
        updatedAt: '2026-12-07',
        area: 'config',
        layouts: { config: configDock() },
      }),
    )
    const api = createApi()
    restoreLayout(asDock(api))
    expect(api.calls.fromJSON).toBe(1)
    expect(api.calls.clear).toBe(0)
    expect(api.panels.map((panel) => panel.id)).toEqual(CONFIG_IDS)
    expect(layoutArea()).toBe('config')
  })

  it('tira una versión vieja, un panel desconocido o un JSON roto', () => {
    const cases = [
      JSON.stringify({ schemaVersion: 1, dockview: dock }),
      JSON.stringify({
        schemaVersion: LAYOUT_SCHEMA_VERSION,
        area: 'config',
        layouts: {
          config: {
            ...configDock(),
            panels: {
              ...configDock().panels,
              raro: { id: 'raro', contentComponent: 'fantasma' },
            },
          },
        },
      }),
      '{',
    ]
    for (const raw of cases) {
      localStorage.setItem(LAYOUT_STORAGE_KEY, raw)
      const api = createApi()
      restoreLayout(asDock(api))
      expect(api.calls.fromJSON).toBe(0)
      expect(layoutArea()).toBe('config')
      expect(api.panels.map((panel) => panel.id)).toEqual(CONFIG_IDS)
      resetLayoutState()
    }
  })

  it('restaura la lista del analista y una sesión abierta', () => {
    const panels = Object.fromEntries(
      [...DESK_IDS.map((id) => [id, id === 'evaluaciones' ? 'evalNav' : 'launch']), ['analyst', 'analyst'], ['analyst:an-1a2b3c4d', 'analyst']].map(
        ([id = '', contentComponent]) => [id, { id, contentComponent }],
      ),
    )
    localStorage.setItem(
      LAYOUT_STORAGE_KEY,
      JSON.stringify({
        schemaVersion: LAYOUT_SCHEMA_VERSION,
        updatedAt: '2026-12-28',
        area: 'desk',
        layouts: { desk: { grid: dock.grid, panels } },
      }),
    )
    const api = createApi()
    restoreLayout(asDock(api))
    expect(api.panels.map((panel) => panel.id)).toEqual([...DESK_IDS, 'analyst', 'analyst:an-1a2b3c4d'])
    expect(panelCloses('analyst')).toBe(true)
    expect(panelCloses('analyst:an-1a2b3c4d')).toBe(true)
  })

  it('una disposición de la versión 4 cae a la de configuración', () => {
    localStorage.setItem(
      LAYOUT_STORAGE_KEY,
      JSON.stringify({ schemaVersion: 4, updatedAt: '2026-12-05', dockview: configDock() }),
    )
    const api = createApi()
    restoreLayout(asDock(api))
    expect(api.calls.fromJSON).toBe(0)
    expect(layoutArea()).toBe('config')
    expect(api.panels.map((panel) => panel.id)).toEqual(CONFIG_IDS)
  })

  it('una disposición a medias usa el defecto de ese modo y conserva el modo', () => {
    localStorage.setItem(
      LAYOUT_STORAGE_KEY,
      JSON.stringify({
        schemaVersion: LAYOUT_SCHEMA_VERSION,
        updatedAt: '2026-12-07',
        area: 'desk',
        layouts: {
          desk: { panels: { lanzar: { id: 'lanzar', contentComponent: 'launchNav' } } },
        },
      }),
    )
    const api = createApi()
    restoreLayout(asDock(api))
    expect(api.calls.fromJSON).toBe(0)
    expect(layoutArea()).toBe('desk')
    expect(api.panels.map((panel) => panel.id)).toEqual(DESK_IDS)
  })

  it('vuelve al defecto si la foto restaurada no deja paneles', () => {
    localStorage.setItem(
      LAYOUT_STORAGE_KEY,
      JSON.stringify({
        schemaVersion: LAYOUT_SCHEMA_VERSION,
        updatedAt: '2026-12-07',
        area: 'config',
        layouts: { config: configDock() },
      }),
    )
    const api = createApi({ emptyAfterRestore: true })
    restoreLayout(asDock(api))
    expect(api.calls.fromJSON).toBe(1)
    expect(api.panels.map((panel) => panel.id)).toEqual(CONFIG_IDS)
  })

  it('escribe la foto al vencer la espera y también si se sale antes', () => {
    vi.useFakeTimers()
    const api = createApi()
    scheduleSaveLayout(asDock(api), 300)
    expect(localStorage.getItem(LAYOUT_STORAGE_KEY)).toBeNull()
    vi.advanceTimersByTime(300)
    expect(stored().layouts.config).toEqual(dock)
    expect(stored().schemaVersion).toBe(LAYOUT_SCHEMA_VERSION)
    expect(stored().area).toBe('config')

    localStorage.clear()
    scheduleSaveLayout(asDock(api), 300)
    flushSaveLayout()
    expect(stored().layouts.config).toEqual(dock)
    vi.advanceTimersByTime(300)
    expect(stored().schemaVersion).toBe(LAYOUT_SCHEMA_VERSION)
  })

  it('un guardado explícito gana a la foto que aún no se había escrito', () => {
    vi.useFakeTimers()
    const first = createApi()
    scheduleSaveLayout(asDock(first), 1000)
    const fresh = { ...dock, activeGroup: 'sections' } as SerializedDockview
    const second = createApi({ snapshot: fresh })
    saveLayout(asDock(second))
    vi.advanceTimersByTime(1000)
    expect(stored().layouts.config).toEqual(fresh)
    expect(stored().area).toBe('config')
  })
})

describe('cambio de modo', () => {
  it('guarda la versión 5 y oculta las pestañas del otro modo', () => {
    const { api, panels, maximize } = liveDock()
    applyDefaultLayout(api)
    expect(panels.panels.map((panel) => panel.id)).toEqual(CONFIG_IDS)

    showDesk(api)
    expect(panels.panels.map((panel) => panel.id)).toEqual(DESK_IDS)
    expect(maximize).not.toHaveBeenCalled()
    expect(stored().schemaVersion).toBe(LAYOUT_SCHEMA_VERSION)
    expect(stored().area).toBe('desk')
    expect(Object.keys(stored().layouts.config?.panels ?? {})).toEqual(CONFIG_IDS)
    expect(Object.keys(stored().layouts.desk?.panels ?? {})).toEqual(DESK_IDS)

    showConfiguration(api)
    expect(panels.panels.map((panel) => panel.id)).toEqual(CONFIG_IDS)
    expect(maximize).not.toHaveBeenCalled()
  })

  it('recargar conserva el modo', () => {
    const first = liveDock()
    applyDefaultLayout(first.api)
    showDesk(first.api)
    saveLayout(first.api)
    expect(stored().area).toBe('desk')

    resetLayoutState()
    const second = liveDock()
    restoreLayout(second.api)
    expect(layoutArea()).toBe('desk')
    expect(second.panels.panels.map((panel) => panel.id)).toEqual(DESK_IDS)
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
    applyDefaultLayout(api as unknown as DockviewApi)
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
    openSectionTab(api as unknown as DockviewApi, 'motor')
    expect(added).toEqual([
      expect.objectContaining({
        id: 'settings-motor',
        component: 'settings',
        title: 'Motor',
        params: { panel: 'settings', section: 'motor' },
        position: { referencePanel: 'settings', direction: 'within' },
      }),
    ])
    openSectionTab(api as unknown as DockviewApi, 'motor')
    expect(added).toHaveLength(1)
    expect(active).toEqual(['settings-motor'])
    expect(showSection(api as unknown as DockviewApi, 'motor')).toBe('pinned')
    expect(active).toEqual(['settings-motor', 'settings-motor'])
  })

  it('sin ficha abierta, la sección nueva queda a la derecha de la navegación', () => {
    const added: unknown[] = []
    const api = {
      getPanel: () => undefined,
      addPanel: (options: unknown) => added.push(options),
    }
    openSectionTab(api as unknown as DockviewApi, 'nodos')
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
    holdNavWidth(api as unknown as DockviewApi)
    expect(sizes).toEqual([440])
  })
})
