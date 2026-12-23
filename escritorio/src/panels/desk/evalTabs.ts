import type { DockviewApi } from 'dockview-react'

import type { PanelParams } from '@/workspace/registry'

/** Pestaña en el grupo de la ficha. Si ya está abierta, se activa. */
function openInMain(
  api: DockviewApi,
  id: string,
  component: string,
  title: string,
  params: PanelParams,
): void {
  const existing = api.getPanel(id)
  if (existing) {
    existing.api.setActive()
    return
  }
  const reference = api.getPanel('review') ?? api.getPanel('launch')
  api.addPanel({
    id,
    component,
    title,
    params,
    ...(reference ? { position: { referencePanel: reference.id, direction: 'within' as const } } : {}),
  })
}

/** La corrida, en el grupo de la ficha. Se puede cerrar. */
export function openEval(api: DockviewApi, runId: string): void {
  openInMain(api, `eval:${runId}`, 'eval', runId, { panel: 'eval', runId })
}

/** Casos, grabaciones, candidatas y el formulario de medir (083). */
export function openGoldset(api: DockviewApi): void {
  openInMain(api, 'goldset', 'goldset', 'Gold set', { panel: 'goldset' })
}

/** Una grabación candidata frente a la versionada (083). */
export function openCandidate(api: DockviewApi, candidateId: string): void {
  openInMain(api, `candidate:${candidateId}`, 'candidate', candidateId, {
    panel: 'candidate',
    candidateId,
  })
}
