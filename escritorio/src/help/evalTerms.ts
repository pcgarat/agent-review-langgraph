/**
 * Código que guarda una medición → nombre que se enseña y término del glosario
 * (086 D1). Los códigos (`compuertas`, `trampa`, `replay`…) no cambian en la
 * base, la API ni la consola: solo esta tabla decide cómo se leen. Un código que
 * no está aquí sale tal cual, con el término general de su familia.
 * `tests/test_help_content.py` comprueba que cada término existe en el glosario.
 */

export interface EvalTerm {
  label: string
  term: string
  /** Color de la etiqueta de antd, para resultados y veredictos. */
  color?: string
}

const CONCLUSION: Record<string, EvalTerm> = {
  base: { label: 'Aprobada', term: 'resultado-aprobada', color: 'success' },
  mejora: { label: 'Mejora', term: 'resultado-mejora', color: 'success' },
  empeora: { label: 'Empeora', term: 'resultado-empeora', color: 'error' },
  compuertas: { label: 'Con errores graves', term: 'resultado-con-errores-graves', color: 'warning' },
  invalida: { label: 'No se pudo medir', term: 'resultado-no-se-pudo-medir', color: 'error' },
  'no concluyente': { label: 'Sin diferencia clara', term: 'resultado-sin-diferencia-clara', color: 'default' },
  muestra: { label: 'Solo diagnóstico', term: 'resultado-solo-diagnostico', color: 'processing' },
  '': { label: 'En curso', term: 'resultado-en-curso', color: 'default' },
}

/** El modo con el que se guardó la medición (`replay`, `live`, `muestra`). */
const RUN_MODE: Record<string, EvalTerm> = {
  replay: { label: 'Con grabación', term: 'con-grabacion' },
  live: { label: 'Con el modelo real', term: 'con-el-modelo-real' },
  muestra: { label: 'Reviews completas', term: 'reviews-completas' },
}

/** Los cuatro botones del formulario «Medir». */
const FORM_MODE: Record<string, EvalTerm> = {
  report: { label: 'Con grabación', term: 'con-grabacion' },
  live: { label: 'Con el modelo real', term: 'con-el-modelo-real' },
  record: { label: 'Grabar de nuevo', term: 'grabar-de-nuevo' },
  banco: { label: 'Entero o por grupos', term: 'entero-o-por-grupos' },
}

const ORIGIN: Record<string, EvalTerm> = {
  escritorio: { label: 'desde el escritorio', term: 'origen-escritorio' },
  cli: { label: 'desde la consola', term: 'origen-consola' },
}

const CONFIG: Record<string, EvalTerm> = {
  grafo: { label: 'Grafo entero', term: 'grafo-entero' },
  completa: { label: 'Grabación completa', term: 'grabacion-completa' },
  fabrica: { label: 'Un solo revisor', term: 'un-solo-revisor' },
  auto: { label: 'Un revisor, por grupos', term: 'un-revisor-por-grupos' },
  publicada: { label: 'Configuración en uso', term: 'configuracion-en-uso' },
  /** Una comparación guarda las dos que mide (`_banco()`). */
  banco: { label: 'Un revisor: entero y por grupos', term: 'entero-o-por-grupos' },
}

/** Qué se mide, en el formulario «Medir» (088 AF39). `correctness` guarda sus celdas como `fabrica`. */
const FORM_CONFIG: Record<string, EvalTerm> = {
  grafo: { label: 'Grafo entero', term: 'grafo-entero' },
  correctness: { label: 'Un solo revisor', term: 'un-solo-revisor' },
}

const VERDICT: Record<string, EvalTerm> = {
  mejora: { label: 'Mejora', term: 'veredicto-mejora', color: 'success' },
  empeora: { label: 'Empeora', term: 'veredicto-empeora', color: 'error' },
  'no concluyente': { label: 'Sin diferencia clara', term: 'veredicto-sin-diferencia-clara', color: 'default' },
  base: { label: 'Referencia', term: 'veredicto-referencia', color: 'blue' },
}

/** Los errores graves de una fila (`gate_hits()`). */
const GATE: Record<string, EvalTerm> = {
  p0: { label: 'Fallo P0 sin encontrar', term: 'error-p0-sin-encontrar' },
  trampa: { label: 'Falsa alarma grave', term: 'error-falsa-alarma-grave' },
  lote: { label: 'Parte sin revisar', term: 'error-parte-sin-revisar' },
  invalida: { label: 'No se pudo medir', term: 'caso-no-se-pudo-medir' },
}

/** Qué pasó con cada fallo o trampa del caso (`attribute()`). */
const CAUSE: Record<string, EvalTerm> = {
  acierto: { label: 'Encontrado', term: 'motivo-encontrado' },
  trampa: { label: 'Cayó en la trampa', term: 'motivo-cayo-en-la-trampa' },
  invisible: { label: 'No podía verlo', term: 'motivo-no-podia-verlo' },
  lote: { label: 'Fichero sin revisar', term: 'motivo-fichero-sin-revisar' },
  puerta: { label: 'Su revisor no participó', term: 'motivo-su-revisor-no-participo' },
  roster: { label: 'No se llamó a su revisor', term: 'motivo-no-se-llamo-a-su-revisor' },
  ancla: { label: 'Señaló otro sitio', term: 'motivo-senalo-otro-sitio' },
  revisor: { label: 'No lo vio', term: 'motivo-no-lo-vio' },
  // 088 AF9: el grafo lo encontró y un nodo de después lo perdió.
  verificador: { label: 'Lo descartó el verificador', term: 'motivo-lo-descarto-el-verificador' },
  politica: { label: 'Lo descartó la política', term: 'motivo-lo-descarto-la-politica' },
  cupo: { label: 'No cupo en lo publicado', term: 'motivo-no-cupo' },
}

/** Si hay fallos bastantes para fiarse del porcentaje de un revisor (088 AF8). */
const SAMPLE: Record<string, EvalTerm> = {
  'sin etiquetas': { label: 'Sin datos', term: 'fiabilidad-sin-datos', color: 'default' },
  insuficiente: { label: 'Pocos datos', term: 'fiabilidad-pocos-datos', color: 'warning' },
  ok: { label: 'Datos suficientes', term: 'fiabilidad-datos-suficientes', color: 'success' },
}

/** Los tres momentos en que se cuenta (088 AF7). */
const MOMENT: Record<string, EvalTerm> = {
  merged: { label: 'Antes de filtrar', term: 'momento-antes-de-filtrar' },
  policy: { label: 'Tras la política', term: 'momento-tras-la-politica' },
  published: { label: 'Publicado', term: 'momento-publicado' },
}

/** Qué hacía falta para ver un fallo: sale en el detalle de «No podía verlo». */
const DIFFICULTY: Record<string, EvalTerm> = {
  obvio: { label: 'se ve en las líneas que cambian', term: 'motivo' },
  local: { label: 'había que leer el resto del fichero', term: 'motivo' },
  cruce: { label: 'había que leer otro fichero del cambio', term: 'motivo' },
  sutil: { label: 'la línea parece correcta', term: 'motivo' },
  ajeno: { label: 'había que leer un fichero que el cambio no toca', term: 'motivo' },
}

/** El estado de una medición en marcha (`EvalJob`). */
const JOB_STATE: Record<string, EvalTerm> = {
  'en cola': { label: 'En cola', term: 'medicion-en-cola' },
  corriendo: { label: 'En marcha', term: 'medicion-en-marcha' },
  hecho: { label: 'Terminada', term: 'medicion-terminada' },
  fallido: { label: 'Fallida', term: 'medicion-fallida' },
}

/** El estado de una sesión del analista (090 AN11). */
const SESSION_STATE: Record<string, EvalTerm> = {
  'en cola': { label: 'En cola', term: 'sesion-en-cola', color: 'default' },
  preparando: { label: 'Preparando', term: 'sesion-preparando', color: 'processing' },
  trabajando: { label: 'Trabajando', term: 'sesion-trabajando', color: 'processing' },
  comprobando: { label: 'Comprobando', term: 'sesion-comprobando', color: 'processing' },
  juzgando: { label: 'Lo mide el juez', term: 'sesion-juzgando', color: 'processing' },
  publicando: { label: 'Abriendo el PR', term: 'sesion-abriendo-el-pr', color: 'processing' },
  hecha: { label: 'PR abierto', term: 'sesion-pr-abierto', color: 'success' },
  'sin mejora': { label: 'Sin mejora', term: 'sesion-sin-mejora', color: 'default' },
  fallida: { label: 'Fallida', term: 'sesion-fallida', color: 'error' },
  cancelada: { label: 'Cancelada', term: 'sesion-cancelada', color: 'warning' },
}

/** Lo que dice el juez de la propuesta del analista (090 AN15). */
const JUDGE_VERDICT: Record<string, EvalTerm> = {
  mejora: { label: 'Mejora', term: 'veredicto-mejora', color: 'success' },
  empeora: { label: 'Empeora', term: 'veredicto-empeora', color: 'error' },
  'no concluyente': { label: 'Sin diferencia clara', term: 'veredicto-sin-diferencia-clara', color: 'default' },
  'muestra insuficiente': { label: 'Faltan casos', term: 'juez-faltan-casos', color: 'warning' },
  invalida: { label: 'No se pudo medir', term: 'juez-no-se-pudo-medir', color: 'error' },
  'no juzgada': { label: 'Sin juzgar', term: 'juez-sin-juzgar', color: 'warning' },
}

/** Las tres cifras del juez, con la clave que usa la API. Cuentan lo que se publicaría. */
export const JUDGE_METRICS = [
  { key: 'recall', label: 'Encontrados', term: 'juez-encontrados' },
  { key: 'precision', label: 'Precisión', term: 'juez-precision' },
  { key: 'trampas', label: 'Trampas', term: 'juez-trampas' },
] as const

/** Los dos grupos de casos que mide. */
export const JUDGE_GROUPS = [
  { key: 'seen', label: 'Casos vistos', term: 'casos-vistos' },
  { key: 'held', label: 'Casos apartados', term: 'casos-apartados' },
] as const

/** En qué estado está una grabación oficial frente a su caso. */
export const RECORDING_STATE = {
  valid: { label: '', term: 'grabacion-valida', color: 'success' },
  expired: { label: 'caducada', term: 'grabacion-caducada', color: 'warning' },
  unreadable: { label: 'ilegible', term: 'grabacion-ilegible', color: 'error' },
} as const satisfies Record<string, EvalTerm>

export const conclusionOf = (code: string): EvalTerm =>
  CONCLUSION[code] ?? { label: code, term: 'resultado', color: 'default' }
export const runModeOf = (code: string): EvalTerm => RUN_MODE[code] ?? { label: code, term: 'forma-de-medir' }
export const formModeOf = (code: string): EvalTerm => FORM_MODE[code] ?? { label: code, term: 'forma-de-medir' }
export const originOf = (code: string): EvalTerm => ORIGIN[code] ?? { label: code, term: 'forma-de-medir' }
export const configOf = (code: string): EvalTerm => CONFIG[code] ?? { label: code, term: 'que-se-midio' }
export const formConfigOf = (code: string): EvalTerm =>
  FORM_CONFIG[code] ?? { label: code, term: 'que-se-midio' }
export const verdictOf = (code: string): EvalTerm =>
  VERDICT[code] ?? { label: code, term: 'veredicto', color: 'default' }
export const gateOf = (code: string): EvalTerm => GATE[code] ?? { label: code, term: 'error-grave' }
export const causeOf = (code: string): EvalTerm => CAUSE[code] ?? { label: code, term: 'motivo' }
export const difficultyOf = (code: string): EvalTerm => DIFFICULTY[code] ?? { label: code, term: 'motivo' }
export const sampleOf = (code: string): EvalTerm => SAMPLE[code] ?? { label: code, term: 'fiabilidad' }
export const momentOf = (code: string): EvalTerm => MOMENT[code] ?? { label: code, term: 'por-revisor' }
export const MOMENTS = ['merged', 'policy', 'published'] as const
export const jobStateOf = (code: string): EvalTerm =>
  JOB_STATE[code] ?? { label: code, term: 'medicion-en-marcha' }
export const judgeVerdictOf = (code: string): EvalTerm =>
  JUDGE_VERDICT[code] ?? { label: code, term: 'juez', color: 'default' }
export const sessionStateOf = (code: string): EvalTerm =>
  SESSION_STATE[code] ?? { label: code, term: 'sesion-del-analista', color: 'default' }

/**
 * Los códigos que una pantalla nunca debe enseñar en crudo (086 EC10). `revisor` y
 * `trampa` no están: son también las palabras que se leen («Un solo revisor»,
 * «Cayó en la trampa»).
 */
export const RAW_CODES: readonly string[] = [
  'base',
  'compuertas',
  'invalida',
  'muestra',
  'abierta',
  'no concluyente',
  'replay',
  'live',
  'grafo',
  'completa',
  'fabrica',
  'auto',
  'publicada',
  'banco',
  'lote',
  'acierto',
  'invisible',
  'puerta',
  'roster',
  'ancla',
  'politica',
  'merged',
  'policy',
  'published',
  'verifier',
  'orchestrator',
  'cli',
  'corriendo',
  'hecho',
]
