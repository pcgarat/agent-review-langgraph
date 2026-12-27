import { describe, expect, it } from 'vitest'

import { foundText, percentText, runScope, runTabTitle, runTitle, runWhat, runWhen, runWhenShort } from '@/panels/desk/runLabel'

const SIETE = ['l-despensa', 'l-inventario', 'l-nomina', 'm-pedido', 'm-sesion', 's-reembolso', 's-reintento']

function run(command: string, mode: string, cases: string[] = SIETE) {
  return { id: 'ev-1', created_at: '2026-12-24T01:40:00+00:00', mode, command, conclusion: '', cases }
}

describe('qué se hizo', () => {
  it('nombra cada orden y modo, y deja lo desconocido tal cual', () => {
    expect(runWhat(run('eval', 'replay'))).toBe('Con grabación')
    expect(runWhat(run('eval', 'live'))).toBe('Con el modelo real')
    expect(runWhat(run('banco', 'replay'))).toBe('Entero o por grupos')
    expect(runWhat(run('launch', 'muestra'))).toBe('Reviews completas')
    expect(runWhat(run('otra', 'raro'))).toBe('otra')
  })
})

describe('sobre qué casos', () => {
  it('uno por su nombre, hasta tres con comas y más como «N casos»', () => {
    expect(runScope(['s-reembolso'])).toBe('s-reembolso')
    expect(runScope(['m-pedido', 's-reintento'])).toBe('m-pedido, s-reintento')
    expect(runScope(SIETE)).toBe('7 casos')
    expect(runScope([])).toBe('')
    expect(runScope(undefined)).toBe('')
  })

  it('el título junta las dos cosas, y sin casos solo dice qué se hizo', () => {
    expect(runTitle(run('eval', 'replay'))).toBe('Con grabación · 7 casos')
    expect(runTitle(run('eval', 'live', ['s-reembolso']))).toBe('Con el modelo real · s-reembolso')
    expect(runTitle(run('eval', 'replay', []))).toBe('Con grabación')
  })
})

describe('cuándo', () => {
  // `TZ=UTC` en `vite.config`: la hora local de los tests es la UTC.
  it('fecha y hora locales, y solo la hora si es de hoy', () => {
    const value = '2026-12-24T01:40:00+00:00'
    expect(runWhen(value)).toMatch(/24 dic 2026.*1:40/)
    expect(runWhenShort(value, new Date('2026-12-24T20:00:00Z'))).toMatch(/^0?1:40$/)
    expect(runWhenShort(value, new Date('2026-12-25T20:00:00Z'))).toMatch(/24 dic 2026/)
    expect(runWhen(null)).toBe('')
    expect(runWhen('no es fecha')).toBe('')
  })

  it('la pestaña lleva el título y la hora', () => {
    expect(runTabTitle(run('eval', 'replay'), new Date('2026-12-24T20:00:00Z'))).toMatch(/^Con grabación · 7 casos · 0?1:40$/)
  })
})

describe('encontrados', () => {
  it('dice «N de M» cuando las cuentas casan con el recall, y si no, solo el porcentaje', () => {
    expect(foundText({ metrics: { recall: 0.6667 }, counts: { tp: 2, fn: 1 } })).toBe('2 de 3 · 67 %')
    expect(foundText({ metrics: { recall: 1 }, counts: { tp: 3, fn: 1 } })).toBe('100 %')
    expect(foundText({ metrics: { recall: 0.5 } })).toBe('50 %')
    expect(foundText({ metrics: { recall: null } })).toBe('—')
    expect(foundText(null)).toBe('—')
    expect(percentText(0.6667)).toBe('67 %')
  })
})
