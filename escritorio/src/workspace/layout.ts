import type { AddPanelOptions, DockviewApi, SerializedDockview } from 'dockview-react'

import { MENUS, sectionSpec, type MenuId, type SectionId } from '@/config/catalog'
import { readStoredSection } from '@/config/sectionMemory'
import { KNOWN_COMPONENTS } from '@/workspace/registry'
import type { PanelParams } from '@/workspace/registry'

/** 5: cada modo guarda su dock. Una versión anterior, o una a medias, cae al defecto de ese modo. */
export const LAYOUT_SCHEMA_VERSION = 5
export const LAYOUT_STORAGE_KEY = 'escritorio.layout'

export type LayoutArea = 'config' | 'desk'

export const NAV_IDS = ['general', 'grafo', 'parametros'] as const satisfies readonly MenuId[]

const DESK_NAV_IDS = ['lanzar', 'reviews', 'evaluaciones', 'bandeja'] as const
const DESK_CARD_IDS = ['launch', 'review', 'decision'] as const

const PERMANENT_IDS = new Set<string>([...NAV_IDS, ...DESK_NAV_IDS, ...DESK_CARD_IDS])

const NAV_WIDTH = { minimumWidth: 440, maximumWidth: 520 }

/** Las pestañas de navegación y las fichas fijas del puesto no se cierran. `review:<clave>` sí. */
export function panelCloses(id: string): boolean {
  return !PERMANENT_IDS.has(id)
}

export interface StoredLayout {
  schemaVersion: number
  updatedAt: string
  area: LayoutArea
  layouts: Partial<Record<LayoutArea, SerializedDockview>>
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

function applyDeskLayout(api: DockviewApi): void {
  api.clear()
  ensureDeskNav(api)
  ensureDeskCards(api)
  api.getPanel('lanzar')?.api.setSize({ width: NAV_WIDTH.minimumWidth })
  api.getPanel('lanzar')?.api.setActive()
  api.getPanel('launch')?.api.setActive()
}

function applyDefaultFor(area: LayoutArea, api: DockviewApi): void {
  if (area === 'desk') applyDeskLayout(api)
  else applyDefaultLayout(api)
}

/** Deja Revisión, Grafo y Despliegue en ese orden, en el mismo grupo. */
export function ensureNav(api: DockviewApi): void {
  let anchor: string | undefined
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
  pinIds(api, NAV_IDS)
}

function ensureDeskNav(api: DockviewApi): void {
  const items = [
    { id: 'lanzar', component: 'launchNav', title: 'Lanzar' },
    { id: 'reviews', component: 'reviewsNav', title: 'Reviews' },
    { id: 'evaluaciones', component: 'evalNav', title: 'Evaluaciones' },
    { id: 'bandeja', component: 'bandejaNav', title: 'Bandeja' },
  ] as const
  let anchor: string | undefined
  for (const [index, item] of items.entries()) {
    if (api.getPanel(item.id)) {
      anchor = item.id
      continue
    }
    const panel = {
      id: item.id,
      component: item.component,
      title: item.title,
      params: { panel: item.id },
    }
    if (anchor === undefined) api.addPanel(panel)
    else {
      api.addPanel({
        ...panel,
        inactive: true,
        position: { referencePanel: anchor, direction: 'within', index },
      })
    }
    anchor = item.id
  }
  pinIds(api, DESK_NAV_IDS)
}

function ensureDeskCards(api: DockviewApi): void {
  const navAnchor = DESK_NAV_IDS.find((id) => api.getPanel(id) !== undefined) ?? DESK_NAV_IDS[0]
  const launch = {
    id: 'launch',
    component: 'launch' as const,
    title: 'Lanzar',
    params: { panel: 'launch' as const },
  }
  const review = {
    id: 'review',
    component: 'review' as const,
    title: 'Review',
    params: { panel: 'review' as const },
  }
  const decision = {
    id: 'decision',
    component: 'decision' as const,
    title: 'Decisión',
    params: { panel: 'decision' as const },
  }
  if (!api.getPanel(launch.id)) {
    api.addPanel({ ...launch, position: { referencePanel: navAnchor, direction: 'right' } })
  }
  if (!api.getPanel(review.id)) {
    api.addPanel({
      ...review,
      inactive: true,
      position: { referencePanel: launch.id, direction: 'within' },
    })
  }
  if (!api.getPanel(decision.id)) {
    api.addPanel({
      ...decision,
      inactive: true,
      position: { referencePanel: review.id, direction: 'within' },
    })
  }
}

/** La navegación del modo que está en pantalla, por si el dock restaurado vino sin alguna. */
export function ensureCurrentNav(api: DockviewApi): void {
  if (activeArea === 'desk') {
    ensureDeskNav(api)
    ensureDeskCards(api)
    return
  }
  ensureNav(api)
}

function pinIds(api: DockviewApi, ids: readonly string[]): void {
  for (const id of ids) api.getPanel(id)?.api.setConstraints(NAV_WIDTH)
}

/** La lista no debe estrecharse hasta cortar los nombres ni las pestañas. */
export function pinNav(api: DockviewApi): void {
  pinIds(api, activeArea === 'desk' ? DESK_NAV_IDS : NAV_IDS)
}

/** Tras encoger el dock (el panel de cambios), vuelve a reservar el ancho de la navegación. */
export function holdNavWidth(api: DockviewApi): void {
  const anchor = activeArea === 'desk' ? DESK_NAV_IDS[0] : NAV_IDS[0]
  pinNav(api)
  const nav = api.getPanel(anchor)
  if (nav !== undefined && nav.api.width < NAV_WIDTH.minimumWidth) {
    nav.api.setSize({ width: NAV_WIDTH.minimumWidth })
  }
}

let activeArea: LayoutArea = 'config'

export function layoutArea(): LayoutArea {
  return activeArea
}

/** Vuelve el modo en memoria al inicio. Lo guardado no se toca. */
export function resetLayoutState(): void {
  dropScheduled()
  activeArea = 'config'
}

/** La disposición del modo que está en pantalla, sin tocar la del otro. */
export function resetActiveLayout(api: DockviewApi): void {
  applyDefaultFor(activeArea, api)
}

let saveTimer: ReturnType<typeof setTimeout> | undefined
let pending: { slot: LayoutArea; dockview: SerializedDockview } | undefined

function writeLayouts(layouts: Partial<Record<LayoutArea, SerializedDockview>>): void {
  try {
    const stored: StoredLayout = {
      schemaVersion: LAYOUT_SCHEMA_VERSION,
      updatedAt: new Date().toISOString(),
      area: activeArea,
      layouts,
    }
    localStorage.setItem(LAYOUT_STORAGE_KEY, JSON.stringify(stored))
  } catch (error) {
    console.warn('[escritorio] no se pudo guardar la disposición', error)
  }
}

function writeSlot(slot: LayoutArea, dockview: SerializedDockview): void {
  const layouts = readLayouts()
  layouts[slot] = dockview
  writeLayouts(layouts)
}

function dropScheduled(): void {
  if (saveTimer !== undefined) {
    window.clearTimeout(saveTimer)
    saveTimer = undefined
  }
  pending = undefined
}

function snapshot(api: DockviewApi): SerializedDockview | undefined {
  try {
    return api.toJSON()
  } catch (error) {
    console.warn('[escritorio] no se pudo leer la disposición', error)
    return undefined
  }
}

/**
 * Captura la disposición ahora y la escribe un poco después, en el hueco del
 * modo que estaba activo al leerla. `toJSON` se llama aquí, con el api aún
 * vivo: al salir, el volcado usa esa foto y no pregunta otra vez a un dock ya
 * desmontado. El otro modo se conserva.
 */
export function scheduleSaveLayout(api: DockviewApi, delayMs = 300): void {
  const dockview = snapshot(api)
  if (dockview === undefined) return
  pending = { slot: activeArea, dockview }
  if (saveTimer !== undefined) window.clearTimeout(saveTimer)
  saveTimer = window.setTimeout(() => {
    saveTimer = undefined
    const next = pending
    pending = undefined
    if (next !== undefined) writeSlot(next.slot, next.dockview)
  }, delayMs)
}

/** Escribe ya la foto pendiente. Si no hay ninguna, no toca lo guardado. */
export function flushSaveLayout(): void {
  if (saveTimer !== undefined) {
    window.clearTimeout(saveTimer)
    saveTimer = undefined
  }
  const next = pending
  pending = undefined
  if (next !== undefined) writeSlot(next.slot, next.dockview)
}

export function saveLayout(api: DockviewApi): void {
  dropScheduled()
  const dockview = snapshot(api)
  if (dockview !== undefined) writeSlot(activeArea, dockview)
}

function readStored(): StoredLayout | null {
  const raw = localStorage.getItem(LAYOUT_STORAGE_KEY)
  if (!raw) return null
  try {
    return storedOf(JSON.parse(raw))
  } catch {
    return null
  }
}

function storedOf(value: unknown): StoredLayout | null {
  if (value === null || typeof value !== 'object') return null
  const parsed = value as Partial<StoredLayout>
  if (parsed.schemaVersion !== LAYOUT_SCHEMA_VERSION) return null
  if (parsed.area !== 'config' && parsed.area !== 'desk') return null
  if (parsed.layouts === null || typeof parsed.layouts !== 'object') return null
  return {
    schemaVersion: parsed.schemaVersion,
    updatedAt: typeof parsed.updatedAt === 'string' ? parsed.updatedAt : '',
    area: parsed.area,
    layouts: parsed.layouts,
  }
}

function readLayouts(): Partial<Record<LayoutArea, SerializedDockview>> {
  const layouts = readStored()?.layouts
  return {
    ...(layouts?.config ? { config: layouts.config } : {}),
    ...(layouts?.desk ? { desk: layouts.desk } : {}),
  }
}

function dockIsUsable(state: SerializedDockview, area: LayoutArea): boolean {
  const panels = state.panels
  if (panels === null || typeof panels !== 'object') return false
  const ids = new Set<string>()
  for (const [key, panel] of Object.entries(panels)) {
    if (panel.contentComponent === undefined || !KNOWN_COMPONENTS.has(panel.contentComponent)) return false
    ids.add(panel.id ?? key)
  }
  if (ids.size === 0) return false
  const required = area === 'desk' ? [...DESK_NAV_IDS, ...DESK_CARD_IDS] : [...NAV_IDS]
  return required.every((id) => ids.has(id))
}

export function restoreLayout(api: DockviewApi): void {
  const raw = localStorage.getItem(LAYOUT_STORAGE_KEY)
  if (!raw) {
    activeArea = 'config'
    applyDefaultLayout(api)
    return
  }
  let parsed: unknown
  try {
    parsed = JSON.parse(raw)
  } catch (error) {
    console.warn('[escritorio] disposición corrupta, se usa la de por defecto', error)
    activeArea = 'config'
    applyDefaultLayout(api)
    return
  }
  const stored = storedOf(parsed)
  if (stored === null) {
    activeArea = 'config'
    applyDefaultLayout(api)
    return
  }
  activeArea = stored.area
  const dock = stored.layouts[stored.area]
  if (dock === undefined || !dockIsUsable(dock, stored.area)) {
    applyDefaultFor(stored.area, api)
    return
  }
  try {
    api.fromJSON(dock)
  } catch (error) {
    console.warn('[escritorio] disposición corrupta, se usa la de por defecto', error)
    applyDefaultFor(stored.area, api)
    return
  }
  if (api.panels.length === 0) applyDefaultFor(stored.area, api)
  else holdNavWidth(api)
}

function settle(api: DockviewApi, area: LayoutArea): void {
  if (area === 'desk') {
    ensureDeskNav(api)
    ensureDeskCards(api)
    return
  }
  if (api.hasMaximizedGroup()) api.exitMaximizedGroup()
  ensureNav(api)
  openOrActivate(api, settingsPanel())
  api.getPanel('settings')?.api.setActive()
}

function enterArea(api: DockviewApi, next: LayoutArea): void {
  if (next === activeArea) {
    settle(api, next)
    return
  }
  dropScheduled()
  const layouts = readLayouts()
  const captured = snapshot(api)
  if (captured !== undefined && api.panels.length > 0) layouts[activeArea] = captured
  activeArea = next
  const incoming = layouts[next]
  if (incoming !== undefined && dockIsUsable(incoming, next)) {
    try {
      api.fromJSON(incoming)
    } catch (error) {
      console.warn('[escritorio] disposición corrupta, se usa la de por defecto', error)
      applyDefaultFor(next, api)
    }
    if (api.panels.length === 0) applyDefaultFor(next, api)
  } else {
    applyDefaultFor(next, api)
  }
  if (next === 'config' && api.hasMaximizedGroup()) api.exitMaximizedGroup()
  holdNavWidth(api)
  dropScheduled()
  const refreshed = snapshot(api)
  if (refreshed !== undefined) layouts[next] = refreshed
  writeLayouts(layouts)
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
  enterArea(api, 'config')
}

export function showDesk(api: DockviewApi): void {
  enterArea(api, 'desk')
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
  const reference = api.getPanel('settings')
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
  if (activeArea !== 'config') showConfiguration(api)
  const pinned = api.getPanel(sectionTabId(section))
  if (pinned) {
    pinned.api.setActive()
    return 'pinned'
  }
  showConfiguration(api)
  return 'main'
}
