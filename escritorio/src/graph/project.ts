import { NODE_LABELS, graphMap } from '@/graph/maps'
import type { Engine, GraphTrace, Phase, ProjectedGraph, ProjectedNode } from '@/graph/types'

/**
 * Nodos, aristas y fase de un motor. Sin traza, el grafo entero está pendiente.
 * Las personas no son cajas: sus nombres viajan en el nodo revisor.
 */
export function projectGraph(
  motor: Engine,
  traza?: GraphTrace | null,
  personas?: readonly string[],
): ProjectedGraph {
  const map = graphMap(motor)
  const names = personas ?? []
  const nodes: ProjectedNode[] = map.nodes.map((id) => ({
    id,
    label: NODE_LABELS[id] ?? id,
    phase: phaseOf(id, traza),
    position: positionOf(map.positions, id),
    personas: id === 'reviewer' ? names : [],
  }))
  const edges = map.edges.map(([source, target]) => ({
    id: `${source}->${target}`,
    source,
    target,
  }))
  return { nodes, edges }
}

/**
 * La pausa gana al «en curso»: en un interrupt el worker ya no ejecuta el nodo,
 * aunque el checkpoint lo deje en `next`. Sin marca de progreso, `next` es el
 * nodo vivo de una review que sigue en curso.
 */
function positionOf(
  positions: Readonly<Record<string, { readonly x: number; readonly y: number }>>,
  id: string,
): { readonly x: number; readonly y: number } {
  const point = positions[id]
  if (!point) throw new Error(`El mapa no tiene posición para ${id}`)
  return { x: point.x, y: point.y }
}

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
  if (traza.state === 'completed') return 'saltado'
  return 'pendiente'
}
