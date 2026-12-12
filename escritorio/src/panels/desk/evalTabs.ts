import type { DockviewApi } from 'dockview-react'

/** La corrida, en el grupo de la ficha. Se puede cerrar. */
export function openEval(api: DockviewApi, runId: string): void {
  const id = `eval:${runId}`
  const existing = api.getPanel(id)
  if (existing) {
    existing.api.setActive()
    return
  }
  const reference = api.getPanel('review') ?? api.getPanel('launch')
  api.addPanel({
    id,
    component: 'eval',
    title: runId,
    params: { panel: 'eval', runId },
    ...(reference ? { position: { referencePanel: reference.id, direction: 'within' as const } } : {}),
  })
}
