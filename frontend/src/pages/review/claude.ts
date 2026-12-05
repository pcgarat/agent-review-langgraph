/**
 * Qué enseña la ficha cuando el motor es el CLI de Claude (029, F2/F7).
 *
 * Los nombres de nodo salen del grafo de `REVIEW_ENGINE=claude`. Las líneas del
 * CLI se reducen a bloques en `claudeTranscript.ts` (033).
 */

const CLAUDE_STEP: Record<string, string> = {
  scope: 'Preparar el diff',
  reviewer: 'Leer los hallazgos de Claude',
  merge: 'Juntar hallazgos',
  stamp: 'Marcar para publicar',
  hitl: 'Esperar decisión',
  publish: 'Publicar en el pull request',
  notify: 'Avisar',
}

export function stepLabel(name: string): string {
  return CLAUDE_STEP[name] ?? name
}

/**
 * La línea que manda el servidor es un JSON *string* (`_sse("line", line)` en
 * `claude_activity.py` envuelve la línea entera), así que hay que desenvolverla
 * antes de leer el evento del CLI. Un payload que ya venga como objeto se usa tal
 * cual: el canal no debe romperse por una forma distinta.
 */
export function unwrap(data: string): unknown {
  let event: unknown
  try {
    event = JSON.parse(data)
  } catch {
    return null
  }
  if (typeof event === 'string') {
    try {
      return JSON.parse(event)
    } catch {
      return event
    }
  }
  return event
}
