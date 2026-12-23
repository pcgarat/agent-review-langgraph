const NUMBER = new Intl.NumberFormat('es-ES')

export interface MeasureStep {
  name: string
  entered_at?: string | null
  closed_at?: string | null
  tokens?: number
  cached_tokens?: number | null
  stream_cuts?: number
  summary?: Readonly<Record<string, number>> | null
  discarded?: readonly { stage?: string }[]
  output?: string
}

export interface NodeMeasure {
  time: string
  tokens: number
  /** `null`: ningún paso de este nodo midió la caché. */
  cached: number | null
}

export interface TuneFigures {
  cached: number | null
  streamCuts: number
  capped: number
  contract: number
  l0: number
  files: number | null
}

export interface PersonaMeasure {
  name: string
  executed?: boolean | null
  tokens?: number
  cached_tokens?: number | null
  /** Lo que tardó su rama (075 D6). Sin él, el reloj del revisor. */
  duration_s?: number | null
}

/**
 * Medidas de los nodos, más las de cada persona que corrió.
 * El tiempo es el de su rama; un hilo anterior sin `duration_s` usa el del paso
 * `reviewer`, que comparten todas las ramas.
 */
export function measuresWithPersonas(
  steps: readonly MeasureStep[],
  personas: readonly PersonaMeasure[] = [],
): Record<string, NodeMeasure> {
  const base = measuresOf(steps)
  const shared = base.reviewer
  for (const lane of personas) {
    if (lane.executed === false) continue
    // Un nombre que ya es un nodo (seams) conserva su medida de nodo.
    if (steps.some((step) => step.name === lane.name)) continue
    const tokens = lane.tokens ?? 0
    const cached = lane.cached_tokens === undefined ? null : lane.cached_tokens
    const own = typeof lane.duration_s === 'number' ? formatSpan(lane.duration_s * 1000) : null
    const time = lane.executed === true ? (own ?? shared?.time ?? '') : ''
    if (time === '' && tokens === 0 && cached == null) continue
    base[lane.name] = { time, tokens, cached }
  }
  return base
}

export function measuresOf(steps: readonly MeasureStep[]): Record<string, NodeMeasure> {
  const grouped = new Map<string, MeasureStep[]>()
  for (const step of steps) {
    const list = grouped.get(step.name) ?? []
    list.push(step)
    grouped.set(step.name, list)
  }
  const out: Record<string, NodeMeasure> = {}
  for (const [name, visits] of grouped) {
    let ms = 0
    let timed = false
    let tokens = 0
    let cached = 0
    let sawCached = false
    const countedSpanKeys = new Set<string>()
    for (const visit of visits) {
      const span = spanMs(visit.entered_at, visit.closed_at)
      if (span !== null) {
        const spanKey = `${visit.entered_at ?? ''}\0${visit.closed_at ?? ''}`
        if (!countedSpanKeys.has(spanKey)) {
          countedSpanKeys.add(spanKey)
          ms += span
          timed = true
        }
      }
      if (typeof visit.tokens === 'number') tokens += visit.tokens
      if (typeof visit.cached_tokens === 'number') {
        cached += visit.cached_tokens
        sawCached = true
      }
    }
    if (!timed && tokens === 0 && !sawCached) continue
    out[name] = {
      time: timed ? formatSpan(ms) : '',
      tokens,
      cached: sawCached ? cached : null,
    }
  }
  return out
}

export function tuneOf(steps: readonly MeasureStep[]): TuneFigures {
  let cached = 0
  let sawCached = false
  let streamCuts = 0
  let capped = 0
  let contract = 0
  let l0 = 0
  let files: number | null = null
  for (const step of steps) {
    if (typeof step.cached_tokens === 'number') {
      cached += step.cached_tokens
      sawCached = true
    }
    streamCuts += step.stream_cuts ?? 0
    capped += step.summary?.capped ?? 0
    contract += step.summary?.contract ?? 0
    l0 += step.summary?.l0 ?? 0
    for (const item of step.discarded ?? []) {
      if (item.stage === 'contract') contract += step.summary?.contract == null ? 1 : 0
      if (item.stage === 'l0') l0 += step.summary?.l0 == null ? 1 : 0
    }
    if (step.name === 'scope' && typeof step.summary?.files === 'number') files = step.summary.files
  }
  return { cached: sawCached ? cached : null, streamCuts, capped, contract, l0, files }
}

export function formatCount(value: number): string {
  return NUMBER.format(value)
}

/** Un paso sin cierre (en curso, en pausa o fallido) no tiene duración aquí. */
function spanMs(entered: string | null | undefined, closed: string | null | undefined): number | null {
  const start = millis(entered)
  const end = millis(closed)
  if (start === null || end === null) return null
  return Math.max(0, end - start)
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
