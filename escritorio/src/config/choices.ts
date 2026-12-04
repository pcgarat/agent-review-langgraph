import type { EnginesAnnouncement } from '@/api/types'
import type { Choice, ParameterRow } from '@/config/catalog'
import type { DraftValue } from '@/config/draft'

const NO_ANNOUNCEMENT = 'el worker no ha anunciado sus motores'

type Engines = EnginesAnnouncement | null | undefined

/** Opciones de un dial de motor, o `undefined` si este parámetro no lo es. */
export function engineChoices(row: ParameterRow, engines: Engines): Choice[] | undefined {
  if (row.name === 'review_engine') return engineOptions(engines)
  if (row.name === 'claude_model') return cliModelOptions(engines)
  if (row.name.startsWith('llm_model_')) return roleModelOptions(row.name.slice('llm_model_'.length), engines)
  return undefined
}

function engineOptions(engines: Engines): Choice[] {
  const claude = engines?.claude
  const reason = claude == null ? NO_ANNOUNCEMENT : claude.available ? '' : claude.reason
  return [
    { value: 'llm', label: 'Personas del grafo' },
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

function roleModelOptions(role: string, engines: Engines): Choice[] {
  const llm = engines?.llm
  const fromYaml = llm?.bindings[role]
  const yamlLabel =
    llm == null ? 'El del fichero de modelos' : fromYaml ? `El del fichero (${fromYaml})` : 'El del fichero (sin modelo)'
  return [
    { value: '', label: yamlLabel },
    { value: 'off', label: 'No corre' },
    ...(llm?.models ?? []).map((value) => ({ value, label: value })),
  ]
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
    extra.push({ value: painted, label: painted === '' ? '(vacío, valor de arranque)' : `${painted} (arranque)` })
    known.add(painted)
  }
  if (typeof current === 'string' && !known.has(current)) {
    extra.push({ value: current, label: current === '' ? '(vacío)' : `${current} (actual)` })
  }
  return [...extra, ...options]
}
