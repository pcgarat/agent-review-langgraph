import { sectionSpec, type SectionId, type VcsProvider } from '@/config/catalog'
import type { DeploymentItem } from '@/api/types'

export interface DeploymentBlock {
  key: string
  title: string
  items: DeploymentItem[]
}

const KNOWN: ReadonlySet<string> = new Set<SectionId>([
  'entorno',
  'repositorio',
  'panel',
  'teams',
  'runner',
  'sandbox',
  'ingesta',
])

/** El proveedor lo anuncia el worker. Sin anuncio, se enseñan los dos bloques. */
export function selectedProvider(items: readonly DeploymentItem[]): VcsProvider | null {
  const slot = items.find((item) => item.name === 'vcs_provider' && item.kind === 'value')
  if (slot?.value === 'twg' || slot?.value === 'github') return slot.value
  return null
}

export function deploymentItems(
  items: readonly DeploymentItem[],
  options: { section: SectionId; query: string; provider?: VcsProvider | null },
): { items: DeploymentItem[]; searching: boolean } {
  const query = options.query.trim().toLowerCase()
  const provider = options.provider ?? null
  const visible = items.filter((item) => matchesProvider(item, provider))
  if (query !== '') {
    return {
      searching: true,
      items: visible.filter((item) => matches(item, query)),
    }
  }
  return {
    searching: false,
    items: visible.filter((item) => item.section === options.section),
  }
}

function matchesProvider(item: DeploymentItem, provider: VcsProvider | null): boolean {
  if (provider === 'twg' && item.group === 'GitHub') return false
  if (provider === 'github' && item.group === 'Bitbucket') return false
  return true
}

/**
 * Conserva el orden del anuncio. En una búsqueda el rótulo dice la sección.
 *
 * Un grupo se junta aunque el anuncio lo parta. Si no, dos tarjetas compartirían
 * la clave `sección:grupo` y React no desmonta la segunda al cambiar de sección.
 */
export function deploymentBlocks(items: readonly DeploymentItem[], searching: boolean): DeploymentBlock[] {
  const blocks: DeploymentBlock[] = []
  const byKey = new Map<string, DeploymentBlock>()
  for (const item of items) {
    const key = `${item.section}:${item.group}`
    const existing = byKey.get(key)
    if (existing !== undefined) {
      existing.items.push(item)
      continue
    }
    const block: DeploymentBlock = { key, title: blockTitle(item, searching), items: [item] }
    byKey.set(key, block)
    blocks.push(block)
  }
  return blocks
}

export function countBySection(
  items: readonly DeploymentItem[],
  provider: VcsProvider | null = null,
): Partial<Record<SectionId, number>> {
  const counts: Partial<Record<SectionId, number>> = {}
  for (const item of items) {
    if (!KNOWN.has(item.section) || !matchesProvider(item, provider)) continue
    const section = item.section as SectionId
    counts[section] = (counts[section] ?? 0) + 1
  }
  return counts
}

function matches(item: DeploymentItem, query: string): boolean {
  return (
    item.label.toLowerCase().includes(query) ||
    item.help.toLowerCase().includes(query) ||
    item.name.toLowerCase().includes(query) ||
    item.group.toLowerCase().includes(query)
  )
}

function blockTitle(item: DeploymentItem, searching: boolean): string {
  if (!searching || !KNOWN.has(item.section)) return item.group
  return `${sectionSpec(item.section as SectionId).title} · ${item.group}`
}
