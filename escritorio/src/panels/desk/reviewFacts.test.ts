import { reviewFacts } from '@/panels/desk/reviewFacts'

describe('cifras de la review', () => {
  it('sin recorrido dice que aún no arrancó', () => {
    expect(reviewFacts(null)).toEqual([{ label: 'Estado', value: 'Aún no ha arrancado.' }])
  })

  it('junta gasto, pr, rama, duración y métricas', () => {
    const rows = reviewFacts(
      {
        state: 'completed',
        started_at: '2026-12-07T10:00:00.000Z',
        updated_at: '2026-12-07T10:02:05.000Z',
        pr_url: 'https://github.com/acme/widget/pull/4',
        source_branch: 'feature',
        tokens: 1500,
        token_limit: 20000,
        findings: 3,
        retries: 1,
        reads: { turns: 2, calls: 4, bytes: 1000, files: ['a.py'] },
      },
      Date.parse('2026-12-07T12:00:00.000Z'),
    )
    const value = (label: string) => rows.find((row) => row.label === label)
    expect(value('Gasto')?.value).toMatch(/1500 tokens/)
    expect(value('Gasto')?.value).toMatch(/20\.000/)
    expect(value('URL del PR')?.href).toBe('https://github.com/acme/widget/pull/4')
    expect(value('Rama')?.value).toBe('feature')
    expect(value('Duración')?.value).toBe('2 min 5 s')
    expect(value('Lecturas')?.value).toMatch(/2 turnos/)
    expect(value('Lecturas')?.value).toMatch(/1 fichero/)
    expect(value('Hallazgos')?.value).toBe('3')
    expect(value('Reintentos')?.value).toBe('1')
  })

  it('dice qué pasó con cada hallazgo', () => {
    const tally = { total: 31, published: 7, left_out: 0, held: 14, refuted: 9, minor: 1, unanchored: 0, declined: 0, pending: 0 }
    const value = (account: Parameters<typeof reviewFacts>[0]) =>
      reviewFacts(account).find((row) => row.label === 'Hallazgos')?.value
    expect(value({ state: 'completed', findings: 31, tally })).toBe(
      '31: 7 publicados, 14 retenidos, 9 refutados, 1 cierto pero no un fallo',
    )
    // Una review anterior, o que aún no llegó a la política, solo tiene el total.
    expect(value({ state: 'completed', findings: 31, tally: null })).toBe('31')
  })

  it('una review en curso cuenta hasta ahora', () => {
    const rows = reviewFacts(
      {
        state: 'in_progress',
        started_at: '2026-12-07T10:00:00.000Z',
        updated_at: '2026-12-07T10:00:10.000Z',
      },
      Date.parse('2026-12-07T10:01:00.000Z'),
    )
    expect(rows.find((row) => row.label === 'Duración')?.value).toBe('1 min')
    expect(rows.find((row) => row.label === 'Gasto')?.value).toBe('Sin gasto registrado')
  })
})
