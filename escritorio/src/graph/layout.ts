import type { EdgeRoute } from '@/graph/types'

/** Caja de un paso. Igual que el ancho de `.graph-node` y algo más alta que el texto. */
export const STEP_W = 200
export const STEP_H = 104
/** Caja de una persona. Igual que `.graph-node--square`. */
export const PERSONA_W = 120
export const PERSONA_H = 120

const GAP_X = 24
const GAP_Y = 64
/** Centro de la columna. Una caja de paso sola queda con el borde izquierdo en 0. */
const COLUMN_CENTER = STEP_W / 2
const LANE = 18
const LANE_MARGIN = 36
const ROUTE_MARGIN = 20

export interface PlacedGraph {
  positions: Readonly<Record<string, { x: number; y: number }>>
  routes: ReadonlyMap<string, EdgeRoute>
}

/**
 * Coloca el grafo por capas. La capa es el camino más largo: arriba llama a
 * abajo. Una arista que salta capas no atraviesa las cajas: sale por un canal
 * a la izquierda. El retorno (`fix_wait` → `fix_dispatch`) no cuenta para la
 * capa: si contara, el bucle no tendría fondo.
 */
export function placeGraph(
  ids: readonly string[],
  edges: readonly (readonly [string, string])[],
  personas: ReadonlySet<string>,
): PlacedGraph {
  const order = new Map(ids.map((id, index) => [id, index]))
  const unique = ids.filter((id, index) => id !== '' && order.get(id) === index)
  const { forward, back } = directions(unique, edges, order)
  const rankOf = ranks(unique, forward, order)
  const layers = group(unique, rankOf, order)
  sweep(layers, forward, order)
  const positions: Record<string, { x: number; y: number }> = {}
  const layerTop = new Map<number, number>()
  const layerBottom = new Map<number, number>()
  let y = 0
  for (const rank of [...layers.keys()].sort((a, b) => a - b)) {
    const members = layers.get(rank) ?? []
    const height = Math.max(...members.map((id) => box(id, personas).h))
    layerTop.set(rank, y)
    placeLayer(members, y, personas, positions)
    layerBottom.set(rank, y + height)
    y += height + GAP_Y
  }
  return {
    positions,
    routes: channels(edges, back, rankOf, layerTop, layerBottom, positions),
  }
}

function box(id: string, personas: ReadonlySet<string>): { w: number; h: number } {
  return personas.has(id) ? { w: PERSONA_W, h: PERSONA_H } : { w: STEP_W, h: STEP_H }
}

function directions(
  ids: readonly string[],
  edges: readonly (readonly [string, string])[],
  order: ReadonlyMap<string, number>,
): { forward: Map<string, string[]>; back: Set<string> } {
  const outgoing = new Map<string, string[]>()
  const incoming = new Map<string, string[]>()
  for (const id of ids) {
    outgoing.set(id, [])
    incoming.set(id, [])
  }
  for (const [source, target] of edges) {
    if (!outgoing.has(source) || !incoming.has(target) || source === target) continue
    push(outgoing, source, target)
    push(incoming, target, source)
  }
  const color = new Map<string, 0 | 1 | 2>()
  const back = new Set<string>()
  const visit = (id: string) => {
    color.set(id, 1)
    for (const target of outgoing.get(id) ?? []) {
      const state = color.get(target) ?? 0
      if (state === 1) back.add(`${id}->${target}`)
      else if (state === 0) visit(target)
    }
    color.set(id, 2)
  }
  const starts = [...ids].sort(
    (a, b) => (incoming.get(a)?.length ?? 0) - (incoming.get(b)?.length ?? 0) || (order.get(a) ?? 0) - (order.get(b) ?? 0),
  )
  for (const id of starts) {
    if ((color.get(id) ?? 0) === 0) visit(id)
  }
  const forward = new Map<string, string[]>()
  for (const id of ids) forward.set(id, [])
  for (const [source, target] of edges) {
    if (!forward.has(source) || !forward.has(target)) continue
    if (back.has(`${source}->${target}`)) continue
    push(forward, source, target)
  }
  return { forward, back }
}

function ranks(
  ids: readonly string[],
  forward: ReadonlyMap<string, readonly string[]>,
  order: ReadonlyMap<string, number>,
): Map<string, number> {
  const incoming = new Map<string, string[]>()
  for (const id of ids) incoming.set(id, [])
  for (const [source, targets] of forward) {
    for (const target of targets) push(incoming, target, source)
  }
  const rank = new Map<string, number>()
  const pending = new Set(ids)
  while (pending.size > 0) {
    const ready = [...pending]
      .filter((id) => (incoming.get(id) ?? []).every((source) => rank.has(source)))
      .sort((a, b) => (order.get(a) ?? 0) - (order.get(b) ?? 0))
    const next = ready[0]
    if (next === undefined) {
      const fallback = [...pending].sort((a, b) => (order.get(a) ?? 0) - (order.get(b) ?? 0))[0]
      if (fallback === undefined) break
      rank.set(fallback, 0)
      pending.delete(fallback)
      continue
    }
    const preds = incoming.get(next) ?? []
    const layer = preds.length === 0 ? 0 : 1 + Math.max(...preds.map((id) => rank.get(id) ?? 0))
    rank.set(next, layer)
    pending.delete(next)
  }
  return rank
}

function group(
  ids: readonly string[],
  rankOf: ReadonlyMap<string, number>,
  order: ReadonlyMap<string, number>,
): Map<number, string[]> {
  const layers = new Map<number, string[]>()
  const sorted = [...ids].sort((a, b) => (order.get(a) ?? 0) - (order.get(b) ?? 0))
  for (const id of sorted) {
    const rank = rankOf.get(id) ?? 0
    const members = layers.get(rank) ?? []
    members.push(id)
    layers.set(rank, members)
  }
  return layers
}

/** Un par de pasadas. Si el baricentro empata, gana el orden de la lista. */
function sweep(
  layers: Map<number, string[]>,
  forward: ReadonlyMap<string, readonly string[]>,
  order: ReadonlyMap<string, number>,
): void {
  const incoming = new Map<string, string[]>()
  for (const [source, targets] of forward) {
    for (const target of targets) push(incoming, target, source)
  }
  const place = new Map<string, number>()
  for (const members of layers.values()) members.forEach((id, index) => place.set(id, index))
  const ranks = [...layers.keys()].sort((a, b) => a - b)
  for (let pass = 0; pass < 4; pass += 1) {
    const sequence = pass % 2 === 0 ? ranks : [...ranks].reverse()
    const neighbors = pass % 2 === 0 ? incoming : forward
    for (const rank of sequence) {
      const members = layers.get(rank)
      if (members === undefined) continue
      members.sort((a, b) => bary(a, neighbors, place) - bary(b, neighbors, place) || (order.get(a) ?? 0) - (order.get(b) ?? 0))
      members.forEach((id, index) => place.set(id, index))
    }
  }
}

function bary(id: string, neighbors: ReadonlyMap<string, readonly string[]>, place: ReadonlyMap<string, number>): number {
  const known = (neighbors.get(id) ?? []).filter((item) => place.has(item))
  if (known.length === 0) return place.get(id) ?? 0
  return known.reduce((sum, item) => sum + (place.get(item) ?? 0), 0) / known.length
}

/**
 * Las personas se centran en la columna. Un paso que comparte capa (costuras)
 * queda a su derecha: si entrara en el promedio, la fila dejaría de caer sobre
 * la columna.
 */
function placeLayer(
  members: readonly string[],
  y: number,
  personas: ReadonlySet<string>,
  positions: Record<string, { x: number; y: number }>,
): void {
  const people = members.filter((id) => personas.has(id))
  const steps = members.filter((id) => !personas.has(id))
  if (people.length === 0) {
    lay(steps, y, COLUMN_CENTER, personas, positions)
    return
  }
  lay(people, y, COLUMN_CENTER, personas, positions)
  const right = Math.max(...people.map((id) => positions[id]!.x + PERSONA_W))
  let x = right + GAP_X
  for (const id of steps) {
    positions[id] = { x, y }
    x += STEP_W + GAP_X
  }
}

function lay(
  ids: readonly string[],
  y: number,
  center: number,
  personas: ReadonlySet<string>,
  positions: Record<string, { x: number; y: number }>,
): void {
  if (ids.length === 0) return
  const width = ids.reduce((sum, id) => sum + box(id, personas).w, 0) + (ids.length - 1) * GAP_X
  let x = center - width / 2
  for (const id of ids) {
    positions[id] = { x, y }
    x += box(id, personas).w + GAP_X
  }
}

function channels(
  edges: readonly (readonly [string, string])[],
  back: ReadonlySet<string>,
  rankOf: ReadonlyMap<string, number>,
  layerTop: ReadonlyMap<number, number>,
  layerBottom: ReadonlyMap<number, number>,
  positions: Readonly<Record<string, { x: number; y: number }>>,
): Map<string, EdgeRoute> {
  const skips: { id: string; source: string; rank: number }[] = []
  for (const [source, target] of edges) {
    const id = `${source}->${target}`
    if (back.has(id)) continue
    const from = rankOf.get(source)
    const to = rankOf.get(target)
    if (from === undefined || to === undefined || to <= from + 1) continue
    skips.push({ id, source, rank: to })
  }
  const groups = new Map<string, { source: string; rank: number; ids: string[] }>()
  for (const skip of skips) {
    const key = `${skip.source}@${skip.rank}`
    const group = groups.get(key) ?? { source: skip.source, rank: skip.rank, ids: [] }
    group.ids.push(skip.id)
    groups.set(key, group)
  }
  const ordered = [...groups.values()].sort(
    (a, b) => (rankOf.get(a.source) ?? 0) - (rankOf.get(b.source) ?? 0) || a.source.localeCompare(b.source),
  )
  const minX = Math.min(...Object.values(positions).map((point) => point.x))
  const routes = new Map<string, EdgeRoute>()
  ordered.forEach((group, index) => {
    const lane = ordered.length - 1 - index
    const top = layerTop.get(group.rank)
    const bottom = layerBottom.get(rankOf.get(group.source) ?? 0)
    if (top === undefined || bottom === undefined) return
    const route: EdgeRoute = {
      channelX: minX - LANE_MARGIN - lane * LANE,
      exitY: bottom + ROUTE_MARGIN,
      enterY: top - ROUTE_MARGIN,
    }
    for (const id of group.ids) routes.set(id, route)
  })
  return routes
}

function push(map: Map<string, string[]>, key: string, value: string): void {
  const list = map.get(key) ?? []
  if (!list.includes(value)) list.push(value)
  map.set(key, list)
}
