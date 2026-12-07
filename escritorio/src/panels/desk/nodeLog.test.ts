import { nodeLogText, reasoningNode } from '@/panels/desk/nodeLog'

describe('diario de nodos', () => {
  it('lista la entrada, la duración, los tokens y la salida', () => {
    const text = nodeLogText(
      [
        {
          name: 'scope',
          entered_at: '2026-12-07T10:00:00.000Z',
          started_at: '2026-12-07T10:00:04.000Z',
          tokens: 0,
          output: '2 ficheros en el diff',
        },
        {
          name: 'reviewer',
          entered_at: '2026-12-07T10:00:04.000Z',
          started_at: '2026-12-07T10:02:09.000Z',
          tokens: 1500,
          output: '- [P1] Naming',
        },
      ],
      [],
      Date.parse('2026-12-07T11:00:00.000Z'),
    )
    expect(text).toContain('Alcance')
    expect(text).toContain('4 s')
    expect(text).toContain('0 tokens')
    expect(text).toContain('2 ficheros en el diff')
    expect(text).toContain('Revisor')
    expect(text).toContain('2 min 5 s')
    expect(text).toContain('1500 tokens')
    expect(text).toContain('- [P1] Naming')
  })

  it('un nodo en curso que aún no cerró se añade al final', () => {
    const text = nodeLogText([], [{ node: 'merge', started_at: '2026-12-07T10:00:00.000Z' }], Date.parse('2026-12-07T10:01:00.000Z'))
    expect(text).toContain('Fusión')
    expect(text).toContain('en curso')
    expect(text).toContain('1 min')
  })

  it('no repite el nodo que el recorrido ya deja abierto', () => {
    const text = nodeLogText(
      [{ name: 'merge', entered_at: '2026-12-07T10:00:00.000Z', started_at: '2026-12-07T10:00:00.000Z', tokens: 0 }],
      [{ node: 'merge', started_at: '2026-12-07T10:00:00.000Z' }],
      Date.parse('2026-12-07T10:00:10.000Z'),
    )
    expect(text.match(/Fusión/g)).toHaveLength(1)
  })
})

describe('nodo de un razonamiento', () => {
  it('el meta manda y, si no viene, las personas son del revisor', () => {
    expect(reasoningNode('correctness', 'reviewer')).toBe('reviewer')
    expect(reasoningNode('verifier', undefined)).toBe('verify')
    expect(reasoningNode('fixer', undefined)).toBe('fix_dispatch')
    expect(reasoningNode('security', undefined)).toBe('reviewer')
  })
})
