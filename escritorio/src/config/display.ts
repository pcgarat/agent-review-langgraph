import type { Choice, ParameterRow } from '@/config/catalog'
import type { DraftValue } from '@/config/draft'

const LIMIT = 80

/** Texto corto de un valor publicado o de un borrador, para la lista de cambios. */
export function displayValue(row: ParameterRow, raw: DraftValue | unknown): string {
  if (row.kind === 'bool') return raw === true ? 'sí' : 'no'
  if (row.kind === 'document') return clip(documentText(raw))
  const text = scalar(raw)
  if (text === '') return 'vacío'
  if (row.kind === 'enum') return labelOf(row.options, text) ?? clip(text)
  if (row.kind === 'tokens') {
    const parts = text.split(',').map((item) => item.trim()).filter(Boolean)
    if (parts.length === 0) return 'vacío'
    return clip(parts.map((part) => labelOf(row.tokens, part) ?? part).join(', '))
  }
  return clip(text)
}

function scalar(raw: unknown): string {
  if (typeof raw === 'string') return raw.trim()
  if (raw == null) return ''
  return String(raw).trim()
}

function documentText(raw: unknown): string {
  if (typeof raw === 'string') {
    const trimmed = raw.trim()
    if (trimmed === '') return 'vacío'
    try {
      return JSON.stringify(JSON.parse(trimmed))
    } catch {
      return trimmed
    }
  }
  if (raw == null) return 'vacío'
  const text = JSON.stringify(raw)
  return text ?? 'vacío'
}

function labelOf(choices: readonly Choice[] | undefined, value: string): string | undefined {
  return choices?.find((choice) => choice.value === value)?.label
}

function clip(text: string): string {
  if (text.length <= LIMIT) return text
  return `${text.slice(0, LIMIT - 1)}…`
}
