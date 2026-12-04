import { Button, Flex, Statistic, Typography } from 'antd'

import { useWorkspace } from '@/config/workspace'
import { useFocusArea } from '@/layout/ui'

export function DeskPanel() {
  const workspace = useWorkspace()
  const focus = useFocusArea()
  const document = workspace.document
  const apartados =
    document === null
      ? 0
      : Object.keys(document.values).filter((name) => !document.locked.includes(name)).length
  const pins = document?.pins ?? []

  return (
    <div className="panel-scroll desk">
      <Typography.Title level={4} style={{ marginTop: 0 }}>
        Panel de control
      </Typography.Title>
      <Typography.Paragraph type="secondary">
        Las revisiones en curso, la bandeja y los comandos se abrirán en este puesto. Esta versión
        publica la configuración.
      </Typography.Paragraph>
      <Flex gap={24} wrap className="desk__figures">
        <Statistic title="Revisión publicada" value={document?.revision ?? '—'} />
        <Statistic title="Apartados del arranque" value={document === null ? '—' : apartados} />
        <Statistic
          title="Revisiones con esta versión"
          value={document?.pins === undefined ? '—' : pins.length}
        />
      </Flex>
      <Typography.Paragraph>
        {document === null
          ? 'Aún no hay configuración.'
          : document.actor.trim() === ''
            ? 'Nadie ha publicado todavía. Se usan los valores de arranque.'
            : `Última publicación: ${document.actor}, ${formatWhen(document.updated_at)}.`}
      </Typography.Paragraph>
      {document?.pins === undefined ? (
        <Typography.Paragraph type="secondary">
          No se pudo leer qué revisiones fijaron esta versión.
        </Typography.Paragraph>
      ) : pins.length > 0 ? (
        <>
          <Typography.Paragraph style={{ marginBottom: 4 }}>
            Revisiones que conservan una versión
          </Typography.Paragraph>
          <ul className="desk__pins">
            {pins.slice(0, 5).map((pin) => (
              <li key={`${pin.review_key}-${pin.revision}`}>
                <Typography.Text code>{pin.review_key}</Typography.Text>
                <Typography.Text type="secondary"> revisión {pin.revision}</Typography.Text>
              </li>
            ))}
          </ul>
        </>
      ) : null}
      {pins.length > 5 ? (
        <Typography.Paragraph type="secondary">Y {pins.length - 5} más.</Typography.Paragraph>
      ) : null}
      <Typography.Paragraph>
        Los secretos, las direcciones y los binarios siguen en el entorno. Un cambio ahí necesita
        rearrancar el servicio; publicarlo en esta ficha no lo aplicaría.
      </Typography.Paragraph>
      <Button type="primary" onClick={() => focus('config')}>
        Ir a configuración
      </Button>
    </div>
  )
}

function formatWhen(value: string | null): string {
  if (value === null || value.trim() === '') return 'sin fecha'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return new Intl.DateTimeFormat('es', { dateStyle: 'medium', timeStyle: 'short' }).format(date)
}
