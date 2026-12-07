import type { Engine } from '@/graph/types'

/** Punto fijo del mapa. El lienzo no recalcula posiciones. */
export interface Point {
  readonly x: number
  readonly y: number
}

export interface GraphMap {
  readonly nodes: readonly string[]
  readonly edges: readonly (readonly [string, string])[]
  readonly positions: Readonly<Record<string, Point>>
}

const COLUMN = 0
const ROW = 96
/** Hueco bajo el revisor: ahí caben los nombres de las personas. */
const AFTER_REVIEWER = 168

/**
 * Nodos y aristas de arquitectura §3, motor `llm`.
 * START, END y las pausas del diagrama no son cajas: la pausa es una fase
 * de `hitl` o de `fix_wait`. El retorno `fix_wait → fix_dispatch` es el
 * reintento cuando un arreglo queda `FAILED`.
 */
const LLM: GraphMap = {
  nodes: [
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
  ],
  edges: [
    ['scope', 'reviewer'],
    ['reviewer', 'merge'],
    ['merge', 'verify'],
    ['verify', 'policy'],
    ['policy', 'hitl'],
    ['hitl', 'fix_dispatch'],
    ['fix_dispatch', 'publish'],
    ['publish', 'fix_wait'],
    ['fix_wait', 'fix_dispatch'],
    ['fix_wait', 'publish_fix'],
    ['publish_fix', 'notify_fix'],
    ['notify_fix', 'notify'],
  ],
  positions: {
    scope: { x: COLUMN, y: 0 },
    reviewer: { x: COLUMN, y: ROW },
    merge: { x: COLUMN, y: ROW + AFTER_REVIEWER },
    verify: { x: COLUMN, y: ROW * 2 + AFTER_REVIEWER },
    policy: { x: COLUMN, y: ROW * 3 + AFTER_REVIEWER },
    hitl: { x: COLUMN, y: ROW * 4 + AFTER_REVIEWER },
    fix_dispatch: { x: COLUMN, y: ROW * 5 + AFTER_REVIEWER },
    publish: { x: COLUMN, y: ROW * 6 + AFTER_REVIEWER },
    fix_wait: { x: COLUMN, y: ROW * 7 + AFTER_REVIEWER },
    publish_fix: { x: COLUMN, y: ROW * 8 + AFTER_REVIEWER },
    notify_fix: { x: COLUMN, y: ROW * 9 + AFTER_REVIEWER },
    notify: { x: COLUMN, y: ROW * 10 + AFTER_REVIEWER },
  },
}

/**
 * Nodos y aristas de arquitectura §3, motor `claude`.
 * No hay `verify`, `policy` ni nodos de fix: `merge` sigue a `stamp`.
 */
const CLAUDE: GraphMap = {
  nodes: ['scope', 'reviewer', 'merge', 'stamp', 'hitl', 'publish', 'notify'],
  edges: [
    ['scope', 'reviewer'],
    ['reviewer', 'merge'],
    ['merge', 'stamp'],
    ['stamp', 'hitl'],
    ['hitl', 'publish'],
    ['publish', 'notify'],
  ],
  positions: {
    scope: { x: COLUMN, y: 0 },
    reviewer: { x: COLUMN, y: ROW },
    merge: { x: COLUMN, y: ROW + AFTER_REVIEWER },
    stamp: { x: COLUMN, y: ROW * 2 + AFTER_REVIEWER },
    hitl: { x: COLUMN, y: ROW * 3 + AFTER_REVIEWER },
    publish: { x: COLUMN, y: ROW * 4 + AFTER_REVIEWER },
    notify: { x: COLUMN, y: ROW * 5 + AFTER_REVIEWER },
  },
}

function freezeMap(map: GraphMap): GraphMap {
  for (const point of Object.values(map.positions)) Object.freeze(point)
  Object.freeze(map.positions)
  Object.freeze(map.nodes)
  Object.freeze(map.edges)
  return Object.freeze(map)
}

const MAPS: Record<Engine, GraphMap> = {
  llm: freezeMap(LLM),
  claude: freezeMap(CLAUDE),
}

/** Rótulo que ve quien opera. El id del nodo sigue siendo el del grafo. */
export const NODE_LABELS: Readonly<Record<string, string>> = {
  scope: 'Alcance',
  reviewer: 'Revisor',
  merge: 'Fusión',
  verify: 'Verificación',
  policy: 'Política',
  hitl: 'Decisión',
  fix_dispatch: 'Arreglos',
  publish: 'Publicación',
  fix_wait: 'Espera',
  publish_fix: 'Seguimiento',
  notify_fix: 'Aviso del fix',
  notify: 'Aviso',
  stamp: 'Sello',
}

export function graphMap(motor: Engine): GraphMap {
  return MAPS[motor]
}
