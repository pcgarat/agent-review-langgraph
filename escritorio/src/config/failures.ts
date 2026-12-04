import { ApiError } from '@/api/client'

export interface SaveFailure {
  title: string
  body: string
  reload: boolean
}

interface ErrorDetail {
  detail?: unknown
  revision?: unknown
  stale?: unknown
  field?: unknown
}

/** FastAPI envuelve `HTTPException(status, {detail, ...})` otra vez en `detail`. */
function nestedDetail(error: ApiError): ErrorDetail {
  const outer = error.detail
  if (outer !== null && typeof outer === 'object' && 'detail' in outer) {
    const inner = (outer as ErrorDetail).detail
    if (inner !== null && typeof inner === 'object') return inner as ErrorDetail
    if (typeof inner === 'string') return { detail: inner }
  }
  return {}
}

export function describeSaveFailure(error: unknown): SaveFailure {
  if (error instanceof ApiError) {
    const inner = nestedDetail(error)
    const reason = typeof inner.detail === 'string' ? inner.detail : ''

    if (error.status === 409 && inner.stale === true) {
      return {
        title: 'Esta ficha es de otra versión',
        body: 'Se pintó con valores de arranque distintos. Recarga antes de publicar, para no guardar un valor que no elegiste.',
        reload: true,
      }
    }

    if (error.status === 409 && typeof inner.revision === 'number') {
      return {
        title: 'Alguien publicó antes',
        body: `La revisión vigente es la ${inner.revision}. Recarga, revisa lo publicado y vuelve a aplicar tus cambios.`,
        reload: true,
      }
    }

    if (error.status === 409) {
      return {
        title: 'La revisión cambió',
        body: reason === '' ? 'El documento se movió mientras editabas. Recarga.' : reason,
        reload: true,
      }
    }

    if (error.status === 400) {
      return {
        title: 'Hay un valor que no encaja',
        body: reason === '' ? 'El servidor rechazó el formulario.' : reason,
        reload: false,
      }
    }

    if (error.status === 403) {
      return {
        title: 'Tu rol no puede publicar',
        body: 'Publicar la configuración es del rol operador.',
        reload: false,
      }
    }

    if (error.status === 503) {
      return {
        title: 'No se pudo guardar',
        body: 'El almacén no respondió. No se escribió nada.',
        reload: false,
      }
    }
  }

  const message = error instanceof Error && error.message.trim() !== '' ? error.message : ''
  return {
    title: 'No se pudo publicar',
    body: message === '' ? 'No se pudo hablar con el servicio.' : message,
    reload: false,
  }
}
