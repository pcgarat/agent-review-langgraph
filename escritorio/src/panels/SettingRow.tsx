import { useRef, useState } from 'react'
import { Button, Input, InputNumber, Select, Switch, Tag, Typography } from 'antd'

import type { Choice, ParameterRow } from '@/config/catalog'
import { mergeTokens, type DraftValue } from '@/config/draft'
import { YamlField } from '@/panels/YamlField'

/** Un documento llega como objeto en `values`; el editor trabaja con texto. */
function documentText(value: unknown): string {
  if (typeof value === 'string') return value
  if (value === null || value === undefined) return ''
  return JSON.stringify(value, null, 2)
}

interface SettingRowProps {
  row: ParameterRow
  value: DraftValue | undefined
  /** Valor publicado. */
  initial: unknown
  changed: boolean
  /** El valor no es el publicado: se puede restaurar. */
  awayFromPublished: boolean
  /** El valor no es el default del código: se puede volver al de fábrica. */
  awayFromFactory: boolean
  disabled: boolean
  error: string | null
  choices?: readonly Choice[]
  otherEngine: boolean
  /** La ficha del nodo no repite lo publicado: el valor pintado es ese, o un cambio sin publicar. */
  showPublished?: boolean
  placeholder?: string
  onChange: (value: DraftValue) => void
  onRestore: () => void
  onFactory: () => void
  onBlur: () => void
}

export function SettingRow({
  row,
  value,
  initial,
  changed,
  awayFromPublished,
  awayFromFactory,
  disabled,
  error,
  choices,
  otherEngine,
  showPublished = true,
  placeholder,
  onChange,
  onRestore,
  onFactory,
  onBlur,
}: SettingRowProps) {
  const controlId = `param-${row.name}`
  const helpId = `param-${row.name}-help`
  const labelId = `param-${row.name}-label`
  const inactive = disabled
  const engineNote =
    otherEngine && row.engine === 'claude'
      ? 'Solo con el motor Claude'
      : otherEngine
        ? 'Solo con el motor Revisores'
        : null

  return (
    <article
      className={rowClass(row)}
      data-changed={changed ? 'true' : 'false'}
      data-testid={`setting-${row.name}`}
    >
      <div className="setting-row__name">
        {row.kind === 'tokens' ? (
          <span id={labelId} className="setting-row__label">
            {row.label}
          </span>
        ) : (
          <label id={labelId} className="setting-row__label" htmlFor={controlId}>
            {row.label}
          </label>
        )}
        <Typography.Text className="setting-row__key" code>
          {row.name}
        </Typography.Text>
        {showPublished ? (
          <Typography.Text type="secondary" className="setting-row__initial">
            Publicado: {formatInitial(initial)}
          </Typography.Text>
        ) : null}
        {engineNote !== null ? <Tag>{engineNote}</Tag> : null}
        {awayFromPublished ? (
          <Button type="link" size="small" disabled={inactive} onClick={onRestore}>
            Restaurar
          </Button>
        ) : null}
        {awayFromFactory ? (
          <Button type="link" size="small" disabled={inactive} onClick={onFactory}>
            Valor de fábrica
          </Button>
        ) : null}
      </div>
      <div className="setting-row__control">
        <Control
          row={row}
          value={value}
          initial={initial}
          inactive={inactive}
          controlId={controlId}
          helpId={helpId}
          labelId={labelId}
          choices={choices}
          placeholder={placeholder}
          error={error}
          onChange={onChange}
          onBlur={onBlur}
        />
        {error !== null ? (
          <p className="setting-row__error" role="alert">
            {error}
          </p>
        ) : null}
      </div>
      <p id={helpId} className="setting-row__help">
        {row.help}
      </p>
    </article>
  )
}

function Control({
  row,
  value,
  initial,
  inactive,
  controlId,
  helpId,
  labelId,
  choices,
  placeholder,
  error,
  onChange,
  onBlur,
}: {
  row: ParameterRow
  value: DraftValue | undefined
  initial: unknown
  inactive: boolean
  controlId: string
  helpId: string
  labelId: string
  choices?: readonly Choice[]
  placeholder?: string
  error: string | null
  onChange: (value: DraftValue) => void
  onBlur: () => void
}) {
  if (row.kind === 'bool') {
    return (
      <Switch
        id={controlId}
        checked={value === true}
        disabled={inactive}
        aria-describedby={helpId}
        onChange={(checked) => onChange(checked)}
      />
    )
  }

  if (row.kind === 'enum') {
    return (
      <Select
        id={controlId}
        style={{ width: '100%' }}
        value={selectValue(value, placeholder)}
        disabled={inactive}
        placeholder={placeholder}
        aria-describedby={helpId}
        popupMatchSelectWidth={false}
        options={[...(choices ?? row.options ?? [])]}
        onChange={(next) => onChange(String(next))}
        onBlur={onBlur}
      />
    )
  }

  if (row.kind === 'tokens') {
    const current = typeof value === 'string' ? value : ''
    const selected = splitTokens(current)
    return (
      <TokenSwitches
        options={tokenOptions(row, selected)}
        selected={selected}
        inactive={inactive}
        controlId={controlId}
        helpId={helpId}
        labelId={labelId}
        onChange={(next) => onChange(mergeTokens(current, next))}
      />
    )
  }

  if (row.kind === 'document') {
    return (
      <YamlField
        id={controlId}
        value={typeof value === 'string' ? value : documentText(value)}
        disabled={inactive}
        helpId={helpId}
        error={error}
        onChange={(next) => onChange(next)}
        onBlur={onBlur}
      />
    )
  }

  if (row.kind === 'number' && row.canDisable) {
    return (
      <TurnLimit
        row={row}
        value={typeof value === 'string' ? value : ''}
        initial={initial}
        inactive={inactive}
        controlId={controlId}
        helpId={helpId}
        onChange={onChange}
        onBlur={onBlur}
      />
    )
  }

  if (row.kind === 'number') {
    return (
      <InputNumber
        id={controlId}
        style={{ width: '100%' }}
        value={numericValue(typeof value === 'string' ? value : '')}
        min={0}
        max={row.bounds?.max}
        step={1}
        disabled={inactive}
        aria-describedby={helpId}
        onChange={(next) => onChange(next == null ? '' : String(next))}
        onBlur={onBlur}
      />
    )
  }

  return (
    <Input
      id={controlId}
      value={typeof value === 'string' ? value : ''}
      disabled={inactive}
      autoComplete="off"
      aria-describedby={helpId}
      onChange={(event) => onChange(event.target.value)}
      onBlur={onBlur}
    />
  )
}

function TurnLimit({
  value,
  initial,
  inactive,
  controlId,
  helpId,
  onChange,
  onBlur,
}: {
  row: ParameterRow
  value: string
  initial: unknown
  inactive: boolean
  controlId: string
  helpId: string
  onChange: (value: DraftValue) => void
  onBlur: () => void
}) {
  const [editing, setEditing] = useState(false)
  const off = value.trim() === '0' && !editing
  const remembered = useRef(positiveSeed(off ? initial : value))

  return (
    <div className="setting-row__turns">
      <Switch
        checked={!off}
        disabled={inactive}
        aria-describedby={helpId}
        onChange={(checked) => {
          if (checked) {
            onChange(remembered.current)
            return
          }
          const current = Number(value)
          if (Number.isFinite(current) && current >= 1) remembered.current = String(current)
          onChange('0')
        }}
      />
      <span>{off ? 'Sin tope' : 'Con tope'}</span>
      {off ? null : (
        <div className="setting-row__number">
        <InputNumber
          id={controlId}
          style={{ width: '100%' }}
          value={numericValue(value)}
          min={1}
          max={2000}
          step={1}
          disabled={inactive}
          aria-describedby={helpId}
          onFocus={() => setEditing(true)}
          onChange={(next) => onChange(next == null ? '' : String(next))}
          onBlur={() => {
            setEditing(false)
            onBlur()
          }}
        />
        </div>
      )}
    </div>
  )
}

function TokenSwitches({
  options,
  selected,
  inactive,
  controlId,
  helpId,
  labelId,
  onChange,
}: {
  options: readonly Choice[]
  selected: readonly string[]
  inactive: boolean
  controlId: string
  helpId: string
  labelId: string
  onChange: (next: readonly string[]) => void
}) {
  return (
    <div
      className="setting-tokens"
      data-columns={options.length >= 7 ? 3 : 2}
      role="group"
      aria-labelledby={labelId}
      aria-describedby={helpId}
    >
      {options.map((option) => {
        const id = `${controlId}-${option.value}`
        const on = selected.includes(option.value)
        return (
          <div key={option.value} className="setting-tokens__item">
            <Switch
              id={id}
              size="small"
              checked={on}
              disabled={inactive}
              onChange={(checked) => onChange(toggleToken(selected, option.value, checked))}
            />
            <label htmlFor={id}>{option.label}</label>
          </div>
        )
      })}
    </div>
  )
}

function rowClass(row: ParameterRow): string {
  if (row.kind !== 'tokens') return 'setting-row'
  const wide = (row.tokens?.length ?? 0) >= 7
  return wide ? 'setting-row setting-row--tokens' : 'setting-row setting-row--tokens setting-row--tokens-few'
}

function toggleToken(selected: readonly string[], token: string, on: boolean): string[] {
  if (on) return selected.includes(token) ? [...selected] : [...selected, token]
  return selected.filter((item) => item !== token)
}

function tokenOptions(row: ParameterRow, selected: readonly string[]): Choice[] {
  const known = new Map((row.tokens ?? []).map((option) => [option.value, option]))
  const extras = selected
    .filter((token) => !known.has(token))
    .map((token) => ({ value: token, label: token }))
  return [...(row.tokens ?? []), ...extras]
}

function splitTokens(value: string): string[] {
  return value.split(',').map((item) => item.trim()).filter(Boolean)
}

function numericValue(value: string): number | null {
  if (value.trim() === '') return null
  const number = Number(value)
  return Number.isFinite(number) ? number : null
}

function positiveSeed(initial: unknown): string {
  const parsed = Number(initial)
  return Number.isFinite(parsed) && parsed >= 1 ? String(parsed) : '200'
}

function selectValue(value: DraftValue | undefined, placeholder: string | undefined): string | undefined {
  if (typeof value !== 'string') return undefined
  if (value === '' && placeholder !== undefined) return undefined
  return value
}

function formatInitial(initial: unknown): string {
  if (typeof initial === 'boolean') return initial ? 'sí' : 'no'
  if (initial === '' || initial == null) return 'vacío'
  if (typeof initial === 'object') {
    const text = JSON.stringify(initial)
    return text.length > 80 ? `${text.slice(0, 77)}…` : text
  }
  return String(initial)
}
