import { editedAway, editedKey, restoredRoleText, shownRoleText, withRoleText } from '@/config/nodePrompts'

describe('textos de un nodo', () => {
  it('un rol que no está publicado enseña el texto de fábrica', () => {
    const shown = shownRoleText(
      { correctness: { system: 'publicado', instructions: 'publicado {max_findings}' } },
      {
        correctness: { system: 'fábrica', instructions: 'fábrica {max_findings}' },
        testing: { system: 'tests', instructions: 'busca ramas {max_findings} "findings"' },
      },
      'testing',
    )
    expect(shown.system).toBe('tests')
    expect(shown.instructions).toContain('ramas')
  })

  it('una persona edita la lente; el verificador, el corrector y cli, su documento', () => {
    expect(editedKey('correctness')).toBe('lens')
    expect(editedKey('arch')).toBe('lens')
    expect(editedKey('verifier')).toBe('persona')
    expect(editedKey('fixer')).toBe('persona')
    expect(editedKey('cli')).toBe('persona')
  })

  it('conserva el sistema al enseñar una lente que el publicado no trae', () => {
    const shown = shownRoleText(
      { correctness: { system: 'publicado', instructions: 'publicado {max_findings}' } },
      { correctness: { system: 'fábrica', lens: 'Caza bordes.', instructions: 'fábrica' } },
      'correctness',
    )
    expect(shown.system).toBe('publicado')
    expect(shown.lens).toBe('Caza bordes.')
    expect(shown.persona).toBeUndefined()
  })

  it('enseña el documento publicado del verificador y conserva la cadena vacía', () => {
    const published = shownRoleText(
      { verifier: { system: 'publicado', persona: 'editada por el operador' } },
      { verifier: { system: 'fábrica', persona: '# Verificador' } },
      'verifier',
    )
    expect(published.persona).toBe('editada por el operador')

    const blank = shownRoleText(
      { verifier: { persona: '' } },
      { verifier: { persona: '# Verificador' } },
      'verifier',
    )
    expect(blank.persona).toBe('')
  })

  it('restaurar deja el sistema publicado y vuelve a poner la lente de fábrica', () => {
    const shown = { system: 'publicado', instructions: 'publicado', lens: 'editada' }
    const seed = { system: 'fábrica', instructions: 'fábrica', lens: 'Caza bordes.' }
    expect(restoredRoleText(shown, seed, 'lens')).toEqual({
      system: 'publicado',
      instructions: 'publicado',
      lens: 'Caza bordes.',
    })
    expect(editedAway(shown, seed, 'lens')).toBe(true)
    expect(editedAway({ system: 'otro', lens: seed.lens }, seed, 'lens')).toBe(false)
  })

  it('al escribir una persona quita la clave persona de un documento viejo', () => {
    const raw = withRoleText({ correctness: { system: 's', persona: '# vieja' } }, 'correctness', {
      lens: 'Caza bordes.',
    })
    expect(JSON.parse(raw)).toEqual({ correctness: { system: 's', lens: 'Caza bordes.' } })
    const verifier = withRoleText({ verifier: { persona: '# v' } }, 'verifier', { system: 'x' })
    expect(JSON.parse(verifier)).toEqual({ verifier: { persona: '# v', system: 'x' } })
  })
})
