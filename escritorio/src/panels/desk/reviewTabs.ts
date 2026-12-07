import type { DockviewApi } from 'dockview-react'

/** Pestaña de esa review, en el grupo de la ficha principal, sin cambiar su clave. */
export function openReviewTab(api: DockviewApi, reviewKey: string): void {
  const id = `review:${reviewKey}`
  const existing = api.getPanel(id)
  if (existing) {
    existing.api.setActive()
    return
  }
  const reference = api.getPanel('review') ?? api.getPanel('launch')
  api.addPanel({
    id,
    component: 'review',
    title: reviewKey,
    params: { panel: 'review', reviewKey },
    ...(reference ? { position: { referencePanel: reference.id, direction: 'within' } } : {}),
  })
}
