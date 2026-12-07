import { ApiError } from '@/api/client'

import {
  filterName,
  filterReviews,
  reviewLoadError,
  reviewsFromPayloads,
  type ReviewRow,
  type ReviewSnapshot,
  type ReviewStatus,
} from './reviews'

function row(reviewKey: string, status: ReviewStatus, engine = 'llm'): ReviewRow {
  return { reviewKey, status, engine }
}

function snapshot(partial: Partial<ReviewSnapshot> = {}): ReviewSnapshot {
  return {
    queue: [],
    active: [],
    human: [],
    fix: [],
    parked: [],
    dead: [],
    done: [],
    ...partial,
  }
}

const MIXED = snapshot({
  queue: [row('q', 'queue')],
  active: [row('a', 'active', 'claude · glm')],
  human: [row('h', 'human')],
  fix: [row('f', 'fix')],
  parked: [row('p', 'parked', 'claude')],
  dead: [row('d1', 'dead'), row('d2', 'dead')],
  done: [row('t1', 'done'), row('t2', 'done')],
})

describe('filtro del listado', () => {
  it('abre con cola, en marcha, pausas y aparcadas, y las terminadas debajo', () => {
    const listed = filterReviews(MIXED, 'current')
    expect(listed.rows.map((item) => item.reviewKey)).toEqual(['q', 'a', 'h', 'f', 'p', 't1', 't2'])
    expect(listed.finishedFrom).toBe(5)
    expect(listed.rows.slice(5).every((item) => item.status === 'done')).toBe(true)
    expect(listed.rows.some((item) => item.status === 'dead')).toBe(false)
  })

  it('un filtro deja solo ese estado y sigue contando los descartes', () => {
    const queued = filterReviews(MIXED, 'queue')
    expect(queued.rows.map((item) => item.status)).toEqual(['queue'])
    expect(queued.finishedFrom).toBeNull()
    expect(queued.discards).toBe(2)

    const running = filterReviews(MIXED, 'active')
    expect(running.rows.map((item) => item.reviewKey)).toEqual(['a'])
    expect(running.discards).toBe(2)

    const dead = filterReviews(MIXED, 'dead')
    expect(dead.rows.map((item) => item.reviewKey)).toEqual(['d1', 'd2'])
    expect(dead.discards).toBe(2)
  })

  it('el número de descartes no depende de qué filtro está elegido', () => {
    expect(filterName('dead', 2)).toBe('Descartes 2')
    expect(filterName('current', 2)).toBe('En curso y últimas')
    expect(filterName('queue', 2)).toBe('En cola')
    expect(filterName('dead', 0)).toBe('Descartes')
  })

  it('sin nada en curso, las terminadas siguen debajo', () => {
    const listed = filterReviews(snapshot({ done: [row('t', 'done')] }), 'current')
    expect(listed.finishedFrom).toBe(0)
    expect(listed.rows.map((item) => item.reviewKey)).toEqual(['t'])
    expect(listed.discards).toBe(0)
  })
})

describe('lectura de state e history', () => {
  it('clasifica cada lista y nombra el motor', () => {
    const read = reviewsFromPayloads(
      {
        queue: [{ review_key: 'org/a:1', engine: 'llm' }],
        active: [{ review_key: 'org/a:2', engine: 'claude', models: { cli: 'glm' } }],
        paused: {
          human: [{ review_key: 'org/a:3' }],
          fix: [{ review_key: 'org/a:4', engine: 'llm' }],
        },
        parked: [{ review_key: 'org/a:5', engine: 'claude', models: { cli: '' } }],
        dead: [{ review_key: 'org/a:9', engine: 'llm' }, { review_key: '' }],
      },
      [{ review_key: 'org/a:7', engine: 'llm' }],
    )
    expect(read.queue).toEqual([{ reviewKey: 'org/a:1', status: 'queue', engine: 'llm' }])
    expect(read.active[0]?.engine).toBe('claude · glm')
    expect(read.human[0]?.reviewKey).toBe('org/a:3')
    expect(read.human[0]?.engine).toBe('')
    expect(read.fix).toHaveLength(1)
    expect(read.parked[0]?.engine).toBe('claude')
    expect(read.dead.map((item) => item.reviewKey)).toEqual(['org/a:9'])
    expect(read.done[0]?.status).toBe('done')
  })

  it('un documento que no es el estado dice qué falló', () => {
    expect(() => reviewsFromPayloads([], [])).toThrow(/estado/)
    expect(() => reviewsFromPayloads({ paused: [] }, [])).toThrow(/pausas/)
    expect(() => reviewsFromPayloads({}, { review_key: 'x' })).toThrow(/histórico/)
    expect(reviewLoadError(new ApiError(503, { detail: 'redis caído' }))).toBe('redis caído')
    expect(reviewLoadError(new ApiError(500, null))).toBe('La lectura falló (HTTP 500).')
  })
})
