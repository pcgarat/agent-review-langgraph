/** Contrato de `GET /api/config` y `POST /config`. El servidor no manda nombres ni ayudas. */

export type Role = 'lector' | 'operador'

export interface SessionUser {
  user: string
  role: Role
}

export interface DialPin {
  review_key: string
  revision: number
}

export interface CliModelState {
  available: boolean
  reason: string
  warning: string
}

export interface EnginesAnnouncement {
  llm: {
    available: boolean
    reason: string
    models: string[]
    bindings: Record<string, string | null>
  }
  claude: {
    available: boolean
    reason: string
    models: Record<string, CliModelState>
  }
  updated_at: string
}

export interface ConfigDocument {
  revision: number
  /** El documento guardado: todos los diales con su valor. */
  values: Record<string, unknown>
  /** Valor publicado de cada dial; el default del código si falta en `values`. */
  initial: Record<string, unknown>
  /** Default del código de cada dial: lo que pone «Valor de fábrica». */
  factory?: Record<string, unknown>
  actor: string
  updated_at: string | null
  pins?: DialPin[]
  engines?: EnginesAnnouncement | null
  /** Variables que siguen en el entorno. Sin anuncio, `items` va vacío. */
  deployment?: DeploymentView
}

export interface DeploymentItem {
  name: string
  label: string
  help: string
  section: string
  group: string
  kind: 'value' | 'secret'
  value?: string
  configured?: boolean
}

export interface DeploymentView {
  announced: boolean
  items: DeploymentItem[]
}
