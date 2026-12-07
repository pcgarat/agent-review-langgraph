import { api } from '@/api/client'

import { readFailure, type BandejaView } from '@/panels/desk/bandeja'
import { resetDecisionSelection } from '@/panels/desk/decisionSelection'

export interface BandejaSnapshot {
  status: 'idle' | 'loading' | 'ready' | 'error'
  view: BandejaView | null
  error: string | null
}

function idle(): BandejaSnapshot {
  return { status: 'idle', view: null, error: null }
}

let snapshot: BandejaSnapshot = idle()
let requestId = 0
let flight: Promise<void> | null = null
const listeners = new Set<() => void>()

export function getBandejaSnapshot(): BandejaSnapshot {
  return snapshot
}

export function subscribeBandeja(listener: () => void): () => void {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

function publish(): void {
  for (const listener of [...listeners]) listener()
}

function start(force: boolean): Promise<void> {
  if (!force && flight) return flight
  const id = ++requestId
  if (snapshot.view === null && snapshot.status !== 'loading') {
    snapshot = { status: 'loading', view: null, error: null }
    publish()
  }
  let task!: Promise<void>
  task = api
    .get<BandejaView>('/api/bandeja')
    .then((view) => {
      if (id !== requestId) return
      snapshot = { status: 'ready', view, error: null }
      publish()
    })
    .catch((caught: unknown) => {
      if (id !== requestId) return
      snapshot = { status: 'error', view: snapshot.view, error: readFailure(caught) }
      publish()
    })
    .finally(() => {
      if (flight === task) flight = null
    })
  flight = task
  return task
}

export function loadBandeja(): Promise<void> {
  return start(false)
}

export function reloadBandeja(): Promise<void> {
  flight = null
  return start(true)
}

export function resetBandejaState(): void {
  requestId += 1
  flight = null
  snapshot = idle()
  resetDecisionSelection()
  publish()
}
