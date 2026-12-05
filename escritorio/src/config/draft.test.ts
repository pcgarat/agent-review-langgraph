import type { ConfigDocument } from '@/api/types'
import { rowsFrom } from '@/config/catalog'
import { changedNames, draftOf, isPristine, localIssue, mergeTokens, savePayload, seedForm } from '@/config/draft'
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

  it('mide lo pendiente contra lo publicado, no contra el de fábrica', () => {
    const doc = document()
    const seeded = seedForm(doc, rows)
    expect(changedNames(seeded, doc, rows)).toEqual([])
    const edited = {
      ...seeded,
      values: { ...seeded.values, llm_max_findings: '10' },
    }
    expect(changedNames(edited, doc, rows)).toEqual(['llm_max_findings'])
  })

  it('al fundir los dos nombres del techo, publicar manda los dos con el mismo valor', () => {
    const initial = { max_autonomy: 'report', max_autonomy_override: '' }
    const merged = rowsFrom(initial)
    const doc = document({ initial, values: initial, factory: initial })
    const payload = savePayload(seedForm(doc, merged), doc, merged)
    expect(merged.map((row) => row.name)).toEqual(['max_autonomy'])
    expect(payload.values.max_autonomy).toBe('report')
    expect(payload.values.max_autonomy_override).toBe('report')
  })

  it('manda el formulario entero: no hay diales bloqueados', () => {
    const doc = document()
    const payload = savePayload(seedForm(doc, rows), doc, rows)
    expect(payload.values).toHaveProperty('llm_budget_tokens_per_pr')
    expect(Object.keys(payload.values)).toHaveLength(rows.length)
    expect(payload.values.llm_max_findings).toBe('12')
    expect(payload.values.review_tools_read_outline).toBe(false)
    expect(payload.initial).toBe(doc.initial)
  })

  it('cualquier dial cuenta como cambio si difiere de lo publicado', () => {
    const doc = document()
    const seeded = seedForm(doc, rows)
    const edited = {
      ...seeded,
      values: { ...seeded.values, llm_budget_tokens_per_pr: '1' },
    }
    expect(changedNames(edited, doc, rows)).toContain('llm_budget_tokens_per_pr')
  })

  it('pinta lo publicado aunque el documento guardado no lo traiga', () => {
    const doc = document({ values: {} })
    expect(seedForm(doc, rows).values.llm_max_findings).toBe('12')
  })

  it('convierte un valor del documento en lo que edita el formulario', () => {
    expect(draftOf('bool', true)).toBe(true)
    expect(draftOf('number', 3600)).toBe('3600')
    expect(draftOf('text', null)).toBe('')
  })

  it('conserva el orden de las severidades al marcar otra', () => {
    expect(mergeTokens('P0,P1', ['P1', 'P0', 'P2'])).toBe('P0,P1,P2')
  })
})
