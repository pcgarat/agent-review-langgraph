import { NODE_LABELS, PERSONA_LABELS, graphMap, type Point } from '@/graph/maps'
import type {
  Engine,
  GraphShape,
  GraphTrace,
  Phase,
  ProjectedEdge,
  ProjectedGraph,
  ProjectedNode,
} from '@/graph/types'

/** Ancho del nodo de columna. La fila de personas se centra sobre él. */
const COLUMN_WIDTH = 200
const PERSONA_SIZE = 120
const PERSONA_GAP = 12
const ROW = 96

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
  const laid = expandReviewers(layoutOf(map, forma), names, traza)
  const reviewerPhase = phaseOf('reviewer', traza)
  const nodes: ProjectedNode[] = laid.nodes.map((id) => {
    const persona = laid.personas.has(id)
    return {
      id,
      label: persona ? (PERSONA_LABELS[id] ?? id) : (NODE_LABELS[id] ?? id),
      phase: persona ? personaPhase(id, traza, reviewerPhase) : phaseOf(id, traza),
      position: laid.positions[id] ?? { x: 0, y: 0 },
      kind: persona ? 'persona' : 'step',
    }
  })
  const edges = laid.edges.map(([source, target]) => ({
    id: `${source}->${target}`,
    source,
    target,
  }))
  return { nodes, edges }
}

/**
 * Quita lo que esta ejecución no llamó y cierra el hueco.
 * Una arista que solo pasaba por nodos ocultos salta al siguiente que sí corrió.
 */
export function onlyExecuted(graph: ProjectedGraph): ProjectedGraph {
  const kept = new Set(graph.nodes.filter((node) => RAN.has(node.phase)).map((node) => node.id))
  if (kept.size === graph.nodes.length) return graph
  const nodes = compact(graph.nodes.filter((node) => kept.has(node.id)))
  return { nodes, edges: bridge(graph.edges, kept) }
}

function compact(nodes: readonly ProjectedNode[]): ProjectedNode[] {
  const rows = new Map<number, ProjectedNode[]>()
  for (const node of nodes) {
    const row = rows.get(node.position.y) ?? []
    row.push(node)
    rows.set(node.position.y, row)
  }
  return [...rows.keys()].sort((a, b) => a - b).flatMap((y, index) => {
    const row = [...(rows.get(y) ?? [])].sort((a, b) => a.position.x - b.position.x)
    const nextY = index * ROW
    const only = row[0]
    if (row.length === 1 && only !== undefined && only.kind !== 'persona') {
      return [{ ...only, position: { x: only.position.x, y: nextY } }]
    }
    const width = row.length * PERSONA_SIZE + (row.length - 1) * PERSONA_GAP
    const start = COLUMN_WIDTH / 2 - width / 2
    return row.map((node, place) => ({
      ...node,
      position: { x: start + place * (PERSONA_SIZE + PERSONA_GAP), y: nextY },
    }))
  })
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
 * del motor de hoy. Un id que el mapa no coloca se apila a la derecha.
 */
function layoutOf(
  map: ReturnType<typeof graphMap>,
  forma: GraphShape | null | undefined,
): {
  nodes: readonly string[]
  edges: readonly (readonly [string, string])[]
  positions: Readonly<Record<string, Point>>
} {
  const nodes = forma?.nodes.filter((id) => id !== '') ?? []
  if (nodes.length === 0) {
    return { nodes: map.nodes, edges: map.edges, positions: map.positions }
  }
  const known = new Set(nodes)
  const edges: [string, string][] = []
  for (const edge of forma?.edges ?? []) {
    const source = edge[0]
    const target = edge[1]
    if (source === undefined || target === undefined) continue
    if (!known.has(source) || !known.has(target)) continue
    edges.push([source, target])
  }
  const positions: Record<string, Point> = {}
  let extra = 0
  for (const id of nodes) {
    const point = map.positions[id]
    if (point) {
      positions[id] = point
      continue
    }
    positions[id] = { x: 280, y: extra * 96 }
    extra += 1
  }
  return { nodes, edges, positions }
}

/**
 * El mapa guarda un solo `reviewer`. Con personas, esa caja se sustituye por
 * una fila de cuadrados y las aristas se abren hacia cada uno. Quien corrió y
 * no estaba en la lista (la estática) se añade al final.
 */
function expandReviewers(
  laid: {
    nodes: readonly string[]
    edges: readonly (readonly [string, string])[]
    positions: Readonly<Record<string, Point>>
  },
  names: readonly string[],
  traza: GraphTrace | null | undefined,
): {
  nodes: readonly string[]
  edges: readonly (readonly [string, string])[]
  positions: Readonly<Record<string, Point>>
  personas: ReadonlySet<string>
} {
  const ids = personaIds(names, traza)
  if (ids.length === 0 || !laid.nodes.includes('reviewer')) {
    return { ...laid, personas: new Set() }
  }
  const anchor = laid.positions.reviewer ?? { x: 0, y: 0 }
  const width = ids.length * PERSONA_SIZE + (ids.length - 1) * PERSONA_GAP
  const start = anchor.x + COLUMN_WIDTH / 2 - width / 2
  const positions: Record<string, Point> = { ...laid.positions }
  delete positions.reviewer
  ids.forEach((id, index) => {
    positions[id] = { x: start + index * (PERSONA_SIZE + PERSONA_GAP), y: anchor.y }
  })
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
  return { nodes, edges, positions, personas: new Set(ids) }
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
