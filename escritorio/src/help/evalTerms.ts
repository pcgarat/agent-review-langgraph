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
  compuertas: { label: 'Controles fallidos', term: 'resultado-controles-fallidos', color: 'warning' },
  invalida: { label: 'No medible', term: 'resultado-no-medible', color: 'error' },
  'no concluyente': { label: 'Sin diferencia clara', term: 'resultado-sin-diferencia-clara', color: 'default' },
  muestra: { label: 'Diagnóstico', term: 'resultado-diagnostico', color: 'processing' },
  '': { label: 'En curso', term: 'resultado-en-curso', color: 'default' },
}

/** El modo con el que se guardó la medición (`replay`, `live`, `muestra`). */
const RUN_MODE: Record<string, EvalTerm> = {
  replay: { label: 'Repetición', term: 'modo-repeticion' },
  live: { label: 'En vivo', term: 'modo-en-vivo' },
  muestra: { label: 'Reviews completas', term: 'lanzar-reviews-completas' },
}

/** Los cuatro botones del formulario «Medir». */
const FORM_MODE: Record<string, EvalTerm> = {
  report: { label: 'Repetición', term: 'modo-repeticion' },
  live: { label: 'En vivo', term: 'modo-en-vivo' },
  record: { label: 'Regrabar', term: 'modo-regrabar' },
  banco: { label: 'Comparativa', term: 'modo-comparativa' },
}

const ORIGIN: Record<string, EvalTerm> = {
  escritorio: { label: 'escritorio', term: 'origen' },
  cli: { label: 'consola', term: 'origen' },
}

const CONFIG: Record<string, EvalTerm> = {
  grafo: { label: 'Grafo de producción', term: 'configuracion-grafo' },
  completa: { label: 'Grabación completa', term: 'configuracion-completa' },
  fabrica: { label: 'De fábrica', term: 'configuracion-de-fabrica' },
  auto: { label: 'Por grupos', term: 'configuracion-por-grupos' },
  publicada: { label: 'Del despliegue', term: 'configuracion-del-despliegue' },
  /** Una comparativa guarda las dos que mide (`_banco()`). */
  banco: { label: 'De fábrica y Por grupos', term: 'modo-comparativa' },
}

/** Qué se mide, en el formulario «Medir» (088 AF39). `correctness` guarda sus celdas como `fabrica`. */
const FORM_CONFIG: Record<string, EvalTerm> = {
  grafo: { label: 'Grafo de producción', term: 'configuracion-grafo' },
  correctness: { label: 'Un revisor', term: 'configuracion-de-fabrica' },
}

const VERDICT: Record<string, EvalTerm> = {
  mejora: { label: 'Mejora', term: 'veredicto', color: 'success' },
  empeora: { label: 'Empeora', term: 'veredicto', color: 'error' },
  'no concluyente': { label: 'Sin diferencia clara', term: 'veredicto', color: 'default' },
  base: { label: 'Referencia', term: 'veredicto', color: 'blue' },
}

/** Los controles obligatorios que saltan en una fila (`gate_hits()`). */
const GATE: Record<string, EvalTerm> = {
  p0: { label: 'P0 no encontrado', term: 'control-p0-no-encontrado' },
  trampa: { label: 'Señuelo publicado', term: 'control-senuelo-publicado' },
  lote: { label: 'Parte sin revisar', term: 'control-parte-sin-revisar' },
  invalida: { label: 'No medible', term: 'control-no-medible' },
}

/** Por qué se perdió (o se encontró) cada anotación (`attribute()`). */
const CAUSE: Record<string, EvalTerm> = {
  acierto: { label: 'Encontrado', term: 'motivo-encontrado' },
  trampa: { label: 'Señuelo publicado', term: 'motivo-senuelo-publicado' },
  invisible: { label: 'Fuera de su vista', term: 'motivo-fuera-de-su-vista' },
  lote: { label: 'Fichero sin revisar', term: 'motivo-fichero-sin-revisar' },
  puerta: { label: 'No entró en la review', term: 'motivo-no-entro' },
  roster: { label: 'No lo eligió el orquestador', term: 'motivo-no-elegido' },
  ancla: { label: 'Mal situado', term: 'motivo-mal-situado' },
  revisor: { label: 'No lo vio', term: 'motivo-no-lo-vio' },
  // 088 AF9: el grafo lo encontró y un nodo de después lo perdió.
  verificador: { label: 'Lo refutó el verificador', term: 'motivo-refutado' },
  politica: { label: 'Lo filtró la política', term: 'motivo-filtrado-por-la-politica' },
  cupo: { label: 'No entró en el cupo', term: 'motivo-fuera-del-cupo' },
}

/** Si un rol tiene anotaciones bastantes para leer su número (088 AF8). */
const SAMPLE: Record<string, EvalTerm> = {
  'sin etiquetas': { label: 'Sin anotaciones', term: 'muestra-por-rol', color: 'default' },
  insuficiente: { label: 'Muestra insuficiente', term: 'muestra-por-rol', color: 'warning' },
  ok: { label: 'Suficiente', term: 'muestra-por-rol', color: 'success' },
}

/** Los tres puntos de medida del informe (088 AF7). */
const MOMENT: Record<string, EvalTerm> = {
  merged: { label: 'Lo encontrado', term: 'punto-de-medida' },
  policy: { label: 'Tras la política', term: 'punto-de-medida' },
  published: { label: 'Lo publicado', term: 'punto-de-medida' },
}

/** La dificultad de una anotación, que sale en el detalle de «Fuera de su vista». */
const DIFFICULTY: Record<string, EvalTerm> = {
  obvio: { label: 'obvio', term: 'dificultad' },
  local: { label: 'mismo fichero', term: 'dificultad' },
  cruce: { label: 'otro fichero del cambio', term: 'dificultad' },
  sutil: { label: 'sutil', term: 'dificultad' },
  ajeno: { label: 'fuera del cambio', term: 'dificultad' },
}

/** El estado de una medición en marcha (`EvalJob`). */
const JOB_STATE: Record<string, EvalTerm> = {
  'en cola': { label: 'En cola', term: 'medicion-en-marcha' },
  corriendo: { label: 'En marcha', term: 'medicion-en-marcha' },
  hecho: { label: 'Terminada', term: 'medicion-en-marcha' },
  fallido: { label: 'Fallida', term: 'medicion-en-marcha' },
}

export const conclusionOf = (code: string): EvalTerm =>
  CONCLUSION[code] ?? { label: code, term: 'resultado', color: 'default' }
export const runModeOf = (code: string): EvalTerm => RUN_MODE[code] ?? { label: code, term: 'modo' }
export const formModeOf = (code: string): EvalTerm => FORM_MODE[code] ?? { label: code, term: 'modo' }
export const originOf = (code: string): EvalTerm => ORIGIN[code] ?? { label: code, term: 'origen' }
export const configOf = (code: string): EvalTerm => CONFIG[code] ?? { label: code, term: 'configuracion' }
export const formConfigOf = (code: string): EvalTerm =>
  FORM_CONFIG[code] ?? { label: code, term: 'configuracion' }
export const verdictOf = (code: string): EvalTerm =>
  VERDICT[code] ?? { label: code, term: 'veredicto', color: 'default' }
export const gateOf = (code: string): EvalTerm => GATE[code] ?? { label: code, term: 'control-obligatorio' }
export const causeOf = (code: string): EvalTerm => CAUSE[code] ?? { label: code, term: 'motivo' }
export const difficultyOf = (code: string): EvalTerm => DIFFICULTY[code] ?? { label: code, term: 'dificultad' }
export const sampleOf = (code: string): EvalTerm => SAMPLE[code] ?? { label: code, term: 'muestra-por-rol' }
export const momentOf = (code: string): EvalTerm => MOMENT[code] ?? { label: code, term: 'punto-de-medida' }
export const MOMENTS = ['merged', 'policy', 'published'] as const
export const jobStateOf = (code: string): EvalTerm =>
  JOB_STATE[code] ?? { label: code, term: 'medicion-en-marcha' }

/** Los códigos que una pantalla nunca debe enseñar en crudo (086 EC10). */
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
  'trampa',
  'lote',
  'acierto',
  'invisible',
  'puerta',
  'roster',
  'ancla',
  'revisor',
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
