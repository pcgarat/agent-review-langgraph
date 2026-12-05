import { afterEach, describe, expect, it } from 'vitest'

import { SECTION_STORAGE_KEY, readStoredSection, storeSection } from '@/config/sectionMemory'

afterEach(() => {
  localStorage.clear()
})

describe('sección recordada', () => {
  it('recupera una sección conocida y descarta el resto', () => {
    expect(readStoredSection()).toBe('motor')
    storeSection('politica')
    expect(localStorage.getItem(SECTION_STORAGE_KEY)).toBe('politica')
    expect(readStoredSection()).toBe('politica')
    localStorage.setItem(SECTION_STORAGE_KEY, 'no-existe')
    expect(readStoredSection()).toBe('motor')
  })
})
