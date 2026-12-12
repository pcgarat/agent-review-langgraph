import { placeGraph } from '@/graph/layout'
import { NODE_LABELS, PERSONA_LABELS, graphMap } from '@/graph/maps'
import type {
  Engine,
  GraphShape,
  GraphTrace,
  Phase,
  ProjectedEdge,
  ProjectedGraph,
  ProjectedNode,
} from '@/graph/types'

const RAN: ReadonlySet<Phase> = new Set(['hecho', 'en curso', 'en pausa'])

/**
 * Nodos, aristas y fase de un motor. Sin traza, el grafo entero está pendiente.
 * Con personas, el nodo revisor se abre en un cuadrado por persona, en fila.
 */
export function projectGraph(
  motor: Engine,
  traza?: GraphTrace | null,
  personas?: readonly string[] | null,
  forma?: GraphShape | null,
): ProjectedGraph {
  const map = graphMap(motor)
  const names = unique(personas ?? [])
  const laid = expandReviewers(structureOf(map, forma), names, traza)
  const reviewerPhase = phaseOf('reviewer', traza)
  return withPlaces(laid.nodes, laid.edges, laid.personas, (id, persona) => ({
    label: persona ? (PERSONA_LABELS[id] ?? id) : (NODE_LABELS[id] ?? id),
    phase: persona ? personaPhase(id, traza, reviewerPhase) : phaseOf(id, traza),
  }))
}

/**
 * Quita lo que esta ejecución no llamó y cierra el hueco.
 * Una arista que solo pasaba por nodos ocultos salta al siguiente que sí corrió.
 */
export function onlyExecuted(graph: ProjectedGraph): ProjectedGraph {
  const kept = new Set(graph.nodes.filter((node) => RAN.has(node.phase)).map((node) => node.id))
  if (kept.size === graph.nodes.length) return graph
  const nodes = graph.nodes.filter((node) => kept.has(node.id))
  const edges = bridge(graph.edges, kept)
  const personas = new Set(nodes.filter((node) => node.kind === 'persona').map((node) => node.id))
  const placed = withPlaces(
    nodes.map((node) => node.id),
    edges.map((edge) => [edge.source, edge.target]),
    personas,
    (id) => {
      const node = nodes.find((item) => item.id === id)
      return { label: node?.label ?? id, phase: node?.phase ?? 'apagado' }
    },
  )
  return placed
}

function bridge(edges: readonly ProjectedEdge[], kept: ReadonlySet<string>): ProjectedEdge[] {
  const outgoing = new Map<string, string[]>()
  for (const edge of edges) {
    const list = outgoing.get(edge.source) ?? []
    list.push(edge.target)
    outgoing.set(edge.source, list)
  }
  const seen = new Set<string>()
  const next: ProjectedEdge[] = []
  for (const source of kept) {
    for (const target of firstKept(source, outgoing, kept)) {
      const id = `${source}->${target}`
      if (seen.has(id)) continue
      seen.add(id)
      next.push({ id, source, target })
    }
  }
  return next
}

function firstKept(
  source: string,
  outgoing: ReadonlyMap<string, readonly string[]>,
  kept: ReadonlySet<string>,
): string[] {
  const direct = outgoing.get(source) ?? []
  const keptDirect = direct.filter((id) => kept.has(id))
  if (keptDirect.length > 0) return [...keptDirect]
  const found: string[] = []
  const stack = [...direct]
  const visited = new Set<string>([source])
  while (stack.length > 0) {
    const id = stack.pop()
    if (id === undefined || visited.has(id)) continue
    visited.add(id)
    if (kept.has(id)) {
      found.push(id)
      continue
    }
    for (const step of outgoing.get(id) ?? []) stack.push(step)
  }
  return found
}

/**
 * Con forma guardada al arrancar, esos nodos y esas aristas. Sin ella, el mapa
 * del motor de hoy.
 */
function structureOf(
  map: ReturnType<typeof graphMap>,
  forma: GraphShape | null | undefined,
): { nodes: readonly string[]; edges: readonly (readonly [string, string])[] } {
  const nodes = forma?.nodes.filter((id) => id !== '') ?? []
  if (nodes.length === 0) return { nodes: map.nodes, edges: map.edges }
  const known = new Set(nodes)
  const edges: [string, string][] = []
  for (const edge of forma?.edges ?? []) {
    const source = edge[0]
    const target = edge[1]
    if (source === undefined || target === undefined) continue
    if (!known.has(source) || !known.has(target)) continue
    edges.push([source, target])
  }
  return { nodes, edges }
}

/**
 * El mapa guarda un solo `reviewer`. Con personas, esa caja se sustituye por
 * una fila de cuadrados y las aristas se abren hacia cada uno. Quien corrió y
 * no estaba en la lista (la estática) se añade al final.
 */
function expandReviewers(
  laid: { nodes: readonly string[]; edges: readonly (readonly [string, string])[] },
  names: readonly string[],
  traza: GraphTrace | null | undefined,
): {
  nodes: readonly string[]
  edges: readonly (readonly [string, string])[]
  personas: ReadonlySet<string>
} {
  // Un nombre que ya es un nodo (seams) no es una persona: si entra en la fila,
  // el paso desaparece y las dos cajas comparten id.
  const ids = personaIds(names, traza).filter((id) => !laid.nodes.includes(id))
  if (ids.length === 0 || !laid.nodes.includes('reviewer')) {
    return { ...laid, personas: new Set() }
  }
  const nodes = laid.nodes.flatMap((id) => (id === 'reviewer' ? ids : [id]))
  const edges = laid.edges.flatMap(([source, target]) => {
    const sources = source === 'reviewer' ? ids : [source]
    const targets = target === 'reviewer' ? ids : [target]
    const pairs: [string, string][] = []
    for (const from of sources) {
      for (const to of targets) pairs.push([from, to])
    }
    return pairs
  })
  return { nodes, edges, personas: new Set(ids) }
}

function withPlaces(
  ids: readonly string[],
  edges: readonly (readonly [string, string])[],
  personas: ReadonlySet<string>,
  describe: (id: string, persona: boolean) => { label: string; phase: Phase },
): ProjectedGraph {
  const placed = placeGraph(ids, edges, personas)
  const nodes: ProjectedNode[] = ids.map((id) => {
    const persona = personas.has(id)
    const described = describe(id, persona)
    return {
      id,
      label: described.label,
      phase: described.phase,
      position: placed.positions[id] ?? { x: 0, y: 0 },
      kind: persona ? 'persona' : 'step',
    }
  })
  const seen = new Set<string>()
  const projected: ProjectedEdge[] = []
  for (const [source, target] of edges) {
    const id = `${source}->${target}`
    if (seen.has(id)) continue
    seen.add(id)
    const route = placed.routes.get(id)
    projected.push(route ? { id, source, target, route } : { id, source, target })
  }
  return { nodes, edges: projected }
}

function personaIds(names: readonly string[], traza: GraphTrace | null | undefined): string[] {
  if (names.length === 0) return []
  const ids = [...names]
  for (const slice of traza?.reviewers ?? []) {
    if (slice.executed === true && slice.name !== '' && !ids.includes(slice.name)) ids.push(slice.name)
  }
  return ids
}

function unique(names: readonly string[]): string[] {
  const out: string[] = []
  for (const name of names) {
    if (name !== '' && !out.includes(name)) out.push(name)
  }
  return out
}

/**
 * La pausa gana al «en curso»: en un interrupt el worker ya no ejecuta el nodo,
 * aunque el checkpoint lo deje en `next`. Sin marca de progreso, `next` es el
 * nodo vivo de una review que sigue en curso. Lo que esta ejecución no llamó
 * queda apagado.
 */
function phaseOf(name: string, traza: GraphTrace | null | undefined): Phase {
  if (traza == null) return 'pendiente'
  const completed = new Set(traza.nodes.map((node) => node.name))
  const pending = new Set(traza.next)
  const active = new Set(traza.running ?? [])
  const useNext = traza.state === 'in_progress' && active.size === 0
  if (traza.state === 'paused' && pending.has(name)) return 'en pausa'
  if (traza.state !== 'paused' && (active.has(name) || (useNext && pending.has(name)))) {
    return 'en curso'
  }
  if (completed.has(name)) return 'hecho'
  return 'apagado'
}

/**
 * `executed: false` → apagado. `executed: true` → hecho salvo revisor en curso/pausa.
 * Slice con executed vacío: hereda revisor; si el revisor ya cerró, hecho.
 * Sin slice y `reviewers` es array: si el revisor cerró, apagado. Si la review
 * sigue y el revisor aún no ha llegado, pendiente. Si no, hereda. Sin el campo
 * `reviewers` (trazas viejas), hereda el revisor.
 */
function personaPhase(id: string, traza: GraphTrace | null | undefined, reviewerPhase: Phase): Phase {
  if (traza == null) return 'pendiente'
  const reviewers = traza.reviewers
  if (reviewers == null) return reviewerPhase
  const slice = reviewers.find((item) => item.name === id)
  if (slice?.executed === false) return 'apagado'
  if (slice?.executed === true) {
    if (reviewerPhase === 'en curso' || reviewerPhase === 'en pausa') return reviewerPhase
    return 'hecho'
  }
  if (slice !== undefined) return reviewerPhase === 'hecho' ? 'hecho' : reviewerPhase
  if (reviewerPhase === 'hecho') return 'apagado'
  // Apagado en una review que sigue: el revisor aún no ha llegado. En una
  // terminada, no llegó a correr.
  if (reviewerPhase === 'apagado' && traza.state === 'in_progress') return 'pendiente'
  return reviewerPhase
}
