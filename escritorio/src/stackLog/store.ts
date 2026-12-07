import { useSyncExternalStore } from 'react'

import { api, ApiError } from '@/api/client'

/**
 * Log del arranque del perfil `stack` (iniciativa 052, ADR-0058).
 *
 * Junta dos fuentes: lo que escribe `stack-status` (`GET /api/stack/up/log`,
 * ya redactado) y lo que ve el escritorio (la petición, la respuesta y los
 * fallos de red). Lo segundo es lo único que queda si `web` o `stack-status`
 * no contestan.
 */

export type LogKind = 'paso' | 'salida' | 'error' | 'escritorio'

export interface LogEntry {
  id: string
  at: string
  kind: LogKind
  text: string
}

export interface ServerLine {
  seq: number
  at: string
  kind: 'paso' | 'salida' | 'error'
  text: string
}

export interface ServerSnapshot {
  run: number
  running: boolean
  next: number
  lines: ServerLine[]
}

export interface StackLogState {
  /** Arranque del servidor al que pertenecen `server`. `null`: aún no se ha leído. */
  run: number | null
  running: boolean
  /** El escritorio espera la respuesta de `POST /api/stack/up`. */
  launching: boolean
  next: number
  server: LogEntry[]
  local: LogEntry[]
  /** Último fallo al leer el log, para no repetir la misma línea en cada sondeo. */
  readError: string | null
}

const MAX_LOCAL = 500
const MAX_SERVER = 5000

const INITIAL: StackLogState = {
  run: null,
  running: false,
  launching: false,
  next: 0,
  server: [],
  local: [],
  readError: null,
}

let state: StackLogState = INITIAL
let localSeq = 0
const listeners = new Set<() => void>()

function set(next: StackLogState): void {
  state = next
  for (const listener of listeners) listener()
}

function now(): string {
  return new Date().toISOString()
}

export function getStackLog(): StackLogState {
  return state
}

export function subscribeStackLog(listener: () => void): () => void {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

export function useStackLog(): StackLogState {
  return useSyncExternalStore(subscribeStackLog, getStackLog, getStackLog)
}

/** Una línea del escritorio. */
export function note(text: string, kind: 'escritorio' | 'error' = 'escritorio'): void {
  localSeq += 1
  const entry: LogEntry = { id: `l${localSeq}`, at: now(), kind, text }
  set({ ...state, local: [...state.local, entry].slice(-MAX_LOCAL) })
}

/**
 * El escritorio pide un arranque: el log del anterior ya no sirve. `run` y
 * `next` se quedan, así que solo vuelve lo nuevo; si la petición no llega a
 * `stack-status`, no reaparece el arranque viejo.
 */
export function beginLaunch(): void {
  set({ ...state, launching: true, server: [], local: [], readError: null })
}

export function endLaunch(): void {
  set({ ...state, launching: false })
}

export function describeStackError(error: unknown): string {
  if (error instanceof ApiError) {
    const detail =
      typeof error.detail === 'string'
        ? error.detail
        : error.detail !== null && typeof error.detail === 'object' && 'detail' in error.detail
          ? String((error.detail as { detail: unknown }).detail)
          : JSON.stringify(error.detail)
    return `HTTP ${error.status}: ${detail}`
  }
  if (error instanceof Error) return `${error.name}: ${error.message}`
  return String(error)
}

export function applySnapshot(snapshot: ServerSnapshot): void {
  const fresh = snapshot.run !== state.run
  const incoming = snapshot.lines.map<LogEntry>((line) => ({
    id: `s${snapshot.run}-${line.seq}`,
    at: line.at,
    kind: line.kind,
    text: line.text,
  }))
  const base = fresh ? [] : state.server
  const known = new Set(base.map((entry) => entry.id))
  const server = [...base, ...incoming.filter((entry) => !known.has(entry.id))].slice(-MAX_SERVER)
  set({
    ...state,
    run: snapshot.run,
    running: snapshot.running,
    next: snapshot.next,
    server,
    readError: null,
  })
}

/**
 * Lee lo nuevo. Si el servidor empezó otro arranque, vuelve a pedir desde el
 * principio: los `seq` del anterior ya no valen.
 */
export async function pollStackLog(): Promise<void> {
  const after = state.run === null ? 0 : state.next
  try {
    let snapshot = await api.get<ServerSnapshot>(`/api/stack/up/log?after=${after}`)
    if (after > 0 && snapshot.run !== state.run) {
      snapshot = await api.get<ServerSnapshot>('/api/stack/up/log?after=0')
    }
    applySnapshot(snapshot)
  } catch (error) {
    const message = `No se pudo leer el log de stack-status: ${describeStackError(error)}`
    if (state.readError === message) return
    note(message, 'error')
    set({ ...state, readError: message })
  }
}

/** Las dos fuentes en orden de hora. A igual hora, el orden en que llegaron. */
export function mergedEntries(current: StackLogState): LogEntry[] {
  const all = [...current.server, ...current.local]
  return all
    .map((entry, index) => ({ entry, index }))
    .sort((a, b) => (a.entry.at === b.entry.at ? a.index - b.index : a.entry.at < b.entry.at ? -1 : 1))
    .map(({ entry }) => entry)
}

export function formatEntries(entries: LogEntry[]): string {
  return entries.map((entry) => `${entry.at} [${entry.kind}] ${entry.text}`).join('\n')
}

/** Solo para los tests. */
export function resetStackLog(): void {
  localSeq = 0
  set(INITIAL)
}
