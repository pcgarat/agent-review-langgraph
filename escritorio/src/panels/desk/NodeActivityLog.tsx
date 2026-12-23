import { useEffect, useState } from 'react'
import { Collapse, Tag, Typography } from 'antd'

import { NODE_LABELS, PERSONA_LABELS } from '@/graph/maps'
import {
  nodeActivity,
  reasoningBelongs,
  timeOfStreamId,
  toneLabel,
  type ActivityTone,
  type ReasoningSlice,
} from '@/panels/desk/nodeActivity'
import { useReviewSession } from '@/panels/desk/reviewSession'

import './nodeActivity.css'

const TONE_COLOR: Record<ActivityTone, string> = {
  invoke: 'blue',
  system: 'cyan',
  guide: 'geekblue',
  lens: 'geekblue',
  persona: 'purple',
  instructions: 'purple',
  steps: 'gold',
  reasoning: 'magenta',
  output: 'green',
}

export function NodeActivityLog({
  nodeId,
  reviewKey,
  reasoningAvailable,
}: {
  nodeId: string
  reviewKey: string
  reasoningAvailable: boolean
}) {
  const session = useReviewSession()
  const detail = session !== null && session.reviewKey === reviewKey ? session.detail : null
  const { slices: reasoning, done } = useNodeReasoning(reviewKey, nodeId, reasoningAvailable && detail !== null)
  const model = nodeActivity(nodeId, detail, reasoning, Date.now(), reasoningAvailable, done)
  const title = PERSONA_LABELS[nodeId] ?? NODE_LABELS[nodeId] ?? nodeId

  return (
    <section className="node-log" aria-label={`Log de ${title}`}>
      <p className="node-log__status" role="status">
        <Typography.Text strong>{title}</Typography.Text>
        <Typography.Text type="secondary">{model.status}</Typography.Text>
      </p>
      {model.sections.length > 0 ? (
        <Collapse
          size="small"
          defaultActiveKey={[]}
          items={model.sections.map((item) => ({
            key: item.id,
            label: (
              <span className="node-log__label">
                <Tag variant="filled" color={item.failed ? 'red' : TONE_COLOR[item.tone]}>
                  {toneLabel(item.tone)}
                </Tag>
                <span className="node-log__title">{item.detail}</span>
                <span className="node-log__when">{item.atLabel}</span>
              </span>
            ),
            children: (
              <pre className="node-log__body" data-tone={item.tone} data-failed={item.failed ? 'true' : 'false'}>
                {item.body}
              </pre>
            ),
          }))}
        />
      ) : null}
    </section>
  )
}

/** Trozos de razonamiento de este nodo y si el SSE ya dijo `fin`. */
function useNodeReasoning(
  reviewKey: string,
  nodeId: string,
  enabled: boolean,
): { slices: ReasoningSlice[]; done: boolean } {
  const [slices, setSlices] = useState<ReasoningSlice[]>([])
  const [done, setDone] = useState(false)
  const url = enabled ? reasoningUrl(reviewKey) : null

  useEffect(() => {
    if (url === null) return
    let received = false
    let canReset = true
    const source = new EventSource(url)
    const reset = () => {
      setSlices([])
      setDone(false)
    }

    source.onopen = () => {
      if (!canReset) return
      canReset = false
      received = false
      reset()
    }

    const listen = (name: string) => {
      source.addEventListener(name, (event) => {
        const message = event as MessageEvent<string>
        received = true
        const record = asRecord(parseJson(typeof message.data === 'string' ? message.data : ''))
        if (record === null) return
        const role = textOf(record.role)
        const node = textOf(asRecord(record.meta)?.node)
        if (!reasoningBelongs(role, node === '' ? undefined : node, nodeId)) return
        const batch = typeof record.batch === 'number' ? record.batch : 0
        const at = timeOfStreamId(message.lastEventId)
        applySlice(setSlices, name, record, role, nodeId, batch, at)
      })
    }

    for (const name of ['start', 'reasoning', 'end', 'fallo']) listen(name)
    source.addEventListener('fin', () => {
      setDone(true)
      source.close()
    })
    source.onerror = () => {
      if (source.readyState === 2) source.close()
      else canReset = false
    }

    return () => {
      source.close()
      if (!received) reset()
    }
  }, [url, nodeId])

  return { slices, done }
}

function applySlice(
  setSlices: (update: (previous: ReasoningSlice[]) => ReasoningSlice[]) => void,
  name: string,
  record: Record<string, unknown>,
  role: string,
  nodeId: string,
  batch: number,
  at: string | null,
): void {
  const key = `${role}/${batch}`
  setSlices((previous) => {
    const index = previous.findIndex((item) => `${item.role}/${item.batch}` === key)
    const fresh: ReasoningSlice = {
      role,
      node: nodeId,
      batch,
      total: typeof record.total === 'number' ? record.total : 0,
      files: [],
      text: '',
      at,
      footer: null,
      failed: false,
    }
    const current = index === -1 ? fresh : (previous[index] ?? fresh)
    const next = evolve(current, name, record, at)
    if (index === -1) return [...previous, next]
    return previous.map((item, position) => (position === index ? next : item))
  })
}

function evolve(
  current: ReasoningSlice,
  name: string,
  record: Record<string, unknown>,
  at: string | null,
): ReasoningSlice {
  if (name === 'start') {
    return { ...current, files: filesOf(record.meta), at: current.at ?? at, footer: null }
  }
  if (name === 'reasoning') {
    return { ...current, text: current.text + textOf(record.text), at: current.at ?? at }
  }
  if (name === 'end') {
    const meta = asRecord(record.meta) ?? {}
    const findings = typeof meta.findings === 'number' ? meta.findings : 0
    const tokens = typeof meta.reasoning_tokens === 'number' ? meta.reasoning_tokens : 0
    return {
      ...current,
      at: current.at ?? at,
      footer: `${findings} hallazgos · ${tokens} tokens de razonamiento`,
      reasoningTokens: tokens,
    }
  }
  if (name === 'fallo') {
    return {
      ...current,
      at: current.at ?? at,
      failed: true,
      footer: textOf(record.text) || 'el lote falló',
    }
  }
  return current
}

function reasoningUrl(reviewKey: string): string {
  return `/api/reviews/${reviewKey.split('/').map((part) => encodeURIComponent(part)).join('/')}/reasoning`
}

function parseJson(data: string): unknown {
  try {
    return JSON.parse(data) as unknown
  } catch {
    return null
  }
}

function asRecord(value: unknown): Record<string, unknown> | null {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null
}

function textOf(value: unknown): string {
  return typeof value === 'string' ? value : ''
}

function filesOf(meta: unknown): string[] {
  const files = asRecord(meta)?.files
  if (!Array.isArray(files)) return []
  return files.filter((file): file is string => typeof file === 'string')
}
