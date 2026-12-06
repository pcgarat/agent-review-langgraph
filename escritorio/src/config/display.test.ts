import { describe, expect, it } from 'vitest'

import { rowsFrom } from '@/config/catalog'
import { displayValue } from '@/config/display'
import { exampleDocument } from '@/config/fixture'

const rows = rowsFrom(exampleDocument.initial)

function row(name: string) {
  const found = rows.find((item) => item.name === name)
  if (found === undefined) throw new Error(name)
  return found
}

describe('texto de un cambio', () => {
  it('dice sí o no en un interruptor y el número tal cual', () => {
    expect(displayValue(row('teams_enabled'), false)).toBe('no')
    expect(displayValue(row('teams_enabled'), true)).toBe('sí')
    expect(displayValue(row('llm_max_findings'), 12)).toBe('12')
    expect(displayValue(row('llm_max_findings'), '3')).toBe('3')
  })

  it('recorta un documento y enseña vacío si no hay texto', () => {
    expect(displayValue(row('scope_ignore'), '')).toBe('vacío')
    expect(displayValue(row('scope_ignore'), '   ')).toBe('vacío')
    const long = 'a'.repeat(90)
    expect(displayValue(row('scope_ignore'), long)).toHaveLength(80)
    expect(displayValue(row('scope_ignore'), long).endsWith('…')).toBe(true)
  })

  it('compacta el JSON de un documento', () => {
    const text = displayValue(row('models_registry'), '{\n  "a": 1\n}')
    expect(text).toBe('{"a":1}')
  })
})
