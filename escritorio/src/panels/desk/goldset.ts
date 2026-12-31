/**
 * Los casos de prueba (el gold set) desde el escritorio (083): tipos de la API, la estimación de gasto
 * y el flujo de confirmación. La API exige `confirm` a lo que gasta: sin él
 * responde `409` con la estimación, el diálogo la enseña y, con el sí, se repite
 * la petición con `confirm: true` (D2).
 */

import { useEffect, useState } from 'react'

import { api, ApiError } from '@/api/client'

export interface Estimate {
  spends: boolean
  cases: number
  reviewer_calls: number
  verifier_calls_max: number
  calls: number
  at_least: boolean
  detail: { case: string; batches: number }[]
  note?: string
}

export interface VersionedRecording {
  name: string
  fingerprint_ok?: boolean
  calls?: number
  error?: string
}

export interface CandidateSummary {
  id: string
  case: string
  recording: string
  case_fingerprint: string
  created_at: string | null
  model: string
  run_id: string
  calls: number
  promoted_at: string | null
}

export interface GoldsetCase {
  name: string
  title: string
  pr_id: number
  size?: string
  labels?: { expected: number; must_not_report: number; acceptable: number }
  recordings?: VersionedRecording[]
  candidates: CandidateSummary[]
  error?: string
}

export interface GoldsetList {
  cases: GoldsetCase[]
  candidates_available: boolean
}

export type EvalMode = 'report' | 'record' | 'live' | 'banco'

/** Qué se mide (088 AF39): el grafo de producción o un revisor, `correctness`. */
export type EvalConfig = 'grafo' | 'correctness'

/** Lo que puede traer una candidata: también la grabación completa. */
export type RecordingConfig = EvalConfig | 'completa'

/** La configuración de una grabación, por su fichero. Lo mismo que `config_of_recording()`. */
export function configOfRecording(name: string): RecordingConfig {
  if (name === 'recorded_grafo.json') return 'grafo'
  if (name === 'recorded_completa.json') return 'completa'
  return 'correctness'
}

export interface EvalJobBody {
  mode: EvalMode
  cases: string[]
  /** Sin ella (entero o por grupos), la API no mide ninguna de las dos. */
  config?: EvalConfig
  tools: boolean
  verifier: boolean
  strict: boolean
  candidate: string
}

export interface JobStatus {
  job_id: string
  state: 'en cola' | 'corriendo' | 'hecho' | 'fallido'
  progress: { case: string; index: number; total: number; state: string } | null
  run_id: string | null
  code: number | null
  error: string
  log: string
  estimate: Estimate
}

export const MODE_LABELS: Record<EvalMode, string> = {
  report: 'Con grabación',
  live: 'Con el modelo real',
  record: 'Grabar de nuevo',
  banco: 'Entero o por grupos',
}

/** «al menos 10 llamadas al modelo en 7 casos, y hasta 35 más del verificador». */
/** Fecha y hora locales, `AAAA-MM-DD HH:mm`. La API las da en UTC con zona. */
export function shortDate(value: string | null): string {
  if (!value) return ''
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`
}

export function estimateText(estimate: Estimate): string {
  if (!estimate.spends) return 'No llama al modelo: no gasta tokens.'
  const casos = estimate.cases === 1 ? '1 caso' : `${estimate.cases} casos`
  const reviewer = estimate.reviewer_calls === 1 ? '1 llamada' : `${estimate.reviewer_calls} llamadas`
  const head = `${estimate.at_least ? 'Al menos ' : ''}${reviewer} al modelo en ${casos}`
  const verifier =
    estimate.verifier_calls_max > 0
      ? `, más las del verificador en hasta ${estimate.verifier_calls_max} sitios del código`
      : ''
  const note = estimate.note ? ` ${estimate.note}` : ''
  return `${head}${verifier}.${note}`
}

/** La estimación de un `409`, o `null` si el error es otro. */
export function estimateOf(caught: unknown): Estimate | null {
  if (!(caught instanceof ApiError) || caught.status !== 409) return null
  const body = caught.detail
  if (typeof body !== 'object' || body === null || !('estimate' in body)) return null
  const estimate = (body as { estimate: unknown }).estimate
  return typeof estimate === 'object' && estimate !== null ? (estimate as Estimate) : null
}

export function failureText(caught: unknown, fallback: string): string {
  if (caught instanceof ApiError) {
    const body = caught.detail
    if (typeof body === 'string' && body.trim() !== '') return body
    if (typeof body === 'object' && body !== null && 'detail' in body) {
      const detail = (body as { detail: unknown }).detail
      if (typeof detail === 'string' && detail.trim() !== '') return detail
    }
  }
  if (caught instanceof Error && caught.message.trim() !== '' && !caught.message.startsWith('HTTP ')) {
    return caught.message
  }
  return fallback
}

/**
 * Manda la petición; si la API pide confirmación, pregunta con la estimación y,
 * con el sí, la repite con `confirm: true`. `null` si la persona dice que no.
 */
export async function postConfirmed<T>(
  path: string,
  body: Record<string, unknown>,
  ask: (estimate: Estimate) => Promise<boolean>,
): Promise<T | null> {
  try {
    return await api.post<T>(path, body)
  } catch (caught) {
    const estimate = estimateOf(caught)
    if (estimate === null) throw caught
    if (!(await ask(estimate))) return null
    return api.post<T>(path, { ...body, confirm: true })
  }
}

const POLL_MS = 2000

function finished(status: JobStatus | null): boolean {
  return status?.state === 'hecho' || status?.state === 'fallido'
}

/** Sigue un trabajo hasta que acaba. La verdad de la medida es su medición. */
export function useEvalJob(jobId: string | null): { status: JobStatus | null; error: string | null } {
  const [status, setStatus] = useState<JobStatus | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    setStatus(null)
    setError(null)
    if (jobId === null) return
    let live = true
    let timer: ReturnType<typeof setTimeout> | undefined
    const tick = async () => {
      try {
        const body = await api.get<JobStatus>(`/api/eval/jobs/${encodeURIComponent(jobId)}`)
        if (!live) return
        setStatus(body)
        setError(null)
        if (!finished(body)) timer = setTimeout(() => void tick(), POLL_MS)
      } catch (caught) {
        if (!live) return
        setError(failureText(caught, 'No se pudo leer el trabajo'))
        timer = setTimeout(() => void tick(), POLL_MS)
      }
    }
    void tick()
    return () => {
      live = false
      if (timer !== undefined) clearTimeout(timer)
    }
  }, [jobId])

  return { status, error }
}
