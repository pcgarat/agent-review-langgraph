import { editedAway, isPersona, restoredRoleText, shownRoleText, withRoleText } from '@/config/nodePrompts'

describe('textos de un nodo', () => {
  it('un rol que no está publicado enseña la guía de fábrica', () => {
    const shown = shownRoleText(
      { correctness: { guide: 'publicada' } },
      { correctness: { guide: 'fábrica' }, testing: { guide: 'busca ramas' } },
      'testing',
    )
    expect(shown.guide).toBe('busca ramas')
  })

  it('una persona edita la guía; el verificador, el corrector y cli, no', () => {
    expect(isPersona('correctness')).toBe(true)
    expect(isPersona('arch')).toBe(true)
    expect(isPersona('verifier')).toBe(false)
    expect(isPersona('fixer')).toBe(false)
    expect(isPersona('cli')).toBe(false)
  })

  it('enseña la guía publicada y no arrastra el sistema viejo', () => {
    const shown = shownRoleText(
      { correctness: { system: 'publicado', guide: 'Caza bordes.' } },
      { correctness: { guide: 'fábrica' } },
      'correctness',
    )
    expect(shown).toEqual({ guide: 'Caza bordes.' })
  })

  it('el verificador enseña sistema e instrucciones, sin el documento', () => {
    const shown = shownRoleText(
      { verifier: { system: 'publicado', instructions: 'contrato', persona: 'vieja' } },
      { verifier: { system: 'fábrica', instructions: 'fábrica' } },
      'verifier',
    )
    expect(shown).toEqual({ system: 'publicado', instructions: 'contrato' })
  })

  it('restaurar vuelve a poner la guía de fábrica', () => {
    const shown = { guide: 'editada' }
    const seed = { guide: 'Caza bordes.' }
    expect(restoredRoleText(shown, seed, 'guide')).toEqual({ guide: 'Caza bordes.' })
    expect(editedAway(shown, seed, 'guide')).toBe(true)
    expect(editedAway(seed, seed, 'guide')).toBe(false)
  })

  it('al escribir una persona solo publica la guía', () => {
    const raw = withRoleText({ correctness: { system: 's', guide: 'vieja' } }, 'correctness', {
      guide: 'Caza bordes.',
    })
    expect(JSON.parse(raw)).toEqual({ correctness: { guide: 'Caza bordes.' } })
    const verifier = withRoleText({ verifier: { system: 'x', instructions: 'y' } }, 'verifier', {
      system: 'z',
    })
    expect(JSON.parse(verifier)).toEqual({ verifier: { system: 'z', instructions: 'y' } })
  })
})
