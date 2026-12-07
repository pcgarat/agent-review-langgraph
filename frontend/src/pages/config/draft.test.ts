import { describe, expect, it } from 'vitest'

import { DIALS, OTHER_SECTION, SECTIONS, dialKind, groupDials } from './catalog'
import { changedNames, isPristine, savePayload, seedForm } from './draft'

const INITIAL: Record<string, unknown> = {
  claude_timeout_s: 3600,
  claude_max_turns: 200,
  scope_ignore: '',
  llm_max_findings: 10,
  review_tools_grep_mode: 'literal',
  review_tools_io_cache: false,
}

function document(overrides: Record<string, unknown> = {}) {
  return {
    revision: 2,
    values: overrides,
    initial: INITIAL,
    actor: 'ana',
    updated_at: null,
  }
}

describe('catálogo de diales', () => {
  it('el control sale del tipo del valor inicial', () => {
    expect(dialKind('review_tools_io_cache', false)).toBe('bool')
    expect(dialKind('claude_max_turns', 200)).toBe('number')
    expect(dialKind('claude_timeout_s', 3600)).toBe('number')
    expect(dialKind('scope_ignore', '')).toBe('text')
    // Un `Literal` no se distingue de un texto por su valor: lo dice el catálogo.
    expect(dialKind('review_tools_grep_mode', 'literal')).toBe('enum')
  })

  it('un dial que el catálogo no conoce se enseña en «Otros» y no se pierde', () => {
    const groups = groupDials({ ...INITIAL, dial_nuevo: 1 })
    expect(groups.map((group) => group.section)).toEqual([
      'Claude',
      'Presupuesto y lotes',
      'Bucle de lectura',
      'Política',
      OTHER_SECTION,
    ])
    expect(groups.at(-1)?.names).toEqual(['dial_nuevo'])
    // Ninguna sección vacía se pinta.
    expect(groups.some((group) => group.section === 'Verificador')).toBe(false)
  })

  it('las secciones van en el orden del servidor', () => {
    expect(groupDials(INITIAL).map((group) => group.section)).toEqual([
      'Claude',
      'Presupuesto y lotes',
      'Bucle de lectura',
      'Política',
    ])
    // El motor va primero (036): decide qué otros diales cuentan.
    expect(SECTIONS).toEqual([
      'Motor',
      'Nodos',
      'Claude',
      'Presupuesto y lotes',
      'Verificador',
      'Bucle de lectura',
      'Política',
      'Operación',
    ])
    expect(DIALS['max_fix_lines']?.bounds).toEqual({ min: 1, max: 10000, step: 1 })
    expect(DIALS['node_prompts']?.section).toBe('Nodos')
    expect(DIALS['claude_max_turns']?.bounds).toEqual({ min: 0, max: 2000, step: 1 })
    expect(DIALS['claude_max_turns']?.canDisable).toBe(true)
    expect(DIALS['claude_timeout_s']?.canDisable).toBeUndefined()
  })
})

describe('borrador', () => {
  it('se siembra con los overrides publicados y el inicial para el resto', () => {
    const state = seedForm(document({ llm_max_findings: 4 }))
    expect(state.revision).toBe(2)
    expect(state.values.llm_max_findings).toBe('4')
    expect(state.values.claude_max_turns).toBe('200')
    expect(state.values.review_tools_io_cache).toBe(false)
  })

  it('un dial se siembra con su override publicado', () => {
    const state = seedForm(document({ llm_max_findings: 1 }))
    expect(state.values.llm_max_findings).toBe('1')
  })

  it('compara normalizado: `3600` y `3600.0` no son un cambio', () => {
    expect(isPristine('number', '3600.0', 3600)).toBe(true)
    expect(isPristine('number', ' 3600 ', 3600)).toBe(true)
    expect(isPristine('number', '3601', 3600)).toBe(false)
    expect(isPristine('number', '', 0)).toBe(false)
    expect(isPristine('text', ' P0,P1 ', 'P0,P1')).toBe(true)
    expect(isPristine('bool', true, true)).toBe(true)
    expect(isPristine('bool', false, true)).toBe(false)
  })

  it('solo cuenta como cambio lo que se aparta de lo publicado', () => {
    const doc = document({ llm_max_findings: 4, claude_max_turns: 200 })
    // Recién pintado: lo publicado no está pendiente aunque se aparte del inicial.
    expect(changedNames(seedForm(doc), doc)).toEqual([])

    const state = {
      revision: 2,
      values: { ...seedForm(doc).values, scope_ignore: 'vendor/', claude_timeout_s: '60' },
    }
    expect(changedNames(state, doc)).toEqual(['claude_timeout_s', 'scope_ignore'])
  })

  it('volver un override a su inicial es un cambio pendiente', () => {
    const doc = document({ llm_max_findings: 4 })
    const state = { revision: 2, values: { ...seedForm(doc).values, llm_max_findings: '10' } }
    expect(changedNames(state, doc)).toEqual(['llm_max_findings'])
  })

  it('el cuerpo lleva el formulario entero y el `initial` recibido', () => {
    const doc = document({ llm_max_findings: 4 })
    const state = { revision: 7, values: seedForm(doc).values }
    const payload = savePayload(state, doc)

    expect(payload.revision).toBe(7)
    expect(Object.keys(payload.values)).toHaveLength(Object.keys(INITIAL).length)
    expect(payload.values.scope_ignore).toBe('')
    expect(payload.values.llm_max_findings).toBe('4')
    expect(payload.values.review_tools_io_cache).toBe(false)
    // Los números viajan como texto: el servidor coerciona y un vacío da 400, no 0.
    expect(payload.values.claude_max_turns).toBe('200')
    expect(payload.initial).toBe(doc.initial)
  })

  it('un dial documento viaja sin recortar, para que la línea del 400 cuadre', () => {
    const doc = document({})
    doc.initial = { ...doc.initial, repo_profile: { image: 'base' } }
    const state = { revision: 7, values: { ...seedForm(doc).values, repo_profile: '\n\nimage: ci\n' } }

    expect(savePayload(state, doc).values.repo_profile).toBe('\n\nimage: ci\n')
  })
})
