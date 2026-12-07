import { Collapse, Typography } from 'antd'

import {
  belongsToEngine,
  belongsToProvider,
  rowsFrom,
  SECTIONS,
  type VcsProvider,
} from '@/config/catalog'

/** Documento del primer tramo, tal como lo devuelve `GET /api/reviews/{key}`. */
export interface LaunchSnapshot {
  revision: number
  at: string | null
  actor: string
  overrides: Record<string, unknown>
}

export interface PhotoInput {
  launch: LaunchSnapshot | null
  /** Valores de fábrica del documento de configuración. */
  factory: Readonly<Record<string, unknown>>
  /**
   * El detalle los trae. No son el documento del arranque: el último tramo
   * no se enseña como si fuera el de salida.
   */
  dial_segments?: readonly unknown[]
  /** Motor de la review, si el documento no trae `review_engine`. */
  engine?: string
  /** Mismo recorte que el menú de Configuración. Sin anuncio, se ven los dos. */
  provider?: VcsProvider | null
  /** La review ya tiene traza. Sin `launch`, no es una cola. */
  traced?: boolean
  /** Está en la DLQ. Sin `launch`, tampoco es una cola. */
  in_dead?: boolean
}

export interface PhotoDial {
  name: string
  label: string
  text: string
}

export interface PhotoSection {
  id: string
  title: string
  /** Distintos de fábrica: se ven abiertos. */
  open: PhotoDial[]
  /** Iguales a fábrica: el grupo nace cerrado y el rótulo lleva el número. */
  closed: PhotoDial[]
}

export type PhotoModel =
  | { kind: 'pending' }
  | { kind: 'missing' }
  | {
      kind: 'snapshot'
      revision: number
      at: string | null
      actor: string
      sections: PhotoSection[]
    }

const WHEN = new Intl.DateTimeFormat('es-ES', { dateStyle: 'short', timeStyle: 'medium' })

/**
 * Foto del arranque. Solo entra el documento de `launch`.
 * Dos tramos no cambian el resultado: no hay documento en el tramo, y el del
 * último no es el de salida.
 */
export function photoOf(input: PhotoInput): PhotoModel {
  const launch = input.launch
  if (launch === null) {
    const started =
      (input.dial_segments?.length ?? 0) > 0 || input.traced === true || input.in_dead === true
    return started ? { kind: 'missing' } : { kind: 'pending' }
  }

  const overrides = launch.overrides
  const factory = input.factory
  const engine = photoEngine(overrides, input.engine)
  const provider = input.provider ?? null
  const rows = rowsFrom(overrides).filter(
    (row) => belongsToEngine(row, engine) && belongsToProvider(row, provider),
  )
  const bySection = new Map<string, typeof rows>()
  for (const row of rows) {
    const list = bySection.get(row.section)
    if (list === undefined) bySection.set(row.section, [row])
    else list.push(row)
  }

  const sections: PhotoSection[] = []
  for (const spec of SECTIONS) {
    const group = bySection.get(spec.id)
    if (group === undefined || group.length === 0) continue
    const open: PhotoDial[] = []
    const closed: PhotoDial[] = []
    for (const row of group) {
      const value = overrides[row.name]
      const dial: PhotoDial = { name: row.name, label: row.label, text: formatValue(value) }
      if (row.name in factory && sameValue(value, factory[row.name])) closed.push(dial)
      else open.push(dial)
    }
    sections.push({ id: spec.id, title: spec.title, open, closed })
  }

  return {
    kind: 'snapshot',
    revision: launch.revision,
    at: launch.at,
    actor: launch.actor,
    sections,
  }
}

export function Photo(props: PhotoInput) {
  const model = photoOf(props)
  if (model.kind === 'pending') {
    return (
      <Typography.Paragraph style={{ marginBottom: 0 }}>Saldrá con lo publicado ahora.</Typography.Paragraph>
    )
  }
  if (model.kind === 'missing') {
    return <Typography.Paragraph style={{ marginBottom: 0 }}>No hay foto del arranque.</Typography.Paragraph>
  }

  const when = formatWhen(model.at)
  const who = [model.actor, when].filter((part) => part !== '').join(' · ')

  return (
    <div>
      <Typography.Title level={5} style={{ marginTop: 0 }}>
        Revisión {model.revision}
      </Typography.Title>
      {who !== '' ? <Typography.Paragraph type="secondary">{who}</Typography.Paragraph> : null}
      {model.sections.map((section) => (
        <section key={section.id} style={{ marginTop: 12 }}>
          <Typography.Text strong>{section.title}</Typography.Text>
          {section.open.length > 0 ? <DialList dials={section.open} /> : null}
          {section.closed.length > 0 ? (
            <Collapse
              size="small"
              bordered={false}
              items={[
                {
                  key: section.id,
                  label: `${section.closed.length} de fábrica`,
                  children: <DialList dials={section.closed} />,
                },
              ]}
            />
          ) : null}
        </section>
      ))}
    </div>
  )
}

function DialList({ dials }: { dials: readonly PhotoDial[] }) {
  return (
    <dl style={{ margin: '8px 0 0' }}>
      {dials.map((dial) => (
        <div key={dial.name} style={{ marginTop: 8 }}>
          <dt>{dial.label}</dt>
          <dd style={{ margin: 0, overflowWrap: 'anywhere', whiteSpace: 'pre-wrap' }}>{dial.text}</dd>
        </div>
      ))}
    </dl>
  )
}

function photoEngine(
  overrides: Readonly<Record<string, unknown>>,
  fallback: string | undefined,
): 'llm' | 'claude' {
  const named = overrides.review_engine ?? fallback
  return named === 'claude' ? 'claude' : 'llm'
}

function formatValue(value: unknown): string {
  if (typeof value === 'boolean') return value ? 'sí' : 'no'
  if (value === null || value === undefined) return '—'
  if (typeof value === 'object') return JSON.stringify(value)
  return String(value)
}

function formatWhen(value: string | null): string {
  if (value === null || value === '') return ''
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : WHEN.format(date)
}

function sameValue(left: unknown, right: unknown): boolean {
  return canonical(left) === canonical(right)
}

function canonical(value: unknown): string {
  if (Array.isArray(value)) return `[${value.map(canonical).join(',')}]`
  if (value !== null && typeof value === 'object') {
    const record = value as Record<string, unknown>
    const keys = Object.keys(record).sort()
    return `{${keys.map((key) => `${JSON.stringify(key)}:${canonical(record[key])}`).join(',')}}`
  }
  return JSON.stringify(value) ?? 'null'
}
