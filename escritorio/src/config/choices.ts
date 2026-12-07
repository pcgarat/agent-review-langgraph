import type { EnginesAnnouncement } from '@/api/types'
import type { Choice, ParameterRow } from '@/config/catalog'
import type { DraftValue } from '@/config/draft'
import { kindOf, modelNames, readRegistry } from '@/config/registryDocument'

const NO_ANNOUNCEMENT = 'el worker no ha anunciado sus motores'

type Engines = EnginesAnnouncement | null | undefined

/**
 * Opciones de un dial de motor, o `undefined` si este parámetro no lo es.
 * Los modelos de rol salen del registro (`registry`): el anuncio solo añade
 * los que el worker ya ve y el borrador todavía no.
 */
export function engineChoices(
  row: ParameterRow,
  engines: Engines,
  registry?: unknown,
): Choice[] | undefined {
  if (row.name === 'review_engine') return engineOptions(engines)
  if (row.name === 'claude_model') return cliModelOptions(engines)
  if (row.name.startsWith('llm_model_')) return roleModelOptions(engines, registry)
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

function roleModelOptions(engines: Engines, registry: unknown): Choice[] {
  // Vacío y `off` no corren. El selector ofrece uno: `off`, que es lo que
  // escribe el interruptor. Un vacío ya publicado se ve igual, ficha apagada.
  return [
    { value: 'off', label: 'No corre' },
    ...roleModelNames(engines, registry).map((value) => ({ value, label: value })),
  ]
}

/** Modelos chat del registro, y después los que solo trae el anuncio. */
function roleModelNames(engines: Engines, registry: unknown): string[] {
  const announced = (engines?.llm?.models ?? []).filter((value) => value.trim() !== '')
  const seen = new Set<string>()
  const names: string[] = []
  for (const value of [...chatModelNames(registry), ...announced]) {
    if (seen.has(value)) continue
    seen.add(value)
    names.push(value)
  }
  return names
}

function chatModelNames(registry: unknown): string[] {
  const document = readRegistry(registry)
  if (document === null) return []
  return modelNames(document).filter((name) => kindOf(document.models[name] ?? {}) === 'chat')
}

/** Modelo que corre. Vacío y `off` no corren. */
export function shownRoleModel(dial: unknown): string | null {
  const choice = typeof dial === 'string' ? dial.trim() : ''
  if (choice === '' || choice === 'off') return null
  return choice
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
