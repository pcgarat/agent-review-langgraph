import { placeGraph } from '@/graph/layout'

describe('capas del grafo', () => {
  it('un ciclo no invierte la columna ni apila las cajas', () => {
    const placed = placeGraph(
      ['a', 'b', 'c'],
      [
        ['a', 'b'],
        ['b', 'c'],
        ['c', 'b'],
      ],
      new Set(),
    )
    expect(placed.positions.a?.y).toBeLessThan(placed.positions.b?.y ?? 0)
    expect(placed.positions.b?.y).toBeLessThan(placed.positions.c?.y ?? 0)
    expect(placed.positions.a?.x).toBe(placed.positions.b?.x)
    expect(placed.routes.has('c->b')).toBe(false)
  })

  it('dos hijos quedan uno al lado del otro y el padre encima', () => {
    const placed = placeGraph(
      ['parent', 'left', 'right'],
      [
        ['parent', 'left'],
        ['parent', 'right'],
      ],
      new Set(),
    )
    expect(placed.positions.parent?.y).toBeLessThan(placed.positions.left?.y ?? 0)
    expect(placed.positions.left?.y).toBe(placed.positions.right?.y)
    expect(placed.positions.left?.x).not.toBe(placed.positions.right?.x)
    const left = placed.positions.left?.x ?? 0
    const right = placed.positions.right?.x ?? 0
    expect(Math.abs(left - right)).toBeGreaterThanOrEqual(200)
  })
})
