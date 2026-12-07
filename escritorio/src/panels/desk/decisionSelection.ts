import type { DockviewApi } from 'dockview-react'

import type { PanelParams } from '@/workspace/registry'

/**
 * La ficha `decision` no admite `reviewKey` en el registro. Hay una sola
 * pestaña: la clave se escribe aquí y la ficha la lee.
 */
export interface DecisionSelection {
  reviewKey: string
  pauseId: string
}

let current: DecisionSelection | null = null
const listeners = new Set<() => void>()

export function decisionSelection(): DecisionSelection | null {
  return current
}

export function subscribeDecision(listener: () => void): () => void {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

export function selectDecision(selection: DecisionSelection): void {
  current = selection
  for (const listener of [...listeners]) listener()
}

export function resetDecisionSelection(): void {
  current = null
  for (const listener of [...listeners]) listener()
}

/** Escribe la clave y abre la ficha. Si ya está, la activa. */
export function openDecision(api: DockviewApi, selection: DecisionSelection): void {
  selectDecision(selection)
  if (api.hasMaximizedGroup()) api.exitMaximizedGroup()
  const existing = api.getPanel('decision')
  if (existing) {
    existing.api.setActive()
    return
  }
  const params: PanelParams = { panel: 'decision' }
  const anchor = api.getPanel('review') ?? api.getPanel('launch')
  if (anchor) {
    api.addPanel({
      id: 'decision',
      component: 'decision',
      title: 'Decisión',
      params,
      position: { referencePanel: anchor.id, direction: 'within' },
    })
    return
  }
  api.addPanel({
    id: 'decision',
    component: 'decision',
    title: 'Decisión',
    params,
  })
}
