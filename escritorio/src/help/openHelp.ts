import type { DockviewApi } from 'dockview-react'

import type { HelpTarget } from '@/help/helpApi'

export const HELP_PANEL_ID = 'help'

/**
 * La ayuda, en un panel a la derecha del grupo activo (084 D2). Hay uno solo:
 * si ya está abierto, va a la página pedida y se trae al frente.
 */
export function openHelpPanel(api: DockviewApi, target: HelpTarget): void {
  // `nonce` hace que dos peticiones de la misma página sigan siendo un cambio.
  const params = { panel: 'help' as const, target, nonce: Date.now() }
  const existing = api.getPanel(HELP_PANEL_ID)
  if (existing) {
    existing.api.updateParameters(params)
    existing.api.setActive()
    return
  }
  const reference =
    api.getPanel('review') ?? api.getPanel('launch') ?? api.getPanel('settings') ?? api.activePanel
  api.addPanel({
    id: HELP_PANEL_ID,
    component: 'help',
    title: 'Ayuda',
    params,
    // La mitad del espacio: se lee al lado de la pantalla que explica.
    initialWidth: Math.max(560, Math.round(api.width / 2)),
    ...(reference ? { position: { referencePanel: reference.id, direction: 'right' as const } } : {}),
  })
}
