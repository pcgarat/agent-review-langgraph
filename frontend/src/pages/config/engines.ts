/**
 * Opciones de la sección «Motor» según el anuncio del worker (036 D4, D14).
 *
 * El servidor rechaza con `400` un motor o un modelo que el worker no puede
 * montar; aquí se pintan deshabilitados con el motivo para no tener que guardar
 * para enterarse. Sin anuncio (worker caído), las opciones siguen ahí: lo
 * publicado tiene que verse, y el guardado dirá lo que no se puede.
 */

import type { EnginesAnnouncement } from '@/api/types/config'

import { dialSpec } from './catalog'

export interface DialChoice {
  value: string
  label: string
  disabled?: boolean
}

type Engines = EnginesAnnouncement | null | undefined

const NO_ANNOUNCEMENT = 'el worker no ha anunciado sus motores'

/** Opciones de un dial de «Motor», o `undefined` si el dial no es de esa sección. */
export function engineChoices(name: string, engines: Engines): DialChoice[] | undefined {
  if (name === 'review_engine') return engineOptions(engines)
  if (name === 'claude_model') return cliModelOptions(engines)
  if (name.startsWith('llm_model_')) return roleModelOptions(name.slice('llm_model_'.length), engines)
  return undefined
}

function engineOptions(engines: Engines): DialChoice[] {
  const claude = engines?.claude
  const reason = claude == null ? NO_ANNOUNCEMENT : claude.available ? '' : claude.reason
  return [
    { value: 'llm', label: 'llm — personas del grafo' },
    {
      value: 'claude',
      label: reason ? `claude — ${reason}` : 'claude — CLI en claude-runner',
      disabled: reason !== '',
    },
  ]
}

function cliModelOptions(engines: Engines): DialChoice[] {
  const announced = engines?.claude
  return (dialSpec('claude_model')?.options ?? []).map((value) => {
    const base = value === 'claude' ? 'claude (Anthropic)' : `${value} (clúster)`
    if (announced == null) return { value, label: base }
    if (!announced.available) return { value, label: `${base} — ${announced.reason}`, disabled: true }
    const state = announced.models[value]
    if (state === undefined) return { value, label: `${base} — no anunciado`, disabled: true }
    if (!state.available) return { value, label: `${base} — ${state.reason}`, disabled: true }
    if (state.warning) return { value, label: `${base} — ${state.warning}` }
    return { value, label: base }
  })
}

function roleModelOptions(role: string, engines: Engines): DialChoice[] {
  const llm = engines?.llm
  const fromYaml = llm?.bindings[role]
  const yamlLabel =
    llm == null ? 'del YAML' : fromYaml ? `del YAML (${fromYaml})` : 'del YAML (sin modelo)'
  return [
    { value: '', label: yamlLabel },
    { value: 'off', label: 'off — el rol no corre' },
    ...(llm?.models ?? []).map((value) => ({ value, label: value })),
  ]
}

/**
 * ¿Se ve este dial con el motor elegido en el borrador? Los modelos del otro
 * motor se ocultan: se guardan igual, pero no deciden nada mientras tanto.
 */
export function visibleWithEngine(name: string, engine: unknown): boolean {
  const owner = dialSpec(name)?.engine
  return owner === undefined || owner === engine
}
