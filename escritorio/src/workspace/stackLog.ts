import type { DockviewApi } from 'dockview-react'

export const STACK_LOG_ID = 'stack-log'

/**
 * Abre el log del arranque debajo de la ficha desde la que se pide, con su
 * mismo ancho. Si ya está abierto, lo trae al frente.
 */
export function openStackLog(api: DockviewApi, referencePanel: string): void {
  const existing = api.getPanel(STACK_LOG_ID)
  if (existing) {
    existing.api.setActive()
    return
  }
  if (api.hasMaximizedGroup()) api.exitMaximizedGroup()
  const reference = api.getPanel(referencePanel) ?? api.getPanel('settings')
  api.addPanel({
    id: STACK_LOG_ID,
    component: 'stackLog',
    title: 'Log del arranque',
    params: { panel: 'stackLog' },
    position: reference ? { referencePanel: reference.id, direction: 'below' } : undefined,
  })
}
