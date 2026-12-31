import { useState } from 'react'
import { Alert, Button, Flex, Popconfirm, Table, Tag, Typography } from 'antd'
import { ControlOutlined } from '@ant-design/icons'
import type { DockviewApi } from 'dockview-react'

import { displayValue } from '@/config/display'
import { hasProposal, planProposal, type Proposal, type ProposalChange } from '@/config/proposal'
import { useWorkspace } from '@/config/workspace'
import { JUDGE_GROUPS, JUDGE_METRICS, judgeVerdictOf } from '@/help/evalTerms'
import { HelpTip } from '@/help/HelpTip'
import { useIsOperador, type AnalystSession, type JudgeGroup } from '@/panels/desk/analyst'
import { roleLabel } from '@/panels/desk/RoleReport'
import { percentText } from '@/panels/desk/runLabel'
import { showSection } from '@/workspace/layout'

interface Row {
  key: string
  group: JudgeGroup
  cases: (typeof JUDGE_GROUPS)[number]
  metric: (typeof JUDGE_METRICS)[number]
}

export function JudgeTag({ code }: { code: string }) {
  const { label, term, color } = judgeVerdictOf(code)
  return (
    <HelpTip term={term}>
      <Tag color={color}>{label}</Tag>
    </HelpTip>
  )
}

/** La medida del juez: sin el cambio y con él, sobre lo publicado, en los casos vistos y en los apartados (090 AN15). */
export function JudgeVerdict({ session, containerApi }: { session: AnalystSession; containerApi: DockviewApi }) {
  const { verdict } = session
  if (!verdict) return null
  const rows: Row[] = JUDGE_GROUPS.flatMap((cases) => {
    const group = verdict[cases.key]
    if (group === null || Object.keys(group.current).length === 0) return []
    return JUDGE_METRICS.map((metric) => ({ key: `${cases.key}-${metric.key}`, group, cases, metric }))
  })
  const value = (metric: Row['metric'], raw: number | null | undefined) =>
    raw == null ? '—' : metric.key === 'trampas' ? raw.toLocaleString('es-ES', { maximumFractionDigits: 1 }) : percentText(raw)

  return (
    <Flex vertical gap={8}>
      <Flex wrap gap={8} align="center">
        <Typography.Text strong>
          <HelpTip term="juez">El juez</HelpTip>
        </Typography.Text>
        <JudgeTag code={verdict.verdict} />
      </Flex>
      {verdict.reason !== '' ? <Typography.Text type="secondary">Motivo: {verdict.reason}.</Typography.Text> : null}
      {rows.length > 0 ? (
        <>
          <Table<Row>
            size="small"
            pagination={false}
            scroll={{ x: 'max-content' }}
            dataSource={rows}
            columns={[
              {
                title: 'Casos',
                onCell: (_, index = 0) => ({ rowSpan: index % JUDGE_METRICS.length === 0 ? JUDGE_METRICS.length : 0 }),
                render: (_, row) => (
                  <Flex vertical align="start" gap={4}>
                    <span>
                      <HelpTip term={row.cases.term}>{row.cases.label}</HelpTip> ({row.group.cases})
                    </span>
                    <JudgeTag code={row.group.verdict} />
                  </Flex>
                ),
              },
              {
                title: 'Qué se mira',
                render: (_, row) => <HelpTip term={row.metric.term}>{row.metric.label}</HelpTip>,
              },
              { title: 'Antes', render: (_, row) => value(row.metric, row.group.current[row.metric.key]) },
              { title: 'Con el cambio', render: (_, row) => value(row.metric, row.group.candidate[row.metric.key]) },
              {
                title: <HelpTip term="margen-de-azar">Margen de azar</HelpTip>,
                render: (_, row) => value(row.metric, row.group.noise[row.metric.key]),
              },
            ]}
          />
          <Typography.Text type="secondary">
            Media de {verdict.passes} vueltas con cada versión
            {verdict.config_revision == null ? '' : `, las dos con la configuración publicada (revisión ${verdict.config_revision})`}. Un
            cambio menor que el margen de azar no cuenta.
          </Typography.Text>
        </>
      ) : null}
      {hasProposal(verdict.proposal) ? (
        <ProposalToDraft
          proposal={verdict.proposal}
          confirmed={verdict.verdict === 'mejora'}
          containerApi={containerApi}
        />
      ) : null}
    </Flex>
  )
}

/** Lleva los ajustes que propone al borrador de Configuración. No publica nada. */
function ProposalToDraft({
  proposal,
  confirmed,
  containerApi,
}: {
  proposal: Proposal
  confirmed: boolean
  containerApi: DockviewApi
}) {
  const workspace = useWorkspace()
  const operador = useIsOperador()
  const [done, setDone] = useState<ProposalChange[] | null>(null)
  const { document, values, rows } = workspace
  if (document === null) {
    return <Typography.Text type="secondary">Sin la configuración no se puede preparar la propuesta.</Typography.Text>
  }
  const plan = planProposal(proposal, values, document, rows)
  const lost = plan.changes.flatMap(({ row, roles, lost: names }) =>
    names.map((name) => (roles.length > 0 ? `${row.label} (${roleLabel(name)})` : row.label)),
  )

  function apply() {
    for (const change of plan.changes) workspace.update(change.name, change.value)
    setDone(plan.changes)
  }

  function reveal(change: ProposalChange) {
    if (showSection(containerApi, change.row.section) === 'pinned') return
    workspace.setQuery('')
    workspace.setSection(change.row.section)
  }

  const [first] = done ?? []
  return (
    <Flex vertical gap={8} align="start">
      <Typography.Text strong>
        <HelpTip term="propuesta-de-configuracion">Ajustes que propone</HelpTip>
      </Typography.Text>
      {plan.changes.length > 0 ? (
        <ul style={{ margin: 0, paddingInlineStart: 20 }}>
          {plan.changes.map(({ name, row, value, roles }) => (
            <li key={name}>
              {row.label}
              {roles.length > 0 ? `: ${roles.map(roleLabel).join(', ')}` : ''}
              {row.kind === 'document' ? '' : `: ${displayValue(row, values[name])} → ${displayValue(row, value)}`}
            </li>
          ))}
        </ul>
      ) : (
        <Typography.Text type="secondary">
          {plan.skipped.length > 0 ? 'No hay nada que se pueda llevar.' : 'El borrador de Configuración ya los tiene.'}
        </Typography.Text>
      )}
      {plan.skipped.length > 0 ? (
        <Alert
          type="warning"
          showIcon
          title={`No se puede llevar: ${plan.skipped.join(', ')}`}
          description="Ese ajuste ya no existe, o su texto está a medio escribir en Configuración."
        />
      ) : null}
      {done !== null ? (
        <Alert
          type="success"
          showIcon
          title="Está en el borrador. Aún no se ha publicado."
          description="Revísalo en Configuración y publícalo si te convence."
          action={
            first === undefined ? undefined : (
              <Button size="small" onClick={() => reveal(first)}>
                Ver en Configuración
              </Button>
            )
          }
        />
      ) : (
        <>
          {!confirmed && plan.changes.length > 0 ? (
            <Typography.Text type="warning">El juez no confirma que estos ajustes mejoren.</Typography.Text>
          ) : null}
          {lost.length > 0 ? (
            <Alert
              type="warning"
              showIcon
              title="Tienes cambios sin publicar en estos ajustes"
              description={`Al llevar la propuesta se pierde lo que escribiste en: ${lost.join(', ')}.`}
            />
          ) : null}
          <Popconfirm
            title="¿Cambiar lo que tienes sin publicar?"
            description="Lo que escribiste en esos ajustes no se puede recuperar."
            okText="Cambiarlo"
            cancelText="No, dejarlo"
            disabled={!operador || lost.length === 0}
            onConfirm={apply}
          >
            <Button
              icon={<ControlOutlined />}
              disabled={!operador || plan.changes.length === 0}
              onClick={lost.length === 0 ? apply : undefined}
            >
              Llevar al borrador
            </Button>
          </Popconfirm>
          {!operador ? (
            <Typography.Text type="secondary">Solo el rol operador puede llevarlos.</Typography.Text>
          ) : null}
        </>
      )}
    </Flex>
  )
}
