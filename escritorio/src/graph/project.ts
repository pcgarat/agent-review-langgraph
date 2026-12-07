import { NODE_LABELS, graphMap, type Point } from '@/graph/maps'
import type { Engine, GraphShape, GraphTrace, Phase, ProjectedGraph, ProjectedNode } from '@/graph/types'

/**
 * Nodos, aristas y fase de un motor. Sin traza, el grafo entero está pendiente.
 * Las personas no son cajas: sus nombres viajan en el nodo revisor.
 */
export function projectGraph(
  motor: Engine,
  traza?: GraphTrace | null,
  personas?: readonly string[],
  forma?: GraphShape | null,
): ProjectedGraph {
  const map = graphMap(motor)
  const laid = layoutOf(map, forma)
  const names = personas ?? []
  const nodes: ProjectedNode[] = laid.nodes.map((id) => ({
    id,
    label: NODE_LABELS[id] ?? id,
    phase: phaseOf(id, traza),
    position: laid.positions[id] ?? { x: 0, y: 0 },
    personas: id === 'reviewer' ? names : [],
  }))
  const edges = laid.edges.map(([source, target]) => ({
    id: `${source}->${target}`,
    source,
    target,
  }))
  return { nodes, edges }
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
