import { useRef, useState } from 'react'
import { App, Button, Flex, Typography } from 'antd'

import { api, ApiError } from '@/api/client'
import { useWorkspace } from '@/config/workspace'
import { useReviewSession, type ReviewSession } from '@/panels/desk/reviewSession'
import { useSession } from '@/session/session'

/**
 * Cancelar, reintentar y olvidar junto al estado de la review. El lector no ve botones.
 *
 * `reviewKey` y `detail`, si vienen, mandan. Si no, se leen de la sesión que la
 * ficha publica al terminar el GET. `onSettled` corre al terminar el POST,
 * para que la ficha vuelva a leerse.
 */
export interface ReviewCommandDetail {
  review_key?: string
  trace?: {
    state?: string | null
    pause_kind?: string | null
  } | null
  paused?: unknown
  /**
   * True si la review está en la DLQ. Lo trae el GET. Sin este dato no se
   * ofrece «Reintentar»: en cola, sin traza, el servidor respondería 409.
   */
  in_dead?: boolean
  /** True si sigue en cola, en curso, aparcada o en pausa. */
  tracked?: boolean
}

export interface ReviewCommandsProps {
  reviewKey?: string
  detail?: ReviewCommandDetail | null
  onSettled?: () => void
}

type Command = 'cancel' | 'retry' | 'forget'

const VERB: Record<Command, string> = {
  cancel: 'cancelar',
  retry: 'reintentar',
  forget: 'olvidar',
}

const EFFECT: Record<string, { title: string; description: string }> = {
  cancelled: {
    title: 'Review cancelada',
    description: 'Lo que estaba en curso se detiene antes de publicar.',
  },
  cancelled_pending: {
    title: 'Cancelado lo pendiente',
    description: 'La review ya había publicado: los comentarios del pull request se quedan.',
  },
  retried: {
    title: 'Review reencolada',
    description: 'Vuelve a la cola con los intentos a cero.',
  },
  forgotten: {
    title: 'Borrado encolado',
    description: 'El worker retirará el hilo y el artefacto. Los comentarios publicados se quedan.',
  },
}

/** Sin `SessionProvider` (la ficha en tests) no hay rol: no se pintan comandos. */
function useIsOperador(): boolean {
  try {
    return useSession().isOperador
  } catch {
    return false
  }
}

/** Misma codificación que la ficha: la clave lleva `/` y `:`. */
function commandPath(reviewKey: string, command: Command): string {
  const key = reviewKey.split('/').map(encodeURIComponent).join('/')
  return `/api/reviews/${key}/${command}`
}

function cancelLabel(detail: ReviewCommandDetail): string | null {
  const trace = detail.trace
  if (trace?.state === 'completed') return null
  if (trace == null) {
    if (detail.in_dead === true || detail.tracked !== true) return null
    return 'Cancelar'
  }
  if (trace.pause_kind === 'fix') return 'Cancelar lo pendiente'
  if (trace.pause_kind === 'human') return 'Cancelar la review'
  return 'Cancelar'
}

function retryAllowed(detail: ReviewCommandDetail): boolean {
  return detail.paused == null && detail.in_dead === true
}

function failureReason(caught: unknown): string {
  if (caught instanceof ApiError) {
    const body = caught.detail
    if (typeof body === 'string' && body.trim() !== '') return body
    if (typeof body === 'object' && body !== null && 'detail' in body) {
      const detail = body.detail
      if (typeof detail === 'string' && detail.trim() !== '') return detail
    }
    if (caught.message.trim() !== '' && !caught.message.startsWith('HTTP ')) return caught.message
  }
  if (caught instanceof Error && caught.message.trim() !== '') return caught.message
  return 'No se pudo completar el comando.'
}

function successNotice(effect: string | undefined, command: Command): { title: string; description: string } {
  const known = effect === undefined ? undefined : EFFECT[effect]
  if (known !== undefined) return known
  const answered = effect !== undefined && effect !== '' ? `«${effect}»` : 'sin efecto'
  return {
    title: `Petición de ${VERB[command]} aceptada`,
    description: `El servidor respondió ${answered}.`,
  }
}

export function ReviewCommands({ reviewKey, detail, onSettled }: ReviewCommandsProps = {}) {
  const operador = useIsOperador()
  const session = useReviewSession()
  const resolved = detail !== undefined ? detail : detailFromSession(session)
  const key = reviewKey ?? resolved?.review_key ?? ''
  if (!operador || resolved == null || key === '') return null
  return <CommandBar key={key} reviewKey={key} detail={resolved} onSettled={onSettled} />
}

/**
 * La sesión publica el cuerpo del GET, `in_dead` incluido. Sin ese booleano
 * no se ofrece reintentar.
 */
function detailFromSession(session: ReviewSession | null): ReviewCommandDetail | null {
  if (session === null) return null
  const source = session.detail
  if (source === null || typeof source !== 'object') return { review_key: session.reviewKey }
  const record = source as unknown as Record<string, unknown>
  const review_key = text(record.review_key) || session.reviewKey
  return {
    review_key,
    trace: traceOf(record.trace),
    paused: 'paused' in record ? record.paused : null,
    in_dead: typeof record.in_dead === 'boolean' ? record.in_dead : undefined,
    tracked: typeof record.tracked === 'boolean' ? record.tracked : undefined,
  }
}

function traceOf(value: unknown): ReviewCommandDetail['trace'] {
  if (value == null || typeof value !== 'object') return null
  const trace = value as Record<string, unknown>
  return {
    state: text(trace.state) || null,
    pause_kind: text(trace.pause_kind) || null,
  }
}

function text(value: unknown): string {
  return typeof value === 'string' ? value : ''
}

function useIsExample(): boolean {
  try {
    return useWorkspace().mode === 'example'
  } catch {
    return false
  }
}

function CommandBar({
  reviewKey,
  detail,
  onSettled,
}: {
  reviewKey: string
  detail: ReviewCommandDetail
  onSettled?: () => void
}) {
  const { notification, modal } = App.useApp()
  const example = useIsExample()
  const [pending, setPending] = useState<Command | null>(null)
  const busy = useRef(false)
  const confirming = useRef(false)
  const label = cancelLabel(detail)
  const retry = retryAllowed(detail)

  async function run(command: Command) {
    if (busy.current) return
    if (example) {
      notification.info({ title: 'En el ejemplo no se toca el servidor.' })
      return
    }
    busy.current = true
    setPending(command)
    try {
      const result = await api.post<{ effect?: string }>(commandPath(reviewKey, command))
      const notice = successNotice(result?.effect, command)
      notification.success({
        title: notice.title,
        description: `${notice.description} ${reviewKey}`,
      })
    } catch (caught) {
      notification.error({
        title: `No se pudo ${VERB[command]}`,
        description: `${failureReason(caught)} ${reviewKey}`,
        duration: 0,
      })
    } finally {
      busy.current = false
      setPending(null)
      onSettled?.()
    }
  }

  function askForget() {
    if (busy.current || confirming.current) return
    confirming.current = true
    modal.confirm({
      title: 'Olvidar esta review',
      content: (
        <div>
          <p>
            Se borrarán el hilo y el artefacto locales de <Typography.Text code>{reviewKey}</Typography.Text>.
          </p>
          <p style={{ marginBottom: 0 }}>
            Los comentarios ya publicados en el pull request no se tocan. Esta acción no se puede deshacer desde el
            panel.
          </p>
        </div>
      ),
      okText: 'Olvidar',
      okButtonProps: { danger: true },
      cancelText: 'No, dejarla',
      afterClose: () => {
        confirming.current = false
      },
      onOk: () => run('forget'),
    })
  }

  return (
    <Flex gap={8} wrap role="group" aria-label="Comandos de la review" style={{ flex: '0 0 auto', padding: '8px 12px' }}>
      {label !== null ? (
        <Button
          size="small"
          disabled={pending !== null}
          loading={pending === 'cancel'}
          onClick={() => void run('cancel')}
        >
          {label}
        </Button>
      ) : null}
      {retry ? (
        <Button
          size="small"
          disabled={pending !== null}
          loading={pending === 'retry'}
          onClick={() => void run('retry')}
        >
          Reintentar
        </Button>
      ) : null}
      <Button size="small" danger disabled={pending !== null} loading={pending === 'forget'} onClick={askForget}>
        Olvidar
      </Button>
    </Flex>
  )
}
