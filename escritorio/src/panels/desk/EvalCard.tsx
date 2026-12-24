import { useEffect, useState } from 'react'
import { Alert, Button, Flex, Select, Skeleton, Table, Tag, Tooltip, Typography } from 'antd'
import type { IDockviewPanelProps } from 'dockview-react'

import { api } from '@/api/client'
import { openCandidate } from '@/panels/desk/evalTabs'
import { failureText } from '@/panels/desk/goldset'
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
  mode?: string
  origin?: string
  command?: string
  config_document?: { recording?: string; recorded_to?: string; tools?: boolean; verifier?: boolean }
  cells: CellRow[]
}

interface RunRow {
  id: string
  created_at: string | null
  conclusion: string
  command: string
  mode: string
}

interface CompareRow {
  case: string
  config: string
  recall: number | null
  baseline_recall: number | null
  verdict: string
  reason: string
}

const CONCLUSION_COLOR: Record<string, string> = {
  base: 'success',
  mejora: 'success',
  empeora: 'error',
  compuertas: 'warning',
  invalida: 'error',
  'no concluyente': 'default',
  muestra: 'processing',
}

const VERDICT_COLOR: Record<string, string> = {
  mejora: 'success',
  empeora: 'error',
  'no concluyente': 'default',
  base: 'blue',
}

/** Lo que `STRICT=1` diría con su código de salida, dicho con palabras. */
export function strictVerdict(cells: CellRow[]): { ok: boolean; text: string } {
  // Un caso sin grabación enseña el oráculo y no falla la guardia, como en la consola.
  const hit = cells.filter(
    (cell) => (cell.invalid !== '' && !cell.invalid.startsWith('sin grabación')) || cell.gates.length > 0,
  )
  if (hit.length === 0) return { ok: true, text: 'Ninguna compuerta salta: la guardia estricta pasa.' }
  const names = hit.map((cell) => cell.case).join(', ')
  return { ok: false, text: `Salta alguna compuerta en ${names}: la guardia estricta fallaría.` }
}

function recallText(value: number | null | undefined): string {
  return value === null || value === undefined ? '—' : String(value)
}

function CompareWith({ runId }: { runId: string }) {
  const [runs, setRuns] = useState<RunRow[] | null>(null)
  const [other, setOther] = useState<string | null>(null)
  const [rows, setRows] = useState<CompareRow[] | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let live = true
    api
      .get<{ runs?: RunRow[] }>('/api/eval-runs')
      .then((body) => {
        if (live) setRuns((body.runs ?? []).filter((run) => run.id !== runId))
      })
      .catch((caught: unknown) => {
        if (live) setError(failureText(caught, 'No se pudieron leer las corridas'))
      })
    return () => {
      live = false
    }
  }, [runId])

  async function compare(target: string) {
    setOther(target)
    setRows(null)
    try {
      const body = await api.get<{ cells: CompareRow[] }>(
        `/api/eval-runs/${encodeURIComponent(runId)}/compare/${encodeURIComponent(target)}`,
      )
      setRows(body.cells)
      setError(null)
    } catch (caught) {
      setError(failureText(caught, 'No se pudo comparar'))
    }
  }

  return (
    <Flex vertical gap={8}>
      <Typography.Text strong>Comparar con…</Typography.Text>
      <Select
        aria-label="Corrida con la que comparar"
        placeholder="Elige otra corrida"
        value={other}
        loading={runs === null && error === null}
        onChange={(value: string) => void compare(value)}
        style={{ maxWidth: 520 }}
        options={(runs ?? []).map((run) => ({
          value: run.id,
          label: `${run.id} · ${run.conclusion || run.command} · ${run.mode} · ${(run.created_at ?? '').slice(0, 16).replace('T', ' ')}`,
        }))}
      />
      {error ? <Alert type="error" title={error} /> : null}
      {rows !== null ? (
        <Table<CompareRow>
          size="small"
          pagination={false}
          rowKey={(row) => `${row.case}:${row.config}`}
          dataSource={rows}
          columns={[
            { title: 'Caso', dataIndex: 'case' },
            { title: 'Configuración', dataIndex: 'config' },
            { title: 'Recall', render: (_, row) => recallText(row.recall) },
            { title: 'Recall de la otra', render: (_, row) => recallText(row.baseline_recall) },
            {
              title: 'Veredicto',
              render: (_, row) =>
                row.verdict ? (
                  <Tag color={VERDICT_COLOR[row.verdict] ?? 'default'}>{row.verdict}</Tag>
                ) : (
                  <Typography.Text type="secondary">{row.reason}</Typography.Text>
                ),
            },
          ]}
        />
      ) : null}
    </Flex>
  )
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
        <Alert type="error" title={error} />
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
  const recording = run.config_document?.recording ?? ''
  const candidate = recording.startsWith('candidata:') ? recording.slice('candidata:'.length) : ''
  const strict = run.command === 'launch' ? null : strictVerdict(run.cells)
  return (
    <div className="panel-scroll">
      <Flex vertical gap={12}>
        <Flex wrap gap={8} align="center">
          <Typography.Title level={5} style={{ margin: 0 }}>
            {run.id}
          </Typography.Title>
          <Tag color={CONCLUSION_COLOR[run.conclusion] ?? 'default'}>{run.conclusion || 'abierta'}</Tag>
          {run.mode ? <Tag>{run.mode}</Tag> : null}
          {run.origin ? <Tag>{run.origin}</Tag> : null}
          {run.config_document?.tools ? <Tag>herramientas</Tag> : null}
          {run.config_document?.verifier ? <Tag>verificador</Tag> : null}
          {candidate ? (
            <Tag color="warning" style={{ cursor: 'pointer' }} onClick={() => openCandidate(containerApi, candidate)}>
              con la candidata {candidate}
            </Tag>
          ) : null}
        </Flex>
        <Typography.Text type="secondary">
          {run.commit ? run.commit.slice(0, 12) : 'sin commit'} · {run.codigo.slice(0, 18)}
        </Typography.Text>
        {candidate ? (
          <Alert
            type="warning"
            title="Medida con una grabación candidata: no es la base de la guardia."
          />
        ) : null}
        {strict ? <Alert type={strict.ok ? 'success' : 'warning'} title={strict.text} /> : null}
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
            {
              title: 'Veredicto',
              render: (_, row) =>
                row.verdict ? <Tag color={VERDICT_COLOR[row.verdict] ?? 'default'}>{row.verdict}</Tag> : null,
            },
            {
              title: 'Compuertas',
              render: (_, row) => (
                <Flex wrap gap={4}>
                  {row.invalid ? (
                    <Tooltip title={row.invalid}>
                      <Tag color="error">invalida</Tag>
                    </Tooltip>
                  ) : null}
                  {row.gates.map((gate) => (
                    <Tooltip key={`${gate.code}:${gate.detail}`} title={gate.detail}>
                      <Tag color="warning">{gate.code}</Tag>
                    </Tooltip>
                  ))}
                </Flex>
              ),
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
        <CompareWith runId={run.id} />
      </Flex>
    </div>
  )
}
