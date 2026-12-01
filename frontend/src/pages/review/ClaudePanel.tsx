import { CCard, CCardBody, CCardHeader } from '@coreui/react'
import { Suspense, lazy, useCallback, useEffect, useRef, useState } from 'react'

import type { ClaudeAvailability } from '@/api/types/review'

import { EMPTY_TRANSCRIPT, applyLines, rootCount } from './claudeTranscript'
import { FollowToggle } from './FollowToggle'
import { CLAUDE_SUBJECT, streamStatusText, useServerStream } from './streams'
import { useAutoScroll } from './useAutoScroll'

// La vista arrastra `react-markdown` y `unified`: solo la descarga la ficha de una
// review con el motor `claude`.
const ClaudeTranscript = lazy(() =>
  import('./ClaudeTranscript').then((module) => ({ default: module.ClaudeTranscript })),
)

interface ClaudePanelProps {
  availability: ClaudeAvailability
  /** Endpoints del contrato, ya construidos con `reviewPath`. */
  eventsEndpoint: string
  downloadEndpoint: string
}

/**
 * Actividad del CLI de Claude (029, F7).
 *
 * Cada parte se ofrece solo si el servidor dice que existe: un `EventSource` contra
 * un endpoint que responde `404` reintenta para siempre, y un enlace de descarga a
 * un fichero que no está es un `404` a la vista. La transcripción es texto de
 * terceros y se pinta como texto (P13), reducida a bloques (033).
 */
export function ClaudePanel({ availability, eventsEndpoint, downloadEndpoint }: ClaudePanelProps) {
  const [transcript, setTranscript] = useState(EMPTY_TRANSCRIPT)
  // Las líneas se aplican por frame y no una a una: una ficha vieja manda miles
  // al abrirse y cada `setState` sería un render.
  const pending = useRef<string[]>([])
  const frame = useRef<number | null>(null)

  const onEvent = useCallback((_name: string, data: string) => {
    pending.current.push(data)
    if (frame.current !== null) return
    frame.current = requestAnimationFrame(() => {
      frame.current = null
      const batch = pending.current
      pending.current = []
      setTranscript((previous) => applyLines(previous, batch))
    })
  }, [])

  const onReset = useCallback(() => {
    pending.current = []
    if (frame.current !== null) cancelAnimationFrame(frame.current)
    frame.current = null
    setTranscript(EMPTY_TRANSCRIPT)
  }, [])

  useEffect(
    () => () => {
      if (frame.current !== null) cancelAnimationFrame(frame.current)
    },
    [],
  )

  const status = useServerStream(availability.events_available ? eventsEndpoint : null, {
    events: ['line'],
    endEvent: 'end',
    onEvent,
    // El transcript emite `id:` y el servidor reanuda por `Last-Event-ID`; solo
    // hay que limpiar en una apertura limpia (una recarga de la ficha).
    resetOnOpen: 'clean',
    onReset,
  })
  const ended = status === 'done'
  // Cuenta bloques de la raíz: lo que pasa dentro de un titular cerrado no se ve
  // y no debe mover la lectura (TC10).
  const autoScroll = useAutoScroll<HTMLDivElement>(rootCount(transcript, ended))
  const { scrollRef, onScroll } = autoScroll

  return (
    <CCard className="review-card">
      <CCardHeader className="d-flex flex-wrap align-items-baseline gap-2">
        <h2 className="h6 mb-0 me-auto">Actividad del CLI</h2>
        {availability.events_available ? (
          <FollowToggle id="claude-follow" autoScroll={autoScroll} />
        ) : null}
        {availability.events_available ? (
          <span className="small text-body-secondary" role="status">
            {streamStatusText(status, CLAUDE_SUBJECT)}
          </span>
        ) : (
          <span className="small text-body-secondary">Sin transcripción todavía</span>
        )}
      </CCardHeader>
      <CCardBody>
        <div
          className="review-console claude-transcript mb-2"
          data-testid="claude-events"
          ref={scrollRef}
          onScroll={onScroll}
        >
          <Suspense fallback={null}>
            <ClaudeTranscript transcript={transcript} ended={ended} />
          </Suspense>
        </div>
        {availability.download_available ? (
          <a href={downloadEndpoint} download>
            Descargar la conversación
          </a>
        ) : (
          <p className="small text-body-secondary mb-0">
            La conversación entera aparecerá aquí cuando el CLI la haya escrito.
          </p>
        )}
      </CCardBody>
    </CCard>
  )
}
