import { measuresWithPersonas } from '@/graph/nodeMeasures'

describe('medidas de una persona', () => {
  it('copia el reloj del revisor y el gasto de esa persona', () => {
    const measures = measuresWithPersonas(
      [
        {
          name: 'reviewer',
          entered_at: '2026-12-07T10:00:00.000Z',
          started_at: '2026-12-07T10:00:04.000Z',
          tokens: 15,
          cached_tokens: 9,
        },
      ],
      [
        { name: 'correctness', executed: true, tokens: 10, cached_tokens: 4 },
        { name: 'security', executed: false, tokens: 5, cached_tokens: 5 },
      ],
      Date.parse('2026-12-07T11:00:00.000Z'),
    )
    expect(measures.correctness).toEqual({ time: '4 s', tokens: 10, cached: 4 })
    expect(measures.security).toBeUndefined()
    expect(measures.reviewer).toMatchObject({ tokens: 15, cached: 9 })
  })
})
