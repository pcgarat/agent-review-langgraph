/**
 * El analista desde el escritorio (090 AN11): tipos de la API, el sondeo de la
 * lista y el de una sesión. Una sesión es un intento de Claude de mejorar la review.
 */

import { useCallback, useEffect, useRef, useState } from 'react'

import { api, ApiError } from '@/api/client'
import type { Proposal } from '@/config/proposal'
import { useWorkspace } from '@/config/workspace'
import { failureText } from '@/panels/desk/goldset'
import { useSession } from '@/session/session'

export interface AnalystUsage {
  calls: number
  prompt_tokens: number
  completion_tokens: number
}

/** Lo que Claude dice haber probado. Texto suyo: nunca se interpreta. */
export interface TriedItem {
  nodo?: string
  hipotesis?: string
  resultado?: string
}

type JudgeFigures = Record<string, number | null>

/** Un grupo de casos medido por el juez. De los apartados solo llega esta suma. */
export interface JudgeGroup {
  verdict: string
  cases: number
  labels: number
  reason: string
  current: JudgeFigures
  candidate: JudgeFigures
  noise: JudgeFigures
}

export interface JudgeResult {
  verdict: string
  reason: string
  seen: JudgeGroup | null
  held: JudgeGroup | null
  passes: number
  usage: AnalystUsage
  /** Los ajustes que midió. Vacío si la propuesta es solo código. */
  proposal: Proposal
  /** Revisión de Configuración con la que midió las dos versiones. */
  config_revision: number | null
}

/** Lo que se aplicó sin una persona, y lo que lo impidió. */
export interface AppliedResult {
  level: string
  /** Revisión de Configuración que publicó la sesión. Cero: ninguna. */
  revision: number
  changed: string[]
  /** GitHub aceptará el PR cuando pasen las comprobaciones. */
  auto_merge: boolean
  missing: string[]
  undone?: { revision: number; actor: string }
}

export interface AnalystSession {
  id: string
  state: string
  closed: boolean
  actor: string
  created_at: string | null
  started_at: string | null
  finished_at: string | null
  request: {
    run_id: string
    node: string
    max_calls: number
    timeout_s: number
    model: string
    judge_max_calls: number
    /** `mano`, `empeora` o `noche`. */
    origin: string
    autonomy: string
  }
  usage: AnalystUsage
  /** Lo que lleva gastado el juez, aparte de `usage`. */
  judge_calls: number
  /** `null` hasta que contesta el juez, y siempre si no llegó a haber propuesta. */
  verdict: JudgeResult | null
  /** `null` si la autonomía era «propone». */
  applied: AppliedResult | null
  title: string
  summary: string
  pr_url: string
  protected: string[]
  error: string
  tried: TriedItem[]
  /** Solo en el detalle. */
  report?: string
}

export interface AnalystLimits {
  max_calls: number
  timeout_s: number
  daily_max_calls: number
  calls_today: number
  /** Aparte de `max_calls`: lo que puede gastar el juez en medir la propuesta. */
  judge_max_calls: number
  model: string
  autonomy: string
  launch: string
  launch_hour: number
}

export interface AnalystList {
  sessions: AnalystSession[]
  active: string | null
  nodes: string[]
  /** Los casos del repositorio: Claude solo puede partir de una medición con alguno. */
  cases: string[]
  limits: AnalystLimits
}

export interface AnalystEvent {
  at: number
  kind: string
  text: string
}

/** Un paso con su posición en la sesión: sirve de clave aunque el texto se repita. */
export interface AnalystStep extends AnalystEvent {
  id: number
}

interface EventsPage {
  events: AnalystEvent[]
  next: number
  state: string
  closed: boolean
  usage: AnalystUsage
}

export const SESSIONS_PATH = '/api/analyst/sessions'
export const SESSION_POLL_MS = 2500
export const LIST_POLL_MS = 10_000
/** Los mismos que guarda el servidor. */
const STEPS_KEEP = 1000

export function sessionPath(id: string): string {
  return `${SESSIONS_PATH}/${encodeURIComponent(id)}`
}

/** Sin `SessionProvider` (la ficha en tests) no hay rol: como un lector. */
export function useIsOperador(): boolean {
  try {
    return useSession().isOperador
  } catch {
    return false
  }
}

export function useIsExample(): boolean {
  try {
    return useWorkspace().mode === 'example'
  } catch {
    return false
  }
}

/** El enlace al PR, o `null` si no es `https`: no se pinta otra cosa. */
export function prLink(url: string): string | null {
  try {
    return new URL(url).protocol === 'https:' ? url : null
  } catch {
    return null
  }
}

const ORIGIN = new Map([
  ['noche', 'Sola, por la noche'],
  ['empeora', 'Sola, tras una medición peor'],
])

/** Quién la lanzó: una persona, o el servicio y por qué. */
export function launchedBy(session: AnalystSession): string {
  return ORIGIN.get(session.request.origin) ?? session.actor
}

/** Cuándo sale una sola, en una frase. Vacío: solo a mano. */
export function launchText({ launch, launch_hour: hour }: Pick<AnalystLimits, 'launch' | 'launch_hour'>): string {
  const when = [
    ...(launch === 'empeora' || launch === 'empeora-y-noche' ? ['tras una medición que empeora'] : []),
    ...(launch === 'noche' || launch === 'empeora-y-noche' ? [`cada noche a las ${String(hour)}:00 UTC`] : []),
  ]
  return when.length === 0 ? '' : `También sale sola ${when.join(' y ')}.`
}

export function callsText(used: number, max: number): string {
  return `${used.toLocaleString('es-ES')} de ${max.toLocaleString('es-ES')} llamadas`
}

/** «2 h», «1 h 30 min», «45 min». */
export function durationText(seconds: number): string {
  const total = Math.floor(seconds / 60)
  if (total < 1) return 'menos de 1 min'
  const hours = Math.floor(total / 60)
  const minutes = total % 60
  if (hours === 0) return `${minutes} min`
  return minutes === 0 ? `${hours} h` : `${hours} h ${minutes} min`
}

/** Cuánto lleva o cuánto tardó, en segundos. `null` si aún no ha empezado. */
export function elapsedOf(session: AnalystSession, now: number = Date.now()): number | null {
  if (!session.started_at) return null
  const end = session.finished_at ? Date.parse(session.finished_at) : now
  const seconds = (end - Date.parse(session.started_at)) / 1000
  return Number.isFinite(seconds) ? Math.max(0, seconds) : null
}

/** Por qué el servidor no lanza: ya hay una abierta, o se acabó el tope de hoy. */
export type Refusal =
  | { code: 'busy'; active: string }
  | { code: 'daily_limit'; calls_today: number; daily_max_calls: number }

export function refusalOf(caught: unknown): Refusal | null {
  if (!(caught instanceof ApiError) || caught.status !== 409) return null
  const body = caught.detail
  if (typeof body !== 'object' || body === null) return null
  const { code, active, calls_today, daily_max_calls } = body as Record<string, unknown>
  if (code === 'busy' && typeof active === 'string' && active !== '') return { code, active }
  if (code === 'daily_limit' && typeof calls_today === 'number' && typeof daily_max_calls === 'number') {
    return { code, calls_today, daily_max_calls }
  }
  return null
}

/** Las sesiones y los topes. Mientras haya una abierta, la lista se actualiza sola. */
export function useAnalystList(enabled = true): {
  list: AnalystList | null
  error: string | null
  reload: () => Promise<void>
} {
  const [list, setList] = useState<AnalystList | null>(null)
  const [error, setError] = useState<string | null>(null)
  const live = useRef(true)

  const reload = useCallback(async () => {
    try {
      const body = await api.get<AnalystList>(SESSIONS_PATH)
      if (!live.current) return
      setList(body)
      setError(null)
    } catch (caught) {
      if (live.current) setError(failureText(caught, 'No se pudieron leer las sesiones'))
    }
  }, [])

  useEffect(() => {
    live.current = true
    if (enabled) void reload()
    return () => {
      live.current = false
    }
  }, [enabled, reload])

  const active = list?.active ?? null
  useEffect(() => {
    if (!enabled || active === null) return
    const timer = setInterval(() => void reload(), LIST_POLL_MS)
    return () => clearInterval(timer)
  }, [enabled, active, reload])

  return { list, error, reload }
}

/**
 * Sigue una sesión con el cursor `next` hasta que se cierra. Un fallo no borra lo
 * que ya se ve: se avisa y se vuelve a intentar desde el mismo cursor. Un `404` no
 * se reintenta.
 */
export function useAnalystSession(id: string): {
  session: AnalystSession | null
  steps: AnalystStep[]
  error: string | null
  /** Lo que devuelve un comando, para no esperar al siguiente sondeo. */
  update: (session: AnalystSession) => void
} {
  const [session, setSession] = useState<AnalystSession | null>(null)
  const [steps, setSteps] = useState<AnalystStep[]>([])
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    setSession(null)
    setSteps([])
    setError(null)
    let live = true
    let timer: ReturnType<typeof setTimeout> | undefined
    let known: AnalystSession | null = null
    let cursor = 0
    let ended = false

    const readSession = async () => {
      const body = await api.get<AnalystSession>(sessionPath(id))
      known = body
      if (live) setSession(body)
      return body
    }
    const readSteps = async () => {
      const page = await api.get<EventsPage>(`${sessionPath(id)}/events?after=${cursor}`)
      if (!live) return page
      cursor = page.next
      const first = page.next - page.events.length
      const fresh = page.events.map((event, index) => ({ ...event, id: first + index }))
      ended ||= fresh.some((event) => event.kind === 'fin')
      if (fresh.length > 0) setSteps((previous) => [...previous, ...fresh].slice(-STEPS_KEEP))
      return page
    }
    const tick = async () => {
      try {
        let current = known ?? (await readSession())
        if (!live) return
        const page = await readSteps()
        if (!live) return
        if (page.state !== current.state || page.closed !== current.closed) {
          // El detalle trae las fechas y el resultado, que el sondeo no lleva.
          current = await readSession()
          if (!live) return
        } else {
          setSession((previous) => (previous === null ? previous : { ...previous, usage: page.usage }))
        }
        // El último paso se escribe justo después de cerrar: puede faltar en esta lectura.
        if (current.closed && !ended) await readSteps()
        if (!live) return
        setError(null)
        if (current.closed) return
      } catch (caught) {
        if (!live) return
        if (caught instanceof ApiError && caught.status === 404) {
          setError('Esta sesión no existe.')
          return
        }
        setError(failureText(caught, 'No se pudo leer la sesión'))
      }
      timer = setTimeout(() => void tick(), SESSION_POLL_MS)
    }
    void tick()
    return () => {
      live = false
      if (timer !== undefined) clearTimeout(timer)
    }
  }, [id])

  return { session, steps, error, update: setSession }
}
