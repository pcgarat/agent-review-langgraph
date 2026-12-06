import { Alert, Button, Flex, Typography } from 'antd'

import type { SectionId } from '@/config/catalog'
import { displayValue } from '@/config/display'
import { useWorkspace } from '@/config/workspace'

interface PendingChangesProps {
  onReveal: (section: SectionId) => void
}

/**
 * Lista lo que aún no se ha publicado. No es un panel de Dockview: su presencia
 * sale del borrador, y meterlo en la disposición guardada lo dejaría vacío al recargar.
 */
export function PendingChanges({ onReveal }: PendingChangesProps) {
  const workspace = useWorkspace()
  const document = workspace.document
  if (document === null || workspace.changes.length === 0) return null

  const entries = workspace.changes.flatMap((name) => {
    const row = workspace.rows.find((item) => item.name === name)
    if (row === undefined) return []
    return [
      {
        name,
        label: row.label,
        section: row.section,
        sectionTitle: row.sectionTitle,
        published: displayValue(row, document.initial[name]),
        next: displayValue(row, workspace.values[name]),
        issue: workspace.issue(row),
      },
    ]
  })
  const count = entries.length
  const countLabel = count === 1 ? '1 cambio' : `${count} cambios`

  return (
    <aside className="pending-panel" aria-label="Cambios sin publicar">
      <div className="pending-panel__bar">
        <Typography.Title level={5} style={{ margin: 0 }}>
          Sin publicar
        </Typography.Title>
        <Typography.Text type="secondary">{countLabel}</Typography.Text>
        {workspace.failure !== null ? (
          <Alert
            type="error"
            showIcon
            style={{ marginTop: 12 }}
            title={workspace.failure.title}
            description={workspace.failure.body}
          />
        ) : null}
        <Flex className="pending-panel__actions" gap={8}>
          <Button onClick={workspace.discard} disabled={workspace.publishing}>
            Descartar
          </Button>
          <Button
            type="primary"
            onClick={workspace.publish}
            disabled={!workspace.canPublish}
            loading={workspace.publishing}
          >
            Publicar
          </Button>
        </Flex>
      </div>
      <div className="pending-panel__list">
        <ul className="pending-list">
          {entries.map((entry) => (
            <li key={entry.name} className="pending-change">
              <div className="pending-change__head">
                <button
                  type="button"
                  className="pending-change__jump"
                  onClick={() => onReveal(entry.section)}
                >
                  {entry.label}
                </button>
                <Button
                  onClick={() => workspace.restore(entry.name)}
                  disabled={workspace.publishing}
                  aria-label={`Deshacer ${entry.label}`}
                >
                  Deshacer
                </Button>
              </div>
              <Typography.Text type="secondary" className="pending-change__where">
                {entry.sectionTitle}
              </Typography.Text>
              <dl className="pending-change__values">
                <dt>Publicado</dt>
                <dd>{entry.published}</dd>
                <dt>Nuevo</dt>
                <dd>{entry.next}</dd>
              </dl>
              {entry.issue !== null ? (
                <Typography.Text type="danger" role="alert">
                  {entry.issue}
                </Typography.Text>
              ) : null}
            </li>
          ))}
        </ul>
      </div>
    </aside>
  )
}
