import { useEffect, useRef, useState } from 'react'
import { Alert, App, Button, Descriptions, Flex, Skeleton, Tag, Typography, theme } from 'antd'
import type { IDockviewPanelProps } from 'dockview-react'

import { api } from '@/api/client'
import { HelpTip } from '@/help/HelpTip'
import { openEval } from '@/panels/desk/evalTabs'
import { failureText, shortDate, type CandidateSummary } from '@/panels/desk/goldset'
import { JobProgress } from '@/panels/desk/JobProgress'
import { useSession } from '@/session/session'
import type { PanelParams } from '@/workspace/registry'

interface CandidateOfficial {
  id: string
  created_at: string | null
}

interface CandidateDetail {
  candidate: CandidateSummary
  fingerprint_ok: boolean | null
  measurable: boolean | null
  measure_error: string
  code_matches: boolean | null
  official: CandidateOfficial | null
  promote: string
  versioned: { name: string; calls: number } | null
  same: boolean
  diff: string[]
  diff_truncated: boolean
}

function DiffLines({ lines }: { lines: string[] }) {
  const { token } = theme.useToken()
  return (
    <pre
      aria-label="Diferencia con la oficial"
      style={{
        margin: 0,
        maxHeight: 480,
        overflow: 'auto',
        fontSize: token.fontSizeSM,
        background: token.colorFillAlter,
        padding: token.paddingXS,
        borderRadius: token.borderRadiusSM,
      }}
    >
      {lines.map((line, index) => {
        const color =
          line.startsWith('+') && !line.startsWith('+++')
            ? token.colorSuccessText
            : line.startsWith('-') && !line.startsWith('---')
              ? token.colorErrorText
              : undefined
        return (
          <div key={index} style={color ? { color } : undefined}>
            {line || ' '}
          </div>
        )
      })}
    </pre>
  )
}

/** Una grabación provisional (candidata, `gr-…`): qué cambia frente a la oficial y cómo se hace oficial (083 D4). */
export function CandidateCard({ params, containerApi }: IDockviewPanelProps<PanelParams>) {
  const candidateId = params.panel === 'candidate' ? params.candidateId : ''
  const { notification, modal } = App.useApp()
  const { isOperador } = useSession()
  const [detail, setDetail] = useState<CandidateDetail | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [jobId, setJobId] = useState<string | null>(null)
  const [promoteNote, setPromoteNote] = useState<string | null>(null)
  const busy = useRef(false)

  useEffect(() => {
    if (candidateId === '') return
    let live = true
    api
      .get<CandidateDetail>(`/api/eval/candidates/${encodeURIComponent(candidateId)}`)
      .then((body) => {
        if (live) {
          setDetail(body)
          setError(null)
        }
      })
      .catch((caught: unknown) => {
        if (live) setError(failureText(caught, 'No se pudo leer la grabación provisional'))
      })
    return () => {
      live = false
    }
  }, [candidateId])

  async function promote() {
    if (busy.current || detail === null) return
    busy.current = true
    try {
      const result = await api.post<{
        committed: boolean
        /** `false`: el fichero ya estaba igual en la rama y `sha` es un commit anterior. */
        created?: boolean
        sha: string
        branch: string
        commit_error?: string
        /** `true`: se cortó la espera y el commit puede haberse hecho. */
        commit_unknown?: boolean
        path: string
      }>(`/api/eval/candidates/${encodeURIComponent(candidateId)}/promote`, { confirm: true })
      if (result.committed && result.created === false) {
        setPromoteNote(
          `Quedó oficial. ${result.path} ya estaba igual en ${result.branch}, así que no hay commit nuevo.`,
        )
      } else if (result.committed) {
        setPromoteNote(
          `Quedó oficial en ${result.path}, commit ${result.sha.slice(0, 7)} en ${result.branch}. Subir la rama es aparte, en Casos de prueba.`,
        )
      } else if (result.commit_unknown) {
        setPromoteNote(
          `El fichero ya está en el caso, pero no se sabe si el commit se hizo: ${result.commit_error ?? 'error'}. Míralo con git log antes de terminarlo a mano.`,
        )
      } else {
        setPromoteNote(
          `El fichero ya está en el caso, pero el commit no se hizo: ${result.commit_error ?? 'error'}. Termínalo a mano.`,
        )
      }
    } catch (caught) {
      notification.error({
        title: 'No se pudo hacer oficial',
        description: failureText(caught, 'No se pudo hacer oficial'),
        duration: 0,
      })
      busy.current = false
      return
    }
    // Desde aquí ya es oficial: un fallo al releer la ficha no lo desmiente.
    try {
      setDetail(await api.get<CandidateDetail>(`/api/eval/candidates/${encodeURIComponent(candidateId)}`))
    } catch (caught) {
      setDetail({
        ...detail,
        candidate: { ...detail.candidate, promoted_at: new Date().toISOString() },
        same: true,
        official: { id: detail.candidate.id, created_at: detail.candidate.created_at },
      })
      notification.warning({
        title: 'Ya es oficial, pero la ficha no se pudo actualizar',
        description: failureText(caught, 'Vuelve a abrir la grabación para ver sus datos al día'),
        duration: 0,
      })
    } finally {
      busy.current = false
    }
  }

  function askPromote() {
    if (detail === null) return
    const avisos: string[] = []
    const officialDate = detail.official?.created_at ?? null
    if (
      officialDate !== null &&
      detail.candidate.created_at !== null &&
      new Date(detail.candidate.created_at).getTime() < new Date(officialDate).getTime()
    ) {
      avisos.push(
        `Esta grabación es más antigua que la oficial: se grabó el ${shortDate(detail.candidate.created_at)} y la oficial el ${shortDate(officialDate)}. Hacerla oficial vuelve a una anterior.`,
      )
    }
    if (detail.code_matches === false) {
      avisos.push('`web` lleva otro código que la rama: haz `make up` y vuelve a intentarlo.')
    }
    const contenido = [
      `Se escribirá ${detail.candidate.recording} en el caso ${detail.candidate.case} y se hará un commit de ese solo fichero en la rama actual. El resto de cambios sin commit no entra. No se sube al remoto.`,
      ...avisos,
    ]
    modal.confirm({
      title: 'Hacer oficial esta grabación',
      content: (
        <Flex vertical gap={8}>
          {contenido.map((text, index) => (
            <span key={index}>{text}</span>
          ))}
        </Flex>
      ),
      okText: 'Hacer oficial',
      cancelText: 'Cancelar',
      onOk: () => promote(),
    })
  }

  async function replay() {
    if (busy.current) return
    busy.current = true
    try {
      // Medir con grabación no gasta: la API no pide confirmación.
      const started = await api.post<{ job_id: string }>('/api/eval/jobs', { mode: 'report', candidate: candidateId })
      setJobId(started.job_id)
    } catch (caught) {
      notification.error({ title: 'No se pudo medir', description: failureText(caught, 'No se pudo medir'), duration: 0 })
    } finally {
      busy.current = false
    }
  }

  if (error) {
    return (
      <div className="panel-scroll">
        <Alert type="error" title={error} />
      </div>
    )
  }
  if (detail === null) {
    return (
      <div className="panel-scroll">
        <Skeleton active />
      </div>
    )
  }
  const item = detail.candidate
  const esOficial = detail.official?.id === item.id
  const fueOficial = item.promoted_at !== null && !esOficial
  const sinMedida = detail.measurable === false
  const bloqueada = detail.fingerprint_ok === false || sinMedida
  return (
    <div className="panel-scroll">
      <Flex vertical gap={12}>
        <Typography.Title level={5} style={{ margin: 0 }}>
          <HelpTip term="grabacion-provisional">Grabación provisional {item.id}</HelpTip>
        </Typography.Title>
        <Descriptions
          size="small"
          column={1}
          items={[
            {
              key: 'case',
              label: <HelpTip term="caso">Caso</HelpTip>,
              children: (
                <>
                  {item.case} · <HelpTip term="fichero-de-grabacion">{item.recording}</HelpTip>
                </>
              ),
            },
            { key: 'model', label: 'Modelo', children: item.model || 'sin dato' },
            { key: 'date', label: 'Grabada', children: shortDate(item.created_at) },
            { key: 'calls', label: <HelpTip term="llamadas">Llamadas</HelpTip>, children: `${item.calls}${detail.versioned ? ` (la oficial, ${detail.versioned.calls})` : ''}` },
            {
              key: 'run',
              label: <HelpTip term="medicion-al-grabarla">Medición al grabarla</HelpTip>,
              children: item.run_id ? (
                <Button type="link" size="small" style={{ padding: 0 }} onClick={() => openEval(containerApi, item.run_id)}>
                  {item.run_id}
                </Button>
              ) : (
                'sin medición'
              ),
            },
            {
              key: 'state',
              label: 'Estado',
              children: (
                <Flex wrap gap={4}>
                  {esOficial ? (
                    <HelpTip term="ya-es-oficial">
                      <Tag color="success">oficial desde {shortDate(item.promoted_at)}</Tag>
                    </HelpTip>
                  ) : fueOficial ? (
                    <HelpTip term="fue-oficial">
                      <Tag>fue oficial</Tag>
                    </HelpTip>
                  ) : (
                    <HelpTip term="aun-no-es-oficial">
                      <Tag>aún no es oficial</Tag>
                    </HelpTip>
                  )}
                  {sinMedida ? (
                    <HelpTip term="no-se-puede-medir" extra={detail.measure_error}>
                      <Tag color="error">no se puede medir</Tag>
                    </HelpTip>
                  ) : null}
                  {detail.fingerprint_ok === false ? (
                    <HelpTip term="provisional-caducada">
                      <Tag color="error">caducada</Tag>
                    </HelpTip>
                  ) : null}
                  {detail.same ? (
                    <HelpTip term="igual-que-la-oficial">
                      <Tag color="success">igual que la oficial</Tag>
                    </HelpTip>
                  ) : null}
                  {detail.versioned === null ? (
                    <HelpTip term="sin-oficial-con-ese-nombre">
                      <Tag color="warning">el caso no tiene una oficial así</Tag>
                    </HelpTip>
                  ) : null}
                </Flex>
              ),
            },
          ]}
        />
        {sinMedida && detail.code_matches === false ? (
          <Alert
            type="warning"
            showIcon
            title="Puede que la grabación esté bien: `web` lleva otro código que la rama"
            description="Haz `make up` y vuelve a abrir esta ficha antes de grabar otra."
          />
        ) : null}
        {isOperador ? (
          <Flex gap={8} align="center" wrap>
            <Button type="primary" onClick={() => void replay()} disabled={bloqueada}>
              <HelpTip term="medir-con-esta" focusable={false}>
                Medir con esta grabación
              </HelpTip>
            </Button>
            <Typography.Text type="secondary">Gratis. Mide solo este caso, con estas respuestas en lugar de las oficiales.</Typography.Text>
          </Flex>
        ) : null}
        {isOperador && item.promoted_at === null ? (
          <Flex gap={8} align="center" wrap>
            <Button onClick={askPromote} disabled={bloqueada}>
              <HelpTip term="hacer-oficial" focusable={false}>
                Hacerla oficial
              </HelpTip>
            </Button>
            <Typography.Text type="secondary">
              Escribe la grabación en el caso y hace el commit de ese fichero.
            </Typography.Text>
          </Flex>
        ) : null}
        {promoteNote !== null ? <Alert type="info" title={promoteNote} /> : null}
        {jobId !== null ? (
          <JobProgress key={jobId} jobId={jobId} onOpenRun={(runId) => openEval(containerApi, runId)} />
        ) : null}
        <Flex vertical gap={4}>
          <Typography.Text strong>
            <HelpTip term="hacer-oficial">Hacerla oficial</HelpTip>
          </Typography.Text>
          <Typography.Text type="secondary">
            El botón escribe la grabación y hace el commit. Desde la consola, con el stack en marcha, también vale:
          </Typography.Text>
          <Typography.Text code copyable>
            {detail.promote}
          </Typography.Text>
          <Typography.Text type="secondary">
            `make eval-promover` solo escribe: después revisa git diff y haz el commit.
          </Typography.Text>
        </Flex>
        {detail.same || detail.diff.length === 0 ? null : (
          <Flex vertical gap={4}>
            <Typography.Text strong>
              <HelpTip term="diferencia-con-la-oficial">Diferencia con la oficial</HelpTip>
            </Typography.Text>
            <DiffLines lines={detail.diff} />
            {detail.diff_truncated ? (
              <Typography.Text type="secondary">La diferencia sigue; aquí se cortó.</Typography.Text>
            ) : null}
          </Flex>
        )}
      </Flex>
    </div>
  )
}
