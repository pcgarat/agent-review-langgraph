/**
 * Valor que enseña una pantalla de Evaluaciones → id de su término en el
 * glosario (084). Un valor que no está aquí cae en el término general.
 * `tests/test_help_content.py` comprueba que cada id existe en el glosario.
 */

const CONCLUSION: Record<string, string> = {
  base: 'conclusion-base',
  mejora: 'conclusion-mejora',
  empeora: 'conclusion-empeora',
  compuertas: 'conclusion-compuertas',
  invalida: 'conclusion-invalida',
  'no concluyente': 'conclusion-no-concluyente',
  muestra: 'conclusion-muestra',
  '': 'conclusion-abierta',
}

const RUN_MODE: Record<string, string> = {
  replay: 'modo-replay',
  live: 'modo-live',
  muestra: 'conclusion-muestra',
}

const FORM_MODE: Record<string, string> = {
  report: 'modo-replay',
  live: 'modo-live',
  record: 'modo-grabar',
  banco: 'modo-banco',
}

const GATE: Record<string, string> = {
  p0: 'compuerta-p0',
  trampa: 'compuerta-trampa',
  lote: 'compuerta-lote',
  invalida: 'compuerta-invalida',
}

const CAUSE: Record<string, string> = {
  acierto: 'causa-acierto',
  trampa: 'causa-trampa',
  invisible: 'causa-invisible',
  lote: 'causa-lote',
  puerta: 'causa-puerta',
  roster: 'causa-roster',
  ancla: 'causa-ancla',
  revisor: 'causa-revisor',
}

const CONFIG: Record<string, string> = {
  fabrica: 'configuracion-fabrica',
  auto: 'configuracion-auto',
}

export const conclusionTerm = (value: string): string => CONCLUSION[value] ?? 'conclusion'
export const runModeTerm = (value: string): string => RUN_MODE[value] ?? 'modo'
export const formModeTerm = (value: string): string => FORM_MODE[value] ?? 'modo'
export const gateTerm = (code: string): string => GATE[code] ?? 'compuerta'
export const causeTerm = (cause: string): string => CAUSE[cause] ?? 'causa'
export const configTerm = (value: string): string => CONFIG[value] ?? 'configuracion'
