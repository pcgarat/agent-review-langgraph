import { lazy, Suspense, useLayoutEffect, useRef, useState } from 'react'
import { Alert, App, Button, Descriptions, Flex, Skeleton, Table, Tag, Typography } from 'antd'
import { StopOutlined } from '@ant-design/icons'
import type { DockviewApi } from 'dockview-react'

import { api } from '@/api/client'
import { sessionStateOf } from '@/help/evalTerms'
import { HelpTip } from '@/help/HelpTip'
import {
  callsText,
  durationText,
  elapsedOf,
  launchedBy,
  prLink,
  sessionPath,
  useAnalystSession,
  useIsOperador,
  type AnalystSession,
  type AnalystStep,
  type TriedItem,
} from '@/panels/desk/analyst'
import { AppliedChanges } from '@/panels/desk/AppliedChanges'
import { openEval } from '@/panels/desk/evalTabs'
import { failureText } from '@/panels/desk/goldset'
import { SpendBar } from '@/panels/desk/ImproveWithClaude'
import { JudgeVerdict } from '@/panels/desk/JudgeVerdict'
import { roleLabel } from '@/panels/desk/RoleReport'
import { runWhen } from '@/panels/desk/runLabel'

import './analyst.css'

// Como en la ayuda: el pintor de markdown solo se baja si hay algo que pintar.
const ReportMarkdown = lazy(() => import('@/panels/desk/ReportMarkdown'))

export function SessionStateTag({ state }: { state: string }) {
  const { label, term, color } = sessionStateOf(state)
  return (
    <HelpTip term={term}>
      <Tag color={color}>{label}</Tag>
    </HelpTip>
  )
}

/** Una sesión del analista: pasos en directo, gasto contra el tope y resultado (090 AN11). */
export function AnalystSessionCard({ sessionId, containerApi }: { sessionId: string; containerApi: DockviewApi }) {
  const { session, steps, error, update } = useAnalystSession(sessionId)

  if (session === null) {
    return (
      <div className="panel-scroll">
        {error === null ? <Skeleton active /> : <Alert type="error" title={error} />}
      </div>
    )
  }
  const { request, usage } = session
  const elapsed = elapsedOf(session)
  const tokens = usage.prompt_tokens + usage.completion_tokens
  return (
    <div className="panel-scroll">
      <Flex vertical gap={16}>
        <Flex vertical gap={4}>
          <Flex wrap gap={8} align="center">
            <Typography.Title level={5} style={{ margin: 0 }}>
              {session.title || 'Sesión del analista'}
            </Typography.Title>
            <span role="status">
              <SessionStateTag state={session.state} />
            </span>
          </Flex>
          <Typography.Text type="secondary">
            {[session.id, launchedBy(session), runWhen(session.created_at)].filter((item) => item !== '').join(' · ')}
          </Typography.Text>
        </Flex>
        {error !== null ? (
          <Alert type="warning" showIcon title={`${error}. Se vuelve a intentar solo; lo que ves es lo último que llegó.`} />
        ) : null}
        <Descriptions
          size="small"
          column={1}
          items={[
            {
              key: 'run',
              label: 'Medición de partida',
              children:
                request.run_id === '' ? (
                  'La última terminada'
                ) : (
                  <Button
                    type="link"
                    size="small"
                    style={{ padding: 0 }}
                    onClick={() => openEval(containerApi, request.run_id)}
                  >
                    {request.run_id}
                  </Button>
                ),
            },
            {
              key: 'node',
              label: <HelpTip term="paso-a-mejorar">Paso a mejorar</HelpTip>,
              children: request.node === '' ? 'Lo elige Claude' : roleLabel(request.node),
            },
            {
              key: 'spend',
              label: <HelpTip term="tope-de-llamadas">Gasto</HelpTip>,
              children: (
                <Flex vertical style={{ width: '100%', maxWidth: 420 }}>
                  <span>
                    {callsText(usage.calls, request.max_calls)}
                    {tokens > 0 ? ` · ${tokens.toLocaleString('es-ES')} tokens` : ''}
                  </span>
                  <SpendBar used={usage.calls} max={request.max_calls} label="Gasto de la sesión" />
                </Flex>
              ),
            },
            ...(session.judge_calls > 0
              ? [
                  {
                    key: 'judge',
                    label: <HelpTip term="gasto-del-juez">Gasto del juez</HelpTip>,
                    children: callsText(session.judge_calls, request.judge_max_calls),
                  },
                ]
              : []),
            {
              key: 'time',
              label: <HelpTip term="tope-de-tiempo">Tiempo</HelpTip>,
              children: `${elapsed === null ? 'Sin empezar' : durationText(elapsed)} · tope ${durationText(request.timeout_s)}`,
            },
          ]}
        />
        {session.closed ? <Result session={session} containerApi={containerApi} onChanged={update} /> : <CancelSession session={session} onCancelled={update} />}
        <Steps steps={steps} closed={session.closed} />
      </Flex>
    </div>
  )
}

function CancelSession({
  session,
  onCancelled,
}: {
  session: AnalystSession
  onCancelled: (session: AnalystSession) => void
}) {
  const { modal, notification } = App.useApp()
  const operador = useIsOperador()
  const [asked, setAsked] = useState(false)

  async function cancel() {
    try {
      const next = await api.post<AnalystSession>(`${sessionPath(session.id)}/cancel`)
      setAsked(true)
      onCancelled(next)
    } catch (caught) {
      // Si ya estaba cerrada, el sondeo trae cómo acabó.
      notification.error({
        title: 'No se pudo cancelar',
        description: failureText(caught, 'No se pudo cancelar'),
        duration: 0,
      })
    }
  }

  function ask() {
    modal.confirm({
      title: 'Cancelar esta sesión',
      content:
        session.state === 'publicando'
          ? 'Si el PR ya está abierto, se queda abierto: ciérralo en GitHub si no lo quieres. No se aplica nada más, pero lo que ya se haya publicado hay que deshacerlo aparte.'
          : 'Claude deja de trabajar y no abre ningún PR. Lo que lleva hecho se pierde y lo gastado no se recupera.',
      okText: 'Cancelar la sesión',
      okButtonProps: { danger: true },
      cancelText: 'No, dejarla',
      onOk: () => cancel(),
    })
  }

  return (
    <Flex wrap gap={8} align="center">
      <Button danger icon={<StopOutlined />} disabled={!operador || asked} onClick={ask}>
        Cancelar
      </Button>
      <Typography.Text type="secondary" role="status">
        {!operador
          ? 'Solo el rol operador puede cancelarla.'
          : asked
            ? 'Cancelando: tarda unos segundos en parar.'
            : 'Puedes cerrar esta pestaña: la sesión sigue.'}
      </Typography.Text>
    </Flex>
  )
}

function Result({
  session,
  containerApi,
  onChanged,
}: {
  session: AnalystSession
  containerApi: DockviewApi
  onChanged: (session: AnalystSession) => void
}) {
  return (
    <Flex vertical gap={16} component="section" aria-label="Resultado">
      <Verdict session={session} />
      <AppliedChanges session={session} onChanged={onChanged} />
      <JudgeVerdict session={session} containerApi={containerApi} />
      {session.protected.length > 0 ? (
        <Alert
          type="warning"
          showIcon
          title={<HelpTip term="ficheros-protegidos">Esta rama la tiene que revisar una persona</HelpTip>}
          description={
            <>
              Toca ficheros de los que depende el propio examen, así que una nota mejor no demuestra nada:
              <ul style={{ margin: '4px 0 0', paddingInlineStart: 20 }}>
                {session.protected.map((path) => (
                  <li key={path}>
                    <Typography.Text code>{path}</Typography.Text>
                  </li>
                ))}
              </ul>
            </>
          }
        />
      ) : null}
      {session.summary !== '' ? (
        <Flex vertical gap={4}>
          <Typography.Text strong>Resumen</Typography.Text>
          <div className="analyst-text">{session.summary}</div>
        </Flex>
      ) : null}
      {session.tried.length > 0 ? <Tried items={session.tried} /> : null}
      {session.report ? (
        <Flex vertical gap={4}>
          <Typography.Text strong>
            <HelpTip term="informe-del-analista">Informe de Claude</HelpTip>
          </Typography.Text>
          <Suspense fallback={<Skeleton active paragraph={{ rows: 4 }} />}>
            <ReportMarkdown markdown={session.report} />
          </Suspense>
        </Flex>
      ) : null}
    </Flex>
  )
}

/** Con PR, qué se puede esperar de él según el juez. */
function opened(verdict: string | undefined): { type: 'success' | 'warning'; title: string; advice: string } {
  if (verdict === 'mejora') {
    return {
      type: 'success',
      title: 'El juez confirma la mejora y hay un PR',
      advice: 'Mejora también en casos que Claude no ha visto.',
    }
  }
  const advice = 'Las cifras del informe las ha medido el propio Claude.'
  if (verdict === undefined || verdict === 'no juzgada') {
    return { type: 'warning', title: 'Hay un PR, pero el juez no lo ha medido', advice }
  }
  return { type: 'warning', title: 'Hay un PR, pero el juez no confirma la mejora', advice }
}

/** Cómo acabó, con lo que toca hacer ahora. */
function Verdict({ session }: { session: AnalystSession }) {
  const link = prLink(session.pr_url)
  if (session.state === 'hecha') {
    const { type, title, advice } = opened(session.verdict?.verdict)
    return (
      <Alert
        type={type}
        showIcon
        title={title}
        description={
          link === null
            ? 'El enlace al PR no es válido y no se muestra. Búscalo en GitHub.'
            : session.applied?.auto_merge
              ? `${advice} GitHub lo aceptará solo cuando pasen las comprobaciones. Para impedirlo, ciérralo.`
              : `${advice} Revisa el PR antes de aceptarlo: no se acepta solo.`
        }
        action={
          link === null ? undefined : (
            <Button type="primary" size="small" href={link} target="_blank" rel="noopener noreferrer">
              Ver el PR
            </Button>
          )
        }
      />
    )
  }
  if (session.state === 'sin mejora') {
    return (
      <Alert
        type="info"
        showIcon
        title="No ha encontrado una mejora"
        description="No hay PR. Lo que probó queda aquí, y la siguiente sesión lo tendrá en cuenta."
      />
    )
  }
  if (session.state === 'cancelada') {
    return <Alert type="info" showIcon title="Sesión cancelada" description="No se ha abierto ningún PR." />
  }
  return (
    <Alert
      type="error"
      showIcon
      title="La sesión falló"
      description={<span className="analyst-text">{session.error || 'El servidor no dijo por qué.'}</span>}
    />
  )
}

function Tried({ items }: { items: TriedItem[] }) {
  return (
    <Flex vertical gap={4}>
      <Typography.Text strong>
        <HelpTip term="lo-probado">Lo que ha probado</HelpTip>
      </Typography.Text>
      <Table<TriedItem & { key: number }>
        size="small"
        pagination={false}
        dataSource={items.map((item, key) => ({ ...item, key }))}
        columns={[
          { title: 'Paso', render: (_, row) => (row.nodo ? roleLabel(row.nodo) : '—') },
          { title: 'Qué pensaba', render: (_, row) => <span className="analyst-text">{row.hipotesis || '—'}</span> },
          { title: 'Qué salió', render: (_, row) => <span className="analyst-text">{row.resultado || '—'}</span> },
        ]}
      />
    </Flex>
  )
}

/** Quién habla en cada paso. Lo desconocido, sin nombre técnico. */
const KIND = new Map([
  ['estado', 'Sesión'],
  ['texto', 'Claude'],
  ['herramienta', 'Acción'],
  ['resultado', 'Respuesta'],
  ['fin', 'Final'],
])

const CLOCK = new Intl.DateTimeFormat('es-ES', { timeStyle: 'medium' })
/** Un paso puede traer la salida de una orden: entero solo si se pide. */
const PREVIEW_CHARS = 400
const PREVIEW_LINES = 6

function preview(text: string): string {
  return text.split('\n', PREVIEW_LINES).join('\n').slice(0, PREVIEW_CHARS)
}

function clock(at: number): string {
  const date = new Date(at * 1000)
  return Number.isNaN(date.getTime()) ? '' : CLOCK.format(date)
}

function StepRow({ step }: { step: AnalystStep }) {
  const [whole, setWhole] = useState(false)
  const start = preview(step.text)
  const long = start.length < step.text.trimEnd().length
  return (
    <div className="analyst-steps__row" data-kind={step.kind}>
      <span className="analyst-steps__time">{clock(step.at)}</span>
      <span className="analyst-steps__kind">{KIND.get(step.kind) ?? 'Paso'}</span>
      <span className="analyst-steps__text">
        {long && !whole ? `${start}…` : step.text}
        {long ? (
          <Button type="link" size="small" aria-expanded={whole} onClick={() => setWhole(!whole)}>
            {whole ? 'Ver menos' : 'Ver entero'}
          </Button>
        ) : null}
      </span>
    </div>
  )
}

function Steps({ steps, closed }: { steps: AnalystStep[]; closed: boolean }) {
  const box = useRef<HTMLDivElement>(null)
  // Se sigue el final mientras nadie suba a leer.
  const atEnd = useRef(true)
  const last = steps.at(-1)?.id

  useLayoutEffect(() => {
    if (atEnd.current && box.current !== null) box.current.scrollTop = box.current.scrollHeight
  }, [last])

  return (
    <Flex vertical gap={4}>
      <Typography.Text strong>
        <HelpTip term="pasos-de-la-sesion">{closed ? 'Pasos' : 'Pasos en directo'}</HelpTip>
      </Typography.Text>
      <div
        ref={box}
        className="analyst-steps"
        role="log"
        aria-live={closed ? 'off' : 'polite'}
        aria-label="Pasos de la sesión"
        tabIndex={0}
        onScroll={(event) => {
          const { scrollTop, scrollHeight, clientHeight } = event.currentTarget
          atEnd.current = scrollHeight - scrollTop - clientHeight < 24
        }}
      >
        {steps.length > 0 ? (
          steps.map((step) => <StepRow key={step.id} step={step} />)
        ) : (
          <Typography.Text type="secondary">
            {closed ? 'Los pasos se guardan una semana. De esta sesión ya no quedan.' : 'Aún no hay pasos.'}
          </Typography.Text>
        )}
      </div>
    </Flex>
  )
}
