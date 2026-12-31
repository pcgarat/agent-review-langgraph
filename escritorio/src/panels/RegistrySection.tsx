import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Alert, App, Button, Card, Flex, Input, Modal, Select, Typography } from 'antd'

import { api, ApiError } from '@/api/client'
import { isPristine } from '@/config/draft'
import {
  addModel,
  addProvider,
  apiKeyIssue,
  applyCapDiffs,
  blameRegistryError,
  budgetParamOf,
  budgetsOverCeiling,
  capDiffs,
  catalogIdentity,
  chatsWithoutWindow,
  deleteModel,
  deleteProvider,
  fillEmptyCaps,
  jsonModeOf,
  JSON_MODES,
  kindOf,
  MODEL_KINDS,
  modelNames,
  modelsUsingProvider,
  numberField,
  optionalNumber,
  OUTPUT_BUDGET_PARAMS,
  pairsOf,
  providerNames,
  readRegistry,
  registryText,
  renameModel,
  rolesUsingModel,
  setModelField,
  setPairs,
  setProviderField,
  textField,
  type CapDiff,
  type CapSuggestion,
  type OutputBudget,
  type RegistryObject,
  type RoleUse,
} from '@/config/registryDocument'
import { NODE_SPECS } from '@/config/nodes'
import { useWorkspace } from '@/config/workspace'
import type { ListedRow } from '@/config/listing'
import { useSession } from '@/session/session'

const { Paragraph, Text, Title } = Typography

const CATALOG_DEBOUNCE_MS = 400

const CALLER: Record<string, string> = {
  persona: 'las personas',
  bucle: 'el bucle',
  agrupador: 'el agrupador',
  verificador: 'el verificador',
  corrector: 'el corrector',
}

interface CatalogEntry {
  context_window: number | null
  max_output_tokens: number | null
  kind: string | null
}

interface CatalogRow {
  model: string
  catalog: CatalogEntry | null
  reason?: string
}

interface CatalogPayload {
  available: boolean
  source: string
  read_at: string | null
  providers: Record<string, CatalogRow[]>
}

function catalogErrorText(error: unknown): string {
  if (error instanceof ApiError) {
    const detail = error.detail
    if (typeof detail === 'string' && detail !== '') return detail
    if (detail !== null && typeof detail === 'object' && 'detail' in detail) {
      const inner = (detail as { detail: unknown }).detail
      if (typeof inner === 'string' && inner !== '') return inner
    }
  }
  return 'No se pudo leer el catálogo.'
}

function firstReason(payload: CatalogPayload): string {
  for (const group of Object.values(payload.providers)) {
    for (const row of group) if (row.reason) return row.reason
  }
  return 'el catálogo no está disponible'
}

function suggestionOf(entry: CatalogEntry | null): CapSuggestion | null {
  if (entry === null) return null
  return { context_window: entry.context_window, max_output_tokens: entry.max_output_tokens }
}

function indexCatalog(payload: CatalogPayload): Map<string, CatalogRow> {
  const rows = new Map<string, CatalogRow>()
  for (const group of Object.values(payload.providers)) {
    for (const row of group) rows.set(row.model, row)
  }
  return rows
}

function ceilingSentence(budgets: readonly OutputBudget[]): string {
  const parts = budgets.map((item) => `${CALLER[item.caller] ?? item.caller} (${item.max_tokens})`)
  return `Piden más que el techo: ${parts.join(', ')}. La llamada saldrá recortada.`
}

export function RegistrySection({ row }: { row: ListedRow }) {
  const workspace = useWorkspace()
  const { message } = App.useApp()
  const { isOperador } = useSession()
  const raw = workspace.values.models_registry
  const document = readRegistry(raw)
  const broken = document === null
  const locked = workspace.publishing || !isOperador
  const disabled = locked || broken
  const issue = workspace.issue(row)
  const blame = issue === null ? null : blameRegistryError(issue)
  const [catalog, setCatalog] = useState<CatalogPayload | null>(null)
  const [catalogFailure, setCatalogFailure] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)
  const [rename, setRename] = useState<{ from: string; to: string; roles: RoleUse[] } | null>(null)
  const [remove, setRemove] = useState<{
    kind: 'provider' | 'model'
    name: string
    roles: RoleUse[]
    models: string[]
  } | null>(null)
  const [pending, setPending] = useState<{ name: string; diffs: CapDiff[] } | null>(null)
  const [providerName, setProviderName] = useState('')
  const [modelName, setModelName] = useState('')
  const [modelProvider, setModelProvider] = useState('')
  const [epoch, setEpoch] = useState(0)

  const commit = (next: RegistryObject) => {
    const text = registryText(next)
    if (text === raw) return
    workspace.update('models_registry', text)
  }

  const fail = (result: RegistryObject | { error: string }): result is { error: string } => {
    if ('error' in result && typeof result.error === 'string' && !('providers' in result)) {
      void message.error(result.error)
      return true
    }
    return false
  }

  const documentRef = useRef(document)
  documentRef.current = document
  const requestSeq = useRef(0)
  const loadCatalog = async (current: RegistryObject): Promise<CatalogPayload | null> => {
    const seq = ++requestSeq.current
    setLoading(true)
    try {
      const payload = await api.post<CatalogPayload>('/api/models/catalog', { models_registry: current })
      const latest = documentRef.current
      const same = latest !== null && catalogIdentity(latest) === catalogIdentity(current)
      if (seq === requestSeq.current && same) {
        setCatalog(payload)
        setCatalogFailure(null)
      }
      return payload
    } catch (error) {
      const latest = documentRef.current
      const same = latest !== null && catalogIdentity(latest) === catalogIdentity(current)
      if (seq === requestSeq.current && same) {
        setCatalog(null)
        setCatalogFailure(catalogErrorText(error))
      }
      return null
    } finally {
      if (seq === requestSeq.current) setLoading(false)
    }
  }

  const signature = document === null ? '' : catalogIdentity(document)

  // La URL y el nombre en la API se teclean. Sin esta espera hay un POST por
  // carácter, y una respuesta vieja pintaría la sugerencia de otro modelo.
  useEffect(() => {
    if (workspace.mode !== 'live' || documentRef.current === null) return
    const timer = window.setTimeout(() => {
      const latest = documentRef.current
      if (latest === null) return
      void loadCatalog(latest)
    }, CATALOG_DEBOUNCE_MS)
    return () => window.clearTimeout(timer)
  }, [signature, workspace.mode])

  const rows = catalog === null ? new Map<string, CatalogRow>() : indexCatalog(catalog)
  const unavailable =
    workspace.mode === 'example'
      ? 'El ejemplo no consulta el catálogo.'
      : catalogFailure !== null
        ? catalogFailure
        : catalog !== null && !catalog.available
          ? firstReason(catalog)
          : null
  const catalogDisabled = disabled || loading || unavailable !== null || catalog === null
  const missing = document === null ? [] : chatsWithoutWindow(document)
  const budgets = workspace.document?.output_budgets ?? []
  const awayPublished = !isPristine(
    'document',
    workspace.values.models_registry,
    workspace.document?.initial.models_registry,
  )
  const awayFactory =
    workspace.document?.factory !== undefined &&
    'models_registry' in workspace.document.factory &&
    !isPristine('document', workspace.values.models_registry, workspace.document.factory.models_registry)

  const fieldError = (scope: { model?: string; provider?: string }, field: string): string | null => {
    if (issue === null || blame === null || blame.field !== field) return null
    if (scope.model !== undefined && blame.model === scope.model) return issue
    if (scope.provider !== undefined && blame.provider === scope.provider) return issue
    return null
  }

  const currentIfSame = (source: RegistryObject): RegistryObject | null => {
    const current = documentRef.current
    if (current === null || catalogIdentity(source) !== catalogIdentity(current)) return null
    return current
  }

  const applyMissing = async () => {
    const source = documentRef.current
    if (source === null) return
    const payload = await loadCatalog(source)
    const current = payload === null || !payload.available ? null : currentIfSame(source)
    if (payload === null || !payload.available || current === null) return
    const suggestions: Record<string, CapSuggestion | null> = {}
    for (const group of Object.values(payload.providers)) {
      for (const item of group) suggestions[item.model] = suggestionOf(item.catalog)
    }
    commit(fillEmptyCaps(current, suggestions))
  }

  const applyOne = async (name: string) => {
    const source = documentRef.current
    if (source === null) return
    const payload = await loadCatalog(source)
    const current = payload === null || !payload.available ? null : currentIfSame(source)
    if (payload === null || !payload.available || current === null || !(name in current.models)) return
    const suggestion = suggestionOf(indexCatalog(payload).get(name)?.catalog ?? null)
    const diffs = capDiffs(current.models[name] ?? {}, suggestion)
    commit(fillEmptyCaps(current, { [name]: suggestion }))
    if (diffs.length > 0) setPending({ name, diffs })
  }

  return (
    <div className="node-list">
      {broken ? (
        <Alert
          type="error"
          showIcon
          title="El registro no se puede leer"
          description="Publicar así respondería 400. Restaura el valor de fábrica de la sección."
        />
      ) : null}
      {issue !== null ? (
        <Alert type="error" showIcon title="Hay un valor que no encaja" description={issue} />
      ) : null}
      {missing.length > 0 ? (
        <Alert
          type="warning"
          showIcon
          title={
            missing.length === 1
              ? '1 modelo de chat sin ventana de contexto'
              : `${missing.length} modelos de chat sin ventana de contexto`
          }
          description="Sin ventana no hay comprobación. Publicar sigue."
        />
      ) : null}
      <Flex gap={8} wrap>
        <Button onClick={() => void applyMissing()} disabled={catalogDisabled}>
          Cargar lo que falte
        </Button>
        <Button onClick={() => workspace.restore(row.name)} disabled={locked || !awayPublished}>
          Restaurar
        </Button>
        <Button onClick={() => workspace.toFactory(row.name)} disabled={locked || !awayFactory}>
          Valor de fábrica
        </Button>
        {unavailable !== null ? <Text type="secondary">{unavailable}</Text> : null}
        {catalog?.read_at ? (
          <Text type="secondary">
            {catalog.source} · {catalog.read_at}
          </Text>
        ) : null}
      </Flex>
      {document === null
        ? null
        : providerNames(document).map((name) => {
            const body = document.providers[name] ?? {}
            return (
              <Card key={name} variant="outlined" className="node-card" data-testid={`provider-${name}`}>
                <Title level={5} style={{ marginTop: 0 }}>
                  {name}
                </Title>
                <Labeled label="URL base">
                  <Input
                    aria-label={`URL base de ${name}`}
                    value={textField(body, 'base_url')}
                    disabled={disabled}
                    onChange={(event) => commit(setProviderField(document, name, 'base_url', event.target.value))}
                  />
                </Labeled>
                <Labeled label="Espera (s)">
                  <NumberInput
                    label={`Espera de ${name}`}
                    integer={false}
                    value={numberField(body, 'timeout_s')}
                    disabled={disabled}
                    onCommit={(value) => commit(setProviderField(document, name, 'timeout_s', value))}
                  />
                </Labeled>
                <Labeled label="Clave" error={fieldError({ provider: name }, 'api_key') ?? apiKeyIssue(textField(body, 'api_key'))}>
                  <Input
                    aria-label={`Clave de ${name}`}
                    value={textField(body, 'api_key')}
                    disabled={disabled}
                    placeholder="${LLM_API_KEY}"
                    onChange={(event) => commit(setProviderField(document, name, 'api_key', event.target.value))}
                  />
                </Labeled>
                <PairsEditor
                  label={`Valores por defecto de ${name}`}
                  pairs={pairsOf(body, 'defaults')}
                  disabled={disabled}
                  onCommit={(pairs) => {
                    const next = setPairs(document, 'provider', name, 'defaults', pairs)
                    if (!fail(next)) commit(next)
                  }}
                />
                <Button
                  danger
                  disabled={disabled}
                  onClick={() =>
                    setRemove({
                      kind: 'provider',
                      name,
                      roles: [],
                      models: modelsUsingProvider(document, name),
                    })
                  }
                >
                  Borrar proveedor
                </Button>
              </Card>
            )
          })}
      {document === null
        ? null
        : modelNames(document).map((name) => {
            const body = document.models[name] ?? {}
            const roles = rolesUsingModel(name, workspace.values, NODE_SPECS)
            const suggestion = rows.get(name)
            const over =
              kindOf(body) === 'chat'
                ? budgetsOverCeiling(numberField(body, 'max_output_tokens'), budgets)
                : []
            const bare = kindOf(body) === 'chat' && numberField(body, 'context_window') === null
            return (
              <Card key={`${name}:${epoch}`} variant="outlined" className="node-card" data-testid={`model-${name}`}>
                <Labeled label="Clave">
                  <Input
                    aria-label={`Clave de ${name}`}
                    defaultValue={name}
                    disabled={disabled}
                    onBlur={(event) => {
                      const to = event.target.value
                      if (to === name) return
                      if (to.trim() === name) {
                        setEpoch((current) => current + 1)
                        return
                      }
                      const used = rolesUsingModel(name, workspace.values, NODE_SPECS)
                      if (used.length > 0) {
                        setRename({ from: name, to: to.trim(), roles: used })
                        return
                      }
                      const next = renameModel(document, name, to)
                      if (fail(next)) {
                        setEpoch((current) => current + 1)
                        return
                      }
                      commit(next)
                    }}
                  />
                </Labeled>
                <Labeled label="Proveedor" error={fieldError({ model: name }, 'provider')}>
                  <Select
                    aria-label={`Proveedor de ${name}`}
                    value={textField(body, 'provider')}
                    disabled={disabled}
                    options={providerNames(document).map((item) => ({ value: item, label: item }))}
                    onChange={(value) => commit(setModelField(document, name, 'provider', value))}
                  />
                </Labeled>
                <Labeled label="Tipo">
                  <Select
                    aria-label={`Tipo de ${name}`}
                    value={kindOf(body)}
                    disabled={disabled}
                    options={MODEL_KINDS.map((item) => ({ value: item, label: item }))}
                    onChange={(value) => commit(setModelField(document, name, 'kind', value))}
                  />
                </Labeled>
                <Labeled label="Nombre en la API">
                  <Input
                    aria-label={`Nombre en la API de ${name}`}
                    value={textField(body, 'api_model')}
                    disabled={disabled}
                    placeholder={name}
                    onChange={(event) =>
                      commit(setModelField(document, name, 'api_model', event.target.value.trim()))
                    }
                  />
                </Labeled>
                <Labeled label="Ventana de contexto" error={fieldError({ model: name }, 'context_window')}>
                  <NumberInput
                    label={`Ventana de ${name}`}
                    integer
                    value={numberField(body, 'context_window')}
                    disabled={disabled}
                    onCommit={(value) => commit(setModelField(document, name, 'context_window', value))}
                  />
                </Labeled>
                <Labeled label="Salida máxima" error={fieldError({ model: name }, 'max_output_tokens')}>
                  <NumberInput
                    label={`Salida máxima de ${name}`}
                    integer
                    value={numberField(body, 'max_output_tokens')}
                    disabled={disabled}
                    onCommit={(value) => commit(setModelField(document, name, 'max_output_tokens', value))}
                  />
                </Labeled>
                <Labeled label="Parámetro de salida">
                  <Select
                    aria-label={`Parámetro de salida de ${name}`}
                    value={budgetParamOf(body)}
                    disabled={disabled}
                    options={OUTPUT_BUDGET_PARAMS.map((item) => ({ value: item, label: item }))}
                    onChange={(value) => commit(setModelField(document, name, 'output_budget_param', value))}
                  />
                </Labeled>
                <Labeled label="JSON">
                  <Select
                    aria-label={`JSON de ${name}`}
                    value={jsonModeOf(body)}
                    disabled={disabled}
                    options={JSON_MODES.map((item) => ({ value: item, label: item === '' ? 'Sin declarar' : item }))}
                    onChange={(value) => commit(setModelField(document, name, 'json_mode', value === '' ? null : value))}
                  />
                </Labeled>
                <Labeled
                  label="Mínimo con razonamiento"
                  error={fieldError({ model: name }, 'reasoning_min_max_tokens')}
                >
                  <NumberInput
                    label={`Mínimo con razonamiento de ${name}`}
                    integer
                    value={numberField(body, 'reasoning_min_max_tokens')}
                    disabled={disabled}
                    onCommit={(value) => commit(setModelField(document, name, 'reasoning_min_max_tokens', value))}
                  />
                </Labeled>
                <PairsEditor
                  label={`Parámetros de ${name}`}
                  pairs={pairsOf(body, 'params')}
                  disabled={disabled}
                  onCommit={(pairs) => {
                    const next = setPairs(document, 'model', name, 'params', pairs)
                    if (!fail(next)) commit(next)
                  }}
                />
                {bare ? <Text type="warning">Sin ventana de contexto. Publicar sigue.</Text> : null}
                {over.length > 0 ? <Text type="warning">{ceilingSentence(over)}</Text> : null}
                {suggestion?.catalog ? (
                  <Paragraph type="secondary">
                    Catálogo: contexto {suggestion.catalog.context_window ?? '—'}, salida{' '}
                    {suggestion.catalog.max_output_tokens ?? '—'}, tipo {suggestion.catalog.kind ?? '—'}.
                  </Paragraph>
                ) : suggestion?.reason ? (
                  <Paragraph type="secondary">{suggestion.reason}</Paragraph>
                ) : null}
                <Flex gap={8} wrap>
                  <Button onClick={() => void applyOne(name)} disabled={catalogDisabled}>
                    Cargar del catálogo
                  </Button>
                  {roles.length > 0 ? (
                    <Button type="link" onClick={() => workspace.setSection('nodos')}>
                      Lo usan {roles.map((item) => item.title).join(', ')}. Ver en Nodos
                    </Button>
                  ) : (
                    <Text type="secondary">Ningún rol lo usa.</Text>
                  )}
                  <Button
                    danger
                    disabled={disabled}
                    onClick={() => setRemove({ kind: 'model', name, roles, models: [] })}
                  >
                    Borrar modelo
                  </Button>
                </Flex>
              </Card>
            )
          })}
      <Flex gap={8} wrap>
        <Input
          aria-label="Nombre del proveedor nuevo"
          value={providerName}
          disabled={disabled}
          placeholder="Proveedor"
          onChange={(event) => setProviderName(event.target.value)}
          style={{ width: 180 }}
        />
        <Button
          disabled={disabled}
          onClick={() => {
            if (document === null) return
            const next = addProvider(document, providerName)
            if (!fail(next)) {
              commit(next)
              setProviderName('')
            }
          }}
        >
          Añadir proveedor
        </Button>
        <Input
          aria-label="Clave del modelo nuevo"
          value={modelName}
          disabled={disabled || providerNames(document ?? emptyRegistry()).length === 0}
          placeholder="Modelo"
          onChange={(event) => setModelName(event.target.value)}
          style={{ width: 180 }}
        />
        <Select
          aria-label="Proveedor del modelo nuevo"
          value={modelProvider || undefined}
          disabled={disabled || providerNames(document ?? emptyRegistry()).length === 0}
          placeholder="Proveedor"
          options={providerNames(document ?? emptyRegistry()).map((item) => ({ value: item, label: item }))}
          onChange={setModelProvider}
          style={{ width: 180 }}
        />
        <Button
          disabled={disabled || providerNames(document ?? emptyRegistry()).length === 0}
          onClick={() => {
            if (document === null) return
            const next = addModel(document, modelName, modelProvider)
            if (!fail(next)) {
              commit(next)
              setModelName('')
            }
          }}
        >
          Añadir modelo
        </Button>
      </Flex>
      <Modal
        open={rename !== null}
        title="Este nombre lo usa algún rol"
        onCancel={() => {
          setRename(null)
          setEpoch((current) => current + 1)
        }}
        footer={[
          <Button
            key="cancel"
            onClick={() => {
              setRename(null)
              setEpoch((current) => current + 1)
            }}
          >
            Cancelar
          </Button>,
          <Button
            key="only"
            onClick={() => {
              if (document === null || rename === null) return
              const next = renameModel(document, rename.from, rename.to)
              if (fail(next)) {
                setEpoch((current) => current + 1)
                setRename(null)
                return
              }
              commit(next)
              setRename(null)
            }}
          >
            Solo el nombre
          </Button>,
          <Button
            key="roles"
            type="primary"
            onClick={() => {
              if (document === null || rename === null) return
              const next = renameModel(document, rename.from, rename.to)
              if (fail(next)) {
                setEpoch((current) => current + 1)
                setRename(null)
                return
              }
              commit(next)
              for (const role of rename.roles) workspace.update(role.dial, rename.to)
              setRename(null)
            }}
          >
            Cambiar también los roles
          </Button>,
        ]}
      >
        <Paragraph>
          {rename?.roles.map((item) => item.title).join(', ')}{' '}
          {rename !== null && rename.roles.length === 1 ? 'usa' : 'usan'} este nombre. Si publicas el cambio y el
          dial sigue apuntando al nombre viejo, el servidor responde 400.
        </Paragraph>
      </Modal>
      <Modal
        open={remove !== null}
        title={remove?.kind === 'provider' ? 'Borrar proveedor' : 'Borrar modelo'}
        onCancel={() => setRemove(null)}
        onOk={() => {
          if (document === null || remove === null) return
          commit(
            remove.kind === 'provider' ? deleteProvider(document, remove.name) : deleteModel(document, remove.name),
          )
          setRemove(null)
        }}
        okText="Borrar"
        cancelText="Cancelar"
        okButtonProps={{ danger: true }}
      >
        <Paragraph>{remove === null ? '' : removeText(remove)}</Paragraph>
      </Modal>
      <Modal
        open={pending !== null}
        title="El catálogo trae otro valor"
        onCancel={() => setPending(null)}
        onOk={() => {
          if (pending === null) return
          const current = documentRef.current
          if (current !== null && pending.name in current.models) {
            commit(applyCapDiffs(current, pending.name, pending.diffs))
          }
          setPending(null)
        }}
        okText="Sustituir"
        cancelText="Dejar el declarado"
      >
        {pending?.diffs.map((diff) => (
          <Paragraph key={diff.field}>
            {diff.field}: declarado {diff.declared}, catálogo {diff.suggested}.
          </Paragraph>
        ))}
      </Modal>
    </div>
  )
}

function emptyRegistry(): RegistryObject {
  return { version: 1, providers: {}, models: {} }
}

function removeText(target: {
  kind: 'provider' | 'model'
  name: string
  roles: RoleUse[]
  models: string[]
}): string {
  if (target.kind === 'provider' && target.models.length > 0) {
    const listed = target.models.join(', ')
    const verb = target.models.length === 1 ? 'sigue apuntando' : 'siguen apuntando'
    return `${listed} ${verb} a ${target.name}. Publicar responderá 400 hasta que cada modelo elija otro proveedor.`
  }
  if (target.roles.length > 0) {
    const listed = target.roles.map((item) => item.title).join(', ')
    return `${listed} sigue apuntando a ${target.name}. Publicar responderá 400 hasta que el dial cambie en Nodos.`
  }
  return `Se quita ${target.name} del borrador. Publicar es el paso siguiente.`
}

function Labeled({
  label,
  error,
  children,
}: {
  label: string
  error?: string | null
  children: ReactNode
}) {
  return (
    <div style={{ marginBottom: 12 }}>
      <Text>{label}</Text>
      {children}
      {error ? <Text type="danger">{error}</Text> : null}
    </div>
  )
}

function NumberInput({
  label,
  integer,
  value,
  disabled,
  onCommit,
}: {
  label: string
  integer: boolean
  value: number | null
  disabled: boolean
  onCommit: (value: number | null) => void
}) {
  const [text, setText] = useState(value === null ? '' : String(value))
  const [invalid, setInvalid] = useState(false)
  useEffect(() => {
    setText(value === null ? '' : String(value))
    setInvalid(false)
  }, [value])
  return (
    <Input
      aria-label={label}
      value={text}
      disabled={disabled}
      status={invalid ? 'error' : undefined}
      onChange={(event) => setText(event.target.value)}
      onBlur={() => {
        const parsed = optionalNumber(text, integer)
        if (parsed === 'invalid') {
          setInvalid(true)
          return
        }
        setInvalid(false)
        onCommit(parsed)
      }}
    />
  )
}

function PairsEditor({
  label,
  pairs,
  disabled,
  onCommit,
}: {
  label: string
  pairs: Array<[string, string]>
  disabled: boolean
  onCommit: (pairs: Array<[string, string]>) => void
}) {
  const [rows, setRows] = useState(pairs)
  const [rowError, setRowError] = useState<number | null>(null)
  const [draftKey, setDraftKey] = useState('')
  const [draftValue, setDraftValue] = useState('')
  const [draftError, setDraftError] = useState(false)
  const incoming = JSON.stringify(pairs)
  const [seen, setSeen] = useState(incoming)
  if (seen !== incoming) {
    setSeen(incoming)
    setRows(pairs)
    setRowError(null)
  }

  const ready = (next: Array<[string, string]>) =>
    next.every(([key, value]) => key.trim() !== '' && value.trim() !== '')

  const publish = (next: Array<[string, string]>) => {
    setRows(next)
    if (ready(next)) onCommit(next)
  }

  const finish = (index: number) => {
    const [key, value] = rows[index] ?? ['', '']
    if (key.trim() === '' && value.trim() === '') {
      setRowError(null)
      publish(rows.filter((_, item) => item !== index))
      return
    }
    if (key.trim() === '' || value.trim() === '') {
      setRowError(index)
      return
    }
    setRowError(null)
    publish(rows)
  }

  return (
    <div style={{ marginBottom: 12 }}>
      <Text>{label}</Text>
      {rows.map(([key, value], index) => (
        <Flex key={index} gap={8} style={{ marginTop: 8 }}>
          <Input
            aria-label={`${label} clave ${index + 1}`}
            value={key}
            disabled={disabled}
            status={rowError === index ? 'error' : undefined}
            onChange={(event) => {
              const next = rows.map((pair, item) => (item === index ? [event.target.value, pair[1]] : pair))
              setRows(next as Array<[string, string]>)
            }}
            onBlur={() => finish(index)}
          />
          <Input
            aria-label={`${label} valor ${index + 1}`}
            value={value}
            disabled={disabled}
            status={rowError === index ? 'error' : undefined}
            onChange={(event) => {
              const next = rows.map((pair, item) => (item === index ? [pair[0], event.target.value] : pair))
              setRows(next as Array<[string, string]>)
            }}
            onBlur={() => finish(index)}
          />
          <Button
            aria-label={`Quitar ${label} ${index + 1}`}
            disabled={disabled}
            onMouseDown={(event) => event.preventDefault()}
            onClick={() => {
              setRowError(null)
              publish(rows.filter((_, item) => item !== index))
            }}
          >
            Quitar
          </Button>
          {rowError === index ? <Text type="danger">Cada par necesita clave y valor.</Text> : null}
        </Flex>
      ))}
      <Flex gap={8} style={{ marginTop: 8 }}>
        <Input
          aria-label={`${label} clave nueva`}
          value={draftKey}
          disabled={disabled}
          placeholder="Clave"
          status={draftError ? 'error' : undefined}
          onChange={(event) => setDraftKey(event.target.value)}
        />
        <Input
          aria-label={`${label} valor nuevo`}
          value={draftValue}
          disabled={disabled}
          placeholder="Valor"
          status={draftError ? 'error' : undefined}
          onChange={(event) => setDraftValue(event.target.value)}
        />
        <Button
          disabled={disabled}
          onClick={() => {
            if (draftKey.trim() === '' || draftValue.trim() === '') {
              setDraftError(true)
              return
            }
            setDraftError(false)
            publish([...rows, [draftKey, draftValue]])
            setDraftKey('')
            setDraftValue('')
          }}
        >
          Añadir par
        </Button>
      </Flex>
      {draftError ? <Text type="danger">Cada par necesita clave y valor.</Text> : null}
    </div>
  )
}
