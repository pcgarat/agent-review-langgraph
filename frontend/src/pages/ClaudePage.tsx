import { CAlert } from '@coreui/react'

import type { ConfigDocument } from '@/api/types/config'
import { useSession } from '@/session/session'

import { ClaudeTokenForm } from './claude/ClaudeTokenForm'
import { useConfigQuery } from './config/useConfig'
import './claude/claude.scss'

/** Valor publicado de un dial: el override o, si no hay o está bloqueado, el inicial. */
function published(document: ConfigDocument, name: string): string {
  const override = document.locked.includes(name) ? undefined : document.values[name]
  return String(override ?? document.initial[name] ?? '')
}

/**
 * Por qué la sesión no se está usando, o `null` si sí (036).
 *
 * El destino del CLI ya no se elige aquí: es el dial `claude_model` de
 * Configuración. El token se puede guardar igual, para tenerlo listo.
 */
function unusedReason(document: ConfigDocument | undefined): string | null {
  if (document === undefined) return null
  const engine = published(document, 'review_engine')
  if (engine !== '' && engine !== 'claude') {
    return `El motor publicado es ${engine}: las reviews nuevas no usan el CLI.`
  }
  const model = published(document, 'claude_model')
  if (model !== '' && model !== 'claude') {
    return `El modelo del CLI publicado es ${model}, del clúster: no usa esta sesión.`
  }
  return null
}

/**
 * Sesión de Claude (029, S8).
 *
 * El sidebar ya esconde el enlace para un `lector` y el servidor respondería
 * `403`, pero la ruta sigue siendo accesible por URL: si alguien llega, se le
 * dice por qué no hay formulario en vez de enseñarle un campo que no puede usar.
 */
export function ClaudePage() {
  const { isOperador } = useSession()
  const config = useConfigQuery()

  if (!isOperador) {
    return (
      <CAlert color="info" className="py-2 small">
        Tu rol es <strong>lector</strong>: guardar el token del CLI es del rol operador.
      </CAlert>
    )
  }

  const unused = unusedReason(config.data)

  return (
    <>
      <p className="eyebrow mb-3">
        Solo el rol operador. El motor y el modelo del CLI se eligen en Configuración, sección
        Motor. Con el modelo claude, las reviews paradas por falta de sesión vuelven a la cola al
        guardar el token.
      </p>
      {unused === null ? null : (
        <CAlert color="info" className="py-2 small" data-testid="session-unused">
          {unused} El token se guarda igual y se usará cuando se elija claude en Configuración.
        </CAlert>
      )}
      <ClaudeTokenForm />
    </>
  )
}
