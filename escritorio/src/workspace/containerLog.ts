import type { DockviewApi, IDockviewPanel } from 'dockview-react'

import { STACK_LOG_ID } from '@/workspace/stackLog'
import type { PanelParams } from '@/workspace/registry'

export function containerLogId(service: string): string {
  return `container-log:${service}`
}

/**
 * Abre el log de un servicio en el grupo del log del arranque. Si la pestaña
 * ya está, la activa y sube `nonce` para que vuelva a leer.
 */
export function openContainerLog(api: DockviewApi, service: string, referencePanel: string): void {
  const id = containerLogId(service)
  const existing = api.getPanel(id)
  if (existing) {
    const nonce = nonceOf(existing.params) + 1
    existing.api.updateParameters({ panel: 'containerLog', service, nonce })
    existing.api.setActive()
    return
  }
  if (api.hasMaximizedGroup()) api.exitMaximizedGroup()
  const params: PanelParams = { panel: 'containerLog', service, nonce: 0 }
  const title = `Log de ${service}`
  const anchor = api.getPanel(STACK_LOG_ID) ?? containerSibling(api)
  if (anchor) {
    api.addPanel({
      id,
      component: 'containerLog',
      title,
      params,
      position: { referencePanel: anchor.id, direction: 'within' },
    })
    return
  }
  const reference = api.getPanel(referencePanel)
  api.addPanel({
    id,
    component: 'containerLog',
    title,
    params,
    position: reference ? { referencePanel: reference.id, direction: 'below' } : undefined,
  })
}

function nonceOf(params: object | undefined): number {
  if (params !== undefined && 'nonce' in params && typeof params.nonce === 'number') {
    return params.nonce
  }
  return 0
}

function containerSibling(api: DockviewApi): IDockviewPanel | undefined {
  const active = api.activePanel
  if (active?.id.startsWith('container-log:')) return active
  return api.panels.find((panel) => panel.id.startsWith('container-log:'))
}
