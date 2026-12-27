import { useEffect, useRef } from 'react'
import { Alert, Button, Collapse, Flex, Progress, Typography } from 'antd'

import { jobStateOf } from '@/help/evalTerms'
import { HelpTip } from '@/help/HelpTip'
import { estimateText, useEvalJob } from '@/panels/desk/goldset'

/** El código de salida de la medida, dicho con palabras. */
const CODE_TEXT: Readonly<Record<number, string>> = {
  1: 'con errores graves',
  2: 'algún caso no se pudo medir',
}

/** Una medición en marcha mientras corre, y la medición guardada cuando acaba. */
export function JobProgress({
  jobId,
  onOpenRun,
  onFinished,
}: {
  jobId: string
  onOpenRun: (runId: string) => void
  /** Una vez, al acabar: la lista recarga sus candidatas. */
  onFinished?: () => void
}) {
  const { status, error } = useEvalJob(jobId)
  const told = useRef(false)
  const state = status?.state
  useEffect(() => {
    if ((state === 'hecho' || state === 'fallido') && !told.current) {
      told.current = true
      onFinished?.()
    }
  }, [state, onFinished])
  if (error !== null && status === null) return <Alert type="warning" title={error} />
  if (status === null) return <Typography.Text type="secondary">Medición en marcha {jobId}: leyendo…</Typography.Text>
  const progress = status.progress
  const percent =
    status.state === 'hecho'
      ? 100
      : progress && progress.total > 0
        ? Math.round(((progress.index + (progress.state === 'termina' ? 1 : 0)) / progress.total) * 100)
        : 0
  return (
    <Flex vertical gap={8} aria-label={`Medición en marcha ${jobId}`}>
      <Typography.Text>
        <HelpTip term={jobStateOf(status.state).term}>{jobStateOf(status.state).label}</HelpTip> · {jobId}
        {progress && status.state === 'corriendo'
          ? ` · caso ${progress.index + 1} de ${progress.total}: ${progress.case}`
          : ''}
      </Typography.Text>
      <Progress
        percent={percent}
        size="small"
        status={status.state === 'fallido' ? 'exception' : status.state === 'hecho' ? 'success' : 'active'}
      />
      {status.estimate ? (
        <Typography.Text type="secondary">
          <HelpTip term="estimacion-de-gasto">{estimateText(status.estimate)}</HelpTip>
        </Typography.Text>
      ) : null}
      {status.state === 'fallido' ? <Alert type="error" title={status.error || 'La medición falló'} /> : null}
      {status.state === 'hecho' && status.run_id ? (
        <Flex gap={8} align="center">
          <Typography.Text>
            Medición {status.run_id}
            {status.code ? ` · ${CODE_TEXT[status.code] ?? `salió con ${status.code}`}` : ''}
          </Typography.Text>
          <Button type="primary" size="small" onClick={() => onOpenRun(status.run_id ?? '')}>
            Abrir la medición
          </Button>
        </Flex>
      ) : null}
      {status.state === 'hecho' && !status.run_id ? (
        <Alert type="warning" title="Terminó sin guardar una medición: mira la salida." />
      ) : null}
      {status.log ? (
        <Collapse
          size="small"
          items={[
            {
              key: 'log',
              label: 'Salida',
              children: (
                <pre style={{ margin: 0, maxHeight: 320, overflow: 'auto', whiteSpace: 'pre-wrap' }}>{status.log}</pre>
              ),
            },
          ]}
        />
      ) : null}
    </Flex>
  )
}
