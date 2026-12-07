import { api, ApiError } from '@/api/client'
import {
  beginLaunch,
  describeStackError,
  endLaunch,
  note,
  pollStackLog,
  showCurrentLaunch,
} from '@/stackLog/store'

export type LaunchOutcome = 'ok' | 'busy' | 'failed'

/**
 * «Arrancar el resto» con su log (052). Lo usan Arranque y el botón Reiniciar
 * del panel de cambios (053 D12). `onOpen` abre el panel del log cuando ya está
 * vacío.
 */
export async function launchStack(onOpen?: () => void): Promise<LaunchOutcome> {
  // `beginLaunch` vacía el log antes de abrir el panel; luego lee qué arranque ocultar.
  const ready = beginLaunch()
  onOpen?.()
  await ready
  note('Pido el arranque: POST /api/stack/up')
  const started = performance.now()
  const seconds = () => ((performance.now() - started) / 1000).toFixed(1)
  try {
    await api.post('/api/stack/up', {})
    note(`El servidor respondió 200 en ${seconds()} s: perfil arrancado`)
    return 'ok'
  } catch (error) {
    if (error instanceof ApiError && error.status === 409) {
      showCurrentLaunch()
      note('Ya había un arranque en curso: el log enseña ese.', 'error')
      return 'busy'
    }
    note(`El arranque falló tras ${seconds()} s. ${describeStackError(error)}`, 'error')
    return 'failed'
  } finally {
    endLaunch()
    void pollStackLog()
  }
}
