import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { App, Button, Checkbox, Flex, Tag, Typography } from 'antd'
import { CopyOutlined } from '@ant-design/icons'
import type { IDockviewPanelProps } from 'dockview-react'

import { useWorkspace } from '@/config/workspace'
import { useSession } from '@/session/session'
import {
  formatEntries,
  mergedEntries,
  pollStackLog,
  useStackLog,
  type LogEntry,
} from '@/stackLog/store'
import type { PanelParams } from '@/workspace/registry'

const FAST_MS = 1000
const SLOW_MS = 5000

/** La hora local con milisegundos: el orden de los pasos importa más que la fecha. */
function clock(at: string): string {
  const date = new Date(at)
  if (Number.isNaN(date.getTime())) return at
  const pad = (value: number, size = 2) => String(value).padStart(size, '0')
  return `${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}.${pad(date.getMilliseconds(), 3)}`
}

export function StackLogPanel(_props: IDockviewPanelProps<PanelParams>) {
  const log = useStackLog()
  const { isOperador } = useSession()
  const example = useWorkspace().mode === 'example'
  const { message } = App.useApp()
  const [follow, setFollow] = useState(true)
  const body = useRef<HTMLDivElement>(null)
  const entries = useMemo(() => mergedEntries(log), [log])
  // Con el log lleno el número de líneas ya no cambia: lo que cambia es la última.
  const lastId = entries.at(-1)?.id
  const canRead = isOperador && !example
  const active = log.running || log.launching

  useEffect(() => {
    if (!canRead) return
    let cancelled = false
    let timer: ReturnType<typeof setTimeout> | undefined
    const tick = async () => {
      await pollStackLog()
      if (cancelled) return
      timer = setTimeout(() => void tick(), active ? FAST_MS : SLOW_MS)
    }
    void tick()
    return () => {
      cancelled = true
      if (timer !== undefined) clearTimeout(timer)
    }
  }, [canRead, active])

  useLayoutEffect(() => {
    if (!follow || body.current === null) return
    body.current.scrollTop = body.current.scrollHeight
  }, [follow, lastId])

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(formatEntries(entries))
      message.success('Log copiado.')
    } catch {
      message.error('El navegador no dejó copiar.')
    }
  }

  return (
    <div className="stack-log">
      <Flex className="stack-log__toolbar" align="center" gap={12} wrap>
        <Checkbox checked={follow} onChange={(event) => setFollow(event.target.checked)}>
          Seguir el final
        </Checkbox>
        <StatusTag running={active} run={log.run} />
        <Button
          size="small"
          icon={<CopyOutlined />}
          style={{ marginLeft: 'auto' }}
          disabled={entries.length === 0}
          onClick={() => void copy()}
        >
          Copiar
        </Button>
      </Flex>
      <div
        ref={body}
        className="stack-log__body"
        role="log"
        aria-live="polite"
        aria-label="Log del arranque"
        tabIndex={0}
      >
        {entries.length > 0 ? (
          entries.map((entry) => <Line key={entry.id} entry={entry} />)
        ) : (
          <Typography.Text type="secondary">
            {example
              ? 'En el ejemplo no hay arranque que mostrar.'
              : !isOperador
                ? 'El log del arranque solo lo ve el rol operador.'
                : 'Todavía no hay ningún arranque. «Arrancar el resto», en Despliegue → Arranque, lo escribe aquí paso a paso.'}
          </Typography.Text>
        )}
      </div>
    </div>
  )
}

function StatusTag({ running, run }: { running: boolean; run: number | null }) {
  if (running) return <Tag color="processing">En curso</Tag>
  if (run === null || run === 0) return <Tag>Sin arranques</Tag>
  return <Tag>Terminado</Tag>
}

function Line({ entry }: { entry: LogEntry }) {
  return (
    <div className={`stack-log__line stack-log__line--${entry.kind}`} data-kind={entry.kind}>
      <span className="stack-log__time">{clock(entry.at)}</span>
      <span className="stack-log__text">{entry.text}</span>
    </div>
  )
}
