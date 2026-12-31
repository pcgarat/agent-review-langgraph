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
  /** Servicios que solo leen cada dial al arrancar (053 D9). */
  startup?: Record<string, string[]>
  /** `max_tokens` que piden los adaptadores (056 D4). Sin el campo, la ficha no avisa. */
  output_budgets?: Array<{ caller: string; max_tokens: number }>
}

/** Un dato que pide reiniciar: un dial publicado o una variable de `data/stack.env`. */
export interface PendingReason {
  kind: 'dial' | 'env'
  name: string
}

/** Contrato de `GET /api/stack/pending` (ADR-0059). Nunca lleva un valor. */
export interface PendingService {
  name: string
  /** `recreate`: el entorno cambió y solo `compose up` lo aplica. */
  action: 'restart' | 'recreate'
  /** `web` no se reinicia desde el panel. */
  restartable: boolean
  reasons: PendingReason[]
}

export interface PendingView {
  available: boolean
  services: PendingService[]
}

/** Una clave de `data/stack.env` (`GET /api/stack/env`). */
export interface StackField {
  name: string
  title: string
  help: string
  /** Sección que la pinta. Sin ella, Arranque. */
  section?: 'arranque' | 'repositorio'
  generated: boolean
  secret: boolean
  set: boolean
  /** Solo si no es secreta. */
  value?: string
  /** Los últimos caracteres de un secreto, solo para quien puede cambiarlo. */
  tail?: string
  choices?: string[]
}

export interface StackEnv {
  fields: StackField[]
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
