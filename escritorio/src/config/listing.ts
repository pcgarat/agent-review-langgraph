import { belongsToEngine, type ParameterRow, type SectionId } from '@/config/catalog'

export interface ListedRow extends ParameterRow {
  /** Coincide con la búsqueda pero pertenece al otro motor. */
  otherEngine: boolean
}

export function listRows(
  rows: readonly ParameterRow[],
  options: { section: SectionId; query: string; engine: 'llm' | 'claude' },
): { items: ListedRow[]; searching: boolean } {
  const query = options.query.trim().toLowerCase()
  if (query !== '') {
    return {
      searching: true,
      items: rows
        .filter((row) => matches(row, query))
        .map((row) => ({ ...row, otherEngine: !belongsToEngine(row, options.engine) })),
    }
  }
  return {
    searching: false,
    items: rows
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

export function sectionCounts(
  rows: readonly ParameterRow[],
  engine: 'llm' | 'claude',
): Partial<Record<SectionId, number>> {
  const counts: Partial<Record<SectionId, number>> = {}
  for (const row of rows) {
    if (!belongsToEngine(row, engine)) continue
    counts[row.section] = (counts[row.section] ?? 0) + 1
  }
  return counts
}
