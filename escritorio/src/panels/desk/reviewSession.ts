import { useSyncExternalStore } from 'react'

/**
 * Lo que la ficha ya cargó de `GET /api/reviews/{key}`.
 * El detalle del nodo lo lee aquí y no vuelve a pedir la review.
 */
export interface ReviewSessionNode {
  readonly name: string
  /** Cuándo corrió la tarea del nodo. */
  readonly entered_at?: string | null
  /** Cuándo se aplicaron sus escrituras. Sin él, el nodo no cerró. */
  readonly closed_at?: string | null
  /** El paso pasó por una pausa: la ventana es espera, no trabajo. */
  readonly waited?: boolean
  readonly summary?: Readonly<Record<string, number>> | null
  readonly discarded?: readonly ReviewDiscard[]
  /** Lecturas del bucle, si el GET las trae en el nodo. */
  readonly readings?: unknown
  readonly tool_usage?: unknown
  /** Gasto del nodo, si el GET lo trae. */
  readonly spend?: unknown
  readonly tokens_spent?: unknown
  /** Tokens de este paso. Cero es un paso que no gastó. */
  readonly tokens?: number
  readonly cached_tokens?: number | null
  readonly stream_cuts?: number
  /** Texto de lo que el nodo dejó. */
  readonly output?: string
  /** Caracteres que se perdieron al acotar `output`. */
  readonly output_truncated?: number | null
}

export interface ReviewDiscard {
  readonly stage?: string
  readonly id?: string | null
  readonly title?: string | null
  readonly reason?: string
}

export interface PersonaSlice {
  readonly name: string
  readonly executed?: boolean | null
  /** La puerta la declinó y aun así corrió: la despachó `select`. */
  readonly declined?: boolean
  readonly tokens?: number
  readonly cached_tokens?: number | null
  readonly stream_cuts?: number
  readonly readings?: unknown
  readonly output?: string
  readonly summary?: Readonly<Record<string, number>> | null
  /** Segundos desde el fan-out hasta que la rama devolvió. */
  readonly duration_s?: number | null
  /** `[antes, tope]` si llegó al tope de hallazgos. */
  readonly findings_capped?: readonly number[] | null
  /** Riesgos residuales y huecos de tests que declaró. */
  readonly notes?: readonly string[]
}

export interface ReviewSessionTrace {
  readonly state?: string
  readonly nodes?: readonly ReviewSessionNode[]
  readonly next?: readonly string[]
  readonly reviewers?: readonly PersonaSlice[]
}

export interface ReviewSessionDetail {
  readonly engine?: string
  /** Modelos fijados en esta review, por rol. Mandan sobre el dial al pintar el acceso. */
  readonly models?: Readonly<Record<string, string | null>>
  readonly launch?: { readonly overrides?: Readonly<Record<string, unknown>> } | null
  readonly trace?: ReviewSessionTrace | null
  readonly running?: readonly { readonly node: string; readonly started_at?: string | null }[]
  /** Tramos ya fijados. Sin `launch`, no se sustituyen por lo publicado ahora. */
  readonly dial_segments?: readonly unknown[]
  /** True si la review está en la DLQ. Lo trae el GET; sin él no se reintenta. */
  readonly in_dead?: boolean
}

export interface ReviewSession {
  reviewKey: string
  detail: ReviewSessionDetail
}

let current: ReviewSession | null = null
const listeners = new Set<() => void>()

function emit(): void {
  for (const listener of [...listeners]) listener()
}

export function getReviewSession(): ReviewSession | null {
  return current
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

export function publishReviewSession(session: ReviewSession): void {
  current = session
  emit()
}

export function clearReviewSession(): void {
  if (current === null) return
  current = null
  emit()
}

export function useReviewSession(): ReviewSession | null {
  return useSyncExternalStore(subscribe, getReviewSession, getReviewSession)
}
