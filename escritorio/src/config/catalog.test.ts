import { PARAMETERS, rowsFrom, SECTIONS, sectionsForMenu } from '@/config/catalog'
import { listRows, sectionCounts, settingGroups } from '@/config/listing'
import { exampleDocument } from '@/config/fixture'

describe('catálogo', () => {
  it('reparte las secciones: Revisión decide, Grafo mecaniza y Despliegue conecta', () => {
    expect(SECTIONS.filter((section) => section.menu === 'general').map((section) => section.id)).toEqual([
      'motor',
      'nodos',
      'registro',
      'politica',
      'vida',
      'claude',
      'sin_clasificar',
    ])
    expect(SECTIONS.filter((section) => section.menu === 'grafo').map((section) => section.id)).toEqual([
      'lotes',
      'lectura',
      'verificador',
      'parches',
      'reintentos',
      'analista',
    ])
    expect(SECTIONS.filter((section) => section.menu === 'parametros').map((section) => section.id)).toEqual([
      'servidores',
      'arranque',
      'entorno',
      'repositorio',
      'panel',
      'teams',
      'runner',
      'sandbox',
      'ingesta',
      'trazas',
      'credenciales',
    ])
    expect(sectionsForMenu('parametros', { counts: {}, current: 'motor' }).map((section) => section.id)).toEqual([
      'servidores',
      'arranque',
      'entorno',
      'repositorio',
      'panel',
      'teams',
      'runner',
      'sandbox',
      'ingesta',
      'trazas',
      'credenciales',
    ])
    expect(sectionsForMenu('general', { counts: {}, current: 'nodos' }).map((section) => section.id)).toEqual([
      'nodos',
    ])
    expect(sectionsForMenu('grafo', { counts: { lotes: 2 }, current: 'motor' }).map((section) => section.title)).toEqual([
      'Lotes y coste',
    ])
  })

  it('nombra los diales que el servidor publica hoy', () => {
    expect(Object.keys(PARAMETERS)).toHaveLength(128)
  })

  it('junta cada interruptor con su servicio y la vida de una revisión aparte del motor', () => {
    const rows = rowsFrom({
      ...exampleDocument.initial,
      teams_enabled: false,
      sandbox_enabled: true,
      llm_reviewer_enabled: true,
      decision_ttl_s: 604800,
      max_review_attempts: 3,
      checkpoint_retention_days: 30,
      cancel_ttl_s: 604800,
    })
    const teams = rows.find((row) => row.name === 'teams_enabled')
    expect(teams?.section).toBe('teams')
    expect(teams?.sectionTitle).toBe('Teams')
    expect(teams?.label).toBe('Avisos por Teams')
    expect(teams?.kind).toBe('bool')
    expect(rows.find((row) => row.name === 'sandbox_enabled')?.section).toBe('sandbox')
    expect(rows.find((row) => row.name === 'llm_reviewer_enabled')?.section).toBe('motor')
    const espera = rows.find((row) => row.name === 'decision_ttl_s')
    expect(espera?.section).toBe('vida')
    expect(espera?.sectionTitle).toBe('Vida de una revisión')
    expect(espera?.integer).toBe(false)
    expect(rows.find((row) => row.name === 'max_review_attempts')?.section).toBe('vida')
    expect(rows.find((row) => row.name === 'checkpoint_retention_days')?.section).toBe('vida')
    expect(rows.find((row) => row.name === 'cancel_ttl_s')?.section).toBe('vida')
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
    expect(extra?.section).toBe('sin_clasificar')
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

  it('parte Lectura, Parches y Reintentos en bloques de a lo sumo siete', () => {
    const rows = listRows(rowsFrom(exampleDocument.initial), {
      section: 'lectura',
      query: '',
      engine: 'llm',
    }).items
    const groups = settingGroups(rows, false)
    expect(groups.map((group) => group.title)).toEqual([
      'Qué puede hacer',
      'Cupo',
      'Qué se reutiliza',
      'Entre lotes',
    ])
    expect(groups.every((group) => group.rows.length <= 7 && group.rows.length > 0)).toBe(true)

    const parches = listRows(
      rowsFrom({
        fix_delivery: 'diff',
        max_fix_lines: 80,
        fixer_window_lines: 400,
        max_fix_attempts_job: 2,
      }),
      { section: 'parches', query: '', engine: 'llm' },
    ).items
    expect(parches.map((row) => row.sectionTitle)).toEqual(['Parches', 'Parches', 'Parches', 'Parches'])
    expect(settingGroups(parches, false).map((group) => group.title)).toEqual(['Entrega', 'Si no se cierra'])
    expect(parches.length).toBeLessThanOrEqual(7)

    const retries = listRows(
      rowsFrom({
        node_retry_max_attempts: 2,
        node_retry_initial_interval_s: 1,
        node_retry_backoff_factor: 2,
        node_retry_max_interval_s: 30,
      }),
      { section: 'reintentos', query: '', engine: 'llm' },
    ).items
    expect(retries.map((row) => row.sectionTitle)).toEqual(['Reintentos', 'Reintentos', 'Reintentos', 'Reintentos'])
    expect(settingGroups(retries, false).map((group) => group.title)).toEqual(['De un paso'])
  })

  it('en una búsqueda el rótulo dice la sección y el bloque', () => {
    const rows = listRows(
      rowsFrom({ ...exampleDocument.initial, node_retry_max_attempts: 2, teams_enabled: false }),
      { section: 'motor', query: 'intento', engine: 'llm' },
    ).items
    const titles = settingGroups(rows, true).map((group) => group.title)
    expect(titles).toEqual(expect.arrayContaining(['Reintentos · De un lote', 'Reintentos · De un paso']))
  })

  it('cuenta solo lo que se ve con el motor elegido', () => {
    const rows = rowsFrom(exampleDocument.initial)
    const claude = sectionCounts(rows, 'claude')
    expect(claude.motor).toBe(1)
    expect(claude.nodos).toBe(2)
    expect(claude.lectura).toBeUndefined()
    expect(claude.claude).toBe(2)
    const llm = sectionCounts(rows, 'llm')
    expect(llm.lectura).toBe(16)
    expect(llm.claude).toBeUndefined()
  })

  it('esconde el proveedor que no está activo y lo deja en el formulario', () => {
    const rows = rowsFrom({ bitbucket_workspace: 'acme', github_owner: 'acme' })
    const shown = listRows(rows, { section: 'repositorio', query: '', engine: 'llm', provider: 'twg' }).items
    expect(shown.map((row) => row.name)).toEqual(['bitbucket_workspace'])
    expect(rows.map((row) => row.name)).toEqual(['bitbucket_workspace', 'github_owner'])
  })
})
