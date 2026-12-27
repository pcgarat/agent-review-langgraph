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

/** Una grabación provisional (candidata, `gr-…`): qué cambia frente a la oficial y cómo se hace oficial (083 D4). */
export function CandidateCard({ params, containerApi }: IDockviewPanelProps<PanelParams>) {
  const candidateId = params.panel === 'candidate' ? params.candidateId : ''
  const { notification } = App.useApp()
  const { isOperador } = useSession()
  const [detail, setDetail] = useState<CandidateDetail | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [jobId, setJobId] = useState<string | null>(null)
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
                  {item.promoted_at ? (
                    <HelpTip term="ya-es-oficial">
                      <Tag color="success">oficial desde {shortDate(item.promoted_at)}</Tag>
                    </HelpTip>
                  ) : (
                    <HelpTip term="aun-no-es-oficial">
                      <Tag>aún no es oficial</Tag>
                    </HelpTip>
                  )}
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
        {isOperador ? (
          <Flex gap={8} align="center" wrap>
            <Button type="primary" onClick={() => void replay()} disabled={detail.fingerprint_ok === false}>
              <HelpTip term="medir-con-esta" focusable={false}>
                Medir con esta grabación
              </HelpTip>
            </Button>
            <Typography.Text type="secondary">Gratis. Mide solo este caso, con estas respuestas en lugar de las oficiales.</Typography.Text>
          </Flex>
        ) : null}
        {jobId !== null ? (
          <JobProgress key={jobId} jobId={jobId} onOpenRun={(runId) => openEval(containerApi, runId)} />
        ) : null}
        <Flex vertical gap={4}>
          <Typography.Text strong>
            <HelpTip term="hacer-oficial">Hacerla oficial</HelpTip>
          </Typography.Text>
          <Typography.Text type="secondary">
            El escritorio no escribe en el repositorio. Desde la consola, en el repositorio y con el stack en marcha:
          </Typography.Text>
          <Typography.Text code copyable>
            {detail.promote}
          </Typography.Text>
          <Typography.Text type="secondary">Después, revisa git diff y haz el commit.</Typography.Text>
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
