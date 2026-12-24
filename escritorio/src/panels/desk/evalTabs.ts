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

/**
 * La medición, en el grupo de la ficha. Se puede cerrar. Sin `title`, la
 * pestaña nace con el id y la ficha le pone su nombre al cargar (086 D11).
 */
export function openEval(api: DockviewApi, runId: string, title?: string): void {
  openInMain(api, `eval:${runId}`, 'eval', title ?? runId, { panel: 'eval', runId })
}

/** Casos, grabaciones, candidatas y el formulario de medir (083). */
export function openGoldset(api: DockviewApi): void {
  openInMain(api, 'goldset', 'goldset', 'Casos de referencia', { panel: 'goldset' })
}

/** Una grabación candidata frente a la versionada (083). */
export function openCandidate(api: DockviewApi, candidateId: string): void {
  openInMain(api, `candidate:${candidateId}`, 'candidate', candidateId, {
    panel: 'candidate',
    candidateId,
  })
}
