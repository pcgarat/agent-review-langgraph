/** Documento `models_registry` que edita la sección (056).

El borrador del escritorio sigue siendo el JSON del dial. Estas funciones lo
leen y lo parchean sin reordenar lo que el operador no ha tocado.
*/

export const MODEL_KINDS = ['chat', 'embedding', 'rerank', 'tts', 'stt'] as const
export type ModelKind = (typeof MODEL_KINDS)[number]

export const OUTPUT_BUDGET_PARAMS = ['max_tokens', 'max_completion_tokens'] as const
export type OutputBudgetParam = (typeof OUTPUT_BUDGET_PARAMS)[number]

export const JSON_MODES = ['', 'json_object', 'json_schema'] as const

const CAP_FIELDS = ['context_window', 'max_output_tokens'] as const
export type CapField = (typeof CAP_FIELDS)[number]

const NAMED_FIELDS = [
  'reasoning_min_max_tokens',
  'max_output_tokens',
  'context_window',
  'output_budget_param',
  'json_mode',
  'api_model',
  'api_key',
  'base_url',
  'timeout_s',
  'provider',
  'kind',
  'params',
  'defaults',
] as const

export interface RegistryObject {
  version: 1
  providers: Record<string, Record<string, unknown>>
  models: Record<string, Record<string, unknown>>
  [key: string]: unknown
}

export interface CapSuggestion {
  context_window: number | null
  max_output_tokens: number | null
}

export interface CapDiff {
  field: CapField
  declared: number
  suggested: number
}

export interface OutputBudget {
  caller: string
  max_tokens: number
}

export interface RoleUse {
  id: string
  title: string
  dial: string
}

function isObject(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
}

function unwrap(value: unknown): unknown {
  if (typeof value !== 'string') return value
  try {
    return JSON.parse(value) as unknown
  } catch {
    return value
  }
}

function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T
}

/** `null` si el documento no se puede editar (JSON roto, `bindings` o un mapa que no lo es). */
export function readRegistry(value: unknown): RegistryObject | null {
  const raw = unwrap(value)
  if (!isObject(raw) || 'bindings' in raw) return null
  if (raw.providers !== undefined && !isObject(raw.providers)) return null
  if (raw.models !== undefined && !isObject(raw.models)) return null
  const providers = isObject(raw.providers) ? raw.providers : {}
  const models = isObject(raw.models) ? raw.models : {}
  for (const body of Object.values(providers)) if (!isObject(body)) return null
  for (const body of Object.values(models)) if (!isObject(body)) return null
  return { ...raw, version: 1, providers, models } as RegistryObject
}

export function registryText(document: RegistryObject): string {
  return JSON.stringify(document, null, 2)
}

export function providerNames(document: RegistryObject): string[] {
  return Object.keys(document.providers)
}

export function modelNames(document: RegistryObject): string[] {
  return Object.keys(document.models)
}

/** URL del proveedor y nombre en la API: lo que cambia la sugerencia del catálogo. */
export function catalogIdentity(document: RegistryObject): string {
  const providers = providerNames(document)
    .map((name) => `${name}:${textField(document.providers[name] ?? {}, 'base_url')}`)
    .join('|')
  const models = modelNames(document)
    .map((name) => {
      const body = document.models[name] ?? {}
      return `${name}:${textField(body, 'provider')}:${textField(body, 'api_model')}`
    })
    .join('|')
  return `${providers}#${models}`
}

export function modelsUsingProvider(document: RegistryObject, provider: string): string[] {
  return modelNames(document).filter(
    (name) => textField(document.models[name] ?? {}, 'provider') === provider,
  )
}

export function textField(body: Record<string, unknown>, key: string): string {
  const value = body[key]
  return typeof value === 'string' || typeof value === 'number' ? String(value) : ''
}

export function numberField(body: Record<string, unknown>, key: string): number | null {
  const value = body[key]
  return typeof value === 'number' && Number.isFinite(value) ? value : null
}

export function kindOf(body: Record<string, unknown>): ModelKind {
  const value = body.kind
  return MODEL_KINDS.includes(value as ModelKind) ? (value as ModelKind) : 'chat'
}

export function budgetParamOf(body: Record<string, unknown>): OutputBudgetParam {
  const value = body.output_budget_param
  return value === 'max_completion_tokens' ? value : 'max_tokens'
}

export function jsonModeOf(body: Record<string, unknown>): (typeof JSON_MODES)[number] {
  const value = body.json_mode
  return value === 'json_object' || value === 'json_schema' ? value : ''
}

export function pairsOf(body: Record<string, unknown>, key: 'defaults' | 'params'): Array<[string, string]> {
  const value = body[key]
  if (!isObject(value)) return []
  return Object.entries(value).map(([name, item]) => [name, item == null ? '' : String(item)])
}

/**
 * Entero o decimal, con signo opcional. `01` y `1e2` se quedan como texto.
 * Vacío no se publica.
 */
export function pairValue(raw: string): string | number | null {
  const text = raw.trim()
  if (text === '') return null
  if (!/^-?(?:0|[1-9]\d*)(?:\.\d+)?$/.test(text)) return text
  return text.includes('.') ? Number(text) : Number(text)
}

export function optionalNumber(raw: string, integer: boolean): number | null | 'invalid' {
  const text = raw.trim()
  if (text === '') return null
  const pattern = integer ? /^(?:0|[1-9]\d*)$/ : /^(?:0|[1-9]\d*)(?:\.\d+)?$/
  if (!pattern.test(text)) return 'invalid'
  return Number(text)
}

export function apiKeyIssue(value: string): string | null {
  const text = value.trim()
  if (text === '' || /^\$\{[A-Za-z_][A-Za-z0-9_]*\}$/.test(text)) return null
  return 'Solo una referencia ${VAR}.'
}

function withProvider(
  document: RegistryObject,
  name: string,
  body: Record<string, unknown>,
): RegistryObject {
  const next = clone(document)
  next.providers[name] = body
  return next
}

function withModel(document: RegistryObject, name: string, body: Record<string, unknown>): RegistryObject {
  const next = clone(document)
  next.models[name] = body
  return next
}

export function setProviderField(
  document: RegistryObject,
  name: string,
  key: string,
  value: unknown,
): RegistryObject {
  const body = { ...(document.providers[name] ?? {}) }
  if (value === null || value === '') delete body[key]
  else body[key] = value
  return withProvider(document, name, body)
}

export function setModelField(
  document: RegistryObject,
  name: string,
  key: string,
  value: unknown,
): RegistryObject {
  const body = { ...(document.models[name] ?? {}) }
  if (value === null || value === '') delete body[key]
  else body[key] = value
  return withModel(document, name, body)
}

export function setPairs(
  document: RegistryObject,
  scope: 'provider' | 'model',
  name: string,
  key: 'defaults' | 'params',
  pairs: ReadonlyArray<readonly [string, string]>,
): RegistryObject | { error: string } {
  const stored: Record<string, string | number> = {}
  for (const [rawKey, rawValue] of pairs) {
    const pairKey = rawKey.trim()
    if (pairKey === '' && rawValue.trim() === '') continue
    if (pairKey === '' || rawValue.trim() === '') return { error: 'Cada par necesita clave y valor.' }
    if (pairKey in stored) return { error: `La clave ${pairKey} está repetida.` }
    const value = pairValue(rawValue)
    if (value === null) return { error: 'Cada par necesita clave y valor.' }
    stored[pairKey] = value
  }
  return scope === 'provider'
    ? setProviderField(document, name, key, Object.keys(stored).length === 0 ? null : stored)
    : setModelField(document, name, key, Object.keys(stored).length === 0 ? null : stored)
}

export function addProvider(document: RegistryObject, name: string): RegistryObject | { error: string } {
  const key = name.trim()
  if (key === '') return { error: 'El proveedor necesita un nombre.' }
  if (key in document.providers) return { error: `Ya hay un proveedor ${key}.` }
  const next = clone(document)
  next.providers[key] = { protocol: 'openai', base_url: '', api_key: '', timeout_s: 60 }
  return next
}

export function addModel(
  document: RegistryObject,
  name: string,
  provider: string,
): RegistryObject | { error: string } {
  const key = name.trim()
  if (key === '') return { error: 'El modelo necesita una clave.' }
  if (key in document.models) return { error: `Ya hay un modelo ${key}.` }
  if (!(provider in document.providers)) return { error: 'Elige un proveedor declarado.' }
  const next = clone(document)
  next.models[key] = { provider, kind: 'chat' }
  return next
}

export function deleteProvider(document: RegistryObject, name: string): RegistryObject {
  const next = clone(document)
  delete next.providers[name]
  return next
}

export function deleteModel(document: RegistryObject, name: string): RegistryObject {
  const next = clone(document)
  delete next.models[name]
  return next
}

/** Conserva el orden del resto de modelos. */
export function renameModel(
  document: RegistryObject,
  from: string,
  to: string,
): RegistryObject | { error: string } {
  const key = to.trim()
  if (key === '') return { error: 'El modelo necesita una clave.' }
  if (key === from) return document
  if (!(from in document.models)) return { error: `No está el modelo ${from}.` }
  if (key in document.models) return { error: `Ya hay un modelo ${key}.` }
  const next = clone(document)
  const models: Record<string, Record<string, unknown>> = {}
  for (const [name, body] of Object.entries(document.models)) {
    models[name === from ? key : name] = body
  }
  next.models = models
  return next
}

export function chatsWithoutWindow(document: RegistryObject): string[] {
  return Object.entries(document.models)
    .filter(([, body]) => kindOf(body) === 'chat' && numberField(body, 'context_window') === null)
    .map(([name]) => name)
}

export function rolesUsingModel(
  modelKey: string,
  dials: Record<string, unknown>,
  specs: readonly { id: string; title: string; model: string }[],
): RoleUse[] {
  return specs
    .filter((spec) => String(dials[spec.model] ?? '') === modelKey)
    .map((spec) => ({ id: spec.id, title: spec.title, dial: spec.model }))
}

function capOf(suggestion: CapSuggestion, field: CapField): number | null {
  const value = suggestion[field]
  return typeof value === 'number' && Number.isFinite(value) ? value : null
}

/** Rellena solo ventanas y techos vacíos. No mira `kind`. */
export function fillEmptyCaps(
  document: RegistryObject,
  suggestions: Readonly<Record<string, CapSuggestion | null>>,
): RegistryObject {
  let next = document
  for (const [name, suggestion] of Object.entries(suggestions)) {
    if (suggestion === null || !(name in next.models)) continue
    for (const field of CAP_FIELDS) {
      const suggested = capOf(suggestion, field)
      if (suggested === null || numberField(next.models[name] ?? {}, field) !== null) continue
      next = setModelField(next, name, field, suggested)
    }
  }
  return next
}

/** Donde el declarado y la sugerencia son números distintos. */
export function capDiffs(body: Record<string, unknown>, suggestion: CapSuggestion | null): CapDiff[] {
  if (suggestion === null) return []
  const diffs: CapDiff[] = []
  for (const field of CAP_FIELDS) {
    const declared = numberField(body, field)
    const suggested = capOf(suggestion, field)
    if (declared !== null && suggested !== null && declared !== suggested) {
      diffs.push({ field, declared, suggested })
    }
  }
  return diffs
}

export function applyCapDiffs(
  document: RegistryObject,
  name: string,
  diffs: readonly CapDiff[],
): RegistryObject {
  return diffs.reduce(
    (current, diff) => setModelField(current, name, diff.field, diff.suggested),
    document,
  )
}

export function budgetsOverCeiling(ceiling: number | null, budgets: readonly OutputBudget[]): OutputBudget[] {
  if (ceiling === null) return []
  return budgets.filter((budget) => budget.max_tokens > ceiling)
}

export function blameRegistryError(message: string): { model?: string; provider?: string; field?: string } {
  const model = message.match(/el modelo '([^']+)'/)?.[1]
  const providerField = message.match(/providers\.([^.]+)\.(\w+)/)
  if (providerField !== null) {
    return { model, provider: providerField[1], field: providerField[2] }
  }
  const dotted = message.match(/models\.([^.[\s]+)\.(\w+)/)
  if (dotted !== null) return { model: dotted[1], field: dotted[2] }
  if (model !== undefined && /proveedor|\bprovider\b/.test(message)) return { model, field: 'provider' }
  const field = NAMED_FIELDS.find((name) => message.includes(name))
  return { model, field }
}
