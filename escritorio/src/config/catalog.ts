/**
 * Nombres y explicaciones de los diales que el servidor ya publica.
 *
 * La clave técnica sigue siendo la del contrato (`review_engine`). La pantalla
 * enseña el nombre. Un dial que el servidor añada y aquí no esté se pinta igual:
 * ocultarlo dejaría el formulario incompleto y el guardado respondería 400.
 */

import { NODE_SPECS } from '@/config/nodes'

export type MenuId = 'general' | 'grafo' | 'parametros'

export const MENUS: readonly { id: MenuId; title: string }[] = [
  { id: 'general', title: 'Revisión' },
  { id: 'grafo', title: 'Grafo' },
  { id: 'parametros', title: 'Despliegue' },
]

export type SectionId =
  | 'arranque'
  | 'servidores'
  | 'motor'
  | 'nodos'
  | 'registro'
  | 'politica'
  | 'vida'
  | 'claude'
  | 'sin_clasificar'
  | 'lotes'
  | 'verificador'
  | 'lectura'
  | 'parches'
  | 'reintentos'
  | 'entorno'
  | 'repositorio'
  | 'panel'
  | 'teams'
  | 'runner'
  | 'sandbox'
  | 'ingesta'
  | 'trazas'
  | 'analista'
  | 'credenciales'

export type VcsProvider = 'twg' | 'github'

export interface SectionSpec {
  id: SectionId
  menu: MenuId
  title: string
  summary: string
  /** Sigue en el menú aunque no tenga diales. */
  always?: boolean
}

export const SECTIONS: readonly SectionSpec[] = [
  {
    id: 'motor',
    menu: 'general',
    title: 'Motor',
    summary:
      'Quién revisa las próximas peticiones. El modelo de cada nodo está en Nodos. ' +
      'Con Revisores, el interruptor enciende las llamadas al modelo.',
  },
  {
    id: 'nodos',
    menu: 'general',
    title: 'Nodos',
    summary: 'Modelo y documento de revisor de cada nodo que llama a un modelo.',
  },
  {
    id: 'registro',
    menu: 'general',
    title: 'Registro de modelos',
    summary:
      'Proveedores y modelos, con sus capacidades. El modelo de cada rol es el dial de Nodos. ' +
      'La clave de un proveedor es una referencia a un secreto, no la clave.',
  },
  {
    id: 'politica',
    menu: 'general',
    title: 'Alcance y autonomía',
    summary:
      'Qué ficheros entran y hasta dónde llega la revisión sin una persona. ' +
      'Si la política trae un umbral de severidad, manda ella.',
  },
  {
    id: 'vida',
    menu: 'general',
    title: 'Vida de una revisión',
    summary:
      'Cuánto se reintenta una revisión, cuánto se espera a una persona y cuánto se guarda. ' +
      'La caducidad de una cancelación tiene que cubrir la espera de la decisión.',
  },
  {
    id: 'claude',
    menu: 'general',
    title: 'Claude',
    summary:
      'Techo y sesión del motor Claude. Si el techo se agota, el trabajo espera y no se reintenta. ' +
      'La conexión del runner está en Despliegue.',
  },
  {
    id: 'sin_clasificar',
    menu: 'general',
    title: 'Sin clasificar',
    summary: 'Parámetros que esta versión aún no nombra. Siguen en el formulario.',
  },
  {
    id: 'lotes',
    menu: 'grafo',
    title: 'Lotes y coste',
    summary: 'Cómo se parte el diff y cuánto puede gastar una revisión hecha con revisores.',
  },
  {
    id: 'lectura',
    menu: 'grafo',
    title: 'Lectura del código',
    summary:
      'Cómo leen el repositorio los revisores mientras revisan. ' +
      'Las copias abiertas viven en Despliegue, en Sandbox.',
  },
  {
    id: 'verificador',
    menu: 'grafo',
    title: 'Verificador',
    summary: 'Qué hallazgos se comprueban antes de aceptarlos, los más graves primero.',
  },
  {
    id: 'parches',
    menu: 'grafo',
    title: 'Parches',
    summary:
      'Formato, tamaño y cierre de un parche. La imagen y el orden de las comprobaciones salen del perfil ' +
      'cuando está publicado. Se aplican al siguiente trabajo, sin reiniciar.',
  },
  {
    id: 'reintentos',
    menu: 'grafo',
    title: 'Reintentos',
    summary:
      'Reintento de un paso del grafo, y de un lote si el proveedor corta la respuesta, ' +
      'sin sacar la revisión de la cola.',
  },
  {
    id: 'analista',
    menu: 'grafo',
    title: 'Analista',
    summary:
      'Modelo y topes de Claude cuando mejora el grafo por su cuenta. ' +
      'Cuentan para la siguiente sesión; una ya empezada no cambia.',
  },
  {
    id: 'servidores',
    menu: 'parametros',
    title: 'Servidores',
    summary:
      'Estado de cada contenedor y para qué sirve. El operador puede reiniciar los procesos que vuelven solos.',
    always: true,
  },
  {
    id: 'arranque',
    menu: 'parametros',
    title: 'Arranque',
    summary:
      'Las claves del resto del stack y el botón que lo levanta. Un secreto no se publica con los diales ni vuelve en la respuesta.',
    always: true,
  },
  {
    id: 'entorno',
    menu: 'parametros',
    title: 'Entorno',
    summary: 'Dónde corre el proceso y con qué se conecta. Cambiarlo es otro arranque.',
    always: true,
  },
  {
    id: 'repositorio',
    menu: 'parametros',
    title: 'Repositorio',
    summary: 'Qué repositorio se revisa, de qué proveedor y con qué token. Se ven los diales del proveedor elegido.',
    always: true,
  },
  {
    id: 'panel',
    menu: 'parametros',
    title: 'Panel',
    summary: 'Enlace de los avisos, y el seguimiento del paso y del razonamiento.',
    always: true,
  },
  {
    id: 'teams',
    menu: 'parametros',
    title: 'Teams',
    summary: 'Canal, bot e interruptor de los avisos. Solo se enciende si el despliegue tiene los secretos.',
    always: true,
  },
  {
    id: 'runner',
    menu: 'parametros',
    title: 'Runner de Claude',
    summary: 'Proceso, pasarela y accesos. El tiempo, los turnos y la sesión están en Revisión, en Claude.',
    always: true,
  },
  {
    id: 'sandbox',
    menu: 'parametros',
    title: 'Sandbox',
    summary:
      'Dónde se verifican los parches y cuántas copias de lectura quedan abiertas. ' +
      'El ritmo es el del worker de parches.',
    always: true,
  },
  {
    id: 'ingesta',
    menu: 'parametros',
    title: 'Ingesta',
    summary: 'Artefactos del CI y token de decisión. Los plazos de un parche están en Grafo, en Parches.',
    always: true,
  },
  {
    id: 'trazas',
    menu: 'parametros',
    title: 'Trazas',
    summary:
      'Envío de la traza de cada revisión a LangSmith y enlace desde la ficha. ' +
      'Solo se enciende si el despliegue tiene la clave.',
    always: true,
  },
  {
    id: 'credenciales',
    menu: 'parametros',
    title: 'Credenciales',
    summary: 'Sesión de Claude y sustitución en caliente del token de Bitbucket. No se publican con el resto.',
    always: true,
  },
]

export interface Choice {
  value: string
  label: string
  disabled?: boolean
}

export interface Bounds {
  min: number
  max: number
}

export interface ParameterSpec {
  label: string
  help: string
  section: Exclude<SectionId, 'sin_clasificar'>
  /** Bloque dentro de la sección, cuando mezcla trabajos distintos. */
  group?: string
  options?: readonly Choice[]
  tokens?: readonly Choice[]
  bounds?: Bounds
  /** `0` apaga el tope. El número solo se edita con el interruptor activo. */
  canDisable?: boolean
  integer?: boolean
  engine?: 'llm' | 'claude'
  /** Solo se lista con ese proveedor. El otro sigue en el formulario. */
  provider?: VcsProvider
  /** El motor y Claude salen del anuncio. Los modelos de rol, del registro. */
  dynamic?: boolean
  /** Lo pinta la ficha del nodo, no una fila suelta. */
  composite?: boolean
}

const MODEL_TAIL = ' Apagado, este rol no participa.'

function field(
  label: string,
  section: ParameterSpec['section'],
  help: string,
  extra: Partial<ParameterSpec> = {},
): ParameterSpec {
  return { label, section, help, ...extra }
}

/** Ajustes que salieron del entorno. El grupo dice si cuentan ya o al arrancar. */
const STARTUP = ' Cuenta al volver a arrancar.'
const NEXT = ' Cuenta en el siguiente trabajo.'

const PARAMETER_FIELDS: Readonly<Record<string, ParameterSpec>> = {
  log_level: field('Nivel de log', 'entorno', 'Cuánto detalle escriben los procesos.' + STARTUP),
  twg_bin: field('Comando de twg', 'repositorio', 'Binario que lee el repositorio.' + STARTUP, {
    group: 'Llamadas',
    provider: 'twg',
  }),
  twg_timeout_s: field('Tiempo máximo de twg', 'repositorio', 'Segundos antes de cortar una llamada que no vuelve.' + NEXT, {
    group: 'Llamadas',
    provider: 'twg',
  }),
  bitbucket_workspace: field('Espacio de Bitbucket', 'repositorio', 'Espacio del repositorio que se revisa.' + STARTUP, {
    group: 'Bitbucket',
    provider: 'twg',
  }),
  bitbucket_repo: field('Repositorio de Bitbucket', 'repositorio', 'Repositorio de Bitbucket que se revisa.' + STARTUP, {
    group: 'Bitbucket',
    provider: 'twg',
  }),
  twg_site: field('Sitio de Atlassian', 'repositorio', 'Sitio del usuario de servicio.' + STARTUP, {
    group: 'Bitbucket',
    provider: 'twg',
  }),
  twg_user: field('Usuario de servicio', 'repositorio', 'Usuario con el que twg entra.' + STARTUP, {
    group: 'Bitbucket',
    provider: 'twg',
  }),
  github_owner: field('Cuenta de GitHub', 'repositorio', 'Cuenta del repositorio que se revisa.' + STARTUP, {
    group: 'GitHub',
    provider: 'github',
  }),
  github_repo: field('Repositorio de GitHub', 'repositorio', 'Repositorio de GitHub que se revisa.' + STARTUP, {
    group: 'GitHub',
    provider: 'github',
  }),
  github_api_url: field('API de GitHub', 'repositorio', 'Dirección de la API. Se cambia en GitHub Enterprise.' + STARTUP, {
    group: 'GitHub',
    provider: 'github',
  }),
  panel_public_url: field('Enlace público', 'panel', 'Lo llevan los avisos. Vacío: el aviso sale sin enlace.' + NEXT, {
    group: 'Quién publica',
  }),
  progress_enabled: field('Progreso en vivo', 'panel', 'Anota el paso en curso para que el panel lo enseñe.' + STARTUP, {
    group: 'Seguimiento',
  }),
  progress_ttl_s: field('Caducidad del progreso', 'panel', 'Segundos que un paso en curso cuenta como vivo.' + NEXT, {
    group: 'Seguimiento',
  }),
  progress_key: field('Clave de progreso', 'panel', 'Dónde se guarda ese paso en Redis.' + STARTUP, {
    group: 'Seguimiento',
  }),
  cancel_ttl_s: field(
    'Caducidad de una cancelación',
    'vida',
    'Segundos que una revisión cancelada sigue rechazando un trabajo rezagado. Tiene que cubrir la espera de una decisión.' +
      NEXT,
  ),
  reasoning_stream_enabled: field(
    'Razonamiento en vivo',
    'panel',
    'El panel enseña lo que el modelo va pensando.' + STARTUP,
    { group: 'Seguimiento' },
  ),
  reasoning_ttl_s: field('Caducidad del razonamiento', 'panel', 'Segundos que se guarda ese texto.' + NEXT, {
    group: 'Seguimiento',
  }),
  reasoning_max_bytes: field(
    'Tope del razonamiento',
    'panel',
    'Bytes de razonamiento que se guardan por revisión.' + NEXT,
    { group: 'Seguimiento', integer: true },
  ),
  tooling_output_template: field(
    'Ruta del artefacto',
    'ingesta',
    'Dónde se espera la salida de cada herramienta. Lleva el id del PR y el commit.' + NEXT,
  ),
  tooling_output_root: field('Carpeta de artefactos', 'ingesta', 'Raíz desde la que se resuelve esa ruta.' + NEXT),
  expected_tools: field(
    'Herramientas esperadas',
    'ingesta',
    'La revisión espera su salida antes de seguir. Separadas por comas.' + NEXT,
  ),
  max_tooling_payload_bytes: field(
    'Tamaño máximo del artefacto',
    'ingesta',
    'Bytes del POST. Por encima, se rechaza.' + NEXT,
    { integer: true },
  ),
  ingest_ttl_ready_s: field('Espera con artefacto', 'ingesta', 'Segundos que se espera un artefacto ya anunciado.' + NEXT),
  ingest_ttl_pending_s: field('Espera sin artefacto', 'ingesta', 'Segundos que se espera un artefacto que aún no llegó.' + NEXT),
  fix_verify_ttl_s: field(
    'Espera de una verificación',
    'parches',
    'Pasada, el parche queda sin verificar.' + NEXT,
    { group: 'Si no se cierra', engine: 'llm' },
  ),
  fix_wait_max_age_s: field(
    'Retención de un parche en espera',
    'parches',
    'Segundos que se guarda un parche cuya revisión ya se publicó.' + NEXT,
    { group: 'Si no se cierra', engine: 'llm' },
  ),
  panel_enabled: field(
    'Panel declarado',
    'panel',
    'Marca que este despliegue tiene panel. Lo usa el diagnóstico.' + STARTUP,
    { group: 'Quién publica' },
  ),
  teams_channel_id: field(
    'Canal de Teams',
    'teams',
    'Vacío: vale el primer canal que escriba. Con valor, solo ese.' + NEXT,
  ),
  teams_bot_poll_s: field('Espera del bot', 'teams', 'Segundos entre lecturas de la cola de avisos.' + NEXT),
  sandbox_console_buffer_lines: field(
    'Líneas de la consola',
    'sandbox',
    'Cuántas líneas de una verificación se guardan para enseñarlas.' + NEXT,
    { group: 'Verificación', integer: true },
  ),
  sandbox_docker_bin: field('Comando de Docker', 'sandbox', 'Binario que usa el runner del sandbox.' + NEXT, {
    group: 'Verificación',
  }),
  sandbox_timeout_s: field(
    'Tiempo máximo del sandbox',
    'sandbox',
    'Segundos si el perfil no pone los suyos. Cuenta en la siguiente verificación.',
    { group: 'Verificación' },
  ),
  sandbox_workspace_ttl_s: field(
    'Vida de una copia',
    'sandbox',
    'Segundos que una copia de lectura sigue abierta. Cuenta en la siguiente apertura.',
    { group: 'Copias de lectura' },
  ),
  sandbox_max_workspaces: field('Copias abiertas', 'sandbox', 'Cuántas copias de lectura puede haber a la vez.' + NEXT, {
    group: 'Copias de lectura',
    integer: true,
  }),
  sandbox_registry_host: field(
    'Registro de imágenes',
    'sandbox',
    'Host para el que vale el token. Cuenta en la siguiente verificación.',
    { group: 'Verificación' },
  ),
  sandbox_registry_user: field(
    'Usuario del registro',
    'sandbox',
    'Vacío: no se hace login. Cuenta en la siguiente verificación.',
    { group: 'Verificación' },
  ),
  fix_recipes: field(
    'Comprobaciones del parche',
    'parches',
    'Nombres, en orden, cuando el perfil no las declara.' + NEXT,
    { group: 'Entrega', engine: 'llm' },
  ),
  fix_poll_s: field('Ritmo del worker de parches', 'sandbox', 'Segundos entre lecturas de la cola de parches.' + NEXT, {
    group: 'Cola de parches',
  }),
  fix_sweep_s: field('Barrido del worker', 'sandbox', 'Segundos entre barridos de la cola y las pausas.' + NEXT, {
    group: 'Cola de parches',
  }),
  claude_gateway_model: field(
    'Modelo de sondeo',
    'claude',
    'Con el que se pregunta si la pasarela responde. No elige el modelo de una revisión.',
    { group: 'Sesión y pasarela', engine: 'claude' },
  ),
  claude_session_ttl_s: field(
    'Caducidad de la sesión',
    'claude',
    'Segundos. 0: no caduca por tiempo. Cuenta la próxima vez que se guarda la sesión.',
    { group: 'Sesión y pasarela', engine: 'claude' },
  ),
}

export const PARAMETERS: Readonly<Record<string, ParameterSpec>> = {
  llm_diff_strategy: {
    label: 'Reparto del diff',
    section: 'motor',
    engine: 'llm',
    options: [
      { value: 'entero', label: 'Diff entero' },
      { value: 'auto', label: 'Reducir y partir si no cabe' },
    ],
    help:
      'entero: cada revisor lee el diff de hoy. auto: se quita el ruido de movimiento y, ' +
      'si no cabe en un lote, se parte en grupos. Una revisión ya empezada no cambia. ' +
      'Con Claude este valor no se usa.',
  },
  llm_model_seams: {
    label: 'Modelo de costuras',
    section: 'nodos',
    engine: 'llm',
    dynamic: true,
    help:
      'Modelo de la pasada que mira lo que solo se ve entre grupos. Vacío o no corre: esa pasada no se hace.',
  },
  review_engine: {
    label: 'Motor de las próximas revisiones',
    section: 'motor',
    dynamic: true,
    help:
      'Decide cómo se hacen las próximas revisiones. Revisores: cada rol usa su modelo. ' +
      'Claude: la skill del runner. Una revisión ya empezada o en pausa sigue como empezó.',
  },
  claude_model: {
    label: 'Modelo de Claude',
    section: 'nodos',
    engine: 'claude',
    dynamic: true,
    help:
      'Modelo del motor Claude. Claude llama a Anthropic con la sesión guardada. ' +
      'Los demás modelos pasan por el clúster. No se usa cuando el motor es Revisores.',
  },
  ...Object.fromEntries(
    NODE_SPECS.filter((spec) => spec.node === 'reviewer' && spec.engine === 'llm').map((spec) => [
      spec.model,
      {
        label: `Modelo de ${spec.title.toLowerCase()}`,
        section: 'nodos' as const,
        engine: 'llm' as const,
        dynamic: true,
        help: `Modelo del revisor de ${spec.title.toLowerCase()}.` + MODEL_TAIL,
      },
    ]),
  ),
  llm_model_verifier: {
    label: 'Modelo del verificador',
    section: 'nodos',
    engine: 'llm',
    dynamic: true,
    help:
      'Modelo que comprueba los hallazgos. No puede ser el mismo que el de un revisor encendido.' +
      MODEL_TAIL,
  },
  llm_model_grouper: {
    label: 'Modelo del agrupador',
    section: 'nodos',
    engine: 'llm',
    dynamic: true,
    help:
      'Modelo que busca hallazgos repetidos lejos o en otro fichero antes de verificarlos. ' +
      'Vacío o no corre: solo se juntan los que están a cinco líneas o menos.',
  },
  llm_model_fixer: {
    label: 'Modelo del corrector',
    section: 'nodos',
    engine: 'llm',
    dynamic: true,
    help: 'Modelo que propone el parche.' + MODEL_TAIL,
  },
  claude_timeout_s: {
    label: 'Tiempo máximo',
    section: 'claude',
    group: 'Techo',
    engine: 'claude',
    bounds: { min: 1, max: 21600 },
    help:
      'Segundos de pared del proceso de Claude y de la descarga del código. Entre 1 y 21600. ' +
      'Si se agota, el trabajo queda en espera y no se reintenta.',
  },
  claude_max_turns: {
    label: 'Turnos máximos',
    section: 'claude',
    group: 'Techo',
    engine: 'claude',
    integer: true,
    canDisable: true,
    bounds: { min: 1, max: 2000 },
    help:
      'Cuántos turnos puede usar Claude. Sin tope, solo corta el tiempo. Con tope, entre 1 y 2000. ' +
      'Si se agotan, el trabajo queda en espera y no se reintenta.',
  },
  max_autonomy: {
    label: 'Techo de autonomía',
    section: 'politica',
    group: 'Hasta dónde',
    options: [
      { value: 'report', label: 'Solo informar' },
      { value: 'fix_with_approval', label: 'Corregir con aprobación' },
      { value: 'fix_auto', label: 'Corregir sin preguntar' },
    ],
    help:
      'Hasta dónde puede llegar la revisión sin una persona. Los hallazgos que la política ' +
      'manda escalar siguen esperando a una persona salvo en «Solo informar».',
  },
  scope_ignore: {
    label: 'Ficheros que no se revisan',
    section: 'politica',
    group: 'Qué entra',
    help:
      'Patrones extra, separados por comas, de ficheros que quedan fuera. ' +
      'Se suman a los que ya se ignoran: lockfiles, generados y vendor.',
  },
  llm_max_findings: {
    label: 'Hallazgos por revisor',
    section: 'lotes',
    group: 'Topes',
    engine: 'llm',
    integer: true,
    help: 'Cuántos hallazgos puede emitir como máximo cada revisor en una revisión.',
  },
  llm_budget_tokens_per_pr: {
    label: 'Presupuesto de tokens',
    section: 'lotes',
    group: 'Topes',
    engine: 'llm',
    integer: true,
    help:
      'Tokens que pueden gastar, en total, los revisores, el verificador y quien propone el parche. ' +
      'Al llegar al tope, lo que falte queda sin hacer por presupuesto.',
  },
  llm_batch_max_chars: {
    label: 'Tamaño de cada lote',
    section: 'lotes',
    group: 'Cómo se parte el diff',
    engine: 'llm',
    integer: true,
    help: 'Caracteres de diff de un lote. Un fichero que no cabe se parte por bloques.',
  },
  scope_moved_min_lines: {
    label: 'Líneas de un bloque movido',
    section: 'lotes',
    group: 'Cómo se parte el diff',
    engine: 'llm',
    integer: true,
    help: 'Cuántas líneas iguales, como mínimo, hacen falta para tratar un bloque como movido al reducir el diff.',
  },
  scope_group_max_batches: {
    label: 'Lotes por grupo',
    section: 'lotes',
    group: 'Cómo se parte el diff',
    engine: 'llm',
    integer: true,
    help: 'A partir de cuántos lotes un grupo de ficheros se parte por directorio. El test se queda con su código.',
  },
  scope_map_max_chars: {
    label: 'Tamaño del mapa',
    section: 'lotes',
    group: 'Cómo se parte el diff',
    engine: 'llm',
    integer: true,
    help: 'Caracteres del mapa del cambio. Lo que no cabe se quita, de menos riesgo a más, y el mapa lo dice.',
  },
  large_review_max_chars: {
    label: 'Tamaño para proponer partir',
    section: 'lotes',
    group: 'Cómo se parte el diff',
    engine: 'llm',
    integer: true,
    help: 'Si el diff efectivo pasa de este tamaño, el resumen propone partir el PR siguiendo los grupos.',
  },
  llm_max_concurrent_calls: {
    label: 'Llamadas a la vez',
    section: 'lotes',
    group: 'Topes',
    engine: 'llm',
    integer: true,
    help: 'Cuántas llamadas al mismo proveedor pueden ir a la vez en este proceso. También vale con el diff entero.',
  },
  llm_batch_retries: {
    label: 'Reintentos de un lote',
    section: 'reintentos',
    group: 'De un lote',
    engine: 'llm',
    integer: true,
    help:
      'Veces que se repite un lote si el proveedor corta la respuesta, la deja vacía o no devuelve JSON. ' +
      'Agotados, ese lote falla y la revisión sigue.',
  },
  llm_context_max_chars: {
    label: 'Contexto por lote',
    section: 'lotes',
    group: 'Cómo se parte el diff',
    engine: 'llm',
    integer: true,
    help:
      'Tamaño máximo del contexto que acompaña a un lote: el fichero completo y los documentos del perfil. ' +
      'El diff no se recorta.',
  },
  llm_context_safety_margin: {
    label: 'Margen de la ventana',
    section: 'lotes',
    group: 'Topes',
    engine: 'llm',
    bounds: { min: 0, max: 1 },
    help:
      'Margen sobre la estimación de tokens al comprobar si el prompt cabe en la ventana del modelo. ' +
      '0 compara el estimado crudo.',
  },
  verifier_max_findings: {
    label: 'Sitios que se verifican',
    section: 'verificador',
    engine: 'llm',
    integer: true,
    help:
      'Cuántos sitios del código comprueba el verificador, los más graves primero. Los hallazgos a cinco ' +
      'líneas o menos son un solo sitio y entran todos, igual que los que el agrupador cree repetidos. ' +
      'El resto queda sin verificar.',
  },
  verifier_max_concurrent: {
    label: 'Sitios a la vez',
    section: 'verificador',
    engine: 'llm',
    integer: true,
    bounds: { min: 1, max: 16 },
    help:
      'Cuántos sitios del código comprueba el verificador a la vez, entre 1 y 16. Con 1, de uno en uno. ' +
      'Todas las llamadas siguen bajo «Llamadas a la vez».',
  },
  verifier_max_tool_calls: {
    label: 'Consultas por sitio',
    section: 'verificador',
    engine: 'llm',
    integer: true,
    help: 'Cuántas veces puede consultar herramientas el verificador en cada sitio del código.',
  },
  verifier_max_context_bytes: {
    label: 'Contexto por sitio',
    section: 'verificador',
    engine: 'llm',
    integer: true,
    help: 'Bytes de contexto que puede pedir el verificador en cada sitio del código.',
  },
  verifier_require_verified_for: {
    label: 'Severidades que exigen verificación',
    section: 'verificador',
    engine: 'llm',
    tokens: [
      { value: 'P0', label: 'P0 · bloqueante' },
      { value: 'P1', label: 'P1 · alta' },
      { value: 'P2', label: 'P2 · media' },
      { value: 'P3', label: 'P3 · baja' },
    ],
    help:
      'Qué severidades exigen un veredicto positivo para publicarse. ' +
      'Si la política de autonomía declara el umbral, manda esa política.',
  },
  review_tools_roles: {
    label: 'Quién puede leer el repositorio',
    section: 'lectura',
    group: 'Qué puede hacer',
    engine: 'llm',
    tokens: NODE_SPECS.filter((spec) => spec.node === 'reviewer' && spec.engine === 'llm').map(
      (spec) => ({ value: spec.id, label: spec.title }),
    ),
    help:
      'Qué revisores pueden leer ficheros y buscar mientras revisan. ' +
      'Si no hay ninguna, cada lote es una sola llamada, sin herramientas.',
  },
  review_tools_max_turns: {
    label: 'Turnos de lectura',
    section: 'lectura',
    group: 'Cupo',
    engine: 'llm',
    integer: true,
    help: 'Turnos de lectura por lote. No cuenta el turno final, que cierra la respuesta.',
  },
  review_tools_max_calls: {
    label: 'Lecturas por lote',
    section: 'lectura',
    group: 'Cupo',
    engine: 'llm',
    integer: true,
    help: 'Cuántas lecturas o búsquedas se atienden por lote.',
  },
  review_tools_max_bytes: {
    label: 'Volumen de lectura',
    section: 'lectura',
    group: 'Cupo',
    engine: 'llm',
    integer: true,
    help: 'Cuántos bytes de fichero se sirven en un lote. Al llegar al tope, esa revisión no lee más en el lote.',
  },
  review_tools_grep_mode: {
    label: 'Tipo de búsqueda',
    section: 'lectura',
    group: 'Qué puede hacer',
    engine: 'llm',
    options: [
      { value: 'literal', label: 'Texto literal' },
      { value: 'regex', label: 'Expresión regular' },
    ],
    help:
      'Cómo se interpreta la búsqueda por defecto. Una expresión pedida de forma explícita ' +
      'se atiende aunque el defecto sea texto literal.',
  },
  review_tools_read_outline: {
    label: 'Esquema del fichero',
    section: 'lectura',
    group: 'Qué puede hacer',
    engine: 'llm',
    help:
      'Permite pedir el esquema de un fichero en lugar del texto completo. ' +
      'Apagado, esa petición se sirve completa y se avisa.',
  },
  review_tools_read_state: {
    label: 'Recordar lo ya leído',
    section: 'lectura',
    group: 'Qué puede hacer',
    engine: 'llm',
    help: 'Incluye en el encargo la lista de lo que ya se leyó en esta revisión.',
  },
  review_tools_truncation_notice: {
    label: 'Avisar si el fichero se corta',
    section: 'lectura',
    group: 'Qué puede hacer',
    engine: 'llm',
    help: 'Si un fichero se corta por tamaño, el aviso dice cuánto ocupa de verdad.',
  },
  review_tools_strict_calls: {
    label: 'El exceso es un error',
    section: 'lectura',
    group: 'Qué puede hacer',
    engine: 'llm',
    help: 'Una petición que no se atiende es un error. Apagado, se descarta y se avisa.',
  },
  review_tools_calls_per_turn: {
    label: 'Lecturas por turno',
    section: 'lectura',
    group: 'Cupo',
    engine: 'llm',
    integer: true,
    help: 'Cuántas peticiones se atienden en un mismo turno.',
  },
  review_tools_precache_context: {
    label: 'Precargar el contexto',
    section: 'lectura',
    group: 'Qué se reutiliza',
    engine: 'llm',
    help: 'Carga el contexto antes del bucle. Apagado, el modelo tiene que leerlo y gasta turnos.',
  },
  review_tools_io_cache: {
    label: 'Reutilizar lecturas',
    section: 'lectura',
    group: 'Qué se reutiliza',
    engine: 'llm',
    help: 'Reutiliza en la misma revisión una lectura ya hecha. Ahorra accesos al repositorio, no tokens.',
  },
  review_tools_notebook_chars: {
    label: 'Cuaderno entre lotes',
    section: 'lectura',
    group: 'Entre lotes',
    engine: 'llm',
    integer: true,
    help:
      'Caracteres del cuaderno de lotes ya cerrados. 0 no lo añade. ' +
      'Lo reciben todas las personas, tengan herramientas o no.',
  },
  review_tools_diff_page_chars: {
    label: 'Página del diff',
    section: 'lectura',
    group: 'Entre lotes',
    engine: 'llm',
    integer: true,
    help:
      'Caracteres de una página de read_diff. Un hunk que no cabe se corta y la línea incompleta no se sirve.',
  },
  review_tools_diff_pages_per_batch: {
    label: 'Páginas por lote',
    section: 'lectura',
    group: 'Entre lotes',
    engine: 'llm',
    integer: true,
    help: 'Páginas de read_diff que un lote puede servir. 0 no anuncia la herramienta.',
  },
  review_tools_diff_pages_per_review: {
    label: 'Páginas por revisión',
    section: 'lectura',
    group: 'Entre lotes',
    engine: 'llm',
    integer: true,
    help: 'Páginas de read_diff que una persona puede servir en toda la revisión.',
  },
  teams_enabled: {
    label: 'Avisos por Teams',
    section: 'teams',
    help:
      'Avisos y decisiones por Teams. Solo se puede encender si el despliegue tiene los secretos del bot.',
  },
  sandbox_enabled: {
    label: 'Verificar parches en el sandbox',
    section: 'sandbox',
    group: 'Verificación',
    help:
      'Comprueba cada parche en el sandbox antes de entregarlo. Apagado, el parche sale sin verificar. ' +
      'Un parche que ya se está verificando termina.',
  },
  llm_reviewer_enabled: {
    label: 'Revisores con modelo',
    section: 'motor',
    engine: 'llm',
    help:
      'Revisores, verificador y corrector con modelo. Apagado, solo corren las comprobaciones fijas. ' +
      'Cuenta para las revisiones nuevas.',
  },
  langsmith_enabled: {
    label: 'Trazas en LangSmith',
    section: 'trazas',
    group: 'LangSmith',
    help:
      'Envía la traza de cada revisión a LangSmith. Solo se puede encender si el despliegue tiene la clave. ' +
      'Cuenta en el siguiente trabajo.',
  },
  langsmith_project: {
    label: 'Proyecto de LangSmith',
    section: 'trazas',
    group: 'LangSmith',
    help: 'Proyecto donde caen las trazas. Se crea solo con la primera. Cuenta en el siguiente trabajo.',
  },
  langsmith_endpoint: {
    label: 'API de LangSmith',
    section: 'trazas',
    group: 'LangSmith',
    help: 'Dirección de la API de la región de la organización. La clave solo vale en la suya.',
  },
  langsmith_payloads: {
    label: 'Contenido de la traza',
    section: 'trazas',
    group: 'LangSmith',
    options: [
      { value: 'completo', label: 'Completo, con secretos tapados' },
      { value: 'metadatos', label: 'Solo árbol, tiempos y tokens' },
    ],
    help: 'Cuánto sale a LangSmith. Completo deja ver por qué un revisor se equivocó; metadatos, solo dónde se va el tiempo.',
  },
  langsmith_project_url: {
    label: 'Enlace al proyecto',
    section: 'trazas',
    group: 'LangSmith',
    help: 'URL del proyecto en LangSmith, copiada del navegador tras la primera traza. Vacía: la ficha no enlaza.',
  },
  analyst_model: {
    label: 'Modelo del analista',
    section: 'analista',
    group: 'Modelo',
    help:
      'Modelo de Claude Code en una sesión del analista: un alias o un id. Vacío: el del CLI. ' +
      'No es el de las revisiones ni el del grafo que mide.',
  },
  analyst_max_calls: {
    label: 'Llamadas por sesión',
    section: 'analista',
    group: 'Topes',
    integer: true,
    bounds: { min: 1, max: 5000 },
    help: 'Llamadas al modelo del grafo que puede gastar una sesión. Al llegar, la pasarela corta.',
  },
  analyst_timeout_s: {
    label: 'Tiempo por sesión',
    section: 'analista',
    group: 'Topes',
    bounds: { min: 300, max: 21600 },
    help: 'Segundos que puede trabajar Claude en una sesión. Pasados, la sesión se corta.',
  },
  analyst_judge_max_calls: {
    label: 'Llamadas del juez',
    section: 'analista',
    group: 'Topes',
    integer: true,
    bounds: { min: 1, max: 20000 },
    help:
      'Llamadas que puede gastar el juez en medir la propuesta de una sesión, aparte de las de la sesión. ' +
      'Si no le alcanzan para un grupo de casos, no lo empieza.',
  },
  analyst_daily_max_calls: {
    label: 'Llamadas por día',
    section: 'analista',
    group: 'Topes',
    integer: true,
    bounds: { min: 1, max: 50000 },
    help:
      'Llamadas que suman las sesiones creadas en el mismo día, en hora UTC, con las de su juez. ' +
      'A una sesión nueva solo le toca lo que queda.',
  },
  analyst_autonomy: {
    label: 'Qué puede aplicar solo',
    section: 'analista',
    group: 'Autonomía',
    options: [
      { value: 'propone', label: 'Nada: propone y decide una persona' },
      { value: 'aplica', label: 'Publica los ajustes' },
      { value: 'aplica-todo', label: 'Publica los ajustes y acepta el PR' },
    ],
    help:
      'Solo vale para una mejora que el juez confirma, con cinco casos apartados como mínimo y sin que nada haya ' +
      'cambiado desde la medida. Bajarlo frena también a la sesión en marcha; subirlo, no.',
  },
  analyst_launch: {
    label: 'Cuándo sale solo',
    section: 'analista',
    group: 'Autonomía',
    options: [
      { value: 'mano', label: 'Nunca: solo a mano' },
      { value: 'empeora', label: 'Tras una medición que empeora' },
      { value: 'noche', label: 'Cada noche' },
      { value: 'empeora-y-noche', label: 'Tras una que empeora y cada noche' },
    ],
    help:
      'Cuesta dinero: publicarlo autoriza el gasto de cada sesión que salga, sin volver a preguntar. ' +
      'No sale si no cabe una sesión entera, con su juez, en lo que queda del tope del día.',
  },
  analyst_launch_hour: {
    label: 'Hora de la sesión nocturna',
    section: 'analista',
    group: 'Autonomía',
    integer: true,
    bounds: { min: 0, max: 23 },
    help: 'Hora UTC a la que sale. Si el servicio estaba parado, sale hasta seis horas después; pasadas, esa noche no hay.',
  },
  fix_delivery: {
    label: 'Formato del parche',
    section: 'parches',
    group: 'Entrega',
    engine: 'llm',
    options: [
      { value: 'diff', label: 'Bloque de diff' },
      { value: 'suggestion', label: 'Sugerencia aplicable' },
    ],
    help: 'Cómo se entrega un parche verificado. La sugerencia solo sirve si el repositorio la pinta.',
  },
  max_fix_lines: {
    label: 'Líneas por parche',
    section: 'parches',
    group: 'Entrega',
    engine: 'llm',
    integer: true,
    bounds: { min: 1, max: 10000 },
    help: 'Cuántas líneas puede tocar como mucho un parche propuesto.',
  },
  fixer_window_lines: {
    label: 'Líneas que ve el corrector',
    section: 'parches',
    group: 'Entrega',
    engine: 'llm',
    integer: true,
    bounds: { min: 1, max: 10000 },
    help:
      'Líneas del fichero, numeradas, que recibe el corrector alrededor del hallazgo. Un rango ' +
      'fuera de esa ventana no se propone.',
  },
  max_fix_attempts_job: {
    label: 'Intentos de verificar un parche',
    section: 'parches',
    group: 'Si no se cierra',
    engine: 'llm',
    integer: true,
    bounds: { min: 1, max: 100 },
    help: 'Intentos ante un fallo pasajero del sandbox antes de dar la verificación por perdida.',
  },
  max_review_attempts: {
    label: 'Intentos de una revisión',
    section: 'vida',
    integer: true,
    bounds: { min: 1, max: 100 },
    help: 'Intentos ante un fallo pasajero del repositorio o de Teams antes de apartar la revisión.',
  },
  decision_ttl_s: {
    label: 'Espera de una decisión',
    section: 'vida',
    bounds: { min: 60, max: 31536000 },
    help:
      'Segundos que una revisión espera a una persona. Pasados, se publica sin decisión. ' +
      'Cuenta para las pausas que empiezan después de guardar.',
  },
  checkpoint_retention_days: {
    label: 'Días que se guarda una revisión',
    section: 'vida',
    bounds: { min: 1, max: 3650 },
    help: 'Días que se guardan el detalle y el histórico de una revisión terminada. Una pausa no se borra.',
  },
  node_retry_max_attempts: {
    label: 'Intentos de un paso',
    section: 'reintentos',
    group: 'De un paso',
    integer: true,
    bounds: { min: 1, max: 20 },
    help: 'Intentos de un paso ante un fallo pasajero, sin sacar la revisión de la cola. 1 no reintenta.',
  },
  node_retry_initial_interval_s: {
    label: 'Primera espera entre intentos',
    section: 'reintentos',
    group: 'De un paso',
    bounds: { min: 0, max: 600 },
    help: 'Segundos antes del primer reintento de un paso.',
  },
  node_retry_backoff_factor: {
    label: 'Crecimiento de la espera',
    section: 'reintentos',
    group: 'De un paso',
    bounds: { min: 1, max: 10 },
    help: 'Factor por el que crece la espera entre reintentos de un paso.',
  },
  node_prompts: {
    label: 'Textos de los nodos',
    section: 'nodos',
    composite: true,
    help:
      'En una persona, la ficha edita la guía y el modelo la recibe dentro de la hoja. ' +
      'El verificador, el corrector y Claude conservan sistema y prompt en el documento; la ficha no los pinta. ' +
      'El código añade el diff, el hallazgo o el fichero, y el protocolo de herramientas.',
  },
  models_registry: {
    label: 'Registro de modelos',
    section: 'registro',
    composite: true,
    help:
      'Proveedores y modelos, con sus capacidades. El modelo de cada rol es el dial de Nodos. ' +
      'La clave de un proveedor es una referencia a un secreto del entorno, nunca la clave en claro.',
  },
  autonomy_policy: {
    label: 'Política de autonomía',
    section: 'politica',
    group: 'Hasta dónde',
    help:
      'Acción por defecto, umbral de severidad, reglas en orden y guardas de los parches. ' +
      'El techo de esta sección limita hasta dónde puede llegar esa política.',
  },
  repo_profile: {
    label: 'Perfil del repositorio',
    section: 'parches',
    group: 'Perfil',
    engine: 'llm',
    help:
      'Imagen del CI, preparación, comprobaciones y documentos de contexto. Las órdenes corren en el sandbox. ' +
      'Si está publicado, manda sobre las comprobaciones sueltas.',
  },
  node_retry_max_interval_s: {
    label: 'Espera máxima entre intentos',
    section: 'reintentos',
    group: 'De un paso',
    bounds: { min: 0, max: 3600 },
    help: 'Segundos de espera, como mucho, entre dos reintentos de un paso.',
  },
  ...PARAMETER_FIELDS,
}

export function sectionSpec(id: SectionId): SectionSpec {
  return SECTIONS.find((section) => section.id === id) ?? SECTIONS[SECTIONS.length - 1]!
}

export function menuOf(section: SectionId): MenuId {
  return sectionSpec(section).menu
}

/** Secciones de una pestaña. Las vacías se ocultan, salvo las marcadas `always` y la abierta. */
export function sectionsForMenu(
  menu: MenuId,
  options: { counts: Partial<Record<SectionId, number>>; current: SectionId },
): readonly SectionSpec[] {
  return SECTIONS.filter((section) => {
    if (section.menu !== menu) return false
    if (section.always === true) return true
    return (options.counts[section.id] ?? 0) > 0 || section.id === options.current
  })
}

/** `document`: un dial cuyo valor es un objeto (040 D7). Se edita como YAML (IM16). */
export type ControlKind = 'bool' | 'number' | 'text' | 'enum' | 'tokens' | 'document'

export interface ParameterRow {
  name: string
  label: string
  help: string
  section: SectionId
  sectionTitle: string
  group?: string
  kind: ControlKind
  options?: readonly Choice[]
  tokens?: readonly Choice[]
  bounds?: Bounds
  canDisable: boolean
  integer: boolean
  engine?: 'llm' | 'claude'
  provider?: VcsProvider
  dynamic: boolean
  composite: boolean
}

const UNKNOWN_HELP =
  'Esta versión no explica este parámetro. Sigue en el formulario para poder publicarlo.'

/**
 * El servidor anterior publica el techo con `max_autonomy_override`. Es el mismo
 * dial que `max_autonomy`: misma sección, mismo selector y la misma explicación.
 * Si llegan los dos, se pinta solo el nombre nuevo.
 */
const SAME_DIAL: Readonly<Record<string, string>> = {
  max_autonomy_override: 'max_autonomy',
}

function parameterSpec(name: string): ParameterSpec | undefined {
  return PARAMETERS[name] ?? PARAMETERS[SAME_DIAL[name] ?? '']
}

export function rowsFrom(initial: Readonly<Record<string, unknown>>): ParameterRow[] {
  return Object.keys(initial)
    .filter((name) => {
      const canonical = SAME_DIAL[name]
      return canonical === undefined || !(canonical in initial)
    })
    .map((name) => {
      const spec = parameterSpec(name)
      const section = spec?.section ?? 'sin_clasificar'
      const initialValue = initial[name]
      const kind = controlKind(initialValue, spec)
      return {
        name,
        label: spec?.label ?? name,
        help: spec?.help ?? UNKNOWN_HELP,
        section,
        sectionTitle: sectionSpec(section).title,
        group: spec?.group,
        kind,
        options: spec?.options,
        tokens: spec?.tokens,
        bounds: spec?.bounds,
        canDisable: spec?.canDisable === true,
        integer: spec?.integer === true || (kind === 'number' && spec?.bounds === undefined),
        engine: spec?.engine,
        provider: spec?.provider,
        dynamic: spec?.dynamic === true,
        composite: spec?.composite === true,
      }
    })
}

/** El nombre antiguo viaja con el valor del dial nuevo, para no perderlo al publicar. */
export function withShadowedDials(
  initial: Readonly<Record<string, unknown>>,
  values: Readonly<Record<string, unknown>>,
): Record<string, unknown> {
  const next: Record<string, unknown> = { ...values }
  for (const [legacy, canonical] of Object.entries(SAME_DIAL)) {
    if (legacy in initial && !(legacy in next) && canonical in next) {
      next[legacy] = next[canonical]
    }
  }
  return next
}

function controlKind(initial: unknown, spec: ParameterSpec | undefined): ControlKind {
  if (initial !== null && typeof initial === 'object') return 'document'
  if (spec?.tokens !== undefined) return 'tokens'
  if (spec?.options !== undefined || spec?.dynamic === true) return 'enum'
  if (typeof initial === 'boolean') return 'bool'
  if (typeof initial === 'number') return 'number'
  return 'text'
}

/** El motor elegido en el borrador. Sin valor, se asume personas. */
export function selectedEngine(values: Readonly<Record<string, string | boolean>>): 'llm' | 'claude' {
  return values.review_engine === 'claude' ? 'claude' : 'llm'
}

export function belongsToEngine(row: ParameterRow, engine: 'llm' | 'claude'): boolean {
  return row.engine === undefined || row.engine === engine
}

/** Sin proveedor anunciado se enseñan los dos: esconder uno dejaría un formulario a medias. */
export function belongsToProvider(row: ParameterRow, provider: VcsProvider | null): boolean {
  return provider === null || row.provider === undefined || row.provider === provider
}
