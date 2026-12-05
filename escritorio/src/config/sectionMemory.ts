import { SECTIONS, type SectionId } from '@/config/catalog'

export const SECTION_STORAGE_KEY = 'escritorio.section'

export function readStoredSection(): SectionId {
  try {
    const raw = localStorage.getItem(SECTION_STORAGE_KEY)
    if (raw !== null && SECTIONS.some((section) => section.id === raw)) return raw as SectionId
  } catch (error) {
    console.warn('[escritorio] no se pudo leer la sección', error)
  }
  return 'motor'
}

export function storeSection(section: SectionId): void {
  try {
    localStorage.setItem(SECTION_STORAGE_KEY, section)
  } catch (error) {
    console.warn('[escritorio] no se pudo guardar la sección', error)
  }
}
