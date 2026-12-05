import { useEffect } from 'react'
import type { DockviewApi } from 'dockview-react'

import { flushSaveLayout, scheduleSaveLayout } from '@/workspace/layout'

/**
 * Suscribe el guardado en el efecto, no en `onReady`. Dockview conserva la
 * instancia cuando StrictMode repite los efectos y no vuelve a avisar: una
 * limpieza que solo desuscribe dejaría la disposición muda.
 */
export function usePersistentLayout(api: DockviewApi | null, onActive: (api: DockviewApi) => void): void {
  useEffect(() => {
    if (api === null) return
    const subs = [
      api.onDidLayoutChange(() => scheduleSaveLayout(api)),
      api.onDidActivePanelChange(() => onActive(api)),
    ]
    onActive(api)
    const flush = () => flushSaveLayout()
    const onHide = () => {
      if (document.visibilityState === 'hidden') flush()
    }
    window.addEventListener('pagehide', flush)
    document.addEventListener('visibilitychange', onHide)
    return () => {
      flush()
      window.removeEventListener('pagehide', flush)
      document.removeEventListener('visibilitychange', onHide)
      for (const sub of subs) sub.dispose()
    }
  }, [api, onActive])
}
