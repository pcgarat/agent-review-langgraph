/** Motor de review. Cada uno tiene su mapa; no se mezclan. */
export type Engine = 'llm' | 'claude'

/**
 * Fase visible de un nodo. Sin traza, todos quedan en `pendiente`.
 * `apagado`: el grafo lo tenía y esta ejecución no lo llamó.
 */
export type Phase = 'pendiente' | 'en curso' | 'en pausa' | 'hecho' | 'saltado' | 'apagado'

/** Nodos y aristas con los que se compiló el grafo al arrancar. */
export interface GraphShape {
  nodes: readonly string[]
  edges: readonly (readonly string[])[]
}

/**
 * Recorrido mínimo para pintar fases.
 * `nodes` son los que ya corrieron; `next` es el punto de parada de LangGraph;
 * `running` son los que el worker ejecuta ahora. Si `running` falta y el hilo
 * sigue `in_progress`, el nodo vivo es `next`.
 */
export interface GraphTrace {
  state: 'completed' | 'paused' | 'in_progress'
  nodes: readonly { readonly name: string }[]
  next: readonly string[]
  running?: readonly string[]
  /**
   * Personas del fan-out. Sin la lista, cada cuadrado hereda la fase del revisor.
   * `executed: false` es una persona que esta review no llamó.
   */
  reviewers?: readonly { readonly name: string; readonly executed?: boolean | null }[]
}

export interface ProjectedNode {
  id: string
  label: string
  phase: Phase
  position: { readonly x: number; readonly y: number }
  /** `persona`: un cuadrado del fan-out. `step`: un nodo del mapa. */
  kind: 'step' | 'persona'
}

/** Atajo que salta capas: el trazo baja por fuera de las cajas. */
export interface EdgeRoute {
  readonly channelX: number
  readonly exitY: number
  readonly enterY: number
}

export interface ProjectedEdge {
  id: string
  source: string
  target: string
  /** Presente solo si la arista salta al menos una capa. */
  route?: EdgeRoute
}

export interface ProjectedGraph {
  nodes: readonly ProjectedNode[]
  edges: readonly ProjectedEdge[]
}
