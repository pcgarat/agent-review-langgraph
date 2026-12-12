import type { Engine } from '@/graph/types'

/** Nodos y aristas de un motor. Las coordenadas las calcula el layout. */
export interface GraphMap {
  readonly nodes: readonly string[]
  readonly edges: readonly (readonly [string, string])[]
}

/**
 * Nodos y aristas de arquitectura §3, motor `llm`.
 * START, END y las pausas del diagrama no son cajas: la pausa es una fase
 * de `hitl` o de `fix_wait`. El retorno `fix_wait → fix_dispatch` es el
 * reintento cuando un arreglo queda `FAILED`. El orden es el de `add_node`.
 */
const LLM: GraphMap = {
  nodes: [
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
  ],
  edges: [
    ['scope', 'depth'],
    ['depth', 'intent'],
    ['depth', 'reviewer'],
    ['depth', 'seams'],
    ['intent', 'learnings_match'],
    ['learnings_match', 'select'],
    ['select', 'reviewer'],
    ['select', 'seams'],
    ['reviewer', 'merge'],
    ['seams', 'merge'],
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
}

function freezeMap(map: GraphMap): GraphMap {
  Object.freeze(map.nodes)
  Object.freeze(map.edges)
  return Object.freeze(map)
}

const MAPS: Record<Engine, GraphMap> = {
  llm: freezeMap(LLM),
  claude: freezeMap(CLAUDE),
}

/** Rótulo de cada persona del fan-out. El id sigue siendo el rol. */
export const PERSONA_LABELS: Readonly<Record<string, string>> = {
  correctness: 'Corrección',
  security: 'Seguridad',
  arch: 'Arquitectura',
  project_standards: 'Criterios del proyecto',
  testing: 'Tests',
  maintainability: 'Mantenibilidad',
  performance: 'Rendimiento',
  api_contract: 'Contrato de API',
  data_migration: 'Migración de datos',
  reliability: 'Fiabilidad',
  adversarial: 'Adversarial',
  previous_comments: 'Comentarios previos',
  julik_frontend_races: 'Carreras de interfaz',
  swift_ios: 'Swift e iOS',
  agent_native: 'Superficie de agente',
  learnings: 'Conocimiento del repo',
  deployment_verification: 'Verificación de despliegue',
  standards: 'Estándares',
}

/** Rótulo que ve quien opera. El id del nodo sigue siendo el del grafo. */
export const NODE_LABELS: Readonly<Record<string, string>> = {
  scope: 'Alcance',
  depth: 'Profundidad',
  intent: 'Intención',
  learnings_match: 'Soluciones',
  select: 'Selección',
  seams: 'Costuras',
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
