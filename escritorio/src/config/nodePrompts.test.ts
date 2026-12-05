import { personaAway, restoredRoleText, shownRoleText } from '@/config/nodePrompts'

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

  it('conserva el sistema al enseñar una persona que el publicado no trae', () => {
    const shown = shownRoleText(
      { correctness: { system: 'publicado', instructions: 'publicado {max_findings}' } },
      {
        correctness: {
          system: 'fábrica',
          instructions: 'fábrica {max_findings}',
          persona: '# Corrección',
        },
      },
      'correctness',
    )
    expect(shown.system).toBe('publicado')
    expect(shown.persona).toBe('# Corrección')
  })

  it('enseña la persona publicada y conserva la cadena vacía', () => {
    const published = shownRoleText(
      {
        correctness: {
          system: 'publicado',
          instructions: 'publicado {max_findings}',
          persona: 'editada por el operador',
        },
      },
      {
        correctness: {
          system: 'fábrica',
          instructions: 'fábrica {max_findings}',
          persona: '# Corrección',
        },
      },
      'correctness',
    )
    expect(published.persona).toBe('editada por el operador')

    const blank = shownRoleText(
      { correctness: { persona: '' } },
      { correctness: { persona: '# Corrección' } },
      'correctness',
    )
    expect(blank.persona).toBe('')
  })

  it('restaurar deja el sistema publicado y vuelve a poner la persona de fábrica', () => {
    const shown = {
      system: 'publicado',
      instructions: 'publicado {max_findings}',
      persona: 'editada',
    }
    const seed = {
      system: 'fábrica',
      instructions: 'fábrica {max_findings}',
      persona: '# Corrección',
    }
    expect(restoredRoleText(shown, seed)).toEqual({
      system: 'publicado',
      instructions: 'publicado {max_findings}',
      persona: '# Corrección',
    })
    expect(personaAway(shown, seed)).toBe(true)
    expect(personaAway({ system: 'otro', persona: seed.persona }, seed)).toBe(false)
  })
})
