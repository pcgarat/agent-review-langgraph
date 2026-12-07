import { ApiError } from '@/api/client'

/** Un hallazgo de `GET /api/bandeja`, con lo que hace falta para responder. */
export interface BandejaPending {
  finding_id: string
  title: string
  severity: string
  file: string
  line: number
  why_it_matters: string
  proposed_action: string
  reason: string
  code_url?: string | null
}

export interface BandejaItem {
  review_key: string
  pause_id: string
  repo: string
  pr_id: number
  /**
   * En el contrato es `publication` o null. `fix` no debería venir: la bandeja
   * lo deja fuera por si el documento lo trae igual.
   */
  pause_kind: string | null
  /** Discriminante `human`/`fix` del índice, si el documento lo trae. */
  kind?: string
  created_at: string
  pending: BandejaPending[]
}

export interface BandejaView {
  teams_enabled: boolean
  items: BandejaItem[]
}

/** La bandeja es de personas. Una pausa de fix no se lista ni cuenta. */
export function humanPauses(items: readonly BandejaItem[]): BandejaItem[] {
  return items.filter((item) => item.kind !== 'fix' && item.pause_kind !== 'fix')
}

export function bandejaTitle(count: number): string {
  return `Bandeja (${count})`
}

export function pauseTitle(item: BandejaItem): string {
  const head = item.pause_kind === 'publication' ? 'Qué se publica' : 'Decisión pendiente'
  return `${head} · ${item.repo}#${item.pr_id}`
}

/** `DecisionOutcome` que se puede marcar a mano. El servidor rechaza el resto. */
export type DecisionOutcome = 'approved' | 'rejected' | 'noted' | 'dropped'

export interface OutcomeOption {
  outcome: DecisionOutcome
  label: string
}

export function outcomesFor(pauseKind: string | null): OutcomeOption[] {
  return pauseKind === 'publication'
    ? [
        { outcome: 'approved', label: 'Publicar' },
        { outcome: 'dropped', label: 'No publicar' },
      ]
    : [
        { outcome: 'approved', label: 'Aprobar' },
        { outcome: 'rejected', label: 'Rechazar' },
        { outcome: 'noted', label: 'Anotar' },
      ]
}

/** Lotes que acepta el servidor en una pausa de publicación. */
export type PublishBatch = 'blockers' | 'all' | 'none'

export const PUBLICATION_BATCHES: { batch: PublishBatch; label: string }[] = [
  { batch: 'blockers', label: 'Solo bloqueantes' },
  { batch: 'all', label: 'Publicar todos' },
  { batch: 'none', label: 'No publicar ninguno' },
]

const ACTION_LABEL: Record<string, string> = {
  escalate: 'escalar',
  fix_with_approval: 'arreglar con aprobación',
  fix_auto: 'arreglar automáticamente',
  report: 'solo informar',
  publish: 'publicar',
}

export function actionLabel(action: string): string {
  return ACTION_LABEL[action] ?? action
}

export interface DecisionItem {
  finding_id: string
  outcome: DecisionOutcome
}

/** El cuerpo es `items` o `batch`, nunca los dos. `pause_id` es la pausa en pantalla. */
export type DecisionBody =
  | { items: DecisionItem[]; pause_id?: string }
  | { batch: PublishBatch; pause_id?: string }

/** La `review_key` lleva `/` y `:`: se codifica por segmento, como la SPA. */
export function decisionPath(reviewKey: string): string {
  return `/api/bandeja/${reviewKey.split('/').map(encodeURIComponent).join('/')}/decision`
}

export interface DecisionFailure {
  title: string
  body: string
  tone: 'warning' | 'error'
}

export function detailText(error: unknown): string {
  if (error instanceof ApiError) {
    const detail = error.detail
    if (typeof detail === 'string' && detail.trim() !== '') return detail
    if (detail && typeof detail === 'object') {
      const nested = (detail as { detail?: unknown }).detail
      if (typeof nested === 'string' && nested.trim() !== '') return nested
    }
    if (error.message.trim() !== '') return error.message
  }
  if (error instanceof Error && error.message.trim() !== '') return error.message
  return ''
}

export function readFailure(error: unknown): string {
  const text = detailText(error)
  if (text === '' || /^HTTP \d+$/.test(text)) return 'No se pudo leer la bandeja.'
  return text
}

/**
 * Un 409 no es un fallo del cliente: la pausa ya la cerró otra persona o ya no
 * existe. El texto es el del servidor.
 */
export function describeDecisionError(error: unknown): DecisionFailure {
  const body = detailText(error) || 'No se pudo enviar la decisión.'
  if (error instanceof ApiError) {
    if (error.status === 409) {
      return body.includes('ya la tomo')
        ? { title: 'Ya lo decidió otra persona', body, tone: 'warning' }
        : { title: 'La pausa ya no está abierta', body, tone: 'warning' }
    }
    if (error.status === 403) return { title: 'Tu rol no puede decidir', body, tone: 'error' }
    if (error.status === 400) return { title: 'La decisión no encaja con la pausa', body, tone: 'error' }
  }
  return { title: 'No se pudo responder', body, tone: 'error' }
}
