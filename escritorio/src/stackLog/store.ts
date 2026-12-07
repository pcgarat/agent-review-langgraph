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
  /** Cambia cada vez que arranca `stack-status`: tras reiniciarlo, `run` vuelve a 1. */
  boot?: string
  run: number
  /** Hora de `stack-status` al contestar. Sirve para llevar las líneas del escritorio a su reloj. */
  now?: string
  running: boolean
  next: number
  lines: ServerLine[]
}

/** El arranque que se veía antes del clic: sus líneas no son del que se acaba de pedir. */
type Hidden = 'pending' | { boot: string; run: number } | null

export interface StackLogState {
  /** Proceso de `stack-status` al que pertenecen `server`. */
  boot: string | null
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
  /**
   * Tras pulsar «Arrancar», lo que llegue del arranque anterior no se enseña.
   * `pending`: aún no se sabe cuál era, y no se enseña nada.
   */
  hidden: Hidden
  /** Milisegundos que el reloj de `stack-status` va por delante del del navegador. */
  skewMs: number
}

const MAX_LOCAL = 500
const MAX_SERVER = 5000

// Un `after` que ningún arranque alcanza: devuelve el estado sin líneas.
const HEAD_ONLY = 2 ** 31 - 1
const SKEW_NOISE_MS = 50

const INITIAL: StackLogState = {
  boot: null,
  run: null,
  running: false,
  launching: false,
  next: 0,
  server: [],
  local: [],
  readError: null,
  hidden: null,
  skewMs: 0,
}

let state: StackLogState = INITIAL
let localSeq = 0
const listeners = new Set<() => void>()

function set(next: StackLogState): void {
  state = next
  for (const listener of listeners) listener()
}

/** La hora en el reloj de `stack-status`, para ordenar las dos fuentes juntas. */
function now(): string {
  return new Date(Date.now() + state.skewMs).toISOString()
}

/** Desfase entre relojes: la hora del servidor contra el punto medio de la petición. */
function skewFrom(snapshot: ServerSnapshot, sentAt: number, receivedAt: number): number | null {
  if (snapshot.now === undefined) return null
  const server = Date.parse(snapshot.now)
  if (Number.isNaN(server)) return null
  return server - (sentAt + receivedAt) / 2
}

async function fetchSnapshot(after: number): Promise<ServerSnapshot> {
  const sentAt = Date.now()
  const snapshot = await api.get<ServerSnapshot>(`/api/stack/up/log?after=${after}`)
  const skew = skewFrom(snapshot, sentAt, Date.now())
  // Un cambio de unos milisegundos es ruido de la red: no merece repintar.
  if (skew !== null && Math.abs(skew - state.skewMs) > SKEW_NOISE_MS) set({ ...state, skewMs: skew })
  return snapshot
}

function sameLaunch(snapshot: ServerSnapshot): boolean {
  return (snapshot.boot ?? '') === state.boot && snapshot.run === state.run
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
 * El escritorio pide un arranque: el log del anterior ya no sirve. Antes de
 * pedirlo, lee qué arranque tiene `stack-status` y lo oculta. Así un sondeo
 * que llegue antes que la petición, o una petición que no llegue a
 * `stack-status`, no enseñan el arranque viejo como si fuera este.
 */
export async function beginLaunch(): Promise<void> {
  set({ ...state, launching: true, server: [], local: [], readError: null, hidden: 'pending' })
  try {
    const snapshot = await fetchSnapshot(HEAD_ONLY)
    const boot = snapshot.boot ?? ''
    // Se sigue leyendo desde su `next`: el arranque oculto no se vuelve a bajar.
    set({ ...state, boot, run: snapshot.run, next: snapshot.next, hidden: { boot, run: snapshot.run } })
  } catch {
    // Sin respuesta, vale lo último que se leyó. La petición dirá el resto.
    const known = state.boot !== null && state.run !== null
    set({ ...state, hidden: known ? { boot: state.boot as string, run: state.run as number } : null })
  }
}

/**
 * `stack-status` ya tenía un arranque en curso (409). Es el que hay que ver,
 * entero: se deja de ocultar y se vuelve a pedir desde el principio.
 */
export function showCurrentLaunch(): void {
  set({ ...state, hidden: null, boot: null, run: null, next: 0, server: [] })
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
  const boot = snapshot.boot ?? ''
  const { hidden } = state
  if (hidden === 'pending') return
  if (hidden !== null && boot === hidden.boot && snapshot.run <= hidden.run) {
    set({ ...state, readError: null })
    return
  }
  const fresh = !sameLaunch(snapshot)
  const incoming = snapshot.lines.map<LogEntry>((line) => ({
    id: `s${boot}-${snapshot.run}-${line.seq}`,
    at: line.at,
    kind: line.kind,
    text: line.text,
  }))
  const base = fresh ? [] : state.server
  const known = new Set(base.map((entry) => entry.id))
  const server = [...base, ...incoming.filter((entry) => !known.has(entry.id))].slice(-MAX_SERVER)
  set({
    ...state,
    boot,
    run: snapshot.run,
    running: snapshot.running,
    next: snapshot.next,
    server,
    readError: null,
    hidden: null,
  })
}

/**
 * Lee lo nuevo. Si el servidor empezó otro arranque, o es otro proceso de
 * `stack-status`, vuelve a pedir desde el principio: los `seq` ya no valen.
 * Si lo que se ve está vacío pero `next` no, también: faltaría el principio.
 */
export async function pollStackLog(): Promise<void> {
  const after =
    state.run === null || (state.server.length === 0 && state.hidden === null) ? 0 : state.next
  try {
    let snapshot = await fetchSnapshot(after)
    if (after > 0 && !sameLaunch(snapshot)) {
      snapshot = await fetchSnapshot(0)
    }
    applySnapshot(snapshot)
  } catch (error) {
    const message = `No se pudo leer el log de stack-status: ${describeStackError(error)}`
    if (state.readError === message) return
    note(message, 'error')
    set({ ...state, readError: message })
  }
}

/**
 * Las dos fuentes en orden de hora. Las del escritorio ya van en el reloj de
 * `stack-status` (`skewMs`). A igual hora, el orden en que llegaron.
 */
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
