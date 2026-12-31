import { beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError } from '@/api/client'
import { estimateText, postConfirmed, shortDate, type Estimate } from '@/panels/desk/goldset'

const harness = vi.hoisted(() => ({ post: vi.fn() }))

vi.mock('@/api/client', async () => {
  const actual = await vi.importActual<typeof import('@/api/client')>('@/api/client')
  return { ...actual, api: { get: vi.fn(), del: vi.fn(), post: (...args: unknown[]) => harness.post(...args) } }
})

const GASTA: Estimate = {
  spends: true,
  cases: 7,
  reviewer_calls: 10,
  verifier_calls_max: 35,
  calls: 45,
  at_least: true,
  detail: [],
}

describe('estimación', () => {
  it('dice al menos cuántas llamadas y el tope del verificador', () => {
    expect(estimateText(GASTA)).toBe(
      'Al menos 10 llamadas al modelo en 7 casos, más las del verificador en hasta 35 sitios del código.',
    )
  })

  it('un replay no gasta', () => {
    expect(estimateText({ ...GASTA, spends: false })).toBe('No llama al modelo: no gasta tokens.')
  })
})

describe('shortDate', () => {
  it('pasa la hora UTC de la API a la hora local', () => {
    const value = '2026-12-23T23:53:53.286965+00:00'
    const local = new Date(value)
    const pad = (n: number) => String(n).padStart(2, '0')
    expect(shortDate(value)).toBe(
      `${local.getFullYear()}-${pad(local.getMonth() + 1)}-${pad(local.getDate())} ${pad(local.getHours())}:${pad(local.getMinutes())}`,
    )
  })

  it('sin fecha no inventa una, y una ilegible sale tal cual', () => {
    expect(shortDate(null)).toBe('')
    expect(shortDate('ayer')).toBe('ayer')
  })
})

describe('postConfirmed', () => {
  beforeEach(() => harness.post.mockReset())

  it('pregunta con la estimación del 409 y repite con confirm', async () => {
    harness.post
      .mockRejectedValueOnce(new ApiError(409, { detail: 'confirma', estimate: GASTA }))
      .mockResolvedValueOnce({ job_id: 'ej-1' })
    const ask = vi.fn().mockResolvedValue(true)
    const result = await postConfirmed('/api/eval/jobs', { mode: 'record' }, ask)
    expect(ask).toHaveBeenCalledWith(GASTA)
    expect(harness.post).toHaveBeenLastCalledWith('/api/eval/jobs', { mode: 'record', confirm: true })
    expect(result).toEqual({ job_id: 'ej-1' })
  })

  it('con un no, no repite', async () => {
    harness.post.mockRejectedValueOnce(new ApiError(409, { detail: 'confirma', estimate: GASTA }))
    const result = await postConfirmed('/api/eval/jobs', { mode: 'live' }, async () => false)
    expect(result).toBeNull()
    expect(harness.post).toHaveBeenCalledTimes(1)
  })

  it('otro error sale tal cual', async () => {
    harness.post.mockRejectedValueOnce(new ApiError(400, { detail: 'No hay caso' }))
    await expect(postConfirmed('/api/eval/jobs', {}, async () => true)).rejects.toThrow()
  })
})
