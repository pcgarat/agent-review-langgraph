import { Fragment, type ReactNode } from 'react'
import { Button, Flex, Tooltip, Typography } from 'antd'

import { useHelp } from '@/help/HelpContext'
import { useHelpTerms } from '@/help/helpApi'

/** Sección de la ayuda de los tooltips de Evaluaciones. */
export const EVAL_HELP = 'evaluaciones'

/** Texto con `código` entre comillas invertidas, sin pintar markdown entero. */
export function InlineCode({ text }: { text: string }) {
  const parts = text.split('`')
  return (
    <>
      {parts.map((part, index) =>
        index % 2 === 1 ? (
          <Typography.Text key={index} code style={{ color: 'inherit' }}>
            {part}
          </Typography.Text>
        ) : (
          <Fragment key={index}>{part}</Fragment>
        ),
      )}
    </>
  )
}

interface HelpTipProps {
  /** Id del término en el glosario de la sección. */
  term: string
  /** Lo concreto de esta fila (el detalle de una compuerta…). Va antes de la definición. */
  extra?: ReactNode
  section?: string
  /** `false` dentro de un botón: el botón ya recibe el foco. */
  focusable?: boolean
  children: ReactNode
}

/**
 * Un término de la pantalla con su definición del glosario (084 D4). El texto
 * sale del glosario, no se escribe aquí, y no repite el nombre: ya se está
 * leyendo en la pantalla. Sin servidor o sin el término, solo
 * queda `extra`, si lo hay.
 */
export function HelpTip({ term, extra, section = EVAL_HELP, focusable = true, children }: HelpTipProps) {
  const terms = useHelpTerms(section)
  const { open } = useHelp()
  const entry = terms?.[term]
  if (entry === undefined && extra === undefined) return <>{children}</>
  // El tooltip va en un portal, pero sus clics suben por el árbol de React: sin
  // cortarlos, «Más en el glosario» dentro de un botón también pulsa el botón.
  const title = (
    <Flex vertical gap={4} style={{ maxWidth: 360 }} onClick={(event) => event.stopPropagation()}>
      {extra !== undefined ? <div>{extra}</div> : null}
      {entry !== undefined ? (
        <>
          <div>
            <InlineCode text={entry.short} />
          </div>
          <Button
            type="link"
            size="small"
            style={{ padding: 0, height: 'auto', alignSelf: 'flex-start' }}
            onClick={() => open({ section, slug: 'glosario', anchor: term })}
          >
            Más en el glosario
          </Button>
        </>
      ) : null}
    </Flex>
  )
  return (
    <Tooltip title={title} mouseEnterDelay={0.3}>
      <span className="help-tip" tabIndex={focusable ? 0 : undefined} data-help-term={term}>
        {children}
      </span>
    </Tooltip>
  )
}
