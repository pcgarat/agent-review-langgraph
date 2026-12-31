import { useId, useState } from 'react'
import { Alert, Button, Flex, InputNumber, Modal, Progress, Select, Skeleton, Typography } from 'antd'
import { RobotOutlined } from '@ant-design/icons'
import type { DockviewApi } from 'dockview-react'

import { api, ApiError } from '@/api/client'
import { HelpTip } from '@/help/HelpTip'
import {
  callsText,
  durationText,
  refusalOf,
  SESSIONS_PATH,
  useAnalystList,
  useIsOperador,
  type AnalystLimits,
  type AnalystSession,
} from '@/panels/desk/analyst'
import { openAnalystSession } from '@/panels/desk/evalTabs'
import { failureText } from '@/panels/desk/goldset'
import { roleLabel } from '@/panels/desk/RoleReport'

/** «Mejorar con Claude»: lanza una sesión que parte de esta medición (090 AN11). */
export function ImproveWithClaude({
  runId,
  cases,
  containerApi,
}: {
  runId: string
  cases: string[]
  containerApi: DockviewApi
}) {
  const operador = useIsOperador()
  const [open, setOpen] = useState(false)
  const [sending, setSending] = useState(false)

  function show(sessionId: string) {
    setOpen(false)
    openAnalystSession(containerApi, sessionId)
  }

  return (
    <Flex wrap gap={8} align="center">
      <Button icon={<RobotOutlined />} disabled={!operador} onClick={() => setOpen(true)}>
        <HelpTip term="mejorar-con-claude" focusable={false}>
          Mejorar con Claude
        </HelpTip>
      </Button>
      <Typography.Text type="secondary">
        {operador
          ? 'Busca qué falla en esta medición, prueba cambios y, si mejora, propone un PR. Cuesta dinero.'
          : 'Solo el rol operador puede lanzarlo.'}
      </Typography.Text>
      <Modal
        title="Mejorar con Claude"
        open={open}
        footer={null}
        destroyOnHidden
        closable={!sending}
        keyboard={!sending}
        mask={{ closable: false }}
        onCancel={() => setOpen(false)}
      >
        <LaunchForm
          runId={runId}
          cases={cases}
          sending={sending}
          onSending={setSending}
          onClose={() => setOpen(false)}
          onSession={show}
        />
      </Modal>
    </Flex>
  )
}

interface LaunchFormProps {
  runId: string
  cases: string[]
  sending: boolean
  onSending: (sending: boolean) => void
  onClose: () => void
  onSession: (sessionId: string) => void
}

function LaunchForm({ runId, cases, sending, onSending, onClose, onSession }: LaunchFormProps) {
  const { list, error, reload } = useAnalystList()
  // Lo que contestó el servidor al lanzar manda sobre lo leído al abrir.
  const [busyWith, setBusyWith] = useState<string | null>(null)
  const [daily, setDaily] = useState<Pick<AnalystLimits, 'calls_today' | 'daily_max_calls'> | null>(null)
  const [failure, setFailure] = useState<string | null>(null)

  if (list === null) {
    if (error === null) return <Skeleton active paragraph={{ rows: 4 }} />
    return (
      <Alert
        type="error"
        title={error}
        action={
          <Button size="small" onClick={() => void reload()}>
            Reintentar
          </Button>
        }
      />
    )
  }

  if (!cases.some((name) => list.cases.includes(name))) {
    return (
      <Flex vertical gap={16}>
        <Alert
          type="warning"
          showIcon
          title="Claude no puede partir de esta medición"
          description="Solo tiene casos que no están en el repositorio, y Claude no puede verlos. Abre otra medición, o lanza una desde Casos de prueba."
        />
        <Flex justify="end">
          <Button onClick={onClose}>Cerrar</Button>
        </Flex>
      </Flex>
    )
  }

  const active = busyWith ?? list.active
  if (active !== null) {
    return (
      <Flex vertical gap={16}>
        <Alert
          type="info"
          showIcon
          title="Ya hay una sesión en marcha"
          description="Claude trabaja en una mejora cada vez. Espera a que acabe o ábrela para ver cómo va."
        />
        <Flex gap={8} justify="end">
          <Button onClick={onClose}>Cerrar</Button>
          <Button type="primary" onClick={() => onSession(active)}>
            Abrir la sesión
          </Button>
        </Flex>
      </Flex>
    )
  }

  async function launch(body: { node: string; max_calls: number; timeout_s: number }) {
    if (sending) return
    onSending(true)
    setFailure(null)
    try {
      const { node, ...caps } = body
      const session = await api.post<AnalystSession>(SESSIONS_PATH, {
        run_id: runId,
        ...(node === '' ? {} : { node }),
        ...caps,
        confirm: true,
      })
      onSession(session.id)
    } catch (caught) {
      const refusal = refusalOf(caught)
      if (refusal?.code === 'busy') setBusyWith(refusal.active)
      else if (refusal?.code === 'daily_limit') setDaily(refusal)
      else if (caught instanceof ApiError) setFailure(failureText(caught, 'No se pudo lanzar'))
      else setFailure('No llegó la respuesta y no se sabe si se lanzó. Míralo en Analista antes de repetirlo.')
    } finally {
      onSending(false)
    }
  }

  return (
    <LaunchFields
      nodes={list.nodes}
      limits={{ ...list.limits, ...daily }}
      failure={failure}
      sending={sending}
      onClose={onClose}
      onLaunch={(body) => void launch(body)}
    />
  )
}

/** Qué pasa si mejora, según el permiso publicado: es lo que se autoriza al lanzar (D8). */
function outcomeText(autonomy: string): string {
  const measured = 'Si mejora, abre un PR, y si además lo confirma el juez,'
  if (autonomy === 'aplica') return `${measured} publica los ajustes en Configuración sin preguntar. El código lo acepta una persona.`
  if (autonomy === 'aplica-todo') {
    return `${measured} publica los ajustes en Configuración sin preguntar y GitHub acepta el PR cuando pasan las comprobaciones.`
  }
  return 'Si mejora, abre un PR para que lo revise una persona. No aplica nada por su cuenta.'
}

function LaunchFields({
  nodes,
  limits,
  failure,
  sending,
  onClose,
  onLaunch,
}: {
  nodes: string[]
  limits: AnalystLimits
  failure: string | null
  sending: boolean
  onClose: () => void
  onLaunch: (body: { node: string; max_calls: number; timeout_s: number }) => void
}) {
  const id = useId()
  const maxMinutes = Math.max(1, Math.floor(limits.timeout_s / 60))
  const [node, setNode] = useState('')
  const [calls, setCalls] = useState<number | null>(limits.max_calls)
  const [minutes, setMinutes] = useState<number | null>(maxMinutes)
  const spent = limits.calls_today >= limits.daily_max_calls
  // Al juez le toca lo que deja la sesión en el tope del día, como lo reparte el servidor.
  const judge = Math.max(0, Math.min(limits.judge_max_calls, limits.daily_max_calls - limits.calls_today - (calls ?? 0)))

  function submit() {
    if (calls === null || minutes === null) return
    onLaunch({
      node,
      max_calls: calls,
      // Sin tocar, el tope exacto: puede no ser un número entero de minutos.
      timeout_s: minutes === maxMinutes ? limits.timeout_s : minutes * 60,
    })
  }

  return (
    <Flex vertical gap={16}>
      <Typography.Text>
        Claude parte de esta medición, busca qué falla, cambia algo y lo mide. {outcomeText(limits.autonomy)} Cuesta
        dinero, aunque no encuentre nada.
      </Typography.Text>
      <Flex vertical gap={4}>
        <label htmlFor={`${id}-node`}>
          <HelpTip term="paso-a-mejorar" focusable={false}>
            Qué paso mejorar
          </HelpTip>
        </label>
        <Select
          id={`${id}-node`}
          value={node}
          disabled={sending}
          onChange={setNode}
          options={[
            { value: '', label: 'Lo elige Claude' },
            ...nodes.map((value) => ({ value, label: roleLabel(value) })),
          ]}
        />
      </Flex>
      <Flex wrap gap={16}>
        <Flex vertical gap={4} style={{ flex: '1 1 200px' }}>
          <label htmlFor={`${id}-calls`}>
            <HelpTip term="tope-de-llamadas" focusable={false}>
              Tope de llamadas
            </HelpTip>
          </label>
          <InputNumber
            id={`${id}-calls`}
            aria-describedby={`${id}-calls-help`}
            style={{ width: '100%' }}
            min={1}
            max={limits.max_calls}
            precision={0}
            value={calls}
            status={calls === null ? 'error' : undefined}
            disabled={sending}
            onChange={setCalls}
          />
          <Typography.Text id={`${id}-calls-help`} type="secondary">
            Como mucho, {limits.max_calls.toLocaleString('es-ES')}.
          </Typography.Text>
        </Flex>
        <Flex vertical gap={4} style={{ flex: '1 1 200px' }}>
          <label htmlFor={`${id}-minutes`}>
            <HelpTip term="tope-de-tiempo" focusable={false}>
              Tope de tiempo, en minutos
            </HelpTip>
          </label>
          <InputNumber
            id={`${id}-minutes`}
            aria-describedby={`${id}-minutes-help`}
            style={{ width: '100%' }}
            min={1}
            max={maxMinutes}
            precision={0}
            value={minutes}
            status={minutes === null ? 'error' : undefined}
            disabled={sending}
            onChange={setMinutes}
          />
          <Typography.Text id={`${id}-minutes-help`} type="secondary">
            Como mucho, {maxMinutes.toLocaleString('es-ES')} ({durationText(limits.timeout_s)}).
          </Typography.Text>
        </Flex>
      </Flex>
      <Typography.Text type="secondary">
        Si propone algo, lo mide después el <HelpTip term="juez">juez</HelpTip>, que puede gastar hasta{' '}
        {judge.toLocaleString('es-ES')} llamadas más.
      </Typography.Text>
      <DailySpend limits={limits} />
      {limits.model !== '' ? <Typography.Text type="secondary">Modelo de Claude: {limits.model}</Typography.Text> : null}
      {spent ? (
        <Alert
          type="warning"
          showIcon
          title="Se ha gastado el tope de hoy"
          description="No se puede lanzar otra sesión hasta mañana."
        />
      ) : null}
      {failure !== null ? <Alert type="error" showIcon title="No se pudo lanzar" description={failure} /> : null}
      <Flex gap={8} justify="end">
        <Button disabled={sending} onClick={onClose}>
          Cancelar
        </Button>
        <Button
          type="primary"
          loading={sending}
          disabled={spent || calls === null || minutes === null}
          onClick={submit}
        >
          Gastar y lanzar
        </Button>
      </Flex>
    </Flex>
  )
}

/** Lo gastado hoy frente al tope de todas las sesiones del día. */
export function DailySpend({ limits }: { limits: Pick<AnalystLimits, 'calls_today' | 'daily_max_calls'> }) {
  const { calls_today: used, daily_max_calls: max } = limits
  return (
    <Flex vertical>
      <Typography.Text>
        <HelpTip term="gasto-de-hoy">Gastado hoy</HelpTip>: {callsText(used, max)}
      </Typography.Text>
      <SpendBar used={used} max={max} label="Gastado hoy" />
    </Flex>
  )
}

export function SpendBar({ used, max, label }: { used: number; max: number; label: string }) {
  const percent = max > 0 ? Math.min(100, Math.round((used / max) * 100)) : 100
  return (
    <Progress
      aria-label={label}
      percent={percent}
      size="small"
      status={percent >= 100 ? 'exception' : 'normal'}
      format={(value) => `${value ?? 0} %`}
    />
  )
}
