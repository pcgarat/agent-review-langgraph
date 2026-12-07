/** Configuración publicada de los diales (`GET /api/config`, iniciativa 027). */

/** Revisión de diales fijada por una review en curso (spec 029, P9). */
export interface DialPin {
  review_key: string
  revision: number
}

/** Un modelo del CLI tal como lo anuncia el worker. */
export interface CliModelState {
  available: boolean
  reason: string
  /** Se puede elegir, pero sus reviews esperarán (p. ej. sin sesión de Claude). */
  warning: string
}

/**
 * Anuncio del worker (`reviews:worker:engines`, 036 D4): qué motores y modelos
 * puede montar ahora.
 */
export interface EnginesAnnouncement {
  llm: {
    available: boolean
    reason: string
    /** Modelos de chat del registro publicado. */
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
  /** Solo las claves que se apartan del valor inicial. */
  values: Record<string, unknown>
  initial: Record<string, unknown>
  actor: string
  updated_at: string | null
  pins?: DialPin[]
  /** `null` si el worker no ha anunciado en los últimos 180 s. */
  engines?: EnginesAnnouncement | null
  /** `max_tokens` que piden los adaptadores (056). La SPA no lo pinta. */
  output_budgets?: Array<{ caller: string; max_tokens: number }>
}
