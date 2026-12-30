import { describe, expect, it } from 'vitest'

import { rowsFrom } from '@/config/catalog'
import { seedForm } from '@/config/draft'
import { exampleDocument } from '@/config/fixture'
import { hasProposal, planProposal } from '@/config/proposal'

const rows = rowsFrom(exampleDocument.initial)
const { values } = seedForm(exampleDocument, rows)

describe('la propuesta del analista en el borrador', () => {
  it('traduce guías, modelos y diales, y no toca lo demás', () => {
    const plan = planProposal(
      {
        name: 'prueba',
        guias: { verifier: { instructions: 'Lee la función entera.' } },
        modelos: { security: 'otro-modelo' },
        diales: { llm_max_findings: 7 },
      },
      values,
      exampleDocument,
      rows,
    )
    expect(plan.skipped).toEqual([])
    expect(plan.changes.map((change) => change.name)).toEqual(['node_prompts', 'llm_model_security', 'llm_max_findings'])
    const prompts = JSON.parse(String(plan.changes[0]?.value)) as Record<string, Record<string, string>>
    expect(prompts.verifier).toEqual({ system: 'Verificador.', instructions: 'Lee la función entera.' })
    expect(prompts.correctness).toEqual(JSON.parse(String(values.node_prompts)).correctness)
    expect(plan.changes[2]?.value).toBe('7')
  })

  it('lo que el borrador ya tiene no es un cambio, aunque el JSON lleve otro sangrado', () => {
    const proposal = { guias: { fixer: { system: 'Corrector.' } }, diales: { llm_max_findings: 12 } }
    const compact = { ...values, node_prompts: JSON.stringify(JSON.parse(String(values.node_prompts))) }
    expect(planProposal(proposal, compact, exampleDocument, rows)).toEqual({ changes: [], skipped: [] })
  })

  it('no pisa un documento a medio escribir ni inventa un dial', () => {
    const plan = planProposal(
      { guias: { select: { guide: 'x' } }, diales: { ya_no_existe: 1 } },
      { ...values, node_prompts: '{"verifier": ' },
      exampleDocument,
      rows,
    )
    expect(plan).toEqual({ changes: [], skipped: ['node_prompts', 'ya_no_existe'] })
  })

  describe('lo que se perdería', () => {
    const proposal = { guias: { verifier: { instructions: 'Lee la función entera.' } }, diales: { llm_max_findings: 7 } }
    const withGuide = (role: string, body: Record<string, string>) => {
      const prompts = JSON.parse(String(values.node_prompts)) as Record<string, Record<string, string>>
      return { ...values, node_prompts: JSON.stringify({ ...prompts, [role]: { ...prompts[role], ...body } }) }
    }
    const lost = (draft: typeof values) => planProposal(proposal, draft, exampleDocument, rows).changes.map((c) => c.lost)

    it('nada, si el borrador es lo publicado', () => {
      const { changes } = planProposal(proposal, values, exampleDocument, rows)
      expect(changes.map((change) => change.roles)).toEqual([['verifier'], []])
      expect(lost(values)).toEqual([[], []])
    })

    it('la guía de ese rol, si alguien la ha editado sin publicar', () => {
      expect(lost(withGuide('verifier', { instructions: 'A medio escribir' }))).toEqual([['verifier'], []])
    })

    it('no cuenta otro rol ni otro texto del mismo rol: se quedan como están', () => {
      expect(lost(withGuide('fixer', { instructions: 'Otra cosa' }))).toEqual([[], []])
      expect(lost(withGuide('verifier', { system: 'Otra cosa' }))).toEqual([[], []])
    })

    it('un dial editado', () => {
      expect(lost({ ...values, llm_max_findings: '20' })).toEqual([[], ['llm_max_findings']])
    })

    it('nada, si ya escribió lo mismo que se propone', () => {
      expect(lost({ ...withGuide('verifier', { instructions: 'Lee la función entera.' }), llm_max_findings: '7' })).toEqual([])
    })
  })

  it('solo hay propuesta si cambia algún ajuste', () => {
    expect(hasProposal(undefined)).toBe(false)
    expect(hasProposal({})).toBe(false)
    expect(hasProposal({ name: 'x', guias: {}, modelos: {}, diales: {} })).toBe(false)
    expect(hasProposal({ diales: { llm_max_findings: 3 } })).toBe(true)
  })
})
