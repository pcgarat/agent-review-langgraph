/**
 * El nombre de una medición (086 D5–D11): qué se hizo, sobre qué casos y cuándo.
 * Se arma con lo que ya guarda la API, así que vale también para las viejas. Lo
 * usan la lista, «Comparar con…» y el título de la pestaña: una sola función
 * para que los tres digan lo mismo y a la misma hora.
 */

export interface RunSummary {
  id: string
  created_at: string | null
  mode: string
  command: string
  conclusion: string
  config?: string
  cases?: string[]
}

const WHAT: Record<string, string> = {
  'eval:replay': 'Con grabación',
  'eval:live': 'Con el modelo real',
  'banco:replay': 'Entero o por grupos',
  'launch:muestra': 'Reviews completas',
}

/** Qué se hizo, según la orden y el modo (D7). Lo desconocido, tal cual. */
export function runWhat(run: Pick<RunSummary, 'command' | 'mode'>): string {
  return WHAT[`${run.command}:${run.mode}`] ?? (run.command || run.mode || 'Medición')
}

/** Sobre qué casos (D8): uno por su nombre, dos o tres con comas, más «N casos». */
export function runScope(cases: readonly string[] | undefined): string {
  const list = cases ?? []
  if (list.length === 0) return ''
  if (list.length <= 3) return list.join(', ')
  return `${list.length} casos`
}

/** «Con grabación · 7 casos». Sin casos, solo qué se hizo. */
export function runTitle(run: RunSummary): string {
  const scope = runScope(run.cases)
  return scope ? `${runWhat(run)} · ${scope}` : runWhat(run)
}

const WHEN = new Intl.DateTimeFormat('es-ES', { dateStyle: 'medium', timeStyle: 'short' })
const TIME = new Intl.DateTimeFormat('es-ES', { timeStyle: 'short' })

function parse(value: string | null | undefined): Date | null {
  if (!value) return null
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? null : date
}

/** Fecha y hora locales (D9): «24 dic 2026, 2:40». La API las da en UTC con zona. */
export function runWhen(value: string | null | undefined): string {
  const date = parse(value)
  return date === null ? '' : WHEN.format(date)
}

/** Como `runWhen`, pero solo la hora si es de hoy: para el título de la pestaña. */
export function runWhenShort(value: string | null | undefined, now: Date = new Date()): string {
  const date = parse(value)
  if (date === null) return ''
  const today =
    date.getFullYear() === now.getFullYear() && date.getMonth() === now.getMonth() && date.getDate() === now.getDate()
  return today ? TIME.format(date) : WHEN.format(date)
}

/** El título de la pestaña (D11, P2): «Con grabación · 7 casos · 2:40». */
export function runTabTitle(run: RunSummary, now: Date = new Date()): string {
  const when = runWhenShort(run.created_at, now)
  return when ? `${runTitle(run)} · ${when}` : runTitle(run)
}

/** El porcentaje de un recall: `0.6667` → «67 %». Sin número, «—». */
export function percentText(value: number | null | undefined): string {
  return value === null || value === undefined ? '—' : `${Math.round(value * 100)} %`
}

interface FoundReport {
  metrics?: { recall?: number | null }
  counts?: { tp?: number; fn?: number }
}

/**
 * «Encontrados» de una fila (D2): «2 de 3 · 67 %». Las cuentas incluyen el
 * subconjunto `tooling` y el recall no: si no dan el mismo número, solo el
 * porcentaje, para no enseñar dos cifras que no casan.
 */
export function foundText(report: FoundReport | null | undefined): string {
  const recall = report?.metrics?.recall
  if (recall === null || recall === undefined) return '—'
  const tp = report?.counts?.tp
  const fn = report?.counts?.fn
  if (typeof tp === 'number' && typeof fn === 'number' && tp + fn > 0 && Math.abs(tp / (tp + fn) - recall) < 1e-4) {
    return `${tp} de ${tp + fn} · ${percentText(recall)}`
  }
  return percentText(recall)
}
