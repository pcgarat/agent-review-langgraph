/**
 * Catálogo de diales del panel (027), espejo de `panel_config.catalog()`.
 *
 * `GET /api/config` trae valores, candado y revisión, pero **ni la sección ni la
 * ayuda**: las dos viven en el metadato `Dial` de `Settings`, que solo conoce
 * Python. Hasta que la API las publique, esta copia es lo que permite agrupar y
 * explicar cada control como hacía la página HTML.
 *
 * Un dial que el servidor añada y aquí falte no desaparece de la pantalla: se
 * pinta en «Otros» y sin ayuda. Ocultarlo dejaría el formulario incompleto y el
 * guardado respondería `400`.
 */

/** Orden de las secciones, el mismo de `SECTIONS` en `panel_config.py`. */
export const SECTIONS = [
  'Motor',
  'Nodos',
  'Claude',
  'Presupuesto y lotes',
  'Verificador',
  'Bucle de lectura',
  'Política',
  'Operación',
] as const

/** Cajón para un dial que esta versión del panel no conoce. */
export const OTHER_SECTION = 'Otros'

export interface DialBounds {
  min: number
  max: number
  /** `1` en un entero; `'any'` cuando el dial admite decimales. */
  step: number | 'any'
}

export interface DialSpec {
  section: string
  help: string
  /** Valores de un `Literal` del servidor. Sin esto, el dial es texto libre. */
  options?: readonly string[]
  /** Cotas de `_RANGES` en `panel_config.py`. */
  bounds?: DialBounds
  /** `0` apaga el dial. El número solo se edita mientras el interruptor está activo. */
  canDisable?: boolean
  /**
   * Las opciones las da el anuncio del worker (`engines`), no el catálogo: el
   * control es un select aunque el inicial sea un texto vacío (036).
   */
  dynamic?: boolean
  /** Motor al que pertenece el dial: solo se ve con ese motor elegido. */
  engine?: 'llm' | 'claude'
}

const LLM_MODEL_HELP =
  ' Vacío: el modelo de config/models.yaml. off: el rol no corre. Con el motor claude no se usa.'

export const DIALS: Readonly<Record<string, DialSpec>> = {
  review_engine: {
    section: 'Motor',
    help:
      'Grafo con el que corren las reviews siguientes. llm: las personas del grafo, con ' +
      'los modelos de abajo. claude: la skill en claude-runner. Una review en curso o en ' +
      'pausa sigue con el suyo.',
    options: ['llm', 'claude'],
    dynamic: true,
  },
  claude_model: {
    section: 'Motor',
    help:
      'Modelo del CLI (motor claude). claude: Anthropic, con la sesión de /claude. El ' +
      'resto: un modelo del clúster a través del gateway.',
    options: ['claude', 'deepseek-v4-flash', 'glm5.3-flash'],
    dynamic: true,
    engine: 'claude',
  },
  llm_model_correctness: {
    section: 'Motor',
    help: 'Modelo de la persona correctness.' + LLM_MODEL_HELP,
    dynamic: true,
    engine: 'llm',
  },
  llm_model_security: {
    section: 'Motor',
    help: 'Modelo de la persona security.' + LLM_MODEL_HELP,
    dynamic: true,
    engine: 'llm',
  },
  llm_model_arch: {
    section: 'Motor',
    help: 'Modelo de la persona arch.' + LLM_MODEL_HELP,
    dynamic: true,
    engine: 'llm',
  },
  llm_model_project_standards: {
    section: 'Motor',
    help: 'Modelo de la persona project_standards.' + LLM_MODEL_HELP,
    dynamic: true,
    engine: 'llm',
  },
  llm_model_testing: {
    section: 'Motor',
    help: 'Modelo de la persona testing.' + LLM_MODEL_HELP,
    dynamic: true,
    engine: 'llm',
  },
  llm_model_maintainability: {
    section: 'Motor',
    help: 'Modelo de la persona maintainability.' + LLM_MODEL_HELP,
    dynamic: true,
    engine: 'llm',
  },
  llm_model_performance: {
    section: 'Motor',
    help: 'Modelo de la persona performance.' + LLM_MODEL_HELP,
    dynamic: true,
    engine: 'llm',
  },
  llm_model_api_contract: {
    section: 'Motor',
    help: 'Modelo de la persona api_contract.' + LLM_MODEL_HELP,
    dynamic: true,
    engine: 'llm',
  },
  llm_model_data_migration: {
    section: 'Motor',
    help: 'Modelo de la persona data_migration.' + LLM_MODEL_HELP,
    dynamic: true,
    engine: 'llm',
  },
  llm_model_reliability: {
    section: 'Motor',
    help: 'Modelo de la persona reliability.' + LLM_MODEL_HELP,
    dynamic: true,
    engine: 'llm',
  },
  llm_model_adversarial: {
    section: 'Motor',
    help: 'Modelo de la persona adversarial.' + LLM_MODEL_HELP,
    dynamic: true,
    engine: 'llm',
  },
  llm_model_previous_comments: {
    section: 'Motor',
    help: 'Modelo de la persona previous_comments.' + LLM_MODEL_HELP,
    dynamic: true,
    engine: 'llm',
  },
  llm_model_julik_frontend_races: {
    section: 'Motor',
    help: 'Modelo de la persona julik_frontend_races.' + LLM_MODEL_HELP,
    dynamic: true,
    engine: 'llm',
  },
  llm_model_swift_ios: {
    section: 'Motor',
    help: 'Modelo de la persona swift_ios.' + LLM_MODEL_HELP,
    dynamic: true,
    engine: 'llm',
  },
  llm_model_agent_native: {
    section: 'Motor',
    help: 'Modelo de la persona agent_native.' + LLM_MODEL_HELP,
    dynamic: true,
    engine: 'llm',
  },
  llm_model_learnings: {
    section: 'Motor',
    help: 'Modelo de la persona learnings.' + LLM_MODEL_HELP,
    dynamic: true,
    engine: 'llm',
  },
  llm_model_deployment_verification: {
    section: 'Motor',
    help: 'Modelo de la persona deployment_verification.' + LLM_MODEL_HELP,
    dynamic: true,
    engine: 'llm',
  },
  llm_model_verifier: {
    section: 'Motor',
    help: 'Modelo del verificador. No puede ser el de una persona encendida.' + LLM_MODEL_HELP,
    dynamic: true,
    engine: 'llm',
  },
  llm_model_fixer: {
    section: 'Motor',
    help: 'Modelo del fixer, que propone el parche.' + LLM_MODEL_HELP,
    dynamic: true,
    engine: 'llm',
  },
  claude_timeout_s: {
    section: 'Claude',
    help:
      'Segundos de pared del CLI y del checkout. Entre 1 y 21600. Es el límite que ' +
      'siempre está, con Anthropic y con el clúster. Si se agota, el job se parkea ' +
      '(ceiling) y no se reintenta.',
    bounds: { min: 1, max: 21600, step: 'any' },
  },
  claude_max_turns: {
    section: 'Claude',
    help:
      'Turnos del CLI (--max-turns). Apagado, no hay tope de turnos y solo corta el ' +
      'tiempo. Encendido, entre 1 y 2000; si se agotan, el job se parkea (ceiling) y ' +
      'no se reintenta.',
    bounds: { min: 0, max: 2000, step: 1 },
    canDisable: true,
  },
  max_autonomy: {
    section: 'Política',
    help:
      'Techo global de autonomía: report (solo informa), fix_with_approval (propone el ' +
      'arreglo y espera aprobación) o fix_auto (aplica el arreglo).',
    options: ['report', 'fix_with_approval', 'fix_auto'],
  },
  scope_ignore: {
    section: 'Política',
    help:
      'Patrones extra, separados por comas, de ficheros que el alcance ignora además ' +
      'de lockfiles, generados y vendor.',
  },
  llm_max_findings: {
    section: 'Presupuesto y lotes',
    help: 'Tope de hallazgos que una persona LLM puede emitir en la review.',
  },
  llm_budget_tokens_per_pr: {
    section: 'Presupuesto y lotes',
    help:
      'Tope de tokens de esa review, compartido por personas, fixer y verificador. ' +
      'Al llegar, lo que falte queda budget_exhausted.',
  },
  llm_batch_max_chars: {
    section: 'Presupuesto y lotes',
    help:
      'Tamaño de un lote, en caracteres de diff. Un fichero que no cabe se trocea por hunks.',
  },
  llm_batch_retries: {
    section: 'Presupuesto y lotes',
    help:
      'Reintentos de un lote si el proveedor corta, cierra vacío o cierra sin JSON. ' +
      'Agotados, el lote sale failed y la review sigue.',
  },
  llm_context_max_chars: {
    section: 'Presupuesto y lotes',
    help:
      'Tope del bloque de contexto (fichero completo y documentos del perfil) por lote. ' +
      'El diff no se recorta.',
  },
  llm_context_safety_margin: {
    section: 'Presupuesto y lotes',
    help:
      'Margen sobre la estimación de tokens al comprobar si el prompt cabe en la ' +
      'ventana del modelo. 0 compara el estimado crudo.',
    bounds: { min: 0, max: 1, step: 'any' },
  },
  verifier_max_findings: {
    section: 'Verificador',
    help:
      'Cuántos hallazgos de la review pasa el verificador, los más graves primero. ' +
      'El resto queda unverified.',
  },
  verifier_max_tool_calls: {
    section: 'Verificador',
    help: 'Llamadas a herramientas del verificador por hallazgo.',
  },
  verifier_max_context_bytes: {
    section: 'Verificador',
    help: 'Bytes de contexto que el verificador puede pedir por hallazgo.',
  },
  verifier_require_verified_for: {
    section: 'Verificador',
    help:
      'Severidades que exigen veredicto positivo. Si autonomy.yaml declara ' +
      'severity_gate.require_verified_for, manda el YAML.',
  },
  review_tools_roles: {
    section: 'Bucle de lectura',
    help:
      'Roles LLM que pueden leer y hacer grep mientras revisan. Vacío: una llamada ' +
      'por lote, sin herramientas.',
  },
  review_tools_max_turns: {
    section: 'Bucle de lectura',
    help: 'Turnos con herramientas por lote, sin contar el turno final forzado.',
  },
  review_tools_max_calls: {
    section: 'Bucle de lectura',
    help: 'Peticiones de herramientas por lote.',
  },
  review_tools_max_bytes: {
    section: 'Bucle de lectura',
    help: 'Bytes servidos por lote.',
  },
  review_tools_grep_mode: {
    section: 'Bucle de lectura',
    help:
      'Modo por defecto de grep: literal o regex. Un regex pedido explícito se atiende ' +
      'igual con el default literal.',
    options: ['literal', 'regex'],
  },
  review_tools_read_outline: {
    section: 'Bucle de lectura',
    help:
      'Permite mode=outline en read_file. Apagado, ese modo se sirve como full y se avisa.',
  },
  review_tools_read_state: {
    section: 'Bucle de lectura',
    help: 'Incluye en el prompt el bloque de lecturas ya hechas en la review.',
  },
  review_tools_truncation_notice: {
    section: 'Bucle de lectura',
    help: 'Al cortar un fichero, el aviso incluye el tamaño real.',
  },
  review_tools_strict_calls: {
    section: 'Bucle de lectura',
    help: 'Una petición no atendida es un error. Apagado, se descarta con un aviso.',
  },
  review_tools_calls_per_turn: {
    section: 'Bucle de lectura',
    help: 'Peticiones atendidas en un mismo turno.',
  },
  review_tools_precache_context: {
    section: 'Bucle de lectura',
    help: 'Precarga el contexto L1 en el bucle. Apagado, el modelo tiene que leerlo y gasta turnos.',
  },
  review_tools_io_cache: {
    section: 'Bucle de lectura',
    help: 'Reutiliza lecturas de la misma review. Ahorra lectura del repo, no tokens del prompt.',
  },
  review_tools_notebook_chars: {
    section: 'Bucle de lectura',
    help:
      'Caracteres del cuaderno de lotes ya cerrados. 0 no lo añade. ' +
      'Lo reciben todas las personas, tengan herramientas o no.',
  },
  review_tools_diff_page_chars: {
    section: 'Bucle de lectura',
    help:
      'Caracteres de una página de read_diff. Un hunk que no cabe se corta y la línea incompleta no se sirve.',
  },
  review_tools_diff_pages_per_batch: {
    section: 'Bucle de lectura',
    help: 'Páginas de read_diff que un lote puede servir. 0 no anuncia la herramienta.',
  },
  review_tools_diff_pages_per_review: {
    section: 'Bucle de lectura',
    help: 'Páginas de read_diff que una persona puede servir en toda la revisión.',
  },
  models_registry: {
    section: 'Motor',
    help:
      'Registro de modelos: proveedores y modelos, con sus capacidades. El modelo de cada rol es el dial de Nodos. ' +
      'La clave de un proveedor es una referencia ${VAR} a un secreto del entorno, nunca la clave.',
  },
  node_prompts: {
    section: 'Nodos',
    help:
      'Documento de persona de cada rol, más el sistema y el prompt que el código sigue ' +
      'enviando. El diff, el hallazgo, el fichero y el protocolo de herramientas los añade el código.',
  },
  autonomy_policy: {
    section: 'Política',
    help:
      'Reglas de la política: acción por defecto, gate de severidad, reglas en orden (gana la ' +
      'primera que casa) y guardas de los fixes.',
  },
  teams_enabled: {
    section: 'Operación',
    help:
      'Avisos y decisiones por el canal de Teams. Se aplica al siguiente job. Solo se puede ' +
      'encender si el despliegue tiene los secretos del bot.',
  },
  sandbox_enabled: {
    section: 'Operación',
    help:
      'Verificar los parches en el sandbox-runner. Apagado, un fix queda NOT_VERIFIABLE. Un fix ' +
      'en vuelo termina; se aplica al siguiente job. Solo se puede encender si el despliegue tiene ' +
      'los secretos del sandbox.',
  },
  fix_delivery: {
    section: 'Operación',
    help:
      'Cómo se entrega un parche verificado. diff: bloque de diff. suggestion: sugerencia ' +
      'aplicable, si el VCS la pinta.',
    options: ['diff', 'suggestion'],
  },
  max_fix_lines: {
    section: 'Operación',
    help: 'Líneas que puede tocar como mucho un parche que propone el fixer.',
    bounds: { min: 1, max: 10000, step: 1 },
  },
  fixer_window_lines: {
    section: 'Operación',
    help:
      'Líneas del fichero, numeradas, que recibe el fixer alrededor del hallazgo. Un rango fuera ' +
      'de esa ventana no se propone.',
    bounds: { min: 1, max: 10000, step: 1 },
  },
  repo_profile: {
    section: 'Operación',
    help:
      'Perfil del repo: imagen del CI, preparación, checks, orden de verificación, alcance y ' +
      'documentos de contexto. Sus órdenes corren en el sandbox.',
  },
  decision_ttl_s: {
    section: 'Operación',
    help:
      'Segundos que una review espera una decisión humana. Pasados, se publica sin decisión. ' +
      'Cuenta para las pausas que empiezan después de guardar.',
    bounds: { min: 60, max: 31536000, step: 'any' },
  },
  max_fix_attempts_job: {
    section: 'Operación',
    help:
      'Intentos de verificar una tanda de fixes ante un fallo transitorio del sandbox antes de ' +
      'mandarla a su DLQ.',
    bounds: { min: 1, max: 100, step: 1 },
  },
  checkpoint_retention_days: {
    section: 'Operación',
    help: 'Días que se guardan el hilo y el histórico de una review terminada. Un hilo en pausa no se poda nunca.',
    bounds: { min: 1, max: 3650, step: 'any' },
  },
  max_review_attempts: {
    section: 'Operación',
    help: 'Intentos de una review ante un fallo transitorio (VCS, Teams) antes de mandarla a la DLQ.',
    bounds: { min: 1, max: 100, step: 1 },
  },
  node_retry_max_attempts: {
    section: 'Operación',
    help: 'Intentos de un paso del grafo ante un fallo transitorio, sin sacar el job de la cola. 1 no reintenta.',
    bounds: { min: 1, max: 20, step: 1 },
  },
  node_retry_initial_interval_s: {
    section: 'Operación',
    help: 'Segundos de espera antes del primer reintento de un paso.',
    bounds: { min: 0, max: 600, step: 'any' },
  },
  node_retry_backoff_factor: {
    section: 'Operación',
    help: 'Factor por el que crece la espera entre reintentos de un paso.',
    bounds: { min: 1, max: 10, step: 'any' },
  },
  node_retry_max_interval_s: {
    section: 'Operación',
    help: 'Espera máxima, en segundos, entre reintentos de un paso.',
    bounds: { min: 0, max: 3600, step: 'any' },
  },
  llm_reviewer_enabled: {
    section: 'Operación',
    help:
      'Personas LLM, verificador y fixer del motor llm. Apagado, solo corren las personas ' +
      'deterministas. Se aplica a las reviews nuevas. Solo se puede encender si el despliegue ' +
      'tiene los secretos de los modelos.',
  },
}

/**
 * Tipo de control, sacado del **valor inicial** y no del nombre.
 *
 * Es la misma regla que `_dial_control` en `ui.py`: un `bool` es un interruptor,
 * un número es una caja numérica y lo demás es texto. La excepción son los
 * `Literal`, que no se distinguen de un texto por su valor y necesitan su lista
 * de opciones: esos salen del catálogo.
 */
export type DialKind = 'bool' | 'number' | 'enum' | 'text' | 'document'

export function dialKind(name: string, initial: unknown): DialKind {
  const spec = DIALS[name]
  // Un dial documento (040 D7): se muestra en solo lectura y se publica tal cual.
  if (initial !== null && typeof initial === 'object') return 'document'
  if (spec?.options !== undefined || spec?.dynamic === true) return 'enum'
  if (typeof initial === 'boolean') return 'bool'
  if (typeof initial === 'number') return 'number'
  return 'text'
}

export function dialSpec(name: string): DialSpec | undefined {
  return DIALS[name]
}

export function dialSection(name: string): string {
  return DIALS[name]?.section ?? OTHER_SECTION
}

export interface DialGroup {
  section: string
  names: string[]
}

/**
 * Agrupa los diales que el servidor publicó, en el orden de `SECTIONS`.
 *
 * Se recorre `initial`, no el catálogo: si el despliegue añade un dial, la
 * pantalla lo enseña aunque esta versión no sepa explicarlo. Una sección vacía no
 * se pinta.
 */
export function groupDials(initial: Readonly<Record<string, unknown>>): DialGroup[] {
  const groups = new Map<string, string[]>()
  for (const section of [...SECTIONS, OTHER_SECTION]) groups.set(section, [])

  for (const name of Object.keys(initial)) {
    const section = dialSection(name)
    const names = groups.get(section)
    if (names === undefined) {
      groups.set(section, [name])
    } else {
      names.push(name)
    }
  }

  return [...groups.entries()]
    .filter(([, names]) => names.length > 0)
    .map(([section, names]) => ({ section, names }))
}
