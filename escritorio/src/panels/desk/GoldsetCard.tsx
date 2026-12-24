import { useCallback, useEffect, useRef, useState } from 'react'
import { Alert, App, Button, Checkbox, Divider, Flex, Select, Segmented, Skeleton, Table, Tag, Typography } from 'antd'
import type { IDockviewPanelProps } from 'dockview-react'

import { api } from '@/api/client'
import { useWorkspace } from '@/config/workspace'
import { formModeTerm } from '@/help/evalTerms'
import { HelpTip } from '@/help/HelpTip'
import { openCandidate, openEval } from '@/panels/desk/evalTabs'
import {
  MODE_LABELS,
  estimateText,
  failureText,
  postConfirmed,
  shortDate,
  type EvalJobBody,
  type EvalMode,
  type Estimate,
  type GoldsetCase,
  type GoldsetList,
} from '@/panels/desk/goldset'
import { JobProgress } from '@/panels/desk/JobProgress'
import { openGoldsetCards } from '@/panels/desk/reviewTabs'
import { requestReviewsRefresh } from '@/panels/desk/reviews'
import { useSession } from '@/session/session'
import type { PanelParams } from '@/workspace/registry'

interface GoldsetLaunch {
  runs: { case: string; review_key: string }[]
}

const MODE_HELP: Record<EvalMode, string> = {
  report: 'Repite las respuestas grabadas, sin red: la guardia de make eval.',
  live: 'Mide contra el modelo real sin grabar. Gasta tokens.',
  record: 'Graba de nuevo contra el modelo real. La grabación queda como candidata, no toca el repositorio.',
  banco: 'Fábrica y auto sobre las grabaciones, con compare(). No gasta.',
}

function useExample(): boolean {
  try {
    return useWorkspace().mode === 'example'
  } catch {
    return false
  }
}

function labelsText(row: GoldsetCase): string {
  if (!row.labels) return ''
  const { expected, must_not_report: traps } = row.labels
  return `${expected} esperada${expected === 1 ? '' : 's'} · ${traps} trampa${traps === 1 ? '' : 's'}`
}

/** Casos del gold set y el formulario que hace lo mismo que `make eval` (083). */
export function GoldsetCard({ containerApi }: IDockviewPanelProps<PanelParams>) {
  const { modal, notification } = App.useApp()
  const { isOperador } = useSession()
  const example = useExample()
  const [list, setList] = useState<GoldsetList | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [selected, setSelected] = useState<string[]>([])
  const [mode, setMode] = useState<EvalMode>('report')
  const [tools, setTools] = useState(false)
  const [verifier, setVerifier] = useState(false)
  const [strict, setStrict] = useState(false)
  const [candidate, setCandidate] = useState('')
  const [jobId, setJobId] = useState<string | null>(null)
  const [pending, setPending] = useState(false)
  const busy = useRef(false)

  const load = useCallback(async () => {
    if (example) return
    try {
      setList(await api.get<GoldsetList>('/api/goldset'))
      setError(null)
    } catch (caught) {
      setError(failureText(caught, 'No se pudo leer el gold set'))
    }
  }, [example])

  useEffect(() => {
    void load()
  }, [load])

  const ask = useCallback(
    (title: string) => (estimate: Estimate) =>
      new Promise<boolean>((resolve) => {
        modal.confirm({
          title,
          content: estimateText(estimate),
          okText: 'Gastar y lanzar',
          cancelText: 'Cancelar',
          onOk: () => resolve(true),
          onCancel: () => resolve(false),
        })
      }),
    [modal],
  )

  async function measure() {
    if (busy.current) return
    busy.current = true
    setPending(true)
    // La candidata solo cuenta en Replay: en otro modo, los casos son los marcados.
    const withCandidate = mode === 'report' ? candidate : ''
    const body: EvalJobBody = {
      mode,
      cases: withCandidate !== '' ? [] : selected,
      tools,
      verifier,
      strict,
      candidate: withCandidate,
    }
    try {
      const started = await postConfirmed<{ job_id: string }>(
        '/api/eval/jobs',
        { ...body },
        ask(`${MODE_LABELS[mode]}: gasta tokens`),
      )
      if (started !== null) setJobId(started.job_id)
    } catch (caught) {
      notification.error({ title: 'No se pudo medir', description: failureText(caught, 'No se pudo medir'), duration: 0 })
    } finally {
      busy.current = false
      setPending(false)
    }
  }

  async function launchAsReviews() {
    if (busy.current) return
    busy.current = true
    setPending(true)
    try {
      const result = await postConfirmed<GoldsetLaunch>(
        '/api/goldset/launch',
        {},
        ask('Lanzar el gold set como reviews'),
      )
      if (result !== null) {
        const keys = (result.runs ?? []).map((run) => run.review_key).filter((key) => key !== '')
        if (keys.length > 0) openGoldsetCards(containerApi, keys)
        requestReviewsRefresh()
        notification.success({ title: 'Gold set encolado como reviews', description: 'Cada caso tiene su ficha.' })
      }
    } catch (caught) {
      notification.error({
        title: 'No se pudo lanzar el gold set',
        description: failureText(caught, 'No se pudo lanzar el gold set'),
        duration: 0,
      })
    } finally {
      busy.current = false
      setPending(false)
    }
  }

  if (example) {
    return (
      <div className="panel-scroll">
        <Typography.Text>En el ejemplo no hay gold set.</Typography.Text>
      </div>
    )
  }
  if (list === null) {
    return (
      <div className="panel-scroll">
        {error ? <Alert type="error" title={error} /> : <Skeleton active paragraph={{ rows: 6 }} />}
      </div>
    )
  }

  const candidates = list.cases.flatMap((row) => row.candidates)
  const verifierImpliesTools = verifier && (mode === 'report' || mode === 'record')

  return (
    <div className="panel-scroll">
      <Flex vertical gap={12}>
        {error ? <Alert type="error" title={error} /> : null}
        {!list.candidates_available ? (
          <Alert
            type="warning"
            title={
              <HelpTip term="grabacion-candidata">La base no responde: no se ven las grabaciones candidatas.</HelpTip>
            }
          />
        ) : null}
        <Table<GoldsetCase>
          size="small"
          pagination={false}
          rowKey="name"
          dataSource={list.cases}
          rowSelection={
            isOperador
              ? {
                  selectedRowKeys: selected,
                  onChange: (keys) => setSelected(keys.map(String)),
                  getCheckboxProps: (row) => ({ 'aria-label': `Elegir ${row.name}` }),
                }
              : undefined
          }
          columns={[
            {
              title: <HelpTip term="caso">Caso</HelpTip>,
              render: (_, row) => (
                <Flex vertical>
                  <Typography.Text strong>{row.name}</Typography.Text>
                  <Typography.Text type="secondary">{row.title}</Typography.Text>
                </Flex>
              ),
            },
            { title: <HelpTip term="tamano">Tamaño</HelpTip>, dataIndex: 'size' },
            {
              title: <HelpTip term="etiqueta">Etiquetas</HelpTip>,
              render: (_, row) =>
                row.error ? <Alert type="error" title={row.error} /> : labelsText(row),
            },
            {
              title: <HelpTip term="grabacion-versionada">Grabaciones</HelpTip>,
              render: (_, row) =>
                (row.recordings ?? []).length === 0 ? (
                  <Typography.Text type="secondary">sin grabación</Typography.Text>
                ) : (
                  <Flex wrap gap={4}>
                    {(row.recordings ?? []).map((item) => (
                      <HelpTip
                        key={item.name}
                        term="huella"
                        extra={item.error ?? (item.fingerprint_ok ? 'La huella casa con el caso.' : 'La huella no casa: regrabar.')}
                      >
                        <Tag color={item.error ? 'error' : item.fingerprint_ok ? 'success' : 'warning'}>
                          {item.name}
                          {item.error ? ' · ilegible' : item.fingerprint_ok ? '' : ' · no casa'}
                        </Tag>
                      </HelpTip>
                    ))}
                  </Flex>
                ),
            },
            {
              title: <HelpTip term="grabacion-candidata">Candidatas</HelpTip>,
              render: (_, row) => (
                <Flex vertical gap={2}>
                  {row.candidates.map((item) => (
                    <Button
                      key={item.id}
                      type="link"
                      size="small"
                      style={{ padding: 0, height: 'auto', textAlign: 'left' }}
                      onClick={() => openCandidate(containerApi, item.id)}
                    >
                      {item.id} · {item.recording} · {shortDate(item.created_at)}
                      {item.promoted_at ? ' · promovida' : ''}
                    </Button>
                  ))}
                </Flex>
              ),
            },
          ]}
        />
        <Flex gap={8}>
          <Button size="small" onClick={() => void load()}>
            Recargar
          </Button>
        </Flex>
        {isOperador ? (
          <>
            <Divider style={{ margin: '4px 0' }} />
            <Typography.Title level={5} style={{ margin: 0 }}>
              <HelpTip term="medir">Medir</HelpTip>
            </Typography.Title>
            <Segmented<EvalMode>
              value={mode}
              onChange={(value) => {
                setMode(value)
                setCandidate('')
              }}
              options={(['report', 'live', 'record', 'banco'] as const).map((value) => ({
                value,
                label: (
                  <HelpTip term={formModeTerm(value)} focusable={false}>
                    {MODE_LABELS[value]}
                  </HelpTip>
                ),
              }))}
            />
            <Typography.Text type="secondary">{MODE_HELP[mode]}</Typography.Text>
            {mode !== 'banco' ? (
              <Flex wrap gap={12}>
                <Checkbox checked={tools || verifierImpliesTools} disabled={verifierImpliesTools} onChange={(event) => setTools(event.target.checked)}>
                  <HelpTip term="herramientas" focusable={false}>
                    Herramientas
                  </HelpTip>
                </Checkbox>
                <Checkbox checked={verifier} onChange={(event) => setVerifier(event.target.checked)}>
                  <HelpTip term="verificador" focusable={false}>
                    Verificador
                  </HelpTip>
                </Checkbox>
                {mode === 'report' ? (
                  <Checkbox checked={strict} onChange={(event) => setStrict(event.target.checked)}>
                    <HelpTip term="guardia-estricta" focusable={false}>
                      Estricta (las compuertas cuentan como fallo)
                    </HelpTip>
                  </Checkbox>
                ) : null}
              </Flex>
            ) : null}
            {mode === 'report' ? (
              <HelpTip term="grabacion" focusable={false}>
                <Typography.Text type="secondary">Grabación</Typography.Text>
              </HelpTip>
            ) : null}
            {mode === 'report' ? (
              <Select
                aria-label="Grabación"
                value={candidate}
                onChange={(value: string) => setCandidate(value)}
                style={{ maxWidth: 520 }}
                options={[
                  { value: '', label: 'Grabación versionada' },
                  ...candidates.map((item) => ({
                    value: item.id,
                    label: `Candidata ${item.id} · ${item.case} · ${item.recording}`,
                  })),
                ]}
              />
            ) : null}
            <Typography.Text type="secondary">
              {candidate !== '' && mode === 'report'
                ? 'Solo el caso de la candidata.'
                : selected.length === 0
                  ? 'Todos los casos.'
                  : `Casos: ${selected.join(', ')}.`}
            </Typography.Text>
            <Flex wrap gap={8}>
              <Button type="primary" loading={pending} onClick={() => void measure()}>
                <HelpTip term="medir" focusable={false}>
                  Medir
                </HelpTip>
              </Button>
              <Button loading={pending} onClick={() => void launchAsReviews()}>
                <HelpTip term="lanzar-como-reviews" focusable={false}>
                  Lanzar como reviews
                </HelpTip>
              </Button>
            </Flex>
            <Typography.Text type="secondary">
              «Medir» corre el harness de correctness y da el número comparable con la base. «Lanzar como
              reviews» corre todos los casos por el grafo publicado entero y abre una ficha por caso.
            </Typography.Text>
            {jobId !== null ? (
              <JobProgress
                key={jobId}
                jobId={jobId}
                onOpenRun={(runId) => openEval(containerApi, runId)}
                onFinished={() => void load()}
              />
            ) : null}
          </>
        ) : null}
      </Flex>
    </div>
  )
}
