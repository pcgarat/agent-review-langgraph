/** Roles que llaman a un modelo, y el nodo del grafo donde corre cada uno. */

export type NodeId = 'correctness' | 'security' | 'arch' | 'verifier' | 'fixer' | 'cli'

export interface NodeSpec {
  id: NodeId
  title: string
  node: string
  engine: 'llm' | 'claude'
  model: string
  /** Lo que el código concatena y el editor no deja tocar. */
  fixed: string
}

export const NODE_SPECS: readonly NodeSpec[] = [
  {
    id: 'correctness',
    title: 'Corrección',
    node: 'persona',
    engine: 'llm',
    model: 'llm_model_correctness',
    fixed:
      'Detrás del prompt van el diff numerado y, si cabe en el tope, el bloque CONTEXT. ' +
      'Si este rol está en el bucle de lectura, al sistema se le concatena el protocolo de herramientas.',
  },
  {
    id: 'security',
    title: 'Seguridad',
    node: 'persona',
    engine: 'llm',
    model: 'llm_model_security',
    fixed:
      'Mismo ensamblado que Corrección: diff numerado, CONTEXT si cabe, y el protocolo de ' +
      'herramientas solo si el rol está en el bucle de lectura.',
  },
  {
    id: 'arch',
    title: 'Arquitectura',
    node: 'persona',
    engine: 'llm',
    model: 'llm_model_arch',
    fixed:
      'Mismo ensamblado que Corrección: diff numerado, CONTEXT si cabe, y el protocolo de ' +
      'herramientas solo si el rol está en el bucle de lectura.',
  },
  {
    id: 'verifier',
    title: 'Verificador',
    node: 'verify',
    engine: 'llm',
    model: 'llm_model_verifier',
    fixed:
      'Detrás del prompt van el hallazgo en JSON y el hunk de su fichero. El protocolo de ' +
      'herramientas se concatena siempre al sistema.',
  },
  {
    id: 'fixer',
    title: 'Corrector',
    node: 'fix_dispatch',
    engine: 'llm',
    model: 'llm_model_fixer',
    fixed:
      'Detrás del prompt van los campos del hallazgo y el contenido del fichero, recortado. ' +
      'No hay herramientas de lectura.',
  },
  {
    id: 'cli',
    title: 'Claude',
    node: 'persona',
    engine: 'claude',
    model: 'claude_model',
    fixed:
      'El runner sustituye {base_sha} por el merge-base del checkout y añade detrás la frase ' +
      'que prohíbe un peer externo y sacar el diff de la máquina. No hay mensaje de sistema.',
  },
]

export function nodeSpec(id: NodeId): NodeSpec {
  const found = NODE_SPECS.find((spec) => spec.id === id)
  if (found === undefined) throw new Error(`rol desconocido: ${id}`)
  return found
}
