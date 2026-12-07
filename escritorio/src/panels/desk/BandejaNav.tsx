import { useEffect, useSyncExternalStore } from 'react'
import { Alert, Button, Skeleton, Typography } from 'antd'
import type { IDockviewPanelProps } from 'dockview-react'

import { useWorkspace } from '@/config/workspace'
import { bandejaTitle, humanPauses, pauseTitle } from '@/panels/desk/bandeja'
import { getBandejaSnapshot, loadBandeja, reloadBandeja, subscribeBandeja } from '@/panels/desk/bandejaStore'
import { decisionSelection, openDecision, subscribeDecision } from '@/panels/desk/decisionSelection'
import type { PanelParams } from '@/workspace/registry'

function useIsExample(): boolean {
  try {
    return useWorkspace().mode === 'example'
  } catch {
    return false
  }
}

export function BandejaNav({ api, containerApi }: IDockviewPanelProps<PanelParams>) {
  const example = useIsExample()
  const snapshot = useSyncExternalStore(subscribeBandeja, getBandejaSnapshot)
  const selection = useSyncExternalStore(subscribeDecision, decisionSelection)
  const pauses = snapshot.view === null ? [] : humanPauses(snapshot.view.items)

  useEffect(() => {
    if (example) return
    void loadBandeja()
  }, [example])

  useEffect(() => {
    if (snapshot.view === null) return
    const title = bandejaTitle(pauses.length)
    if (api.title !== title) api.setTitle(title)
  }, [api, pauses.length, snapshot.view])

  if (example) {
    return (
      <nav className="panel-scroll section-nav" aria-label="Bandeja">
        <Typography.Text>En el ejemplo no hay decisiones.</Typography.Text>
      </nav>
    )
  }

  if (snapshot.view === null && (snapshot.status === 'idle' || snapshot.status === 'loading')) {
    return (
      <div className="panel-scroll" aria-busy="true" aria-label="Bandeja">
        <Skeleton active title paragraph={{ rows: 2 }} />
        <Skeleton active title paragraph={{ rows: 2 }} />
      </div>
    )
  }

  if (snapshot.status === 'error' && snapshot.view === null) {
    return (
      <div className="panel-scroll">
        <Alert
          type="error"
          showIcon
          title={snapshot.error ?? 'No se pudo leer la bandeja.'}
          action={
            <Button size="small" onClick={() => void reloadBandeja()}>
              Reintentar
            </Button>
          }
        />
      </div>
    )
  }

  return (
    <nav className="panel-scroll section-nav" aria-label="Bandeja">
      {snapshot.status === 'error' ? (
        <Alert
          type="error"
          showIcon
          title={snapshot.error ?? 'No se pudo leer la bandeja.'}
          action={
            <Button size="small" onClick={() => void reloadBandeja()}>
              Reintentar
            </Button>
          }
        />
      ) : null}
      {pauses.length === 0 ? (
        <Typography.Text>No hay decisiones esperando.</Typography.Text>
      ) : (
        pauses.map((item) => {
          const current =
            selection !== null &&
            selection.reviewKey === item.review_key &&
            selection.pauseId === item.pause_id
          return (
            <button
              key={`${item.review_key}:${item.pause_id}`}
              type="button"
              className="section-button"
              aria-current={current ? 'true' : undefined}
              onClick={() =>
                openDecision(containerApi, { reviewKey: item.review_key, pauseId: item.pause_id })
              }
            >
              <span>{pauseTitle(item)}</span>
            </button>
          )
        })
      )}
    </nav>
  )
}
