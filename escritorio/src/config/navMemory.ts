import { menuOf, type MenuId, type SectionId } from '@/config/catalog'

const lastInMenu: Partial<Record<MenuId, SectionId>> = {}

/** Recuerda la sección abierta en su pestaña, para volver a ella al cambiar de pestaña. */
export function rememberSection(section: SectionId): void {
  lastInMenu[menuOf(section)] = section
}

export function preferredSection(menu: MenuId, available: readonly SectionId[]): SectionId | null {
  const remembered = lastInMenu[menu]
  if (remembered !== undefined && available.includes(remembered)) return remembered
  return available[0] ?? null
}

export function resetNavMemory(): void {
  for (const key of Object.keys(lastInMenu)) delete lastInMenu[key as MenuId]
}
