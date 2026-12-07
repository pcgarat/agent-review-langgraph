import { useSyncExternalStore } from 'react'

import { api } from '@/api/client'
import type { PendingService, PendingView } from '@/api/types'
import { launchStack, type LaunchOutcome } from '@/stackLog/launch'

/**
 * Qué servidor hay que reiniciar (053 D10–D12, ADR-0059).
 *
 * El servidor lo calcula; aquí solo se guarda la última respuesta para que la
 * lean el panel de cambios y el bloque Proveedor. No se recuerda nada entre
 * recargas: la próxima lectura vuelve a preguntar.
 */

export interface PendingState {
  available: boolean
  services: PendingService[]
  /** Se está reiniciando o recreando. */
  busy: boolean
}

const INITIAL: PendingState = { available: false, services: [], busy: false }

let state: PendingState = INITIAL
const listeners = new Set<() => void>()

function set(next: Partial<PendingState>): void {
  state = { ...state, ...next }
  for (const listener of listeners) listener()
}

export function getPending(): PendingState {
  return state
}

export function subscribePending(listener: () => void): () => void {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

export function usePending(): PendingState {
  return useSyncExternalStore(subscribePending, getPending)
}

export function resetPending(): void {
  state = INITIAL
  for (const listener of listeners) listener()
}

// Número de la última pregunta enviada. Preguntan a la vez el sondeo, el botón,
// el bloque Proveedor y Arranque: una respuesta que llega tarde no pisa a otra
// más nueva.
let asked = 0

/** Vuelve a preguntar. Un fallo deja la lista vacía: no se inventa un aviso. */
export async function refreshPending(): Promise<void> {
  const mine = ++asked
  try {
    const view = await api.get<PendingView>('/api/stack/pending')
    if (mine !== asked) return
    set({ available: view.available === true, services: Array.isArray(view.services) ? view.services : [] })
  } catch {
    if (mine !== asked) return
    set({ available: false, services: [] })
  }
}

/** Servicios que leen al arrancar alguno de los diales cambiados, con esos diales. */
export function previewRestarts(
  changes: readonly string[],
  startup: Record<string, string[]> | undefined,
): Map<string, string[]> {
  const found = new Map<string, string[]>()
  if (startup === undefined) return found
  for (const name of changes) {
    for (const service of startup[name] ?? []) {
      found.set(service, [...(found.get(service) ?? []), name])
    }
  }
  return new Map([...found.entries()].sort(([a], [b]) => a.localeCompare(b)))
}

export interface RestartPlan {
  /** Hay que lanzar «Arrancar el resto»: algún entorno cambió. */
  recreate: boolean
  /** Se reinician uno a uno, después del arranque si lo hay. */
  restart: string[]
  /** No se pueden reiniciar desde aquí (`web`). */
  manual: string[]
}

export function restartPlan(services: readonly PendingService[]): RestartPlan {
  return {
    recreate: services.some((item) => item.restartable && item.action === 'recreate'),
    restart: services
      .filter((item) => item.restartable && item.action === 'restart')
      .map((item) => item.name),
    manual: services.filter((item) => !item.restartable).map((item) => item.name),
  }
}

export interface RestartResult {
  launch: LaunchOutcome | null
  restarted: string[]
  failed: string[]
  /** No se tocaron: el arranque de antes falló o ya había otro en curso. */
  skipped: string[]
}

/**
 * Lo mínimo para cada servicio (053 D12): si alguno tiene el entorno cambiado,
 * «Arrancar el resto» (recrea solo esos); después, reinicio de los que solo
 * tienen diales. Si ese arranque no acabó bien, no se reinicia nada: un
 * `docker restart` en mitad de un `compose up` ajeno se pisaría con él. Al
 * acabar vuelve a preguntar.
 */
export async function applyRestarts(onOpenLog?: () => void): Promise<RestartResult> {
  const plan = restartPlan(state.services)
  const result: RestartResult = { launch: null, restarted: [], failed: [], skipped: [] }
  set({ busy: true })
  try {
    if (plan.recreate) {
      result.launch = await launchStack(onOpenLog)
    }
    if (result.launch === 'busy' || result.launch === 'failed') {
      result.skipped = [...plan.restart]
      return result
    }
    for (const service of plan.restart) {
      try {
        await api.post(`/api/stack/${encodeURIComponent(service)}/restart`, {})
        result.restarted.push(service)
      } catch {
        result.failed.push(service)
      }
    }
  } finally {
    await refreshPending()
    set({ busy: false })
  }
  return result
}
