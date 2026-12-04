import type { AddPanelOptions, DockviewApi, SerializedDockview } from 'dockview-react'

import { KNOWN_COMPONENTS } from '@/workspace/registry'
import type { PanelParams } from '@/workspace/registry'

export const LAYOUT_SCHEMA_VERSION = 2
export const LAYOUT_STORAGE_KEY = 'escritorio.layout'

export interface StoredLayout {
  schemaVersion: number
  updatedAt: string
  dockview: SerializedDockview
}

type PanelOptions = AddPanelOptions<PanelParams> & { id: string }

const defaultPanels: PanelOptions[] = [
  {
    id: 'sections',
    component: 'sections',
    title: 'Secciones',
    initialWidth: 240,
    params: { panel: 'sections' },
  },
  {
    id: 'settings',
    component: 'settings',
    title: 'Configuración',
    params: { panel: 'settings' },
    position: { referencePanel: 'sections', direction: 'right' },
  },
]

export function applyDefaultLayout(api: DockviewApi): void {
  api.clear()
  for (const panel of defaultPanels) api.addPanel(panel)
  pinSections(api)
  api.getPanel('sections')?.api.setSize({ width: 260 })
  api.getPanel('settings')?.api.setActive()
}

/** La lista de secciones no debe estrecharse hasta cortar los nombres. */
export function pinSections(api: DockviewApi): void {
  api.getPanel('sections')?.api.setConstraints({ minimumWidth: 220, maximumWidth: 320 })
}

let saveTimer: ReturnType<typeof setTimeout> | undefined

export function scheduleSaveLayout(api: DockviewApi, delayMs = 300): void {
  if (saveTimer !== undefined) window.clearTimeout(saveTimer)
  saveTimer = window.setTimeout(() => {
    saveTimer = undefined
    saveLayout(api)
  }, delayMs)
}

export function saveLayout(api: DockviewApi): void {
  try {
    const stored: StoredLayout = {
      schemaVersion: LAYOUT_SCHEMA_VERSION,
      updatedAt: new Date().toISOString(),
      dockview: api.toJSON(),
    }
    localStorage.setItem(LAYOUT_STORAGE_KEY, JSON.stringify(stored))
  } catch (error) {
    console.warn('[escritorio] no se pudo guardar la disposición', error)
  }
}

export function restoreLayout(api: DockviewApi): void {
  const raw = localStorage.getItem(LAYOUT_STORAGE_KEY)
  if (!raw) {
    applyDefaultLayout(api)
    return
  }
  try {
    const parsed = JSON.parse(raw) as Partial<StoredLayout>
    if (
      parsed.schemaVersion !== LAYOUT_SCHEMA_VERSION ||
      parsed.dockview === undefined ||
      !layoutUsesKnownPanels(parsed.dockview)
    ) {
      applyDefaultLayout(api)
      return
    }
    api.fromJSON(parsed.dockview)
    if (api.panels.length === 0) applyDefaultLayout(api)
  } catch (error) {
    console.warn('[escritorio] disposición corrupta, se usa la de por defecto', error)
    applyDefaultLayout(api)
  }
}

function layoutUsesKnownPanels(state: SerializedDockview): boolean {
  return Object.values(state.panels).every(
    (panel) => panel.contentComponent !== undefined && KNOWN_COMPONENTS.has(panel.contentComponent),
  )
}

export function openOrActivate(api: DockviewApi, options: PanelOptions): void {
  const existing = api.getPanel(options.id)
  if (existing) {
    existing.api.setActive()
    return
  }
  api.addPanel(options)
}

export function showConfiguration(api: DockviewApi): void {
  if (api.hasMaximizedGroup()) api.exitMaximizedGroup()
  openOrActivate(api, defaultPanels[0]!)
  openOrActivate(api, {
    id: 'settings',
    component: 'settings',
    title: 'Configuración',
    params: { panel: 'settings' },
    position: { referencePanel: 'sections', direction: 'right' },
  })
  api.getPanel('settings')?.api.setActive()
}

export function showDesk(api: DockviewApi): void {
  openOrActivate(api, {
    id: 'desk',
    component: 'desk',
    title: 'Panel de control',
    params: { panel: 'desk' },
    position: api.getPanel('settings')
      ? { referencePanel: 'settings', direction: 'within' }
      : { referencePanel: 'sections', direction: 'right' },
  })
  const panel = api.getPanel('desk')
  if (panel) panel.api.maximize()
}
