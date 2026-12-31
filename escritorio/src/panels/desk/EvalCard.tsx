import { useEffect, useState } from 'react'
import { Alert, Button, Flex, Select, Skeleton, Table, Tag, Typography } from 'antd'
import type { IDockviewPanelProps } from 'dockview-react'

import { api } from '@/api/client'
import { causeOf, conclusionOf, configOf, difficultyOf, gateOf, originOf, runModeOf, verdictOf } from '@/help/evalTerms'
import { HelpTip } from '@/help/HelpTip'
import { openCandidate } from '@/panels/desk/evalTabs'
import { failureText } from '@/panels/desk/goldset'
import { ImproveWithClaude } from '@/panels/desk/ImproveWithClaude'
import { openMainReview } from '@/panels/desk/reviewTabs'
import { RoleReport, type RoleTotals } from '@/panels/desk/RoleReport'
import { foundText, percentText, runTabTitle, runTitle, runWhen, type RunSummary } from '@/panels/desk/runLabel'
import type { PanelParams } from '@/workspace/registry'

interface CellRow {
  case: string
  config: string
  review_key: string
  invalid: string
  verdict: string
  /** Por qué el veredicto no compara (092 D6). No viene de un `web` anterior. */
  reason?: string
  path: string
  report: { metrics?: { recall?: number | null }; counts?: { tp?: number; fn?: number; repeated?: number } } | null
  gates: { code: string; detail: string }[]
  attribution: { id: string; cause: string; detail: string }[]
}

interface RunDetail {
  id: string
  conclusion: string
  codigo: string
  commit: string
  created_at?: string | null
  cases?: string[]
  mode?: string
  origin?: string
  command?: string
  config_document?: { name?: string; recording?: string; recorded_to?: string; tools?: boolean; verifier?: boolean }
  cells: CellRow[]
  /** Lo de cada rol sumando los casos medidos (088 AF8). Vacío en una medición anterior. */
  by_role?: Record<string, RoleTotals>
}

type RunRow = RunSummary

interface CompareRow {
  case: string
  config: string
  recall: number | null
  baseline_recall: number | null
  verdict: string
  reason: string
}

/**
 * Un caso que aún no tiene grabación: no es un fallo, es un caso por grabar.
 * La misma regla que `eval_runs.conclude()`, y vale para las mediciones viejas
 * porque el motivo guardado siempre empezó así (085 D1).
 */
export function isUnrecorded(cell: Pick<CellRow, 'invalid'>): boolean {
  return cell.invalid.startsWith('sin grabación')
}

/**
 * El detalle de un motivo, con nombre. El de «No podía verlo» es la
 * dificultad; el de un nodo (088 AF9) es `nodo: hallazgo`, y se enseña el hallazgo.
 */
export function causeDetail(cause: string, detail: string): string {
  if (cause === 'invisible') return difficultyOf(detail).label
  if (cause === 'verificador' || cause === 'politica' || cause === 'cupo') {
    const finding = detail.split(': ').slice(1).join(': ')
    return finding ? `hallazgo ${finding}` : ''
  }
  return detail
}

/** Lo que `STRICT=1` diría con su código de salida, dicho con palabras. */
export function strictVerdict(cells: CellRow[]): { ok: boolean; text: string } {
  // Un caso sin grabación enseña sus anotaciones y no tumba la prueba, como en la consola.
  const hit = cells.filter((cell) => (cell.invalid !== '' && !isUnrecorded(cell)) || cell.gates.length > 0)
  if (hit.length === 0) return { ok: true, text: 'Sin errores graves: la prueba de regresión pasaría.' }
  const names = hit.map((cell) => cell.case).join(', ')
  return { ok: false, text: `Hay errores graves en ${names}: la prueba de regresión no pasaría.` }
}

function VerdictTag({ code }: { code: string }) {
  const verdict = verdictOf(code)
  return (
    <HelpTip term={verdict.term}>
      <Tag color={verdict.color}>{verdict.label}</Tag>
    </HelpTip>
  )
}

/**
 * El veredicto y, si lo hay, su motivo. Con veredicto también puede haberlo: dos
 * criterios de cuenta distintos no se comparan (092 D6).
 */
function VerdictWithReason({ verdict, reason }: { verdict: string; reason?: string }) {
  return (
    <Flex wrap gap={4} align="center">
      {verdict ? <VerdictTag code={verdict} /> : null}
      {reason ? <Typography.Text type="secondary">{reason}</Typography.Text> : null}
    </Flex>
  )
}

function ConfigName({ code }: { code: string }) {
  const config = configOf(code)
  return <HelpTip term={config.term}>{config.label}</HelpTip>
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
        if (live) setError(failureText(caught, 'No se pudieron leer las mediciones'))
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
      <Typography.Text strong>
        <HelpTip term="comparar-con">Comparar con…</HelpTip>
      </Typography.Text>
      <Select
        aria-label="Medición con la que comparar"
        placeholder="Elige otra medición"
        value={other}
        loading={runs === null && error === null}
        onChange={(value: string) => void compare(value)}
        style={{ maxWidth: 520 }}
        options={(runs ?? []).map((run) => ({
          value: run.id,
          label: `${runTitle(run)} · ${conclusionOf(run.conclusion).label} · ${runWhen(run.created_at)}`,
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
            { title: <HelpTip term="caso">Caso</HelpTip>, dataIndex: 'case' },
            {
              title: <HelpTip term="que-se-midio">Qué se midió</HelpTip>,
              render: (_, row) => <ConfigName code={row.config} />,
            },
            { title: <HelpTip term="encontrados-en-esta">Encontrados en esta</HelpTip>, render: (_, row) => percentText(row.recall) },
            {
              title: <HelpTip term="encontrados-en-la-otra">Encontrados en la otra</HelpTip>,
              render: (_, row) => percentText(row.baseline_recall),
            },
            {
              title: <HelpTip term="veredicto">Veredicto</HelpTip>,
              render: (_, row) => <VerdictWithReason verdict={row.verdict} reason={row.reason} />,
            },
          ]}
        />
      ) : null}
    </Flex>
  )
}

export function EvalCard({ params, api: panel, containerApi }: IDockviewPanelProps<PanelParams>) {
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
        if (live) setError(caught instanceof Error ? caught.message : 'No se pudo leer la medición')
      })
    return () => {
      live = false
    }
  }, [runId])

  // La pestaña lleva el nombre de la medición, venga de donde venga (086 D11).
  const tabTitle =
    run === null
      ? ''
      : runTabTitle({
          id: run.id,
          created_at: run.created_at ?? null,
          mode: run.mode ?? '',
          command: run.command ?? '',
          conclusion: run.conclusion,
          cases: run.cases,
        })
  useEffect(() => {
    if (tabTitle !== '') panel?.setTitle?.(tabTitle)
  }, [panel, tabTitle])

  if (runId === '') {
    return (
      <div className="panel-scroll">
        <Typography.Text>Elige una medición</Typography.Text>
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
  const result = conclusionOf(run.conclusion)
  const mode = run.mode ? runModeOf(run.mode) : null
  const origin = run.origin ? originOf(run.origin) : null
  // Qué se midió (088 AF39): el grafo de producción, un revisor (`fabrica`) o la comparativa.
  const measured = run.config_document?.name ? configOf(run.config_document.name) : null
  const summary: RunSummary = {
    id: run.id,
    created_at: run.created_at ?? null,
    mode: run.mode ?? '',
    command: run.command ?? '',
    conclusion: run.conclusion,
    cases: run.cases,
  }
  return (
    <div className="panel-scroll">
      <Flex vertical gap={12}>
        <Flex wrap gap={8} align="center">
          <Typography.Title level={5} style={{ margin: 0 }}>
            {runTitle(summary)}
          </Typography.Title>
          <HelpTip term={result.term}>
            <Tag color={result.color}>{result.label}</Tag>
          </HelpTip>
          {mode ? (
            <HelpTip term={mode.term}>
              <Tag>{mode.label}</Tag>
            </HelpTip>
          ) : null}
          {origin ? (
            <HelpTip term={origin.term}>
              <Tag>{origin.label}</Tag>
            </HelpTip>
          ) : null}
          {measured ? (
            <HelpTip term={measured.term}>
              <Tag>{measured.label}</Tag>
            </HelpTip>
          ) : null}
          {run.config_document?.tools ? (
            <HelpTip term="leer-otros-ficheros">
              <Tag>lee otros ficheros</Tag>
            </HelpTip>
          ) : null}
          {run.config_document?.verifier ? (
            <HelpTip term="verificador">
              <Tag>verificador</Tag>
            </HelpTip>
          ) : null}
          {candidate ? (
            <HelpTip term="medida-con-provisional" focusable={false}>
              <Tag color="warning" style={{ cursor: 'pointer' }} onClick={() => openCandidate(containerApi, candidate)}>
                con la provisional {candidate}
              </Tag>
            </HelpTip>
          ) : null}
        </Flex>
        <Typography.Text type="secondary">
          {run.created_at ? `${runWhen(run.created_at)} · ` : ''}
          <HelpTip term="identificador">{run.id}</HelpTip>
          {' · '}
          <HelpTip term="commit">{run.commit ? run.commit.slice(0, 12) : 'sin commit'}</HelpTip>
          {' · '}
          <HelpTip term="version-del-codigo">{run.codigo.slice(0, 18)}</HelpTip>
        </Typography.Text>
        {candidate ? (
          <Alert
            type="warning"
            title="Medida con una grabación provisional: sirve para decidir si la haces oficial, no como referencia."
          />
        ) : null}
        {strict ? (
          <Alert
            type={strict.ok ? 'success' : 'warning'}
            title={<HelpTip term="prueba-de-regresion">{strict.text}</HelpTip>}
          />
        ) : null}
        {run.conclusion !== '' ? (
          <ImproveWithClaude runId={run.id} cases={run.cells.map((cell) => cell.case)} containerApi={containerApi} />
        ) : null}
        <Table<CellRow>
          size="small"
          pagination={false}
          rowKey={(row) => `${row.case}:${row.config}`}
          dataSource={run.cells}
          columns={[
            { title: <HelpTip term="caso">Caso</HelpTip>, dataIndex: 'case' },
            {
              title: <HelpTip term="que-se-midio">Qué se midió</HelpTip>,
              render: (_, row) => <ConfigName code={row.config} />,
            },
            {
              title: <HelpTip term="fallos-encontrados">Fallos encontrados</HelpTip>,
              render: (_, row) =>
                isUnrecorded(row) ? (
                  <HelpTip term="sin-grabacion" extra={row.invalid}>
                    <Typography.Text type="secondary">sin grabación</Typography.Text>
                  </HelpTip>
                ) : row.invalid ? (
                  <HelpTip term="caso-no-se-pudo-medir" extra={row.invalid}>sin nota</HelpTip>
                ) : (
                  foundText(row.report)
                ),
            },
            {
              title: <HelpTip term="repetidos">Repetidos</HelpTip>,
              // Una medición anterior a la 092 no los contaba: «—», no 0.
              render: (_, row) => row.report?.counts?.repeated ?? '—',
            },
            {
              title: <HelpTip term="veredicto">Veredicto</HelpTip>,
              render: (_, row) => <VerdictWithReason verdict={row.verdict} reason={row.reason} />,
            },
            {
              title: <HelpTip term="error-grave">Errores graves</HelpTip>,
              render: (_, row) => (
                <Flex wrap gap={4}>
                  {isUnrecorded(row) ? (
                    <HelpTip term="sin-grabacion" extra={row.invalid}>
                      <Tag>sin grabación</Tag>
                    </HelpTip>
                  ) : row.invalid ? (
                    <HelpTip term={gateOf('invalida').term} extra={row.invalid}>
                      <Tag color="error">{gateOf('invalida').label}</Tag>
                    </HelpTip>
                  ) : null}
                  {[...new Set(row.gates.map((gate) => gate.code))].map((code) => {
                    // Una etiqueta por clase de error: el detalle de cada uno va en el tooltip.
                    const control = gateOf(code)
                    const details = row.gates.filter((gate) => gate.code === code && gate.detail)
                    return (
                      <HelpTip
                        key={code}
                        term={control.term}
                        extra={details.map((gate) => gate.detail).join(' · ') || undefined}
                      >
                        <Tag color="warning">{control.label}</Tag>
                      </HelpTip>
                    )
                  })}
                </Flex>
              ),
            },
            {
              title: <HelpTip term="motivo">Qué falló y por qué</HelpTip>,
              render: (_, row) => (
                <Flex wrap gap={4} component="span">
                  {row.attribution
                    .filter((item) => item.cause !== 'acierto')
                    .map((item, index, all) => {
                      const cause = causeOf(item.cause)
                      const detail = causeDetail(item.cause, item.detail)
                      return (
                        <span key={`${item.id}:${item.cause}`}>
                          {item.id}:{' '}
                          <HelpTip term={cause.term} extra={detail || undefined}>
                            {cause.label}
                          </HelpTip>
                          {index < all.length - 1 ? ',' : ''}
                        </span>
                      )
                    })}
                </Flex>
              ),
            },
            {
              title: <HelpTip term="ficha">Ficha</HelpTip>,
              render: (_, row) =>
                row.review_key ? (
                  <Button type="link" onClick={() => openMainReview(containerApi, row.review_key)}>
                    Abrir
                  </Button>
                ) : null,
            },
          ]}
        />
        <RoleReport byRole={run.by_role ?? {}} />
        <CompareWith runId={run.id} />
      </Flex>
    </div>
  )
}
