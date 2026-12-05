import { afterEach, describe, expect, it } from 'vitest'

import { preferredSection, rememberSection, resetNavMemory } from '@/config/navMemory'

afterEach(() => {
  resetNavMemory()
})

describe('memoria de la pestaña', () => {
  it('vuelve a la sección que estaba abierta en esa pestaña', () => {
    expect(preferredSection('grafo', ['nodos', 'politica'])).toBe('nodos')
    rememberSection('politica')
    rememberSection('motor')
    expect(preferredSection('grafo', ['nodos', 'politica'])).toBe('politica')
    expect(preferredSection('general', ['servidores', 'motor', 'claude'])).toBe('motor')
    expect(preferredSection('parametros', [])).toBeNull()
  })
})
