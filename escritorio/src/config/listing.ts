import {
  belongsToEngine,
  belongsToProvider,
  SECTIONS,
  sectionSpec,
  type ParameterRow,
  type SectionId,
  type VcsProvider,
} from '@/config/catalog'

export interface ListedRow extends ParameterRow {
  /** Coincide con la búsqueda pero pertenece al otro motor. */
  otherEngine: boolean
}

export function listRows(
  rows: readonly ParameterRow[],
  options: {
    section: SectionId
    query: string
    engine: 'llm' | 'claude'
    provider?: VcsProvider | null
  },
): { items: ListedRow[]; searching: boolean } {
  const query = options.query.trim().toLowerCase()
  const provider = options.provider ?? null
  const visible = rows.filter((row) => belongsToProvider(row, provider))
  if (query !== '') {
    return {
      searching: true,
      items: visible
        .filter((row) => matches(row, query))
        .map((row) => ({ ...row, otherEngine: !belongsToEngine(row, options.engine) })),
    }
  }
  return {
    searching: false,
    items: visible
      .filter((row) => row.section === options.section && belongsToEngine(row, options.engine))
      .map((row) => ({ ...row, otherEngine: false })),
  }
}

function matches(row: ParameterRow, query: string): boolean {
  return (
    row.label.toLowerCase().includes(query) ||
    row.help.toLowerCase().includes(query) ||
    row.name.toLowerCase().includes(query) ||
    row.sectionTitle.toLowerCase().includes(query)
  )
}

export interface SettingGroup {
  key: string
  title: string | null
  rows: ListedRow[]
}

/** Orden de los rótulos. Un bloque sin nombre va delante: la cabecera de la sección ya lo dice. */
const GROUP_ORDER = [
  'Qué puede hacer',
  'Cupo',
  'Qué se reutiliza',
  'Entre lotes',
  'Cómo se parte el diff',
  'Topes',
  'Autonomía',
  'Entrega',
  'Si no se cierra',
  'Perfil',
  'De un paso',
  'De un lote',
  'Qué entra',
  'Hasta dónde',
  'Techo',
  'Sesión y pasarela',
  'Quién publica',
  'Seguimiento',
  'Verificación',
  'Copias de lectura',
  'Cola de parches',
  'Bitbucket',
  'Llamadas',
  'GitHub',
]

/**
 * Parte las filas en tarjetas. Sin búsqueda, un solo bloque no repite el título
 * de la sección. Con búsqueda, el rótulo dice la sección y, si la hay, la agrupación.
 */
export function settingGroups(rows: readonly ListedRow[], searching: boolean): SettingGroup[] {
  if (rows.length === 0) return []
  const sectionIds = searching
    ? SECTIONS.map((section) => section.id).filter((id) => rows.some((row) => row.section === id))
    : [rows[0]!.section]
  const groups: SettingGroup[] = []
  for (const section of sectionIds) {
    const inSection = searching ? rows.filter((row) => row.section === section) : [...rows]
    const names = [...new Set(inSection.map((row) => row.group ?? ''))].sort(
      (left, right) => groupRank(left) - groupRank(right) || left.localeCompare(right, 'es'),
    )
    for (const name of names) {
      groups.push({
        key: `${section}:${name}`,
        title: groupTitle(section, name, searching),
        rows: inSection.filter((row) => (row.group ?? '') === name),
      })
    }
  }
  return groups
}

function groupTitle(section: SectionId, name: string, searching: boolean): string | null {
  if (name === '') return searching ? sectionSpec(section).title : null
  return searching ? `${sectionSpec(section).title} · ${name}` : name
}

function groupRank(name: string): number {
  if (name === '') return -1
  const index = GROUP_ORDER.indexOf(name)
  return index === -1 ? GROUP_ORDER.length : index
}

export function sectionCounts(
  rows: readonly ParameterRow[],
  engine: 'llm' | 'claude',
  provider: VcsProvider | null = null,
): Partial<Record<SectionId, number>> {
  const counts: Partial<Record<SectionId, number>> = {}
  for (const row of rows) {
    if (!belongsToEngine(row, engine) || !belongsToProvider(row, provider)) continue
    counts[row.section] = (counts[row.section] ?? 0) + 1
  }
  return counts
}
