import { vi } from 'vitest'

import {
  applySnapshot,
  beginLaunch,
  getStackLog,
  mergedEntries,
  note,
  pollStackLog,
  resetStackLog,
} from '@/stackLog/store'

function line(seq: number, text: string, kind: 'paso' | 'salida' | 'error' = 'salida') {
  return { seq, at: `2026-12-07T05:40:0${seq}.000Z`, kind, text }
}

function respond(status: number, body: unknown) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

describe('log del arranque', () => {
  beforeEach(() => resetStackLog())
  afterEach(() => vi.unstubAllGlobals())

  it('añade lo nuevo del mismo arranque y empieza de cero con otro', () => {
    applySnapshot({ run: 1, running: true, next: 2, lines: [line(1, 'a'), line(2, 'b')] })
    applySnapshot({ run: 1, running: true, next: 3, lines: [line(2, 'b'), line(3, 'c')] })
    expect(getStackLog().server.map((entry) => entry.text)).toEqual(['a', 'b', 'c'])
    applySnapshot({ run: 2, running: true, next: 1, lines: [line(1, 'nuevo')] })
    expect(getStackLog().server.map((entry) => entry.text)).toEqual(['nuevo'])
  })

  it('mezcla lo del escritorio y lo del servidor por hora', () => {
    applySnapshot({ run: 1, running: false, next: 2, lines: [line(1, 'antes'), line(5, 'después')] })
    const state = getStackLog()
    const local = { id: 'l1', at: '2026-12-07T05:40:03.000Z', kind: 'escritorio' as const, text: 'medio' }
    expect(mergedEntries({ ...state, local: [local] }).map((entry) => entry.text)).toEqual([
      'antes',
      'medio',
      'después',
    ])
  })

  it('un arranque nuevo vacía lo que se veía', () => {
    applySnapshot({ run: 1, running: false, next: 1, lines: [line(1, 'viejo')] })
    note('pido')
    beginLaunch()
    expect(getStackLog().server).toEqual([])
    expect(getStackLog().local).toEqual([])
    expect(getStackLog().launching).toBe(true)
  })

  it('si stack-status empezó otro arranque, vuelve a pedir desde el principio', async () => {
    applySnapshot({ run: 1, running: false, next: 4, lines: [line(4, 'viejo')] })
    const fetch = vi
      .fn()
      .mockResolvedValueOnce(respond(200, { run: 2, running: true, next: 9, lines: [line(9, 'parcial')] }))
      .mockResolvedValueOnce(
        respond(200, { run: 2, running: true, next: 2, lines: [line(1, 'uno'), line(2, 'dos')] }),
      )
    vi.stubGlobal('fetch', fetch)
    await pollStackLog()
    expect(fetch.mock.calls.map((call) => call[0])).toEqual([
      '/api/stack/up/log?after=4',
      '/api/stack/up/log?after=0',
    ])
    expect(getStackLog().server.map((entry) => entry.text)).toEqual(['uno', 'dos'])
  })

  it('un fallo de lectura queda en el log una vez, con el código y el detalle', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockImplementation(() =>
        Promise.resolve(respond(502, { detail: 'no se pudo leer el log de stack-status' })),
      ),
    )
    await pollStackLog()
    await pollStackLog()
    const errors = getStackLog().local.filter((entry) => entry.kind === 'error')
    expect(errors).toHaveLength(1)
    expect(errors[0]?.text).toContain('HTTP 502: no se pudo leer el log de stack-status')
  })
})
