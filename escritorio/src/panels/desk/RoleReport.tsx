import { useState } from 'react'
import { Flex, Segmented, Table, Tag, Typography } from 'antd'

import { MOMENTS, momentOf, sampleOf } from '@/help/evalTerms'
import { HelpTip } from '@/help/HelpTip'
import { NODE_LABELS, PERSONA_LABELS } from '@/graph/maps'
import { percentText } from '@/panels/desk/runLabel'

type Moment = (typeof MOMENTS)[number]

interface MomentTotals {
  findings: number
  tp: number
  fp: number
  fp_labeled: number
  /** Lo que repite de sí mismo. Una medición anterior a la 092 no lo trae. */
  repeated?: number | null
  recall: number | null
  precision: number | null
}

/** Lo de un rol sumando los casos de la medición (`eval_runs.aggregate_by_role`). */
export interface RoleTotals {
  labels: number
  calls: number
  tokens: number
  cases: number
  sample: string
  merged?: MomentTotals
  policy?: MomentTotals
  published?: MomentTotals
}

interface RoleRow extends RoleTotals {
  role: string
}

/** Los roles que no son personas: el verificador, el agrupador y el orquestador entran por su coste. */
const OTHER_ROLES: Readonly<Record<string, string>> = {
  verifier: NODE_LABELS.verify ?? 'Verificación',
  orchestrator: 'Orquestador',
  grouper: 'Agrupador',
  seams: NODE_LABELS.seams ?? 'Costuras',
}

/** Solo claves propias: el nodo de una sesión del analista lo escribe Claude (`constructor`…). */
export function roleLabel(role: string): string {
  if (Object.hasOwn(PERSONA_LABELS, role)) return PERSONA_LABELS[role] ?? role
  if (Object.hasOwn(OTHER_ROLES, role)) return OTHER_ROLES[role] ?? role
  return role
}

const tokens = (value: number) => value.toLocaleString('es-ES')

/**
 * Encontrados, precisión, trampas, repetidos y coste por revisor (088 AF8, 092), en el momento
 * que se elija. Un revisor sin fallos anotados no tiene número: solo trampas y coste.
 * Entero o por grupos y un lanzamiento solo traen «Antes de filtrar»: los otros puntos
 * salen «—».
 */
export function RoleReport({ byRole }: { byRole: Record<string, RoleTotals> }) {
  const [moment, setMoment] = useState<Moment>('merged')
  const rows: RoleRow[] = Object.entries(byRole).map(([role, totals]) => ({ role, ...totals }))
  if (rows.length === 0) return null
  const calls = rows.reduce((sum, row) => sum + row.calls, 0)
  const spent = rows.reduce((sum, row) => sum + row.tokens, 0)
  return (
    <Flex vertical gap={8}>
      <Flex wrap gap={8} align="center">
        <Typography.Title level={5} style={{ margin: 0 }}>
          <HelpTip term="por-revisor">Por revisor</HelpTip>
        </Typography.Title>
        <Segmented<Moment>
          value={moment}
          onChange={setMoment}
          options={MOMENTS.map((value) => ({
            value,
            label: (
              <HelpTip term={momentOf(value).term} focusable={false}>
                {momentOf(value).label}
              </HelpTip>
            ),
          }))}
        />
        <Typography.Text type="secondary">
          {calls} llamadas · {tokens(spent)} tokens
        </Typography.Text>
      </Flex>
      <Table<RoleRow>
        size="small"
        pagination={false}
        rowKey="role"
        dataSource={rows}
        columns={[
          { title: <HelpTip term="revisor">Revisor</HelpTip>, render: (_, row) => roleLabel(row.role) },
          { title: <HelpTip term="fallos-que-le-tocan">Fallos que le tocan</HelpTip>, dataIndex: 'labels' },
          {
            title: <HelpTip term="fiabilidad">Fiabilidad</HelpTip>,
            render: (_, row) => {
              const sample = sampleOf(row.sample)
              return (
                <HelpTip term={sample.term}>
                  <Tag color={sample.color}>{sample.label}</Tag>
                </HelpTip>
              )
            },
          },
          {
            title: <HelpTip term="encontrados-por-revisor">Encontrados</HelpTip>,
            render: (_, row) => percentText(row[moment]?.recall),
          },
          {
            title: <HelpTip term="precision">Precisión</HelpTip>,
            render: (_, row) => percentText(row[moment]?.precision),
          },
          {
            title: <HelpTip term="trampas-por-revisor">Trampas</HelpTip>,
            render: (_, row) => row[moment]?.fp_labeled ?? '—',
          },
          {
            title: <HelpTip term="repetidos-por-revisor">Repetidos</HelpTip>,
            render: (_, row) => row[moment]?.repeated ?? '—',
          },
          {
            title: <HelpTip term="hallazgo">Hallazgos</HelpTip>,
            render: (_, row) => row[moment]?.findings ?? '—',
          },
          { title: <HelpTip term="llamadas">Llamadas</HelpTip>, dataIndex: 'calls' },
          { title: <HelpTip term="tokens">Tokens</HelpTip>, render: (_, row) => tokens(row.tokens) },
        ]}
      />
    </Flex>
  )
}
