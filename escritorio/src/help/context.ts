/**
 * Qué página de ayuda abre el botón (084 D3): la de la pantalla que tiene el
 * foco. Cada pantalla con ayuda la declara con `panel:` en su cabecera. Si la
 * pestaña activa no tiene, manda la sección del menú visible; si tampoco, la
 * portada con un aviso.
 */

import type { DockviewApi } from 'dockview-react'

import { HOME, type HelpIndex, type HelpTarget } from '@/help/helpApi'

/** Menú del panel de control → sección de la ayuda. */
const DESK_NAV_SECTION: Record<string, { section: string; label: string }> = {
  lanzar: { section: 'lanzar', label: 'Lanzar' },
  reviews: { section: 'reviews', label: 'Reviews' },
  evaluaciones: { section: 'evaluaciones', label: 'Evaluaciones' },
  bandeja: { section: 'bandeja', label: 'Bandeja' },
}

export interface ActiveView {
  /** Componente de Dockview de la pestaña activa (`eval`, `goldset`…). */
  component: string | null
  /** Id del menú visible del panel de control (`evaluaciones`…), o `null` en Configuración. */
  deskNav: string | null
}

export function activeView(api: DockviewApi): ActiveView {
  const active = api.activePanel
  const component = active && active.id !== 'help' ? active.api.component : null
  const nav = Object.keys(DESK_NAV_SECTION).find((id) => api.getPanel(id)?.api.isVisible === true) ?? null
  return { component, deskNav: nav }
}

export function helpTargetFor(view: ActiveView, index: HelpIndex): HelpTarget {
  if (view.component !== null) {
    for (const section of index.sections) {
      const page = section.pages.find((item) => item.panel === view.component)
      if (page !== undefined) return { section: section.id, slug: page.slug }
    }
  }
  if (view.deskNav !== null) {
    const nav = DESK_NAV_SECTION[view.deskNav]
    if (nav !== undefined) {
      const section = index.sections.find((item) => item.id === nav.section)
      if (section !== undefined) return { section: section.id, slug: 'index' }
      return { ...HOME, notice: `${nav.label} aún no tiene ayuda. Puedes leer la de las demás secciones.` }
    }
  }
  return { ...HOME, notice: 'Esta pantalla aún no tiene ayuda. Puedes leer la de las demás secciones.' }
}
