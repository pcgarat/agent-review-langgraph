import { PARAMETERS, rowsFrom, SECTIONS, sectionsForMenu } from '@/config/catalog'
import { listRows, sectionCounts } from '@/config/listing'
import { exampleDocument } from '@/config/fixture'

describe('catálogo', () => {
  it('reparte las secciones: General se queda con servidores, motor y Claude', () => {
    expect(SECTIONS.filter((section) => section.menu === 'general').map((section) => section.id)).toEqual([
      'servidores',
      'motor',
      'claude',
    ])
    expect(SECTIONS.filter((section) => section.menu === 'parametros')).toEqual([])
    expect(sectionsForMenu('general', { counts: {}, current: 'nodos' }).map((section) => section.id)).toEqual([
      'servidores',
    ])
    expect(sectionsForMenu('grafo', { counts: { nodos: 2, otros: 0 }, current: 'motor' }).map((section) => section.title)).toEqual([
      'Nodos',
    ])
  })

  it('nombra los diales que el servidor publica hoy', () => {
    expect(Object.keys(PARAMETERS)).toHaveLength(60)
  })

  it('pinta la sección Operación con sus interruptores', () => {
    const rows = rowsFrom({ ...exampleDocument.initial, teams_enabled: false, decision_ttl_s: 604800 })
    const teams = rows.find((row) => row.name === 'teams_enabled')
    expect(teams?.section).toBe('operacion')
    expect(teams?.sectionTitle).toBe('Operación')
    expect(teams?.kind).toBe('bool')
    expect(rows.find((row) => row.name === 'decision_ttl_s')?.integer).toBe(false)
  })

  it('cada nombre es legible y cada explicación dice qué hace', () => {
    for (const [name, spec] of Object.entries(PARAMETERS)) {
      expect(spec.label.includes('_'), name).toBe(false)
      expect(spec.label.length, name).toBeGreaterThan(3)
      expect(spec.help.length, name).toBeGreaterThan(40)
      expect(SECTIONS.some((section) => section.id === spec.section), name).toBe(true)
    }
  })

  it('el techo antiguo se pinta en Alcance y autonomía, con el selector y la explicación', () => {
    const canon = PARAMETERS.max_autonomy
    const rows = rowsFrom({ max_autonomy_override: '', scope_ignore: 'vendor/' })
    const techo = rows.find((row) => row.name === 'max_autonomy_override')
    expect(techo?.section).toBe('politica')
    expect(techo?.sectionTitle).toBe('Alcance y autonomía')
    expect(techo?.label).toBe(canon?.label)
    expect(techo?.help).toBe(canon?.help)
    expect(techo?.kind).toBe('enum')
    expect(techo?.options).toEqual(canon?.options)
  })

  it('si llegan los dos nombres del techo, queda un solo control', () => {
    const rows = rowsFrom({ max_autonomy: 'report', max_autonomy_override: '' })
    expect(rows.map((row) => row.name)).toEqual(['max_autonomy'])
  })

  it('un dial desconocido sigue en el formulario, en Otros', () => {
    const rows = rowsFrom({ ...exampleDocument.initial, futuro_dial: 3 })
    const extra = rows.find((row) => row.name === 'futuro_dial')
    expect(extra?.section).toBe('otros')
    expect(extra?.kind).toBe('number')
    expect(extra?.label).toBe('futuro_dial')
  })

  it('la búsqueda cruza secciones y marca el otro motor', () => {
    const rows = rowsFrom(exampleDocument.initial)
    const found = listRows(rows, { section: 'motor', query: 'turnos', engine: 'llm' })
    expect(found.searching).toBe(true)
    expect(found.items.map((row) => row.name)).toEqual(
      expect.arrayContaining(['claude_max_turns', 'review_tools_max_turns']),
    )
    const hidden = listRows(rows, { section: 'motor', query: '', engine: 'llm' })
    expect(hidden.items.some((row) => row.name === 'claude_model')).toBe(false)
    const searched = listRows(rows, { section: 'motor', query: 'claude_model', engine: 'llm' })
    expect(searched.items[0]?.otherEngine).toBe(true)
  })

  it('cuenta solo lo que se ve con el motor elegido', () => {
    const rows = rowsFrom(exampleDocument.initial)
    const counts = sectionCounts(rows, 'claude')
    expect(counts.motor).toBe(1)
    expect(counts.nodos).toBe(2)
    expect(counts.lectura).toBe(12)
  })
})
