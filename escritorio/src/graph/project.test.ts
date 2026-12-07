import { graphMap } from '@/graph/maps'
import { projectGraph } from '@/graph/project'
import type { Engine, GraphTrace, Phase } from '@/graph/types'

const LLM_NODES = [
  'scope',
  'reviewer',
  'merge',
  'verify',
  'policy',
  'hitl',
  'fix_dispatch',
  'publish',
  'fix_wait',
  'publish_fix',
  'notify_fix',
  'notify',
]

const CLAUDE_NODES = ['scope', 'reviewer', 'merge', 'stamp', 'hitl', 'publish', 'notify']

const FIX_NODES = ['fix_dispatch', 'fix_wait', 'publish_fix', 'notify_fix']

function phases(motor: Engine, traza?: GraphTrace | null, personas?: readonly string[]): Record<string, Phase> {
  return Object.fromEntries(projectGraph(motor, traza, personas).nodes.map((node) => [node.id, node.phase]))
}

describe('proyección del grafo', () => {
  it('no comparte el mapa entre motores', () => {
    const llm = graphMap('llm')
    const claude = graphMap('claude')
    expect(llm).not.toBe(claude)
    expect(llm.positions).not.toBe(claude.positions)
    expect(llm.nodes).not.toEqual(claude.nodes)
    expect(llm.positions.scope).not.toBe(claude.positions.scope)

    const llmIds = projectGraph('llm').nodes.map((node) => node.id)
    const claudeIds = projectGraph('claude').nodes.map((node) => node.id)
    expect(llmIds).toEqual(LLM_NODES)
    expect(claudeIds).toEqual(CLAUDE_NODES)
    expect(llmIds).not.toEqual(claudeIds)
  })

  it('el motor claude no incluye verify, policy ni los nodos de fix', () => {
    const projected = projectGraph('claude')
    const ids = projected.nodes.map((node) => node.id)
    expect(ids).not.toContain('verify')
    expect(ids).not.toContain('policy')
    for (const id of FIX_NODES) expect(ids).not.toContain(id)
    const mentioned = projected.edges.flatMap((edge) => [edge.source, edge.target])
    expect(mentioned).not.toContain('verify')
    expect(mentioned).not.toContain('policy')
    for (const id of FIX_NODES) expect(mentioned).not.toContain(id)
    expect(projected.edges.map((edge) => [edge.source, edge.target])).toEqual([
      ['scope', 'reviewer'],
      ['reviewer', 'merge'],
      ['merge', 'stamp'],
      ['stamp', 'hitl'],
      ['hitl', 'publish'],
      ['publish', 'notify'],
    ])
  })

  it('sin traza deja todos los nodos pendientes', () => {
    expect(Object.values(phases('llm'))).toEqual(LLM_NODES.map(() => 'pendiente'))
    expect(Object.values(phases('claude', null))).toEqual(CLAUDE_NODES.map(() => 'pendiente'))
  })

  it('marca en curso el nodo que corre y hechos los que la traza ya registró', () => {
    const traza: GraphTrace = {
      state: 'in_progress',
      nodes: [{ name: 'scope' }, { name: 'reviewer' }],
      next: ['merge'],
      running: ['merge'],
    }
    const got = phases('llm', traza)
    expect(got.merge).toBe('en curso')
    expect(got.scope).toBe('hecho')
    expect(got.reviewer).toBe('hecho')
    expect(got.verify).toBe('apagado')
    expect(got.notify).toBe('apagado')
  })

  it('sin marca de progreso, el next de una review en curso es el nodo vivo', () => {
    const got = phases('claude', {
      state: 'in_progress',
      nodes: [{ name: 'scope' }],
      next: ['reviewer'],
    })
    expect(got.scope).toBe('hecho')
    expect(got.reviewer).toBe('en curso')
    expect(got.merge).toBe('apagado')
  })

  it('la pausa gana al nodo que el checkpoint deja en next', () => {
    const got = phases('llm', {
      state: 'paused',
      nodes: [{ name: 'scope' }, { name: 'reviewer' }, { name: 'merge' }],
      next: ['hitl'],
      running: ['hitl'],
    })
    expect(got.hitl).toBe('en pausa')
    expect(got.merge).toBe('hecho')
    expect(got.policy).toBe('apagado')
  })

  it('un nodo que no corrió queda apagado', () => {
    const got = phases('llm', {
      state: 'completed',
      nodes: [{ name: 'scope' }, { name: 'notify' }],
      next: [],
    })
    expect(got.scope).toBe('hecho')
    expect(got.notify).toBe('hecho')
    expect(got.reviewer).toBe('apagado')
  })

  it('con forma guardada pinta esos nodos y no el mapa de hoy', () => {
    const projected = projectGraph('llm', null, undefined, {
      nodes: ['scope', 'reviewer', 'extra'],
      edges: [
        ['scope', 'reviewer'],
        ['reviewer', 'extra'],
      ],
    })
    expect(projected.nodes.map((node) => node.id)).toEqual(['scope', 'reviewer', 'extra'])
    expect(projected.edges.map((edge) => [edge.source, edge.target])).toEqual([
      ['scope', 'reviewer'],
      ['reviewer', 'extra'],
    ])
    expect(projected.nodes.find((node) => node.id === 'extra')?.position).toEqual({ x: 280, y: 0 })
    expect(projected.nodes.find((node) => node.id === 'verify')).toBeUndefined()
  })

  it('pone los nombres de personas solo en el revisor', () => {
    const projected = projectGraph('llm', null, ['correctness', 'security'])
    const reviewer = projected.nodes.find((node) => node.id === 'reviewer')
    const scope = projected.nodes.find((node) => node.id === 'scope')
    expect(reviewer?.personas).toEqual(['correctness', 'security'])
    expect(scope?.personas).toEqual([])
    expect(projectGraph('claude').nodes.find((node) => node.id === 'reviewer')?.personas).toEqual([])
  })

  it('el motor llm conserva el retorno de fix_wait a fix_dispatch', () => {
    const pairs = projectGraph('llm').edges.map((edge) => `${edge.source}->${edge.target}`)
    expect(pairs).toContain('fix_wait->fix_dispatch')
    expect(pairs).toContain('fix_wait->publish_fix')
    expect(pairs).not.toContain('merge->stamp')
  })
})
