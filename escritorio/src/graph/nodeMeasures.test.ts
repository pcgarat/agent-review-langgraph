import { measuresOf, measuresWithPersonas } from '@/graph/nodeMeasures'

describe('medidas de una persona', () => {
  it('copia el reloj del revisor y el gasto de esa persona', () => {
    const measures = measuresWithPersonas(
      [
        {
          name: 'reviewer',
          entered_at: '2026-12-07T10:00:00.000Z',
          closed_at: '2026-12-07T10:00:04.000Z',
          tokens: 15,
          cached_tokens: 9,
        },
      ],
      [
        { name: 'correctness', executed: true, tokens: 10, cached_tokens: 4 },
        { name: 'security', executed: false, tokens: 5, cached_tokens: 5 },
      ]
    )
    expect(measures.correctness).toEqual({ time: '4 s', tokens: 10, cached: 4 })
    expect(measures.security).toBeUndefined()
    expect(measures.reviewer).toMatchObject({ tokens: 15, cached: 9 })
  })

  it('no multiplica el tiempo del reviewer cuando el fan-out repite las mismas marcas', () => {
    const stamp = {
      entered_at: '2026-12-07T10:00:00.000Z',
      closed_at: '2026-12-07T10:00:04.000Z',
    }
    const branchCount = 4
    const steps = [
      ...Array.from({ length: branchCount - 1 }, () => ({ name: 'reviewer', ...stamp })),
      { name: 'reviewer', ...stamp, tokens: 30, cached_tokens: 6 },
    ]
    const measures = measuresWithPersonas(
      steps,
      [{ name: 'correctness', executed: true, tokens: 12, cached_tokens: 2 }]
    )
    expect(measuresOf(steps).reviewer).toEqual({
      time: '4 s',
      tokens: 30,
      cached: 6,
    })
    expect(measures.reviewer?.time).toBe('4 s')
    expect(measures.correctness?.time).toBe('4 s')
  })

  it('una persona con duración propia usa su reloj (075 D6)', () => {
    const measures = measuresWithPersonas(
      [{ name: 'reviewer', entered_at: '2026-12-07T10:00:00.000Z', closed_at: '2026-12-07T10:10:00.000Z' }],
      [{ name: 'security', executed: true, tokens: 3, duration_s: 95 }],
    )
    expect(measures.reviewer?.time).toBe('10 min')
    expect(measures.security?.time).toBe('1 min 35 s')
  })

  it('un nombre que ya es nodo conserva su medida de nodo', () => {
    const measures = measuresWithPersonas(
      [
        { name: 'reviewer', entered_at: '2026-12-07T10:00:00.000Z', closed_at: '2026-12-07T10:10:00.000Z' },
        { name: 'seams', entered_at: '2026-12-07T10:00:00.000Z', closed_at: '2026-12-07T10:00:30.000Z', tokens: 7 },
      ],
      [{ name: 'seams', executed: true, tokens: 99, duration_s: 600 }],
    )
    expect(measures.seams).toEqual({ time: '30 s', tokens: 7, cached: null })
  })
})
