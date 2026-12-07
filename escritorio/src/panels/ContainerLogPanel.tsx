import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { Alert, App, Button, Checkbox, Flex, Typography } from 'antd'
import { CopyOutlined, ReloadOutlined } from '@ant-design/icons'
import type { IDockviewPanelProps } from 'dockview-react'

import { api } from '@/api/client'
import { LOGGABLE } from '@/config/servers'
import { useWorkspace } from '@/config/workspace'
import { useSession } from '@/session/session'
import type { PanelParams } from '@/workspace/registry'

interface LogLine {
  at: string
  stream: 'stdout' | 'stderr'
  text: string
}

interface ContainerLogReport {
  service: string
  container: string
  at: string
  truncated: boolean
  lines: LogLine[]
}

const EXAMPLE_LINES: LogLine[] = [
  { at: '2026-12-07T09:11:58.004Z', stream: 'stdout', text: 'INFO worker listo, cola reviews:jobs' },
  { at: '2026-12-07T09:12:01.230Z', stream: 'stderr', text: 'WARNING la cola tardó en contestar' },
]

function clock(at: string): string {
  const date = new Date(at)
  if (Number.isNaN(date.getTime())) return at
  const pad = (value: number, size = 2) => String(value).padStart(size, '0')
  return `${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}.${pad(date.getMilliseconds(), 3)}`
}

function serviceOf(params: PanelParams | undefined): string {
  return params?.panel === 'containerLog' ? params.service : ''
}

function nonceOf(params: PanelParams | undefined): number {
  return params?.panel === 'containerLog' ? params.nonce : 0
}

export function ContainerLogPanel({ params }: IDockviewPanelProps<PanelParams>) {
  const service = serviceOf(params)
  const nonce = nonceOf(params)
  const { isOperador } = useSession()
  const example = useWorkspace().mode === 'example'
  const { message } = App.useApp()
  const body = useRef<HTMLDivElement>(null)
  const [follow, setFollow] = useState(true)
  const [reload, setReload] = useState(0)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [report, setReport] = useState<ContainerLogReport | null>(null)
  const allowed = LOGGABLE.has(service)
  const canRead = isOperador && !example && allowed

  useEffect(() => {
    if (!canRead) return
    let cancelled = false
    setLoading(true)
    setError(null)
    void api
      .get<ContainerLogReport>(`/api/stack/${encodeURIComponent(service)}/logs`)
      .then((next) => {
        if (!cancelled) setReport(next)
      })
      .catch(() => {
        if (!cancelled) setError('No se pudo leer el log.')
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [canRead, service, nonce, reload])

  const lines = example && allowed ? EXAMPLE_LINES : (report?.lines ?? [])
  const last = lines.at(-1)

  useLayoutEffect(() => {
    if (!follow || body.current === null) return
    body.current.scrollTop = body.current.scrollHeight
  }, [follow, last, nonce, reload])

  const copy = async () => {
    const text = lines.map((line) => `${clock(line.at)}  ${line.text}`).join('\n')
    try {
      await navigator.clipboard.writeText(text)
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
        <Typography.Text type="secondary">
          {example ? 'Ejemplo' : (report?.container ?? service)}
        </Typography.Text>
        <Button
          size="small"
          icon={<ReloadOutlined />}
          style={{ marginLeft: 'auto' }}
          loading={loading}
          disabled={!canRead}
          onClick={() => setReload((value) => value + 1)}
        >
          Recargar
        </Button>
        <Button
          size="small"
          icon={<CopyOutlined />}
          disabled={lines.length === 0}
          onClick={() => void copy()}
        >
          Copiar
        </Button>
      </Flex>
      {report?.truncated ? (
        <Alert
          className="stack-log__notice"
          type="warning"
          showIcon
          title="Faltan las primeras líneas"
          description="El volcado se cortó por tamaño. Lo que se ve es el final."
        />
      ) : null}
      {error !== null ? (
        <Alert className="stack-log__notice" type="error" showIcon title={error} />
      ) : null}
      <div
        ref={body}
        className="stack-log__body"
        role="log"
        aria-live="polite"
        aria-label={`Log de ${service}`}
        tabIndex={0}
      >
        {lines.length > 0 ? (
          lines.map((line, index) => (
            <div
              key={`${line.at}-${index}`}
              className={`stack-log__line stack-log__line--${line.stream}`}
              data-kind={line.stream}
            >
              <span className="stack-log__time">{clock(line.at)}</span>
              <span className="stack-log__text">{line.text}</span>
            </div>
          ))
        ) : error !== null ? null : (
          <Typography.Text type="secondary">
            {example && !allowed
              ? 'Este servicio no tiene log desde aquí.'
              : !isOperador
                ? 'El log de un contenedor solo lo ve el rol operador.'
                : !allowed
                  ? 'Este servicio no tiene log desde aquí.'
                  : canRead && (loading || report === null)
                    ? 'Leyendo el log…'
                    : 'El contenedor no ha escrito nada.'}
          </Typography.Text>
        )}
      </div>
    </div>
  )
}
