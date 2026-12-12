import { useEffect, useState } from 'react'
import { Alert, Button, Skeleton, Table, Typography } from 'antd'
import type { IDockviewPanelProps } from 'dockview-react'

import { api } from '@/api/client'
import { openMainReview } from '@/panels/desk/reviewTabs'
import type { PanelParams } from '@/workspace/registry'

interface CellRow {
  case: string
  config: string
  review_key: string
  invalid: string
  verdict: string
  path: string
  report: { metrics?: { recall?: number | null } } | null
  gates: { code: string; detail: string }[]
  attribution: { id: string; cause: string; detail: string }[]
}

interface RunDetail {
  id: string
  conclusion: string
  codigo: string
  commit: string
  cells: CellRow[]
}

export function EvalCard({ params, containerApi }: IDockviewPanelProps<PanelParams>) {
  const runId = params.panel === 'eval' ? params.runId : ''
  const [run, setRun] = useState<RunDetail | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (runId === '') return
    let live = true
    api
      .get<RunDetail>(`/api/eval-runs/${encodeURIComponent(runId)}`)
      .then((body) => {
        if (live) {
          setRun(body)
          setError(null)
        }
      })
      .catch((caught: unknown) => {
        if (live) setError(caught instanceof Error ? caught.message : 'No se pudo leer la corrida')
      })
    return () => {
      live = false
    }
  }, [runId])

  if (runId === '') {
    return (
      <div className="panel-scroll">
        <Typography.Text>Elige una corrida</Typography.Text>
      </div>
    )
  }
  if (error) {
    return (
      <div className="panel-scroll">
        <Alert type="error" message={error} />
      </div>
    )
  }
  if (run === null) {
    return (
      <div className="panel-scroll">
        <Skeleton active />
      </div>
    )
  }
  return (
    <div className="panel-scroll">
      <Typography.Title level={5}>
        {run.conclusion || 'abierta'}
      </Typography.Title>
      <Typography.Paragraph type="secondary">
        {run.commit ? run.commit.slice(0, 12) : 'sin commit'} · {run.codigo.slice(0, 18)}
      </Typography.Paragraph>
      <Table<CellRow>
        size="small"
        pagination={false}
        rowKey={(row) => `${row.case}:${row.config}`}
        dataSource={run.cells}
        columns={[
          { title: 'Caso', dataIndex: 'case' },
          { title: 'Configuración', dataIndex: 'config' },
          {
            title: 'Recall',
            render: (_, row) => (row.invalid ? 'inválida' : String(row.report?.metrics?.recall ?? '')),
          },
          { title: 'Veredicto', dataIndex: 'verdict' },
          {
            title: 'Compuertas',
            render: (_, row) => row.gates.map((gate) => gate.code).join(', '),
          },
          {
            title: 'Causas',
            render: (_, row) =>
              row.attribution
                .filter((item) => item.cause !== 'acierto')
                .map((item) => `${item.id}: ${item.cause}`)
                .join(', '),
          },
          {
            title: 'Ficha',
            render: (_, row) =>
              row.review_key ? (
                <Button type="link" onClick={() => openMainReview(containerApi, row.review_key)}>
                  Abrir
                </Button>
              ) : null,
          },
        ]}
      />
    </div>
  )
}
