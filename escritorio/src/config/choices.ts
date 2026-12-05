import type { EnginesAnnouncement } from '@/api/types'
import type { Choice, ParameterRow } from '@/config/catalog'
import type { DraftValue } from '@/config/draft'

const NO_ANNOUNCEMENT = 'el worker no ha anunciado sus motores'

type Engines = EnginesAnnouncement | null | undefined

/** Opciones de un dial de motor, o `undefined` si este parámetro no lo es. */
export function engineChoices(row: ParameterRow, engines: Engines): Choice[] | undefined {
  if (row.name === 'review_engine') return engineOptions(engines)
  if (row.name === 'claude_model') return cliModelOptions(engines)
  if (row.name.startsWith('llm_model_')) return roleModelOptions(engines)
  return undefined
}

function engineOptions(engines: Engines): Choice[] {
  const claude = engines?.claude
  const reason = claude == null ? NO_ANNOUNCEMENT : claude.available ? '' : claude.reason
  return [
    { value: 'llm', label: 'Revisores del grafo' },
    {
      value: 'claude',
      label: reason === '' ? 'Claude (skill)' : `Claude — ${reason}`,
      disabled: reason !== '',
    },
  ]
}

function cliModelOptions(engines: Engines): Choice[] {
  const announced = engines?.claude
  const known = ['claude', 'deepseek-v4-flash', 'glm5.3-flash']
  return known.map((value) => {
    const base = value === 'claude' ? 'Claude (Anthropic)' : `${value} (clúster)`
    if (announced == null) return { value, label: base }
    if (!announced.available) return { value, label: `${base} — ${announced.reason}`, disabled: true }
    const state = announced.models[value]
    if (state === undefined) return { value, label: `${base} — no anunciado`, disabled: true }
    if (!state.available) return { value, label: `${base} — ${state.reason}`, disabled: true }
    if (state.warning) return { value, label: `${base} — ${state.warning}` }
    return { value, label: base }
  })
}

function roleModelOptions(engines: Engines): Choice[] {
  return (engines?.llm?.models ?? []).map((value) => ({ value, label: value }))
}

/** Modelo que corre: el dial, o el del fichero si el dial está vacío. `off` no corre. */
export function shownRoleModel(dial: unknown, fromFile: string | null): string | null {
  const choice = typeof dial === 'string' ? dial.trim() : ''
  if (choice === '') return fromFile
  if (choice === 'off') return null
  return choice
}

export function fileModel(role: string, engines: Engines): string | null {
  const binding = engines?.llm?.bindings[role]
  return typeof binding === 'string' && binding.trim() !== '' ? binding : null
}

/** El modelo efectivo sigue en la lista aunque el anuncio ya no lo traiga. */
export function withShownModel(options: readonly Choice[], shown: string | null): Choice[] {
  if (shown === null || shown === '' || options.some((option) => option.value === shown)) {
    return [...options]
  }
  return [{ value: shown, label: shown }, ...options]
}

/**
 * El valor pintado tiene que seguir en la lista aunque el anuncio ya no lo traiga.
 * Si no, el desplegable mostraría otra opción y parecería un cambio.
 */
export function withCurrent(
  options: readonly Choice[],
  current: DraftValue | undefined,
  initial: unknown,
): Choice[] {
  const known = new Set(options.map((option) => option.value))
  const extra: Choice[] = []
  const painted = String(initial ?? '')
  if (!known.has(painted)) {
    extra.push({ value: painted, label: painted === '' ? '(vacío, valor publicado)' : `${painted} (publicado)` })
    known.add(painted)
  }
  if (typeof current === 'string' && !known.has(current)) {
    extra.push({ value: current, label: current === '' ? '(vacío)' : `${current} (actual)` })
  }
  return [...extra, ...options]
}
