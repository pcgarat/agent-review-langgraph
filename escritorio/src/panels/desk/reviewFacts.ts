const NUMBER = new Intl.NumberFormat('es-ES')
const WHEN = new Intl.DateTimeFormat('es-ES', { dateStyle: 'short', timeStyle: 'medium' })

export interface ReviewReads {
  turns?: number
  calls?: number
  bytes?: number
  files?: readonly string[]
}

/** Campos que el recorrido trae además de los nodos. Todos opcionales: un hilo viejo no los tiene. */
export interface ReviewAccount {
  state?: string
  started_at?: string | null
  updated_at?: string | null
  pr_url?: string
  source_branch?: string
  tokens?: number
  token_limit?: number | null
  findings?: number
  retries?: number
  reads?: ReviewReads | null
}

export interface FactRow {
  label: string
  value: string
  href?: string
}

/**
 * Cifras de la review cuando no hay nodo elegido.
 * El gasto es el de tokens: el registro no tiene precio.
 */
export function reviewFacts(account: ReviewAccount | null, now = Date.now()): FactRow[] {
  if (account == null) {
    return [{ label: 'Estado', value: 'Aún no ha arrancado.' }]
  }
  const rows: FactRow[] = [
    { label: 'Gasto', value: tokensText(account.tokens, account.token_limit) },
    { label: 'Inicio', value: whenText(account.started_at) },
    { label: 'URL del PR', value: urlText(account.pr_url), href: hrefOf(account.pr_url) },
    { label: 'Rama', value: textOrDash(account.source_branch) },
    { label: 'Duración', value: durationText(account, now) },
    { label: 'Lecturas', value: readsText(account.reads) },
    { label: 'Hallazgos', value: countText(account.findings) },
    { label: 'Reintentos', value: countText(account.retries) },
  ]
  return rows
}

function tokensText(tokens: number | undefined, limit: number | null | undefined): string {
  if (tokens == null) return 'Sin gasto registrado'
  const spent = `${NUMBER.format(tokens)} ${tokens === 1 ? 'token' : 'tokens'}`
  if (limit == null) return spent
  return `${spent} · tope ${NUMBER.format(limit)}`
}

function whenText(value: string | null | undefined): string {
  if (value == null || value === '') return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : WHEN.format(date)
}

function urlText(value: string | undefined): string {
  const text = value?.trim() ?? ''
  return text === '' ? '—' : text
}

function hrefOf(value: string | undefined): string | undefined {
  const text = value?.trim() ?? ''
  if (!text.startsWith('http://') && !text.startsWith('https://')) return undefined
  return text
}

function textOrDash(value: string | undefined): string {
  const text = value?.trim() ?? ''
  return text === '' ? '—' : text
}

function durationText(account: ReviewAccount, now: number): string {
  const start = millis(account.started_at)
  if (start == null) return '—'
  const running = account.state === 'in_progress'
  const end = running ? now : millis(account.updated_at)
  if (end == null) return '—'
  return formatSpan(Math.max(0, end - start))
}

function millis(value: string | null | undefined): number | null {
  if (value == null || value === '') return null
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? null : date.getTime()
}

function formatSpan(ms: number): string {
  const total = Math.round(ms / 1000)
  const hours = Math.floor(total / 3600)
  const minutes = Math.floor((total % 3600) / 60)
  const seconds = total % 60
  if (hours > 0) return `${hours} h ${minutes} min`
  if (minutes > 0) return seconds > 0 ? `${minutes} min ${seconds} s` : `${minutes} min`
  return `${seconds} s`
}

function readsText(reads: ReviewReads | null | undefined): string {
  if (reads == null) return '—'
  const turns = reads.turns ?? 0
  const calls = reads.calls ?? 0
  const bytes = reads.bytes ?? 0
  const files = reads.files?.length ?? 0
  if (turns === 0 && calls === 0 && bytes === 0 && files === 0) return 'Sin lecturas'
  const parts = [
    `${NUMBER.format(turns)} ${turns === 1 ? 'turno' : 'turnos'}`,
    `${NUMBER.format(calls)} ${calls === 1 ? 'lectura' : 'lecturas'}`,
    `${NUMBER.format(bytes)} bytes`,
  ]
  if (files > 0) parts.push(`${NUMBER.format(files)} ${files === 1 ? 'fichero' : 'ficheros'}`)
  return parts.join(' · ')
}

function countText(value: number | undefined): string {
  if (value == null) return '—'
  return NUMBER.format(value)
}
