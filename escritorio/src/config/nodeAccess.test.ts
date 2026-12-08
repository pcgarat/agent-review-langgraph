import { graphNodeAccess, roleAccess } from '@/config/nodeAccess'

const LOOP = {
  review_tools_roles: 'correctness, security',
  review_tools_diff_pages_per_batch: 1,
  llm_reviewer_enabled: true,
  sandbox_enabled: true,
}

describe('acceso de un nodo', () => {
  it('un nodo sin modelo ni sandbox no gana ni lo uno ni lo otro', () => {
    expect(graphNodeAccess({ nodeId: 'scope', engine: 'llm', dials: LOOP })).toEqual({
      known: true,
      tools: [],
      byPersona: [],
      sandbox: 'no',
    })
    expect(graphNodeAccess({ nodeId: 'merge', engine: 'claude', dials: null })).toMatchObject({
      sandbox: 'no',
      tools: [],
    })
  })

  it('sin foto del arranque no rellena el revisor con lo de fuera', () => {
    expect(graphNodeAccess({ nodeId: 'reviewer', engine: 'llm', dials: null })).toMatchObject({
      known: false,
      sandbox: 'desconocido',
    })
  })

  it('el verificador no anuncia read_diff y el corrector apagado no entra al sandbox', () => {
    expect(
      roleAccess('verifier', { llm_reviewer_enabled: true, review_tools_diff_pages_per_batch: 1 }),
    ).toMatchObject({ tools: ['read_file', 'grep', 'list_dir'], sandbox: 'no' })
    expect(roleAccess('fixer', { sandbox_enabled: false, llm_reviewer_enabled: true })).toMatchObject({
      sandbox: 'no',
      tools: [],
    })
    expect(roleAccess('fixer', { sandbox_enabled: true })).toMatchObject({
      sandbox: 'si',
      sandboxNote: 'El parche se comprueba ahí.',
    })
  })

  it('apagar los revisores quita herramientas y sandbox a quien llama a un modelo', () => {
    const off = { ...LOOP, llm_reviewer_enabled: false }
    expect(roleAccess('correctness', off)).toMatchObject({ tools: [], sandbox: 'no' })
    expect(roleAccess('verifier', off).tools).toEqual([])
    expect(roleAccess('fixer', off).sandbox).toBe('no')
    expect(roleAccess('cli', off).tools).toEqual(['Read', 'Grep', 'Glob', 'Bash'])
  })

  it('un cuadrado de persona enseña solo las herramientas de ese rol', () => {
    expect(graphNodeAccess({ nodeId: 'correctness', engine: 'llm', dials: LOOP }).tools).toEqual([
      'read_file',
      'grep',
      'list_dir',
      'read_diff',
    ])
    expect(
      graphNodeAccess({
        nodeId: 'security',
        engine: 'llm',
        dials: { ...LOOP, review_tools_roles: 'correctness' },
      }).tools,
    ).toEqual([])
    expect(graphNodeAccess({ nodeId: 'correctness', engine: 'llm', dials: null })).toMatchObject({
      known: false,
    })
  })

  it('una persona fuera del bucle no hereda las herramientas de otra', () => {
    expect(roleAccess('security', { ...LOOP, review_tools_roles: 'correctness' }).tools).toEqual([])
    expect(roleAccess('correctness', { ...LOOP, review_tools_roles: 'correctness' }).tools).toEqual([
      'read_file',
      'grep',
      'list_dir',
      'read_diff',
    ])
  })
})
