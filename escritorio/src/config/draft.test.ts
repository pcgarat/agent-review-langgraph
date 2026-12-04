import type { ConfigDocument } from '@/api/types'
import { rowsFrom } from '@/config/catalog'
import { changedNames, isPristine, localIssue, mergeTokens, savePayload, seedForm } from '@/config/draft'
import { exampleDocument } from '@/config/fixture'

const rows = rowsFrom(exampleDocument.initial)

function document(patch: Partial<ConfigDocument> = {}): ConfigDocument {
  return { ...exampleDocument, ...patch }
}

describe('borrador', () => {
  it('trata 3600 y 3600.0 como el mismo tiempo', () => {
    const row = rows.find((item) => item.name === 'claude_timeout_s')
    expect(row).toBeDefined()
    expect(isPristine('number', '3600.0', 3600)).toBe(true)
    expect(localIssue(row!, '3600.0', 3600)).toBeNull()
  })

  it('no deja publicar un número vacío ni un tope fuera de rango', () => {
    const turns = rows.find((item) => item.name === 'claude_max_turns')!
    const timeout = rows.find((item) => item.name === 'claude_timeout_s')!
    expect(localIssue(turns, '', 0)).toBe('Escribe un número.')
    expect(localIssue(turns, '0', 4)).toBeNull()
    expect(localIssue(timeout, '99999', 3600)).toMatch(/Entre/)
    expect(localIssue(timeout, '99999', 99999)).toBeNull()
  })

  it('mide lo pendiente contra lo publicado, no contra el arranque', () => {
    const doc = document()
    const seeded = seedForm(doc, rows)
    expect(changedNames(seeded, doc, rows)).toEqual([])
    const edited = {
      ...seeded,
      values: { ...seeded.values, llm_max_findings: '10' },
    }
    expect(changedNames(edited, doc, rows)).toEqual(['llm_max_findings'])
  })

  it('omite el bloqueado y manda el resto del formulario', () => {
    const doc = document()
    const payload = savePayload(seedForm(doc, rows), doc, rows)
    expect(payload.values).not.toHaveProperty('llm_budget_tokens_per_pr')
    expect(Object.keys(payload.values)).toHaveLength(rows.length - 1)
    expect(payload.values.llm_max_findings).toBe('12')
    expect(payload.values.review_tools_read_outline).toBe(false)
    expect(payload.initial).toBe(doc.initial)
  })

  it('un candado no cuenta como cambio aunque el texto difiera', () => {
    const doc = document()
    const seeded = seedForm(doc, rows)
    const edited = {
      ...seeded,
      values: { ...seeded.values, llm_budget_tokens_per_pr: '1' },
    }
    expect(changedNames(edited, doc, rows)).not.toContain('llm_budget_tokens_per_pr')
  })

  it('conserva el orden de las severidades al marcar otra', () => {
    expect(mergeTokens('P0,P1', ['P1', 'P0', 'P2'])).toBe('P0,P1,P2')
  })
})
