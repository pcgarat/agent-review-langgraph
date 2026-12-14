import { useEffect } from 'react'
import { Alert, App, Button, Flex, Typography } from 'antd'

import type { PendingService } from '@/api/types'
import { sectionSpec, type SectionId } from '@/config/catalog'
import { displayValue } from '@/config/display'
import { useWorkspace } from '@/config/workspace'
import { applyRestarts, previewRestarts, refreshPending, restartPlan, usePending } from '@/restart/pending'
import { useSession } from '@/session/session'

interface PendingChangesProps {
  onReveal: (section: SectionId) => void
  /** Abre el log del arranque cuando el botón Reiniciar tiene que recrear. */
  onOpenLog?: () => void
}

// Las variables de `data/stack.env` que pinta el escritorio. El resto, por su nombre.
const ENV_LABEL: Record<string, string> = {
  VCS_PROVIDER: 'Proveedor',
  GITHUB_TOKEN: 'Token de GitHub',
  TWG_BBC_TOKEN: 'Token de Bitbucket',
}

// Sondeo mientras hay algo pendiente: lo quita también un reinicio hecho a mano.
const POLL_MS = 30_000

/**
 * Lista lo que aún no se ha publicado. No es un panel de Dockview: su presencia
 * sale del borrador, y meterlo en la disposición guardada lo dejaría vacío al recargar.
 */
export function PendingChanges({ onReveal, onOpenLog }: PendingChangesProps) {
  const workspace = useWorkspace()
  const { isOperador } = useSession()
  const { message } = App.useApp()
  const pending = usePending()
  const document = workspace.document
  const live = workspace.mode === 'live'
  const revision = document?.revision

  // Se pregunta al cargar y tras cada publicación (053 D10).
  useEffect(() => {
    if (live && revision !== undefined) void refreshPending()
  }, [live, revision])

  const waiting = pending.services.length > 0
  useEffect(() => {
    if (!live || !waiting) return
    const timer = window.setInterval(() => void refreshPending(), POLL_MS)
    return () => window.clearInterval(timer)
  }, [live, waiting])

  if (document === null || (workspace.pendingCount === 0 && !waiting)) return null

  const labelOf = (name: string) => workspace.rows.find((row) => row.name === name)?.label ?? name
  const preview = previewRestarts(workspace.changes, document.startup)
  const plan = restartPlan(pending.services)
  const actionable = plan.recreate || plan.restart.length > 0

  const restart = async () => {
    const result = await applyRestarts(plan.recreate ? onOpenLog : undefined)
    if (result.launch === 'failed' || result.failed.length > 0) {
      const missing = [...result.failed, ...result.skipped]
      const which = missing.length > 0 ? ` No se reinició: ${missing.join(', ')}.` : ''
      void message.error(`No se pudo reiniciar todo.${which} El log del arranque tiene el detalle.`)
    } else if (result.launch === 'busy') {
      void message.warning('Ya había un arranque en curso. Vuelve a pulsar cuando acabe.')
    } else {
      void message.success('Reiniciado. El aviso se va cuando el servidor lo confirma.')
    }
  }

  const dialEntries = workspace.changes.flatMap((name) => {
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
        undo: () => workspace.restore(name),
      },
    ]
  })
  // El proveedor y su token no son diales: van a `data/stack.env`, en la misma publicación.
  const stackEntries = workspace.stackChanges.map((change) => ({
    name: change.name,
    label: change.label,
    section: 'repositorio' as SectionId,
    sectionTitle: `${sectionSpec('repositorio').title} · data/stack.env`,
    published: change.published,
    next: change.next,
    issue: null,
    undo: () => workspace.restoreStack(change.name),
  }))
  const entries = [...stackEntries, ...dialEntries]
  const count = entries.length
  const countLabel = count === 1 ? '1 cambio' : `${count} cambios`

  return (
    <aside className="pending-panel" aria-label="Cambios sin publicar">
      <div className="pending-panel__bar">
        <Typography.Title level={5} style={{ margin: 0 }}>
          {count > 0 ? 'Sin publicar' : 'Reinicio pendiente'}
        </Typography.Title>
        {count > 0 ? <Typography.Text type="secondary">{countLabel}</Typography.Text> : null}
        {workspace.failure !== null ? (
          <Alert
            type="error"
            showIcon
            style={{ marginTop: 12 }}
            title={workspace.failure.title}
            description={workspace.failure.body}
          />
        ) : null}
        {count > 0 ? (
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
        ) : null}
        {preview.size > 0 || stackEntries.length > 0 ? (
          <Alert
            type="info"
            showIcon
            style={{ marginTop: 12 }}
            title="Al publicar habrá que reiniciar"
            description={
              <ul className="pending-restart__list">
                {stackEntries.length > 0 ? (
                  <li key="stack-env">
                    <strong>data/stack.env</strong>: {stackEntries.map((entry) => entry.label).join(', ')} (se
                    vuelven a crear los servicios que lo leen)
                  </li>
                ) : null}
                {[...preview.entries()].map(([service, dials]) => (
                  <li key={service}>
                    <strong>{service}</strong>: {dials.map(labelOf).join(', ')}
                  </li>
                ))}
              </ul>
            }
          />
        ) : null}
        {waiting ? (
          <Alert
            type="warning"
            showIcon
            style={{ marginTop: 12 }}
            title="Hay que reiniciar"
            description={
              <>
                <ul className="pending-restart__list" aria-label="Servidores por reiniciar">
                  {pending.services.map((service) => (
                    <li key={service.name}>
                      <strong>{service.name}</strong>: {reasonsText(service, labelOf)}
                      {service.restartable ? null : (
                        <>
                          {' '}
                          · a mano: <code>docker compose restart {service.name}</code>
                        </>
                      )}
                    </li>
                  ))}
                </ul>
                {actionable ? (
                  <Button
                    type="primary"
                    style={{ marginTop: 8 }}
                    onClick={() => void restart()}
                    disabled={!isOperador || pending.busy}
                    loading={pending.busy}
                  >
                    Reiniciar
                  </Button>
                ) : null}
              </>
            }
          />
        ) : null}
      </div>
      {count > 0 ? (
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
                  onClick={entry.undo}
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
      ) : null}
    </aside>
  )
}

function reasonsText(service: PendingService, labelOf: (name: string) => string): string {
  const names = service.reasons.map((reason) =>
    reason.kind === 'env' ? (ENV_LABEL[reason.name] ?? reason.name) : labelOf(reason.name),
  )
  const tail = service.action === 'recreate' ? ' (se vuelve a crear)' : ''
  return `${names.join(', ')}${tail}`
}
