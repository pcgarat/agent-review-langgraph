import { nodeDetail } from '@/panels/desk/nodeDetail'
import type { ReviewSessionDetail } from '@/panels/desk/reviewSession'

const format = new Intl.NumberFormat('es-ES').format

const PUBLISHED: Record<string, unknown> = {
  review_tools_roles: 'correctness',
  review_tools_max_turns: 4,
  review_tools_max_calls: 8,
  review_tools_max_bytes: 60_000,
  review_tools_calls_per_turn: 3,
  review_tools_diff_pages_per_batch: 1,
}

const DONE: ReviewSessionDetail = {
  engine: 'llm',
  launch: null,
  running: [],
  trace: {
    state: 'completed',
    next: [],
    nodes: [
      { name: 'scope', summary: { files: 2, ignored: 1 } },
      {
        name: 'reviewer',
        summary: { returned: 3, contract: 1, l0: 0, kept: 2, capped: 1 },
        discarded: [{ stage: 'contract', id: 'f1', title: 'Roto', reason: 'no ancla' }],
        readings: { turns: 2, tool_calls: 4, bytes_served: 1000, files_read: ['src/a.py'] },
        spend: { tokens: 1500, limit: 20_000 },
      },
    ],
  },
}

const NOT_STARTED: ReviewSessionDetail = {
  engine: 'llm',
  launch: {
    overrides: {
      review_tools_roles: 'correctness, security',
      review_tools_max_turns: 7,
      review_tools_max_calls: 8,
      review_tools_max_bytes: 60_000,
      review_tools_calls_per_turn: 3,
      review_tools_diff_pages_per_batch: 1,
    },
  },
  trace: { state: 'in_progress', nodes: [], next: ['scope'] },
  running: [],
}

describe('detalle de un nodo', () => {
  it('un nodo hecho enseña cifras, lecturas y gasto', () => {
    const reviewer = nodeDetail({
      nodeId: 'reviewer',
      detail: DONE,
      published: PUBLISHED,
    })
    expect(reviewer).toMatchObject({
      kind: 'done',
      title: 'Revisor',
      personas: [],
      cifras:
        'La skill devolvió 3 · 1 descartado por contrato · 2 entran · 1 llamada recortada por el techo de salida',
      lecturas: `2 turnos · 4 lecturas · ${format(1000)} bytes · src/a.py`,
      gasto: `${format(1500)} tokens de ${format(20_000)}`,
    })
    if (reviewer.kind !== 'done') return
    expect(reviewer.discarded.map((item) => item.text)).toEqual(['#f1 · Roto — contrato: no ancla'])

    const scope = nodeDetail({
      nodeId: 'scope',
      detail: DONE,
      published: PUBLISHED,
      personas: ['correctness'],
    })
    expect(scope).toMatchObject({
      kind: 'done',
      title: 'Alcance',
      personas: [],
      cifras: '2 ficheros en el diff · 1 ignorado',
      lecturas: 'La traza no trae lecturas.',
      gasto: 'La traza no trae el gasto.',
      access: { known: true, tools: [], sandbox: 'no' },
    })
    expect(reviewer).toMatchObject({ access: { known: false, sandbox: 'desconocido' } })
    expect(JSON.stringify(reviewer)).not.toContain('read_file')
  })

  it('publish cuenta los inline que el VCS rechazó', () => {
    const detail: ReviewSessionDetail = {
      ...DONE,
      trace: {
        state: 'completed',
        next: [],
        nodes: [{ name: 'publish', summary: { published: 1, inline: 2, failed: 1 } }],
      },
    }
    expect(nodeDetail({ nodeId: 'publish', detail, published: PUBLISHED })).toMatchObject({
      kind: 'done',
      cifras: 'Comentario en el PR · 2 en línea · 1 rechazados por el VCS',
    })
  })

  it('una persona enseña sus cifras y la que no corrió dice que no se ejecutó', () => {
    const detail: ReviewSessionDetail = {
      ...DONE,
      models: { correctness: 'a', security: 'b' },
      launch: { overrides: PUBLISHED },
      trace: {
        state: 'completed',
        next: [],
        nodes: [
          {
            name: 'reviewer',
            entered_at: '2026-12-07T10:00:00.000Z',
            started_at: '2026-12-07T10:02:00.000Z',
            tokens: 15,
            cached_tokens: 9,
          },
        ],
        reviewers: [
          {
            name: 'correctness',
            executed: true,
            tokens: 10,
            cached_tokens: 4,
            stream_cuts: 1,
            summary: { returned: 1, contract: 0, l0: 0, kept: 1 },
            readings: { turns: 1, tool_calls: 2, bytes_served: 10, files_read: ['a.py'] },
            output: '- [P1] Naming',
          },
          { name: 'security', executed: false, tokens: 0, output: '' },
        ],
      },
    }
    const ran = nodeDetail({
      nodeId: 'correctness',
      detail,
      published: null,
      personas: ['correctness', 'security'],
    })
    expect(ran).toMatchObject({
      kind: 'done',
      title: 'Corrección',
      phase: 'hecho',
      cifras: 'La skill devolvió 1 · 1 entra',
      lecturas: `1 turno · 2 lecturas · ${format(10)} bytes · a.py`,
      gasto: `${format(10)} tokens`,
      output: '- [P1] Naming',
    })
    if (ran.kind !== 'done') return
    expect(ran.ajuste).toEqual([`Caché ${format(4)} tokens`, '1 corte de stream'])
    expect(JSON.stringify(ran)).not.toContain(format(15))

    const skipped = nodeDetail({
      nodeId: 'security',
      detail,
      published: null,
      personas: ['correctness', 'security'],
    })
    expect(skipped).toMatchObject({ kind: 'skipped', title: 'Seguridad', phase: 'apagado' })
  })

  it('acepta el uso y el gasto con los nombres del dominio', () => {
    const detail: ReviewSessionDetail = {
      engine: 'llm',
      trace: {
        state: 'completed',
        next: [],
        nodes: [
          {
            name: 'reviewer',
            summary: { returned: 1, contract: 0, l0: 0, kept: 1 },
            tool_usage: {
              correctness: { turns: 1, tool_calls: 2, bytes_served: 10, files_read: ['a.py'] },
            },
            tokens_spent: { correctness: 10, security: 5 },
          },
        ],
      },
    }
    const model = nodeDetail({ nodeId: 'reviewer', detail, published: null })
    expect(model).toMatchObject({
      kind: 'done',
      lecturas: `1 turno · 2 lecturas · ${format(10)} bytes · a.py`,
      gasto: `${format(15)} tokens`,
    })
  })

  it('un nodo pendiente que no lee no gana herramientas', () => {
    const scope = nodeDetail({
      nodeId: 'scope',
      detail: NOT_STARTED,
      published: PUBLISHED,
      personas: ['correctness'],
    })
    expect(scope).toMatchObject({ kind: 'plan', title: 'Alcance', reads: false, personas: [] })
    expect(JSON.stringify(scope)).not.toContain('read_file')

    const quiet: ReviewSessionDetail = {
      ...NOT_STARTED,
      launch: { overrides: { review_tools_roles: '' } },
    }
    const reviewer = nodeDetail({
      nodeId: 'correctness',
      detail: quiet,
      published: PUBLISHED,
      personas: ['correctness'],
    })
    expect(reviewer).toMatchObject({ kind: 'skipped', title: 'Corrección' })
    expect(JSON.stringify(reviewer)).not.toContain('read_file')
  })

  it('el revisor con bucle enseña herramientas y los topes del launch', () => {
    const model = nodeDetail({
      nodeId: 'correctness',
      detail: { ...NOT_STARTED, trace: null },
      published: PUBLISHED,
      personas: ['correctness'],
    })
    expect(model).toMatchObject({
      kind: 'plan',
      title: 'Corrección',
      personas: [],
      reads: true,
      tools: ['read_file', 'grep', 'list_dir', 'read_diff'],
    })
    if (model.kind !== 'plan' || !model.reads) return
    expect(model.limits).toContainEqual({ label: 'Turnos de lectura', value: format(7) })
    expect(model.limits).toContainEqual({ label: 'Volumen de lectura', value: format(60_000) })
  })

  it('en cola, sin launch, los topes salen de lo publicado', () => {
    const detail: ReviewSessionDetail = { engine: 'llm', launch: null, trace: null }
    const model = nodeDetail({ nodeId: 'reviewer', detail, published: PUBLISHED })
    if (model.kind !== 'plan' || !model.reads) throw new Error('el revisor debería leer')
    expect(model.limits).toContainEqual({ label: 'Turnos de lectura', value: format(4) })
  })

  it('con traza y sin launch no rellena el plan con lo publicado', () => {
    const detail: ReviewSessionDetail = { ...NOT_STARTED, launch: null }
    const model = nodeDetail({
      nodeId: 'correctness',
      detail,
      published: PUBLISHED,
      personas: ['correctness'],
    })
    expect(model).toMatchObject({ kind: 'skipped', title: 'Corrección' })
    expect(JSON.stringify(model)).not.toContain('read_file')
  })

  it('con el cupo de páginas a cero no anuncia read_diff', () => {
    const detail: ReviewSessionDetail = {
      ...NOT_STARTED,
      trace: null,
      launch: {
        overrides: {
          review_tools_roles: 'correctness',
          review_tools_diff_pages_per_batch: 0,
          review_tools_max_turns: 4,
        },
      },
    }
    const model = nodeDetail({ nodeId: 'reviewer', detail, published: null })
    if (model.kind !== 'plan' || !model.reads) throw new Error('el revisor debería leer')
    expect(model.tools).toEqual(['read_file', 'grep', 'list_dir'])
    expect(model.tools).not.toContain('read_diff')
  })

  it('el revisor de claude no hereda el bucle de lectura', () => {
    const detail: ReviewSessionDetail = { ...NOT_STARTED, engine: 'claude', trace: null }
    const model = nodeDetail({ nodeId: 'reviewer', detail, published: PUBLISHED })
    expect(model).toMatchObject({
      kind: 'plan',
      reads: false,
      access: {
        known: true,
        tools: ['Read', 'Grep', 'Glob', 'Bash'],
        sandbox: 'si',
        sandboxNote: 'Corre dentro del sandbox del runner.',
      },
    })
    expect(JSON.stringify(model)).not.toContain('read_file')
  })

  it('un nodo hecho usa las herramientas del arranque, no las publicadas ahora', () => {
    const detail: ReviewSessionDetail = {
      ...DONE,
      models: { correctness: 'a', security: 'b' },
      launch: {
        overrides: {
          review_tools_roles: 'security',
          review_tools_diff_pages_per_batch: 0,
        },
      },
    }
    const security = nodeDetail({
      nodeId: 'security',
      detail,
      published: PUBLISHED,
      personas: ['correctness', 'security'],
    })
    const correctness = nodeDetail({
      nodeId: 'correctness',
      detail,
      published: PUBLISHED,
      personas: ['correctness', 'security'],
    })
    expect(security).toMatchObject({
      kind: 'done',
      access: { tools: ['read_file', 'grep', 'list_dir'], byPersona: [], sandbox: 'no' },
    })
    expect(correctness).toMatchObject({
      kind: 'done',
      access: { tools: [], byPersona: [], sandbox: 'no' },
    })
  })

  it('en curso y sin arranque no copia las herramientas publicadas', () => {
    const detail: ReviewSessionDetail = {
      engine: 'llm',
      launch: null,
      trace: { state: 'in_progress', nodes: [], next: ['reviewer'] },
    }
    const model = nodeDetail({
      nodeId: 'correctness',
      detail,
      published: PUBLISHED,
      personas: ['correctness'],
    })
    expect(model).toMatchObject({ kind: 'plan', title: 'Corrección', reads: false, unavailable: true })
    expect(JSON.stringify(model)).not.toContain('read_file')
  })

  it('el verificador lee y el corrector solo entra al sandbox si iba a correr', () => {
    const verify = nodeDetail({
      nodeId: 'verify',
      detail: {
        engine: 'llm',
        trace: null,
        models: { verifier: 'otro' },
        launch: { overrides: { llm_model_verifier: 'otro' } },
      },
      published: null,
    })
    expect(verify).toMatchObject({
      kind: 'plan',
      access: { tools: ['read_file', 'grep', 'list_dir'], sandbox: 'no' },
    })

    const fix = nodeDetail({
      nodeId: 'fix_dispatch',
      detail: {
        engine: 'llm',
        trace: null,
        models: { fixer: 'parche' },
        launch: { overrides: { sandbox_enabled: true, llm_model_fixer: 'parche' } },
      },
      published: null,
    })
    expect(fix).toMatchObject({
      kind: 'plan',
      access: { tools: [], sandbox: 'si', sandboxNote: 'El parche se comprueba ahí.' },
    })

    const quiet = nodeDetail({
      nodeId: 'fix_dispatch',
      detail: {
        engine: 'llm',
        trace: null,
        models: { fixer: null },
        launch: { overrides: { sandbox_enabled: true, llm_model_fixer: 'parche' } },
      },
      published: null,
    })
    expect(quiet).toMatchObject({ access: { sandbox: 'no', tools: [] } })
  })

  it('un nodo que la review terminada no tocó no se ejecutó', () => {
    const model = nodeDetail({ nodeId: 'notify', detail: DONE, published: null })
    expect(model).toMatchObject({ kind: 'skipped', title: 'Aviso' })
  })
})
