import { afterEach, describe, expect, it } from 'vitest'

import { preferredSection, rememberSection, resetNavMemory } from '@/config/navMemory'

afterEach(() => {
  resetNavMemory()
})

describe('memoria de la pestaña', () => {
  it('vuelve a la sección que estaba abierta en esa pestaña', () => {
    expect(preferredSection('grafo', ['lectura', 'reintentos'])).toBe('lectura')
    rememberSection('lectura')
    rememberSection('motor')
    expect(preferredSection('grafo', ['lectura', 'reintentos'])).toBe('lectura')
    expect(preferredSection('general', ['motor', 'nodos', 'claude'])).toBe('motor')
    expect(preferredSection('parametros', [])).toBeNull()
  })
})
