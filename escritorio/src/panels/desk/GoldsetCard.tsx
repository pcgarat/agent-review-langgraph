import { useCallback, useEffect, useRef, useState } from 'react'
import { Alert, App, Button, Checkbox, Divider, Flex, Select, Segmented, Skeleton, Table, Tag, Typography } from 'antd'
import type { IDockviewPanelProps } from 'dockview-react'

import { api } from '@/api/client'
import { useWorkspace } from '@/config/workspace'
import { RECORDING_STATE, configOf, formConfigOf, formModeOf } from '@/help/evalTerms'
import { HelpTip } from '@/help/HelpTip'
import { openCandidate, openEval } from '@/panels/desk/evalTabs'
import {
  MODE_LABELS,
  configOfRecording,
  estimateText,
  failureText,
  postConfirmed,
  shortDate,
  type EvalConfig,
  type EvalJobBody,
  type EvalMode,
  type Estimate,
  type GoldsetCase,
  type GoldsetList,
  type RecordingConfig,
} from '@/panels/desk/goldset'
import { JobProgress } from '@/panels/desk/JobProgress'
import { PushBranch } from '@/panels/desk/PushBranch'
import { openGoldsetCards } from '@/panels/desk/reviewTabs'
import { requestReviewsRefresh } from '@/panels/desk/reviews'
import { useSession } from '@/session/session'
import type { PanelParams } from '@/workspace/registry'

interface GoldsetLaunch {
  runs: { case: string; review_key: string }[]
}

/** Las dos configuraciones del formulario, con el código que guarda la medición (`grafo`, `fabrica`). */
interface MeasureOption {
  value: RecordingConfig
  code: string
  help: string
}

const GRAFO: MeasureOption = {
  value: 'grafo',
  code: 'grafo',
  help: 'La review de principio a fin: elige revisores, revisa, verifica y filtra. Usa los valores de fábrica, no lo publicado en Configuración.',
}

const MEASURE_CONFIGS: MeasureOption[] = [
  GRAFO,
  {
    value: 'correctness',
    code: 'fabrica',
    help: 'Solo el revisor de Corrección, sin el resto de la cadena. Es más rápido y barato, pero no dice cómo sale la review.',
  },
]

/** Solo la impone una candidata: el formulario no la ofrece porque se graba con `make eval-completa`. */
const COMPLETA: MeasureOption = {
  value: 'completa',
  code: 'completa',
  help: 'El grafo con todos los revisores posibles y todo verificado. Se usa para probar variantes gratis desde la consola.',
}

const MODE_HELP: Record<EvalMode, string> = {
  report: 'Gratis y en segundos. Usa las respuestas del modelo que ya están guardadas, así que da siempre el mismo resultado.',
  live: 'Cuesta dinero. Pregunta al modelo ahora y no guarda sus respuestas: si repites la medida, puede salir otra cosa.',
  record: 'Cuesta dinero. Pregunta al modelo y guarda sus respuestas en una grabación provisional, que luego puedes medir gratis.',
  banco: 'Gratis. Compara dos formas de darle el cambio a un revisor: todo junto o repartido en grupos de ficheros. Necesita su propia grabación.',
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
  const defects = expected === 1 ? '1 fallo' : `${expected} fallos`
  return `${defects} · ${traps} trampa${traps === 1 ? '' : 's'}`
}

/** Los casos de prueba y el formulario que hace lo mismo que `make eval` (083). */
export function GoldsetCard({ containerApi }: IDockviewPanelProps<PanelParams>) {
  const { modal, notification } = App.useApp()
  const { isOperador } = useSession()
  const example = useExample()
  const [list, setList] = useState<GoldsetList | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [selected, setSelected] = useState<string[]>([])
  const [mode, setMode] = useState<EvalMode>('report')
  // Lo mismo que `make eval`: por defecto, el grafo de producción (088 AF39).
  const [config, setConfig] = useState<EvalConfig>('grafo')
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
      setError(failureText(caught, 'No se pudieron leer los casos de prueba'))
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
    // La grabación provisional (candidata) solo cuenta con grabación: en otro modo, los casos son los marcados.
    const withCandidate = mode === 'report' ? candidate : ''
    // El grafo monta herramientas y verificador según los diales: las casillas son de un revisor.
    // Una candidata de la grabación completa impone `completa`; el formulario no la ofrece.
    const own = list?.cases.flatMap((row) => row.candidates).find((item) => item.id === withCandidate)
    const measuredConfig = own ? configOfRecording(own.recording) : config
    const oneReviewer = mode !== 'banco' && measuredConfig === 'correctness'
    const body: EvalJobBody = {
      mode,
      cases: withCandidate !== '' ? [] : selected,
      // «Entero o por grupos» mide las dos: no lleva configuración.
      // Con candidata manda su grabación: la API rechaza un `config` que no case,
      // y `completa` ni siquiera cabe en el cuerpo.
      ...(mode === 'banco' || withCandidate !== '' ? {} : { config }),
      tools: oneReviewer && tools,
      verifier: oneReviewer && verifier,
      // «Terminar con error» solo existe con grabación: en otro modo no viaja aunque quedara marcada (085 D2).
      strict: mode === 'report' && strict,
      candidate: withCandidate,
    }
    try {
      const started = await postConfirmed<{ job_id: string }>(
        '/api/eval/jobs',
        { ...body },
        ask(`${MODE_LABELS[mode]}: cuesta dinero`),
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
        ask('Lanzar reviews completas de los casos de prueba'),
      )
      if (result !== null) {
        const keys = (result.runs ?? []).map((run) => run.review_key).filter((key) => key !== '')
        if (keys.length > 0) openGoldsetCards(containerApi, keys)
        requestReviewsRefresh()
        notification.success({ title: 'Reviews completas encoladas', description: 'Cada caso tiene su ficha.' })
      }
    } catch (caught) {
      notification.error({
        title: 'No se pudieron lanzar las reviews completas',
        description: failureText(caught, 'No se pudieron lanzar las reviews completas'),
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
        <Typography.Text>En el ejemplo no hay casos de prueba.</Typography.Text>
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

  // Una candidata impone la configuración de su grabación: se ofrecen todas.
  const candidates = list.cases.flatMap((row) => row.candidates)
  const chosen = mode === 'report' ? candidates.find((item) => item.id === candidate) : undefined
  const imposed = chosen ? configOfRecording(chosen.recording) : null
  const offered = imposed === 'completa' ? [...MEASURE_CONFIGS, COMPLETA] : MEASURE_CONFIGS
  const measured = offered.find((item) => item.value === (imposed ?? config)) ?? GRAFO
  const verifierImpliesTools =
    measured.value === 'correctness' && verifier && (mode === 'report' || mode === 'record')

  return (
    <div className="panel-scroll">
      <Flex vertical gap={12}>
        {error ? <Alert type="error" title={error} /> : null}
        {isOperador ? <PushBranch /> : null}
        {!list.candidates_available ? (
          <Alert
            type="warning"
            title="La base de datos no responde: no se ven las grabaciones provisionales. Las oficiales sí."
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
                  {row.title && row.title !== row.name ? (
                    <Typography.Text type="secondary">{row.title}</Typography.Text>
                  ) : null}
                </Flex>
              ),
            },
            { title: <HelpTip term="tamano">Tamaño</HelpTip>, dataIndex: 'size' },
            {
              title: <HelpTip term="fallos-y-trampas">Fallos y trampas</HelpTip>,
              render: (_, row) =>
                row.error ? <Alert type="error" title={row.error} /> : labelsText(row),
            },
            {
              title: <HelpTip term="grabacion-oficial">Grabaciones oficiales</HelpTip>,
              render: (_, row) =>
                (row.recordings ?? []).length === 0 ? (
                  <Typography.Text type="secondary">sin grabación</Typography.Text>
                ) : (
                  <Flex wrap gap={4}>
                    {(row.recordings ?? []).map((item) => {
                      const state = item.error
                        ? RECORDING_STATE.unreadable
                        : item.fingerprint_ok
                          ? RECORDING_STATE.valid
                          : RECORDING_STATE.expired
                      return (
                        <HelpTip key={item.name} term={state.term} extra={item.error || undefined}>
                          <Tag color={state.color}>
                            {item.name}
                            {state.label ? ` · ${state.label}` : ''}
                          </Tag>
                        </HelpTip>
                      )
                    })}
                  </Flex>
                ),
            },
            {
              title: <HelpTip term="grabacion-provisional">Grabaciones provisionales</HelpTip>,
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
                      {item.promoted_at ? ' · ya es oficial' : ''}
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
              Medir
            </Typography.Title>
            <Segmented<EvalMode>
              value={mode}
              onChange={(value) => {
                setMode(value)
                setCandidate('')
                setStrict(false)
              }}
              options={(['report', 'live', 'record', 'banco'] as const).map((value) => ({
                value,
                label: (
                  <HelpTip term={formModeOf(value).term} focusable={false}>
                    {formModeOf(value).label}
                  </HelpTip>
                ),
              }))}
            />
            <Typography.Text type="secondary">{MODE_HELP[mode]}</Typography.Text>
            {mode !== 'banco' ? (
              <Flex wrap gap={8} align="center">
                <HelpTip term="que-se-mide" focusable={false}>
                  <Typography.Text type="secondary">Qué se mide</Typography.Text>
                </HelpTip>
                <Segmented<RecordingConfig>
                  aria-label="Qué se mide"
                  value={imposed ?? config}
                  disabled={imposed === 'completa'}
                  onChange={(value) => {
                    if (value !== 'completa') {
                      setConfig(value)
                      setCandidate('')
                    }
                  }}
                  options={offered.map((item) => ({
                    value: item.value,
                    label: (
                      <HelpTip
                        term={item.value === 'correctness' ? formConfigOf(item.value).term : configOf(item.code).term}
                        focusable={false}
                      >
                        {item.value === 'correctness' ? formConfigOf(item.value).label : configOf(item.code).label}
                      </HelpTip>
                    ),
                  }))}
                />
              </Flex>
            ) : null}
            {mode !== 'banco' ? (
              <Typography.Text type="secondary">
                {imposed !== null ? 'Lo decide la grabación provisional que has elegido. ' : ''}
                {measured.help}
              </Typography.Text>
            ) : null}
            {mode !== 'banco' ? (
              <Flex wrap gap={12}>
                {measured.value === 'correctness' ? (
                  <>
                    <Checkbox checked={tools || verifierImpliesTools} disabled={verifierImpliesTools} onChange={(event) => setTools(event.target.checked)}>
                      <HelpTip term="leer-otros-ficheros" focusable={false}>
                        Leer otros ficheros
                      </HelpTip>
                    </Checkbox>
                    <Checkbox checked={verifier} onChange={(event) => setVerifier(event.target.checked)}>
                      <HelpTip term="verificador" focusable={false}>
                        Verificador
                      </HelpTip>
                    </Checkbox>
                  </>
                ) : null}
                {mode === 'report' ? (
                  <Checkbox checked={strict} onChange={(event) => setStrict(event.target.checked)}>
                    <HelpTip term="terminar-con-error" focusable={false}>
                      Terminar con error si hay errores graves
                    </HelpTip>
                  </Checkbox>
                ) : null}
              </Flex>
            ) : null}
            {mode === 'report' ? (
              <HelpTip term="elegir-grabacion" focusable={false}>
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
                  { value: '', label: 'Las oficiales' },
                  ...candidates.map((item) => ({
                    value: item.id,
                    label: `Provisional ${item.id} · ${item.case} · ${item.recording}`,
                  })),
                ]}
              />
            ) : null}
            <Typography.Text type="secondary">
              {candidate !== '' && mode === 'report'
                ? 'Se mide solo el caso de esa grabación.'
                : selected.length === 0
                  ? 'Se miden todos los casos. Marca alguno en la tabla para medir solo esos.'
                  : `Se mide solo: ${selected.join(', ')}.`}
            </Typography.Text>
            <Flex wrap gap={8}>
              <Button type="primary" loading={pending} onClick={() => void measure()}>
                <HelpTip term="medir" focusable={false}>
                  Medir
                </HelpTip>
              </Button>
              <Button loading={pending} onClick={() => void launchAsReviews()}>
                <HelpTip term="reviews-completas" focusable={false}>
                  Lanzar reviews completas
                </HelpTip>
              </Button>
            </Flex>
            <Typography.Text type="secondary">
              «Medir» pone nota y sirve para comparar. «Lanzar reviews completas» cuesta dinero, no hace caso de lo
              elegido arriba y pasa todos los casos por la configuración en uso, para ver qué hizo cada paso.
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
