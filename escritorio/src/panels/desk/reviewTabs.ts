import type { DockviewApi } from 'dockview-react'

import { openOrActivate } from '@/workspace/layout'

/** La ficha principal. Si ya está, cambia la clave: activarla sola la dejaría en la anterior. */
export function openMainReview(api: DockviewApi, reviewKey: string): void {
  const params = { panel: 'review' as const, reviewKey }
  const existing = api.getPanel('review')
  if (existing) {
    existing.api.updateParameters(params)
    existing.api.setActive()
    return
  }
  const launch = api.getPanel('launch')
  openOrActivate(api, {
    id: 'review',
    component: 'review',
    title: 'Review',
    params,
    ...(launch ? { position: { referencePanel: launch.id, direction: 'within' as const } } : {}),
  })
}

/** La primera en la ficha principal y el resto en pestañas. */
export function openGoldsetCards(api: DockviewApi, keys: readonly string[]): void {
  const [first, ...rest] = keys
  if (first === undefined || first === '') return
  openMainReview(api, first)
  for (const key of rest) openReviewTab(api, key)
}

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
