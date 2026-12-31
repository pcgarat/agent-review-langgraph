import { Alert, Button, Flex, Skeleton, Table, Typography } from 'antd'
import type { DockviewApi, IDockviewPanelProps } from 'dockview-react'

import { HelpTip } from '@/help/HelpTip'
import {
  callsText,
  launchedBy,
  launchText,
  prLink,
  useAnalystList,
  useIsExample,
  type AnalystSession,
} from '@/panels/desk/analyst'
import { AnalystSessionCard, SessionStateTag } from '@/panels/desk/AnalystSessionCard'
import { openAnalystSession } from '@/panels/desk/evalTabs'
import { DailySpend } from '@/panels/desk/ImproveWithClaude'
import { roleLabel } from '@/panels/desk/RoleReport'
import { runWhen } from '@/panels/desk/runLabel'
import type { PanelParams } from '@/workspace/registry'

/** «Analista» (090 AN11): la lista de sesiones o, con `sessionId`, la ficha de una. */
export function AnalystCard({ params, containerApi }: IDockviewPanelProps<PanelParams>) {
  const example = useIsExample()
  const sessionId = params.panel === 'analyst' ? params.sessionId : undefined
  if (example) {
    return (
      <div className="panel-scroll">
        <Typography.Text>El ejemplo no tiene sesiones del analista.</Typography.Text>
      </div>
    )
  }
  if (sessionId !== undefined) {
    return <AnalystSessionCard key={sessionId} sessionId={sessionId} containerApi={containerApi} />
  }
  return <SessionList containerApi={containerApi} />
}

/** Lo que dejó una sesión, en una línea. Lo escribe Claude: se pinta como texto. */
function Outcome({ session }: { session: AnalystSession }) {
  const link = prLink(session.pr_url)
  const text =
    session.state === 'fallida' ? session.error : session.closed ? session.title || session.summary : ''
  if (text === '' && link === null) return <Typography.Text type="secondary">—</Typography.Text>
  return (
    <Flex vertical align="start">
      {text !== '' ? (
        <Typography.Paragraph style={{ margin: 0 }} ellipsis={{ rows: 2 }}>
          {text}
        </Typography.Paragraph>
      ) : null}
      {link !== null ? (
        <a href={link} target="_blank" rel="noopener noreferrer" aria-label={`Ver el PR de ${session.id}`}>
          Ver el PR
        </a>
      ) : null}
    </Flex>
  )
}

function SessionList({ containerApi }: { containerApi: DockviewApi }) {
  const { list, error, reload } = useAnalystList()

  if (list === null) {
    return (
      <div className="panel-scroll">
        {error === null ? (
          <Skeleton active paragraph={{ rows: 4 }} />
        ) : (
          <Alert
            type="error"
            title={error}
            action={
              <Button size="small" onClick={() => void reload()}>
                Reintentar
              </Button>
            }
          />
        )}
      </div>
    )
  }

  return (
    <div className="panel-scroll">
      <Flex vertical gap={12}>
        <Flex wrap gap={8} align="center" justify="space-between">
          <Typography.Title level={5} style={{ margin: 0 }}>
            <HelpTip term="analista">Analista</HelpTip>
          </Typography.Title>
          <Button size="small" onClick={() => void reload()}>
            Recargar
          </Button>
        </Flex>
        <Typography.Text type="secondary">
          Cada sesión es un intento de Claude de mejorar la review a partir de una medición. Para lanzar una, abre una
          medición y pulsa «Mejorar con Claude». {launchText(list.limits)}
        </Typography.Text>
        <div style={{ maxWidth: 420 }}>
          <DailySpend limits={list.limits} />
        </div>
        {error !== null ? <Alert type="warning" title={`${error}. Lo que ves puede no estar al día.`} /> : null}
        <Table<AnalystSession>
          size="small"
          pagination={false}
          rowKey="id"
          scroll={{ x: 'max-content' }}
          dataSource={list.sessions}
          locale={{ emptyText: 'Aún no se ha lanzado ninguna sesión.' }}
          columns={[
            {
              title: <HelpTip term="sesion-del-analista">Sesión</HelpTip>,
              render: (_, row) => (
                <Button
                  type="link"
                  size="small"
                  style={{ padding: 0 }}
                  onClick={() => openAnalystSession(containerApi, row.id)}
                >
                  {row.id}
                </Button>
              ),
            },
            { title: 'Estado', render: (_, row) => <SessionStateTag state={row.state} /> },
            { title: 'Quién', render: (_, row) => launchedBy(row) },
            { title: 'Cuándo', render: (_, row) => runWhen(row.created_at) },
            {
              title: <HelpTip term="paso-a-mejorar">Paso</HelpTip>,
              render: (_, row) => (row.request.node === '' ? 'Lo elige Claude' : roleLabel(row.request.node)),
            },
            {
              title: <HelpTip term="tope-de-llamadas">Gasto</HelpTip>,
              render: (_, row) => callsText(row.usage.calls, row.request.max_calls),
            },
            { title: 'Resultado', width: 320, render: (_, row) => <Outcome session={row} /> },
          ]}
        />
      </Flex>
    </div>
  )
}
