import { useCallback, useEffect, useState } from 'react'
import { Alert, App, Button, Flex, Skeleton, Tag, Typography } from 'antd'
import type { DockviewApi } from 'dockview-react'

import { api } from '@/api/client'
import {
  EXAMPLE_REPORT,
  LOGGABLE,
  RESTARTABLE,
  serverRows,
  type ServerRow,
  type ServerTone,
  type StackReport,
} from '@/config/servers'
import { useWorkspace } from '@/config/workspace'
import { useSession } from '@/session/session'
import { openContainerLog } from '@/workspace/containerLog'

const POLL_MS = 15_000

function canReadLogs(
  name: string,
  options: { example: boolean; isOperador: boolean; report: StackReport | null },
): boolean {
  if (!options.isOperador || !LOGGABLE.has(name)) return false
  if (options.example) return true
  return (
    options.report?.available === true && options.report.services.some((item) => item.name === name)
  )
}

function canRestart(
  name: string,
  options: { example: boolean; isOperador: boolean; report: StackReport | null },
): boolean {
  if (!options.isOperador || !RESTARTABLE.has(name)) return false
  if (options.example) return true
  return (
    options.report?.available === true && options.report.services.some((item) => item.name === name)
  )
}

const TONE: Record<ServerTone, string> = {
  ok: 'success',
  warn: 'warning',
  bad: 'error',
  muted: 'default',
}

export function ServersSection({
  dockview,
  referencePanel,
}: {
  dockview?: DockviewApi
  referencePanel?: string
}) {
  const example = useWorkspace().mode === 'example'
  const { isOperador } = useSession()
  const { message, modal } = App.useApp()
  const [report, setReport] = useState<StackReport | null>(example ? EXAMPLE_REPORT : null)
  const [loading, setLoading] = useState(!example)
  const [refreshing, setRefreshing] = useState(false)
  const [busy, setBusy] = useState<string | null>(null)

  const load = useCallback(
    async (manual: boolean) => {
      if (example) return
      if (manual) setRefreshing(true)
      try {
        setReport(await api.get<StackReport>('/api/stack'))
      } catch {
        setReport({ available: false, services: [] })
      } finally {
        setLoading(false)
        setRefreshing(false)
      }
    },
    [example],
  )

  const restart = useCallback(
    (row: ServerRow) => {
      modal.confirm({
        title: `Reiniciar ${row.title}`,
        content: 'Se para y vuelve a arrancar. Lo que tenga a medias espera a que vuelva.',
        okText: 'Reiniciar',
        cancelText: 'Cancelar',
        onOk: async () => {
          if (example) {
            message.info('En el ejemplo no se reinicia.')
            return
          }
          setBusy(row.name)
          try {
            await api.post(`/api/stack/${encodeURIComponent(row.name)}/restart`, {})
            message.success(`${row.title} se está reiniciando.`)
            await load(true)
          } catch {
            message.error(`No se pudo reiniciar ${row.title}.`)
          } finally {
            setBusy(null)
          }
        },
      })
    },
    [example, load, message, modal],
  )

  useEffect(() => {
    if (example) return
    void load(false)
    const timer = window.setInterval(() => void load(false), POLL_MS)
    return () => window.clearInterval(timer)
  }, [example, load])

  if (loading) {
    return <Skeleton active title paragraph={{ rows: 6 }} />
  }

  const rows = serverRows(report)
  const unread = report !== null && !report.available

  return (
    <div className="servers">
      <Flex className="servers__bar" align="center" gap={8} wrap>
        <Typography.Text type="secondary">
          {example
            ? 'Ejemplo: estos estados no salen de Docker.'
            : unread
              ? 'No se pudo leer Docker.'
              : 'Se actualiza solo.'}
        </Typography.Text>
        {example ? null : (
          <Button onClick={() => void load(true)} loading={refreshing} style={{ marginInlineStart: 'auto' }}>
            Actualizar
          </Button>
        )}
      </Flex>
      {unread ? (
        <Alert
          type="warning"
          showIcon
          style={{ margin: '8px 0' }}
          title="Sin lectura del estado"
          description="Los textos de cada contenedor siguen siendo los de esta versión."
        />
      ) : null}
      {rows.map((row) => (
        <article
          key={row.name}
          className="setting-row"
          data-testid={`server-${row.name}`}
          aria-labelledby={`server-${row.name}-label`}
        >
          <div className="setting-row__name">
            <span id={`server-${row.name}-label`} className="setting-row__label">
              {row.title}
            </span>
            <Typography.Text className="setting-row__key" code>
              {row.name}
            </Typography.Text>
          </div>
          <div className="setting-row__control">
            <Flex align="center" gap={8} wrap>
              <Tag color={TONE[row.tone]}>{row.status}</Tag>
              {canReadLogs(row.name, { example, isOperador, report }) ? (
                <Button
                  size="small"
                  aria-label={`Logs de ${row.title}`}
                  onClick={() => {
                    if (dockview !== undefined && referencePanel !== undefined) {
                      openContainerLog(dockview, row.name, referencePanel)
                    }
                  }}
                >
                  Logs
                </Button>
              ) : null}
              {canRestart(row.name, { example, isOperador, report }) ? (
                <Button
                  size="small"
                  aria-label={`Reiniciar ${row.title}`}
                  loading={busy === row.name}
                  disabled={busy !== null && busy !== row.name}
                  onClick={() => restart(row)}
                >
                  Reiniciar
                </Button>
              ) : null}
            </Flex>
          </div>
          <p className="setting-row__help" id={`server-${row.name}-help`}>
            {row.help}
          </p>
        </article>
      ))}
    </div>
  )
}
