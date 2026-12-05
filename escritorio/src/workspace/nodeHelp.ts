import type { DockviewApi } from 'dockview-react'

import { nodeSpec, type NodeId } from '@/config/nodes'

/** Ayuda del nodo, pestaña hermana de Configuración en el mismo grupo. */
export function openNodeHelp(api: DockviewApi, referencePanel: string, role: NodeId): void {
  const id = `node-help-${role}`
  const existing = api.getPanel(id)
  if (existing) {
    existing.api.setActive()
    return
  }
  api.addPanel({
    id,
    component: 'nodeHelp',
    title: nodeSpec(role).title,
    params: { panel: 'nodeHelp', role },
    position: { referencePanel, direction: 'within' },
  })
}
