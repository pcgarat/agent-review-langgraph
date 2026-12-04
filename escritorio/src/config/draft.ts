import type { ConfigDocument } from '@/api/types'
import { PARAMETERS, type ControlKind, type ParameterRow } from '@/config/catalog'

/** Lo que edita la persona: texto, o `true`/`false` si es un interruptor. */
export type DraftValue = string | boolean

export type Draft = Record<string, DraftValue>

export interface FormState {
  revision: number
  values: Draft
}

function shownRaw(document: ConfigDocument, name: string): unknown {
  if (document.locked.includes(name)) return document.initial[name]
  const override = document.values[name]
  return override === undefined ? document.initial[name] : override
}

export function seedForm(document: ConfigDocument, rows: readonly ParameterRow[]): FormState {
  const values: Draft = {}
  for (const row of rows) {
    const shown = shownRaw(document, row.name)
    values[row.name] = row.kind === 'bool' ? shown === true : shown == null ? '' : String(shown)
  }
  return { revision: document.revision, values }
}

export function isPristine(kind: ControlKind, value: DraftValue | undefined, initial: unknown): boolean {
  if (kind === 'bool') return (value === true) === (initial === true)
  const text = typeof value === 'string' ? value.trim() : String(value ?? '')
  if (kind === 'number') {
    if (text === '' || !Number.isFinite(Number(text))) return false
    return Number(text) === Number(initial)
  }
  if (kind === 'tokens') return sameTokens(text, String(initial ?? ''))
  return text === String(initial ?? '')
}

function sameTokens(left: string, right: string): boolean {
  const a = left.split(',').map((item) => item.trim()).filter(Boolean)
  const b = right.split(',').map((item) => item.trim()).filter(Boolean)
  if (a.length !== b.length) return false
  return a.every((token, index) => token === b[index])
}

/** Lo que cambiaría al publicar, comparado con lo publicado y no con el arranque. */
export function changedNames(
  state: FormState,
  document: ConfigDocument,
  rows: readonly ParameterRow[],
): string[] {
  return rows
    .filter((row) => {
      if (document.locked.includes(row.name)) return false
      return !isPristine(row.kind, state.values[row.name], shownRaw(document, row.name))
    })
    .map((row) => row.name)
}

export interface SavePayload {
  revision: number
  values: Record<string, unknown>
  initial: Record<string, unknown>
}

/**
 * El formulario entero, menos los bloqueados.
 * El servidor rechaza un dial del catálogo que no llegue. Los números viajan
 * como texto: un entero vacío no es `0`.
 */
export function savePayload(
  state: FormState,
  document: ConfigDocument,
  rows: readonly ParameterRow[],
): SavePayload {
  const values: Record<string, unknown> = {}
  for (const row of rows) {
    if (document.locked.includes(row.name)) continue
    const value = state.values[row.name]
    values[row.name] = row.kind === 'bool' ? value === true : String(value ?? '').trim()
  }
  return { revision: state.revision, values, initial: document.initial }
}

/** Error local, o `null` si el valor se puede publicar. Un bloqueado no se valida. */
export function localIssue(row: ParameterRow, value: DraftValue | undefined, initial: unknown): string | null {
  if (row.kind === 'bool' || row.kind === 'text' || row.kind === 'tokens' || row.kind === 'enum') {
    return null
  }
  const text = typeof value === 'string' ? value.trim() : ''
  if (text === '' || !Number.isFinite(Number(text))) return 'Escribe un número.'
  const number = Number(text)
  if (row.integer && !Number.isInteger(number)) return 'Tiene que ser un entero.'
  if (number < 0) return 'No puede ser negativo.'
  if (row.canDisable && number === 0) return null
  if (isPristine('number', text, initial)) return null
  const bounds = row.bounds ?? PARAMETERS[row.name]?.bounds
  if (bounds !== undefined && (number < bounds.min || number > bounds.max)) {
    return `Entre ${bounds.min} y ${bounds.max}.`
  }
  if (row.canDisable && number < 1) return 'Con el tope activo, al menos 1.'
  return null
}

/** Conserva el orden anterior y añade al final lo nuevo. */
export function mergeTokens(previous: string, selected: readonly string[]): string {
  const prev = previous.split(',').map((item) => item.trim()).filter(Boolean)
  const set = new Set(selected)
  const kept = prev.filter((token) => set.has(token))
  const added = selected.filter((token) => !prev.includes(token))
  return [...kept, ...added].join(',')
}
