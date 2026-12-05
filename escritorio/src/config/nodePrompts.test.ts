import { shownRoleText } from '@/config/nodePrompts'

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
})
