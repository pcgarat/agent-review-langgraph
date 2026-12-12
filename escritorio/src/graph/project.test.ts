import { PERSONA_H, PERSONA_W, STEP_H, STEP_W } from '@/graph/layout'
import { graphMap } from '@/graph/maps'
import { onlyExecuted, projectGraph } from '@/graph/project'
import type { Engine, GraphTrace, Phase, ProjectedGraph, ProjectedNode } from '@/graph/types'

const LLM_NODES = [
  'scope',
  'depth',
  'intent',
  'learnings_match',
  'select',
  'reviewer',
  'seams',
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
    expect(llm.nodes).not.toBe(claude.nodes)
    expect(llm.edges).not.toBe(claude.edges)
    expect(llm.nodes).not.toEqual(claude.nodes)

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
    const extra = projected.nodes.find((node) => node.id === 'extra')
    const reviewer = projected.nodes.find((node) => node.id === 'reviewer')
    expect(extra?.position.x).toBe(reviewer?.position.x)
    expect((extra?.position.y ?? 0) > (reviewer?.position.y ?? 0)).toBe(true)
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
      'depth',
      'intent',
      'learnings_match',
      'select',
      'correctness',
      'security',
      'standards',
      'seams',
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
        ['depth', 'correctness'],
        ['depth', 'security'],
        ['depth', 'standards'],
        ['select', 'correctness'],
        ['correctness', 'merge'],
        ['security', 'merge'],
        ['standards', 'merge'],
      ]),
    )
    expect(projected.edges.find((edge) => edge.source === 'depth' && edge.target === 'correctness')?.route).toEqual(
      expect.objectContaining({ channelX: expect.any(Number) }),
    )
    expect(projected.edges.find((edge) => edge.source === 'select' && edge.target === 'correctness')?.route).toBeUndefined()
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
    expect(ran.edges.map((edge) => [edge.source, edge.target])).toEqual([
      ['scope', 'verify'],
      ['scope', 'correctness'],
      ['correctness', 'verify'],
    ])
    expect(ran.edges.find((edge) => edge.id === 'scope->verify')?.route?.channelX).toBeLessThan(0)
    const scope = ran.nodes.find((node) => node.id === 'scope')
    const verify = ran.nodes.find((node) => node.id === 'verify')
    expect(scope?.position.y).toBe(0)
    expect((verify?.position.y ?? 0) > (scope?.position.y ?? 0)).toBe(true)
  })

  it('el motor llm conserva el retorno de fix_wait a fix_dispatch', () => {
    const projected = projectGraph('llm')
    const pairs = projected.edges.map((edge) => `${edge.source}->${edge.target}`)
    expect(pairs).toContain('fix_wait->fix_dispatch')
    expect(pairs).toContain('fix_wait->publish_fix')
    expect(pairs).not.toContain('merge->stamp')
    const dispatch = projected.nodes.find((node) => node.id === 'fix_dispatch')
    const wait = projected.nodes.find((node) => node.id === 'fix_wait')
    expect((wait?.position.y ?? 0) > (dispatch?.position.y ?? 0)).toBe(true)
    expect(projected.edges.find((edge) => edge.source === 'fix_wait' && edge.target === 'fix_dispatch')?.route).toBeUndefined()
  })

  it('la columna del orquestador no se pisa y el atajo sale por fuera', () => {
    const personas = [
      'correctness',
      'security',
      'arch',
      'testing',
      'maintainability',
      'performance',
      'api_contract',
      'reliability',
      'adversarial',
      'julik_frontend_races',
    ]
    const projected = projectGraph('llm', null, personas)
    expect(separated(projected)).toBe(true)
    const y = (id: string) => projected.nodes.find((node) => node.id === id)?.position.y ?? 0
    const spine = ['scope', 'depth', 'intent', 'learnings_match', 'select', 'correctness', 'merge', 'verify']
    for (let index = 1; index < spine.length; index += 1) {
      expect(y(spine[index] ?? '')).toBeGreaterThan(y(spine[index - 1] ?? ''))
    }
    const row = projected.nodes.filter((node) => node.kind === 'persona')
    expect(new Set(row.map((node) => node.position.y)).size).toBe(1)
    const seams = projected.nodes.find((node) => node.id === 'seams')
    const last = row[row.length - 1]
    expect((seams?.position.x ?? 0) >= (last?.position.x ?? 0) + PERSONA_W).toBe(true)
    expect(seams?.position.y).toBe(row[0]?.position.y)
    const minX = Math.min(...projected.nodes.map((node) => node.position.x))
    for (const edge of projected.edges) {
      if (edge.route === undefined) continue
      expect(edge.route.channelX).toBeLessThan(minX)
      expect(edge.route.exitY).toBeLessThan(edge.route.enterY)
    }
    expect(projected.nodes.find((node) => node.id === 'depth')?.label).toBe('Profundidad')
    expect(projected.nodes.find((node) => node.id === 'intent')?.label).toBe('Intención')
    expect(projected.nodes.find((node) => node.id === 'learnings_match')?.label).toBe('Soluciones')
    expect(projected.nodes.find((node) => node.id === 'select')?.label).toBe('Selección')
    expect(projected.nodes.find((node) => node.id === 'seams')?.label).toBe('Costuras')
  })

  it('seams sigue siendo un paso aunque la traza lo liste como revisor', () => {
    const projected = projectGraph(
      'llm',
      {
        state: 'completed',
        nodes: [{ name: 'scope' }, { name: 'reviewer' }, { name: 'seams' }],
        next: [],
        reviewers: [
          { name: 'correctness', executed: true },
          { name: 'security', executed: true },
          { name: 'seams', executed: true },
        ],
      },
      ['correctness', 'security'],
    )
    const seams = projected.nodes.filter((node) => node.id === 'seams')
    expect(seams).toHaveLength(1)
    expect(seams[0]?.kind).toBe('step')
    expect(seams[0]?.label).toBe('Costuras')
    const row = projected.nodes.filter((node) => node.kind === 'persona')
    expect(row.map((node) => node.id)).toEqual(['correctness', 'security'])
    expect((seams[0]?.position.x ?? 0) > (row[1]?.position.x ?? 0) + PERSONA_W).toBe(true)
    expect(seams[0]?.position.y).toBe(row[0]?.position.y)
  })
})

function size(node: ProjectedNode): { w: number; h: number } {
  return node.kind === 'persona' ? { w: PERSONA_W, h: PERSONA_H } : { w: STEP_W, h: STEP_H }
}

function separated(graph: ProjectedGraph): boolean {
  const nodes = graph.nodes
  for (let i = 0; i < nodes.length; i += 1) {
    for (let j = i + 1; j < nodes.length; j += 1) {
      const a = nodes[i]
      const b = nodes[j]
      if (a === undefined || b === undefined) continue
      const as = size(a)
      const bs = size(b)
      const apartX = a.position.x + as.w + 8 <= b.position.x || b.position.x + bs.w + 8 <= a.position.x
      const apartY = a.position.y + as.h + 8 <= b.position.y || b.position.y + bs.h + 8 <= a.position.y
      if (!apartX && !apartY) return false
    }
  }
  return true
}
