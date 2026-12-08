import { ApiError } from '@/api/client'

/** Estados del listado (058 D9). Viven aquí: no son el contrato compartido de `api/types`. */

export const ONGOING_STATUSES = ['queue', 'active', 'human', 'fix', 'parked'] as const

export const REVIEW_STATUSES = [...ONGOING_STATUSES, 'dead', 'done'] as const

export type ReviewStatus = (typeof REVIEW_STATUSES)[number]

/** `current` es la vista inicial: en curso y, debajo, las últimas terminadas. */
export type ReviewView = 'current' | ReviewStatus

export const REVIEW_VIEWS: readonly ReviewView[] = ['current', ...REVIEW_STATUSES]

export const VIEW_LABEL: Record<ReviewView, string> = {
  current: 'En curso y últimas',
  queue: 'En cola',
  active: 'En marcha',
  human: 'Pausa humana',
  fix: 'Pausa de fix',
  parked: 'Aparcadas',
  dead: 'Descartes',
  done: 'Terminadas',
}

export const STATUS_LABEL: Record<ReviewStatus, string> = {
  queue: 'En cola',
  active: 'En marcha',
  human: 'Pausa humana',
  fix: 'Pausa de fix',
  parked: 'Aparcada',
  dead: 'Descarte',
  done: 'Terminada',
}

export interface ReviewRow {
  reviewKey: string
  status: ReviewStatus
  engine: string
}

export type ReviewSnapshot = Record<ReviewStatus, ReviewRow[]>

export interface FilteredReviews {
  rows: ReviewRow[]
  /**
   * Índice de la primera terminada en la vista inicial.
   * `null` cuando el filtro deja un solo estado.
   */
  finishedFrom: number | null
  discards: number
}

export const STATE_PATH = '/api/state'

/** Lo dispara Lanzar cuando encola, para que el listado no espere a remontarse. */
export const REVIEWS_REFRESH = 'escritorio:reviews-refresh'

export function requestReviewsRefresh(): void {
  window.dispatchEvent(new Event(REVIEWS_REFRESH))
}

/** Tope de `GET /api/history`. El servidor devuelve la más reciente primero. */
export const HISTORY_LIMIT = 500

export function historyPath(): string {
  return `/api/history?limit=${HISTORY_LIMIT}`
}

/**
 * Vista inicial o un solo estado.
 * Los descartes no entran en la inicial: su número viaja aparte, el filtro lo enseña siempre.
 */
export function filterReviews(snapshot: ReviewSnapshot, view: ReviewView): FilteredReviews {
  const discards = snapshot.dead.length
  if (view === 'current') {
    const ongoing = ONGOING_STATUSES.flatMap((status) => snapshot[status])
    return { rows: [...ongoing, ...snapshot.done], finishedFrom: ongoing.length, discards }
  }
  return { rows: snapshot[view], finishedFrom: null, discards }
}

/** El filtro de descartes dice cuántos hay. El resto de filtros no lleva cifra. */
export function filterName(view: ReviewView, discards: number): string {
  if (view === 'dead' && discards > 0) return `${VIEW_LABEL.dead} ${discards}`
  return VIEW_LABEL[view]
}

export function reviewsFromPayloads(state: unknown, history: unknown): ReviewSnapshot {
  if (!isRecord(state)) throw new Error('El estado no tiene la forma esperada.')
  const paused = pausedOf(state.paused)
  if (!Array.isArray(history)) throw new Error('El histórico no tiene la forma esperada.')
  return {
    queue: rowsOf(state.queue, 'queue', 'la cola'),
    active: rowsOf(state.active, 'active', 'en marcha'),
    human: rowsOf(paused.human, 'human', 'las pausas humanas'),
    fix: rowsOf(paused.fix, 'fix', 'las pausas de fix'),
    parked: rowsOf(state.parked, 'parked', 'las aparcadas'),
    dead: rowsOf(state.dead, 'dead', 'los descartes'),
    done: rowsOf(history, 'done', 'las terminadas'),
  }
}

export function reviewLoadError(error: unknown): string {
  if (error instanceof ApiError) {
    const text = detailText(error.detail)
    if (text !== null) return text
    return `La lectura falló (HTTP ${error.status}).`
  }
  if (error instanceof Error && error.message !== '') return error.message
  return 'No se pudo leer el listado.'
}

export function engineText(engine: string): string {
  return engine === '' ? 'sin motor' : engine
}

function pausedOf(value: unknown): { human: unknown; fix: unknown } {
  if (value === undefined || value === null) return { human: undefined, fix: undefined }
  if (!isRecord(value)) throw new Error('Las pausas no tienen la forma esperada.')
  return { human: value.human, fix: value.fix }
}

function rowsOf(value: unknown, status: ReviewStatus, label: string): ReviewRow[] {
  const rows: ReviewRow[] = []
  for (const item of requireList(value, label)) {
    if (!isRecord(item) || typeof item.review_key !== 'string' || item.review_key === '') continue
    rows.push({ reviewKey: item.review_key, status, engine: engineOf(item) })
  }
  return rows
}

function requireList(value: unknown, label: string): unknown[] {
  if (value === undefined || value === null) return []
  if (!Array.isArray(value)) throw new Error(`El listado de ${label} no tiene la forma esperada.`)
  return value
}

function engineOf(record: Record<string, unknown>): string {
  const engine = typeof record.engine === 'string' ? record.engine : ''
  if (engine !== 'claude' || !isRecord(record.models)) return engine
  const cli = record.models.cli
  return typeof cli === 'string' && cli !== '' ? `claude · ${cli}` : engine
}

function detailText(detail: unknown): string | null {
  if (typeof detail === 'string' && detail.trim() !== '') return detail
  if (isRecord(detail) && typeof detail.detail === 'string' && detail.detail.trim() !== '') {
    return detail.detail
  }
  return null
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
}
