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

interface CandidateDetail {
  candidate: CandidateSummary
  fingerprint_ok: boolean | null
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

/** Una grabación candidata: qué cambia frente a la oficial y cómo se hace oficial (083 D4). */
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
        if (live) setError(failureText(caught, 'No se pudo leer la candidata'))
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
        path: string
      }>(`/api/eval/candidates/${encodeURIComponent(candidateId)}/promote`, { confirm: true })
      if (result.committed && result.created === false) {
        setPromoteNote(
          `Quedó oficial. ${result.path} ya estaba igual en ${result.branch}, así que no hay commit nuevo.`,
        )
      } else if (result.committed) {
        setPromoteNote(
          `Quedó oficial en ${result.path}, commit ${result.sha.slice(0, 7)} en ${result.branch}. El push es aparte, en Casos de referencia.`,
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
      })
      notification.warning({
        title: 'Ya es oficial, pero la ficha no se pudo actualizar',
        description: failureText(caught, 'Vuelve a abrir la candidata para ver sus datos al día'),
        duration: 0,
      })
    } finally {
      busy.current = false
    }
  }

  function askPromote() {
    if (detail === null) return
    modal.confirm({
      title: 'Hacer oficial esta candidata',
      content: `Se escribirá ${detail.candidate.recording} en el caso ${detail.candidate.case} y se hará un commit de ese solo fichero en la rama actual. El resto de cambios sin commit no entra. No se sube al remoto.`,
      okText: 'Hacer oficial',
      cancelText: 'Cancelar',
      onOk: () => promote(),
    })
  }

  async function replay() {
    if (busy.current) return
    busy.current = true
    try {
      // Un replay no gasta: la API no pide confirmación.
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
  return (
    <div className="panel-scroll">
      <Flex vertical gap={12}>
        <Typography.Title level={5} style={{ margin: 0 }}>
          <HelpTip term="grabacion-candidata">Candidata {item.id}</HelpTip>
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
                  {item.case} · <HelpTip term="grabacion">{item.recording}</HelpTip>
                </>
              ),
            },
            { key: 'model', label: 'Modelo', children: item.model || 'sin dato' },
            { key: 'date', label: 'Grabada', children: shortDate(item.created_at) },
            { key: 'calls', label: <HelpTip term="llamadas">Llamadas</HelpTip>, children: `${item.calls}${detail.versioned ? ` (la oficial, ${detail.versioned.calls})` : ''}` },
            {
              key: 'run',
              label: <HelpTip term="medicion">Medición de la grabación</HelpTip>,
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
                  <HelpTip term="hacer-oficial">
                    {item.promoted_at ? <Tag color="success">oficial desde {shortDate(item.promoted_at)}</Tag> : <Tag>aún no es oficial</Tag>}
                  </HelpTip>
                  {detail.fingerprint_ok === false ? (
                    <HelpTip term="huella">
                      <Tag color="error">el caso cambió desde que se grabó</Tag>
                    </HelpTip>
                  ) : null}
                  {detail.same ? (
                    <HelpTip term="grabacion-oficial">
                      <Tag color="success">igual que la oficial</Tag>
                    </HelpTip>
                  ) : null}
                  {detail.versioned === null ? (
                    <HelpTip term="grabacion-oficial">
                      <Tag color="warning">el caso no tiene esta grabación</Tag>
                    </HelpTip>
                  ) : null}
                </Flex>
              ),
            },
          ]}
        />
        {isOperador ? (
          <Flex gap={8} align="center" wrap>
            <Button type="primary" onClick={() => void replay()} disabled={detail.fingerprint_ok === false}>
              <HelpTip term="modo-repeticion" focusable={false}>
                Usar en una repetición
              </HelpTip>
            </Button>
            <Typography.Text type="secondary">Mide el caso con esta grabación; la medición lo dice.</Typography.Text>
          </Flex>
        ) : null}
        {isOperador && item.promoted_at === null ? (
          <Flex gap={8} align="center" wrap>
            <Button onClick={askPromote} disabled={detail.fingerprint_ok === false}>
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
              <HelpTip term="grabacion-oficial">Diferencia con la oficial</HelpTip>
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
