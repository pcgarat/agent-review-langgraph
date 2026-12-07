/** Ficha de una review: traza y recurso agregado de la spec 029, P8. */

import type { ActiveNode, PausedItem } from './state'

/** Un hallazgo que un filtro tiró antes de juntar (034). */
export interface DiscardedFinding {
  stage: 'contract' | 'l0'
  id: string | null
  title: string | null
  file: string | null
  reason: string
}

export interface TraceNode {
  name: string
  index: number
  started_at: string | null
  writes: string[]
  /** Cifras de lo que hizo el nodo; `null` si no tiene resumen. */
  summary: Record<string, number> | null
  discarded: DiscardedFinding[]
}

export interface ReviewTrace {
  review_key: string
  thread_id: string
  state: 'completed' | 'paused' | 'in_progress'
  nodes: TraceNode[]
  next: string[]
  pause_kind: 'human' | 'fix' | null
  updated_at: string | null
}

/** `GET /api/reviews/{review_key}` (spec 029, P8). */
export interface ReviewDetail {
  review_key: string
  trace: ReviewTrace | null
  paused: PausedItem | null
  notes: string[]
  journal: string[]
  console_available: boolean
  reasoning_available: boolean
  /** Motor de esta review (036): el de su hilo, no el publicado ahora. */
  engine?: string
  /** Modelo de cada rol con el que corre (`cli` con `claude`); `null`, sin modelo. */
  models?: Record<string, string | null>
  claude: ClaudeAvailability | null
  /**
   * Aviso si la review corre con otro motor o modelo que lo publicado (040 D4).
   * Un hilo empezado conserva los suyos; solo relanzar los cambia.
   */
  pinned_drift?: string | null
  /** Nodos que el worker está ejecutando ahora. Vacío si la review no corre. */
  running: ActiveNode[]
}

/** Lo que el CLI de Claude tiene de una review que corre con el motor `claude`. */
export interface ClaudeAvailability {
  available: boolean
  events_available: boolean
  download_available: boolean
}
