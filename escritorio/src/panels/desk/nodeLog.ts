import { NODE_LABELS } from '@/graph/maps'

const WHEN = new Intl.DateTimeFormat('es-ES', { dateStyle: 'short', timeStyle: 'medium' })
const NUMBER = new Intl.NumberFormat('es-ES')

export interface LogStep {
  name: string
  entered_at?: string | null
  started_at?: string | null
  tokens?: number
  output?: string
}

export interface RunningStep {
  node: string
  started_at?: string | null
}

/** Líneas del diario: entrada, duración, tokens y salida de cada nodo. */
export function nodeLogText(
  steps: readonly LogStep[],
  running: readonly RunningStep[] = [],
  now = Date.now(),
): string {
  const lines = steps.map((step) => stepText(step, now))
  for (const item of running) {
    if (openVisit(steps, item.node)) continue
    lines.push(runningText(item, now))
  }
  return lines.filter((line) => line !== '').join('\n\n')
}

/**
 * Nodo del grafo al que pertenece un razonamiento.
 * `meta.node` manda. Si no viene, el verificador y el corrector tienen nodo
 * propio; el resto de roles son personas del revisor.
 */
export function reasoningNode(role: string, metaNode: unknown): string {
  if (typeof metaNode === 'string' && metaNode !== '') return metaNode
  if (role === 'verifier') return 'verify'
  if (role === 'fixer') return 'fix_dispatch'
  return 'reviewer'
}

function stepText(step: LogStep, now: number): string {
  const entered = step.entered_at ?? step.started_at
  const head = [
    whenText(entered),
    NODE_LABELS[step.name] ?? step.name,
    durationText(step.entered_at, step.started_at, now, false),
    tokenText(step.tokens),
  ]
    .filter((part) => part !== '')
    .join(' · ')
  const body = step.output?.trim() ? step.output.trim() : 'Sin salida.'
  return `${head}\n${body}`
}

function runningText(item: RunningStep, now: number): string {
  const head = [
    whenText(item.started_at),
    NODE_LABELS[item.node] ?? item.node,
    durationText(item.started_at, null, now, true),
    'en curso',
  ]
    .filter((part) => part !== '')
    .join(' · ')
  return head
}

function openVisit(steps: readonly LogStep[], name: string): boolean {
  let last: LogStep | undefined
  for (const step of steps) {
    if (step.name === name) last = step
  }
  if (last === undefined) return false
  const entered = millis(last.entered_at)
  const closed = millis(last.started_at)
  return entered !== null && (closed === null || closed <= entered)
}

export function whenText(value: string | null | undefined): string {
  if (value == null || value === '') return 'sin hora'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : WHEN.format(date)
}

export function durationText(
  entered: string | null | undefined,
  closed: string | null | undefined,
  now: number,
  live: boolean,
): string {
  const start = millis(entered)
  if (start === null) return ''
  const end = live || closed == null || closed === '' ? now : millis(closed)
  if (end === null) return ''
  return formatSpan(Math.max(0, end - start))
}

function tokenText(tokens: number | undefined): string {
  if (tokens == null) return ''
  return `${NUMBER.format(tokens)} ${tokens === 1 ? 'token' : 'tokens'}`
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
