/**
 * Cómo se lee el motor y los modelos de una review (036).
 *
 * `models` llega por rol; con el motor `claude` hay uno solo, `cli`. Un rol en
 * `null` no corre (apagado o sin modelo en el YAML).
 */

import type { ReviewChoice } from '@/api/types/state'

/** Rol del modelo con el motor `claude`: el del CLI. */
const CLI_ROLE = 'cli'

/** `llm`, `claude · deepseek-v4-flash` o `''` si la review no lo dice. */
export function engineLabel(choice: ReviewChoice): string {
  const engine = choice.engine ?? ''
  if (engine === '') return ''
  const cli = choice.models?.[CLI_ROLE]
  return engine === 'claude' && cli ? `claude · ${cli}` : engine
}

/** Modelo de cada rol en una línea, para el `title` o la ficha. */
export function modelsSummary(choice: ReviewChoice): string {
  return Object.entries(choice.models ?? {})
    .filter(([role]) => role !== CLI_ROLE)
    .map(([role, model]) => `${role}: ${model ?? 'sin modelo'}`)
    .join(' · ')
}

/** Modelo de un rol, `sin modelo` si no corre, o `undefined` si no se sabe. */
export function modelOf(choice: ReviewChoice, role: string): string | undefined {
  const models = choice.models ?? {}
  if (!(role in models)) return undefined
  return models[role] ?? 'sin modelo'
}
