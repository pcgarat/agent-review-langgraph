/** Roles que llaman a un modelo, y el nodo del grafo donde corre cada uno. */

const PERSONA_FIXED =
  'El código añade las normas, el contrato y el contexto. Detrás van el diff numerado del lote y, si cabe, el bloque CONTEXT. ' +
  'Si este rol tiene herramientas, el protocolo va al final del sistema.'

export type NodeId =
  | 'correctness'
  | 'security'
  | 'arch'
  | 'project_standards'
  | 'testing'
  | 'maintainability'
  | 'performance'
  | 'api_contract'
  | 'data_migration'
  | 'reliability'
  | 'adversarial'
  | 'previous_comments'
  | 'julik_frontend_races'
  | 'swift_ios'
  | 'agent_native'
  | 'learnings'
  | 'deployment_verification'
  | 'verifier'
  | 'fixer'
  | 'cli'

export interface NodeSpec {
  id: NodeId
  title: string
  node: string
  engine: 'llm' | 'claude'
  model: string
  /** Lo que el código concatena y el editor no deja tocar. */
  fixed: string
}

const PERSONAS: readonly { id: NodeId; title: string }[] = [
  { id: 'correctness', title: 'Corrección' },
  { id: 'security', title: 'Seguridad' },
  { id: 'arch', title: 'Arquitectura' },
  { id: 'project_standards', title: 'Criterios del proyecto' },
  { id: 'testing', title: 'Tests' },
  { id: 'maintainability', title: 'Mantenibilidad' },
  { id: 'performance', title: 'Rendimiento' },
  { id: 'api_contract', title: 'Contrato de API' },
  { id: 'data_migration', title: 'Migración de datos' },
  { id: 'reliability', title: 'Fiabilidad' },
  { id: 'adversarial', title: 'Adversarial' },
  { id: 'previous_comments', title: 'Comentarios previos' },
  { id: 'julik_frontend_races', title: 'Carreras de interfaz' },
  { id: 'swift_ios', title: 'Swift e iOS' },
  { id: 'agent_native', title: 'Superficie de agente' },
  { id: 'learnings', title: 'Conocimiento del repo' },
  { id: 'deployment_verification', title: 'Verificación de despliegue' },
]

export const NODE_SPECS: readonly NodeSpec[] = [
  ...PERSONAS.map(
    (persona): NodeSpec => ({
      id: persona.id,
      title: persona.title,
      node: 'reviewer',
      engine: 'llm',
      model: `llm_model_${persona.id}`,
      fixed: PERSONA_FIXED,
    }),
  ),
  {
    id: 'verifier',
    title: 'Verificador',
    node: 'verify',
    engine: 'llm',
    model: 'llm_model_verifier',
    fixed:
      'Detrás de lo que el modelo recibe, el código pone el encabezado «Hallazgos a verificar:» y el JSON de los ' +
      'hallazgos con el hunk de sus ficheros y las rutas que los revisores citaron sin leer. El protocolo de herramientas se concatena siempre ' +
      'al sistema. Si hay que refutar, está en el sistema y el prompt ya publicados; esta ficha no los edita.',
  },
  {
    id: 'fixer',
    title: 'Corrector',
    node: 'fix_dispatch',
    engine: 'llm',
    model: 'llm_model_fixer',
    fixed:
      'Detrás de lo que el modelo recibe van los campos del hallazgo y una ventana numerada del fichero ' +
      'alrededor de su línea (fixer_window_lines). ' +
      'No hay herramientas de lectura.',
  },
  {
    id: 'cli',
    title: 'Claude',
    node: 'reviewer',
    engine: 'claude',
    model: 'claude_model',
    fixed:
      'El runner sustituye {base_sha} en la línea ya publicada por el merge-base del checkout y añade detrás la frase ' +
      'que prohíbe un peer externo y sacar el diff de la máquina. No hay mensaje de sistema.',
  },
]

export function nodeSpec(id: NodeId): NodeSpec {
  const found = NODE_SPECS.find((spec) => spec.id === id)
  if (found === undefined) throw new Error(`rol desconocido: ${id}`)
  return found
}
