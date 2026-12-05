import { useCallback, useEffect, useState } from 'react'
import { Alert, Button, Flex, Skeleton, Tag, Typography } from 'antd'

import { api } from '@/api/client'
import {
  EXAMPLE_REPORT,
  serverRows,
  type ServerTone,
  type StackReport,
} from '@/config/servers'
import { useWorkspace } from '@/config/workspace'

const POLL_MS = 15_000

const TONE: Record<ServerTone, string> = {
  ok: 'success',
  warn: 'warning',
  bad: 'error',
  muted: 'default',
}

export function ServersSection() {
  const example = useWorkspace().mode === 'example'
  const [report, setReport] = useState<StackReport | null>(example ? EXAMPLE_REPORT : null)
  const [loading, setLoading] = useState(!example)
  const [refreshing, setRefreshing] = useState(false)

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
            <Tag color={TONE[row.tone]}>{row.status}</Tag>
          </div>
          <p className="setting-row__help" id={`server-${row.name}-help`}>
            {row.help}
          </p>
        </article>
      ))}
    </div>
  )
}
