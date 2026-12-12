import { graphMap } from '@/graph/maps'
import { onlyExecuted, projectGraph } from '@/graph/project'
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

  it('abre un cuadrado por persona, en fila, y apaga la que no corrió', () => {
    const projected = projectGraph(
      'llm',
      {
        state: 'completed',
        nodes: [{ name: 'scope' }, { name: 'reviewer' }],
        next: [],
        reviewers: [
          { name: 'correctness', executed: true },
          { name: 'security', executed: false },
          { name: 'standards', executed: true },
        ],
      },
      ['correctness', 'security'],
    )
    const ids = projected.nodes.map((node) => node.id)
    expect(ids).not.toContain('reviewer')
    expect(ids).toEqual([
      'scope',
      'correctness',
      'security',
      'standards',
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
    ])
    const row = projected.nodes.filter((node) => node.kind === 'persona')
    expect(row.map((node) => node.label)).toEqual(['Corrección', 'Seguridad', 'Estándares'])
    expect(row.map((node) => node.phase)).toEqual(['hecho', 'apagado', 'hecho'])
    expect(new Set(row.map((node) => node.position.y)).size).toBe(1)
    expect(row[0]?.position.x).toBeLessThan(row[1]?.position.x ?? 0)
    expect(row[1]?.position.x).toBeLessThan(row[2]?.position.x ?? 0)
    const left = row[0]?.position.x ?? 0
    const right = (row[2]?.position.x ?? 0) + 120
    expect((left + right) / 2).toBe(100)
    expect(projected.edges.map((edge) => [edge.source, edge.target])).toEqual(
      expect.arrayContaining([
        ['scope', 'correctness'],
        ['scope', 'security'],
        ['scope', 'standards'],
        ['correctness', 'merge'],
        ['security', 'merge'],
        ['standards', 'merge'],
      ]),
    )
    expect(projected.edges.some((edge) => edge.source === 'reviewer' || edge.target === 'reviewer')).toBe(false)
    expect(projectGraph('claude').nodes.find((node) => node.id === 'reviewer')?.kind).toBe('step')
  })

  it('sin traza los cuadrados quedan pendientes', () => {
    const projected = projectGraph('llm', null, ['correctness'])
    expect(projected.nodes.find((node) => node.id === 'correctness')?.phase).toBe('pendiente')
  })

  it('con review en curso y reviewers vacío, las personas quedan pendientes', () => {
    const got = phases(
      'llm',
      {
        state: 'in_progress',
        nodes: [],
        next: ['scope'],
        running: ['scope'],
        reviewers: [],
      },
      ['correctness', 'security'],
    )
    expect(got.correctness).toBe('pendiente')
    expect(got.security).toBe('pendiente')
    expect(got.correctness).not.toBe('apagado')
    expect(got.security).not.toBe('apagado')
  })

  it('una review terminada que no llamó al revisor deja las personas apagadas', () => {
    const got = phases(
      'llm',
      {
        state: 'completed',
        nodes: [{ name: 'scope' }, { name: 'notify' }],
        next: [],
        reviewers: [],
      },
      ['correctness'],
    )
    expect(got.correctness).toBe('apagado')
  })

  it('al cerrar el revisor, sin slice en la lista la persona queda apagada', () => {
    const got = phases(
      'llm',
      {
        state: 'completed',
        nodes: [{ name: 'scope' }, { name: 'reviewer' }],
        next: [],
        reviewers: [{ name: 'correctness', executed: true }],
      },
      ['correctness', 'security'],
    )
    expect(got.correctness).toBe('hecho')
    expect(got.security).toBe('apagado')
  })

  it('solo ejecutados quita los apagados y salta al siguiente que corrió', () => {
    const full = projectGraph(
      'llm',
      {
        state: 'completed',
        nodes: [{ name: 'scope' }, { name: 'reviewer' }, { name: 'verify' }],
        next: [],
        reviewers: [
          { name: 'correctness', executed: true },
          { name: 'security', executed: false },
        ],
      },
      ['correctness', 'security'],
    )
    const ran = onlyExecuted(full)
    expect(ran.nodes.map((node) => node.id)).toEqual(['scope', 'correctness', 'verify'])
    expect(ran.nodes.find((node) => node.id === 'security')).toBeUndefined()
    expect(ran.nodes.find((node) => node.id === 'merge')).toBeUndefined()
    expect(ran.edges).toEqual([
      { id: 'scope->correctness', source: 'scope', target: 'correctness' },
      { id: 'correctness->verify', source: 'correctness', target: 'verify' },
    ])
    const scope = ran.nodes.find((node) => node.id === 'scope')
    const verify = ran.nodes.find((node) => node.id === 'verify')
    expect(scope?.position.y).toBe(0)
    expect((verify?.position.y ?? 0) > (scope?.position.y ?? 0)).toBe(true)
  })

  it('el motor llm conserva el retorno de fix_wait a fix_dispatch', () => {
    const pairs = projectGraph('llm').edges.map((edge) => `${edge.source}->${edge.target}`)
    expect(pairs).toContain('fix_wait->fix_dispatch')
    expect(pairs).toContain('fix_wait->publish_fix')
    expect(pairs).not.toContain('merge->stamp')
  })
})
