/** Estado operativo: lo que devuelve `GET /api/state` (`PanelState` en `read_model.py`). */

/**
 * Motor y modelos de una review (036). `models` va por rol (`cli` con el motor
 * `claude`); `null` es un rol sin modelo. Vacíos si la review aún no se montó o
 * si el servidor es anterior a la 036.
 */
export interface ReviewChoice {
  engine?: string
  models?: Record<string, string | null>
}

export interface QueueItem extends ReviewChoice {
  review_key: string
  repo: string
  pr_id: number
  head_sha: string
  pipeline_id: string
  attempts: number
  launch: boolean
}

export interface ActiveNode {
  node: string
  started_at: string | null
  branches: number
}

export interface ActiveReview extends ReviewChoice {
  review_key: string
  nodes: ActiveNode[]
}

export interface PendingDecision {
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

export interface PausedItem extends ReviewChoice {
  review_key: string
  /** `human` espera una persona; `fix` espera la wave de corrección. */
  kind: 'human' | 'fix'
  created_at: string
  state: string
  pending: PendingDecision[]
  command_hint: string
  jobs: Record<string, unknown>[]
  publication: boolean
}

export interface DeadLetterItem extends ReviewChoice {
  review_key: string
  attempts: number
  reason: string
  discarded_at: string | null
  error: string
}

export interface BudgetItem {
  review_key: string
  committed: number
  reserved: number
  total: number
  remaining: number
}

/**
 * Jobs que el worker apartó en `reviews:claude:parked` (030).
 *
 * No van a arrancar solos: hace falta una acción, o que caduque el aviso de
 * cupo. `reason` dice cuál, y es lo único que distingue esperar un token de
 * haber agotado el cupo.
 */
export type ParkReason =
  | 'session'
  | 'quota'
  | 'quota-wait'
  | 'ceiling'
  | 'gateway'
  | 'cluster-wait'

export interface ParkedItem extends ReviewChoice {
  review_key: string
  repo: string
  pr_id: number
  pipeline_id: string
  reason: ParkReason
  launch: boolean
}

export interface PanelState {
  generated_at: string
  queue: QueueItem[]
  active: ActiveReview[]
  paused: { human: PausedItem[]; fix: PausedItem[] }
  parked: ParkedItem[]
  dead: DeadLetterItem[]
  budget: BudgetItem[]
}
