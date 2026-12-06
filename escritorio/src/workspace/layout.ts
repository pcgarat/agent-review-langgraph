import type { AddPanelOptions, DockviewApi, SerializedDockview } from 'dockview-react'

import { MENUS, sectionSpec, type MenuId, type SectionId } from '@/config/catalog'
import { readStoredSection } from '@/config/sectionMemory'
import { KNOWN_COMPONENTS } from '@/workspace/registry'
import type { PanelParams } from '@/workspace/registry'

/** 4: las pestañas pasan a Revisión, Grafo y Despliegue. Una disposición anterior conserva los títulos viejos. */
export const LAYOUT_SCHEMA_VERSION = 4
export const LAYOUT_STORAGE_KEY = 'escritorio.layout'

export const NAV_IDS = ['general', 'grafo', 'parametros'] as const satisfies readonly MenuId[]

const NAV_WIDTH = { minimumWidth: 440, maximumWidth: 520 }

/** Las tres pestañas de navegación no se cierran: sin ellas no se llega a las secciones. */
export function panelCloses(id: string): boolean {
  return !(NAV_IDS as readonly string[]).includes(id)
}

export interface StoredLayout {
  schemaVersion: number
  updatedAt: string
  dockview: SerializedDockview
}

type PanelOptions = AddPanelOptions<PanelParams> & { id: string }

/** La ficha que sigue al menú. El título es la sección que va a mostrar. */
function settingsPanel(): PanelOptions {
  return {
    id: 'settings',
    component: 'settings',
    title: sectionSpec(readStoredSection()).title,
    params: { panel: 'settings' },
    position: { referencePanel: 'general', direction: 'right' },
  }
}

export function applyDefaultLayout(api: DockviewApi): void {
  api.clear()
  ensureNav(api)
  api.addPanel(settingsPanel())
  api.getPanel('general')?.api.setSize({ width: NAV_WIDTH.minimumWidth })
  api.getPanel('general')?.api.setActive()
  api.getPanel('settings')?.api.setActive()
}

/** Deja Revisión, Grafo y Despliegue en ese orden, en el mismo grupo. */
export function ensureNav(api: DockviewApi): void {
  let anchor = NAV_IDS.find((id) => api.getPanel(id) !== undefined)
  for (const [index, id] of NAV_IDS.entries()) {
    if (api.getPanel(id)) {
      anchor = id
      continue
    }
    const menu = MENUS.find((item) => item.id === id)
    const panel = {
      id,
      component: 'sectionNav' as const,
      title: menu?.title ?? id,
      params: { panel: id, menu: id },
    }
    if (anchor === undefined) api.addPanel(panel)
    else {
      api.addPanel({
        ...panel,
        inactive: true,
        position: { referencePanel: anchor, direction: 'within', index },
      })
    }
    anchor = id
  }
  pinNav(api)
}

/** La lista no debe estrecharse hasta cortar los nombres ni las tres pestañas. */
export function pinNav(api: DockviewApi): void {
  for (const id of NAV_IDS) api.getPanel(id)?.api.setConstraints(NAV_WIDTH)
}

/** Tras encoger el dock (el panel de cambios), vuelve a reservar el ancho de las tres pestañas. */
export function holdNavWidth(api: DockviewApi): void {
  pinNav(api)
  const nav = api.getPanel(NAV_IDS[0])
  if (nav !== undefined && nav.api.width < NAV_WIDTH.minimumWidth) {
    nav.api.setSize({ width: NAV_WIDTH.minimumWidth })
  }
}

let saveTimer: ReturnType<typeof setTimeout> | undefined
let pendingDockview: SerializedDockview | undefined

function writeStored(dockview: SerializedDockview): void {
  try {
    const stored: StoredLayout = {
      schemaVersion: LAYOUT_SCHEMA_VERSION,
      updatedAt: new Date().toISOString(),
      dockview,
    }
    localStorage.setItem(LAYOUT_STORAGE_KEY, JSON.stringify(stored))
  } catch (error) {
    console.warn('[escritorio] no se pudo guardar la disposición', error)
  }
}

function dropScheduled(): void {
  if (saveTimer !== undefined) {
    window.clearTimeout(saveTimer)
    saveTimer = undefined
  }
  pendingDockview = undefined
}

/**
 * Captura la disposición ahora y la escribe un poco después. `toJSON` se llama
 * aquí, con el api aún vivo: al salir, el volcado usa esa foto y no pregunta
 * otra vez a un dock ya desmontado.
 */
export function scheduleSaveLayout(api: DockviewApi, delayMs = 300): void {
  let snapshot: SerializedDockview
  try {
    snapshot = api.toJSON()
  } catch (error) {
    console.warn('[escritorio] no se pudo leer la disposición', error)
    return
  }
  pendingDockview = snapshot
  if (saveTimer !== undefined) window.clearTimeout(saveTimer)
  saveTimer = window.setTimeout(() => {
    saveTimer = undefined
    const next = pendingDockview
    pendingDockview = undefined
    if (next !== undefined) writeStored(next)
  }, delayMs)
}

/** Escribe ya la foto pendiente. Si no hay ninguna, no toca lo guardado. */
export function flushSaveLayout(): void {
  if (saveTimer !== undefined) {
    window.clearTimeout(saveTimer)
    saveTimer = undefined
  }
  const snapshot = pendingDockview
  pendingDockview = undefined
  if (snapshot !== undefined) writeStored(snapshot)
}

export function saveLayout(api: DockviewApi): void {
  dropScheduled()
  try {
    writeStored(api.toJSON())
  } catch (error) {
    console.warn('[escritorio] no se pudo leer la disposición', error)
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
  ensureNav(api)
  openOrActivate(api, settingsPanel())
  api.getPanel('settings')?.api.setActive()
}

export function showDesk(api: DockviewApi): void {
  ensureNav(api)
  openOrActivate(api, {
    id: 'desk',
    component: 'desk',
    title: 'Panel de control',
    params: { panel: 'desk' },
    position: api.getPanel('settings')
      ? { referencePanel: 'settings', direction: 'within' }
      : { referencePanel: 'general', direction: 'right' },
  })
  const panel = api.getPanel('desk')
  if (panel) panel.api.maximize()
}

export function sectionTabId(section: SectionId): string {
  return `settings-${section}`
}

/**
 * Añade la sección como pestaña del grupo de la ficha. No toca la ficha
 * que sigue al menú: esa conserva la sección que ya estaba mostrando.
 */
export function openSectionTab(api: DockviewApi, section: SectionId): void {
  const id = sectionTabId(section)
  const existing = api.getPanel(id)
  if (existing) {
    existing.api.setActive()
    return
  }
  const reference = api.getPanel('settings') ?? api.getPanel('desk')
  api.addPanel({
    id,
    component: 'settings',
    title: sectionSpec(section).title,
    params: { panel: 'settings', section },
    position: reference
      ? { referencePanel: reference.id, direction: 'within' }
      : { referencePanel: 'general', direction: 'right' },
  })
}

/** La pestaña de esa sección, si ya está abierta. Si no, la ficha principal. */
export function showSection(api: DockviewApi, section: SectionId): 'pinned' | 'main' {
  const pinned = api.getPanel(sectionTabId(section))
  if (pinned) {
    pinned.api.setActive()
    return 'pinned'
  }
  showConfiguration(api)
  return 'main'
}
