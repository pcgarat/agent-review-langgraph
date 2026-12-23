Última modificación: 2026-12-23 | Creado: 2026-12-12

# Plan — El recorrido cuenta lo que pasó (075)

> Plan de la [spec](spec.md), aprobada el 2026-12-23. Diecinueve tareas en tres
> bloques. Rehecho ese día con la segunda enmienda: T1, T7, T8 y T10 cambian de
> contenido y entran T13–T19.

## Overview

El problema es de datos, no de pintura: el log de un nodo no cuenta lo que pasó
porque el `ReviewTrace` no lleva la información, y la que lleva sobre tiempos es la
del nodo anterior. Primero se arregla el origen (`trace.py` y los canales nuevos) y
después la vista. Al revés, el frontend tendría que seguir adivinando.

## Decisiones de implementación

1. **La ventana se corrige en `_build_trace`, sin marcas nuevas.** Los sellos de
   los checkpoints bastan para los nodos: el error es de índice, no de falta de
   datos. Sirve también para los hilos ya guardados.
2. **`closed_at` sustituye a `started_at` en el mismo bloque que la ventana.** El
   escritorio lee los dos nombres durante el bloque A y solo el nuevo al cerrarlo:
   el `web` y el escritorio se despliegan juntos, pero un navegador abierto con el
   bundle viejo no debe romperse.
3. **La pausa se marca con un booleano.** `TraceNode.waited` es `True` si el paso
   del nodo tiene `__interrupt__`. La ficha dice «esperó» en vez de «tardó».
4. **Los reintentos se cuentan por tramos.** Las visitas consecutivas con el mismo
   nombre son un solo paso (las ramas de un fan-out salen seguidas). `_retries`
   cuenta los tramos de más de cada nodo, sin datos nuevos.
5. **Agrupar por `task_id` solo donde hace falta.** `_annotate_batch` separa la
   tarea de `seams` (la que escribe `persona_clock` con la clave `seams`) del resto.
   Las cifras de `reviewer` siguen en su última visita.
6. **`output_truncated` en el dominio, no una tupla.** `_clip` no cambia de firma:
   quien la llama compara la longitud con `_OUTPUT_LIMIT`.
7. **`writes` solo nombres.** Se filtran `branch:*`, los que empiezan por `__` y
   los de LangGraph.
8. **Los canales nuevos los escribe quien tiene el dato.** `persona_clock` y
   `findings_capped`, la rama de `reviewer` y `seams`; `merge_dropped`, `merge`;
   `notified`, `notify` y `notify_fix`; `quota_left_out`, `publish`. Ninguno pasa
   por `node_wrapper`. Los diccionarios usan un *reducer* de «el último gana».
9. **El razonamiento vacío lo decide el escritorio** con los eventos que ya recibe
   y con el `fin` del SSE. El backend no cambia para eso.

## Orden y dependencias

**Bloque A — lo que miente.**

- **T6.** Ventana de la tarea en `_build_trace`, una visita por arista `branch:to:`
  repetida, `closed_at` y `waited`. Docstrings corregidos. Tests con tres
  checkpoints de sello conocido y con un fan-out de doce ramas.
- **T13.** `_retries` por tramos. Test con un fan-out sin reintentos.
- **T9.** `_personas_of`: la evidencia antes que `declined_personas`, y
  `PersonaStep.declined`.
- **T1.** Razonamiento: texto del lote sin razonamiento y estado vacío según el `fin`
  del SSE.

**Checkpoint A.** El hilo de una review con fan-out pinta `merge` en milisegundos y
una sola vez, `verify` con su duración y «Reintentos» a cero. `make ci` verde.

**Bloque B — lo que falta.**

- **T8.** `persona_clock` en la rama de `reviewer` y en `seams`; `duration_s` en
  `PersonaStep`.
- **T14.** Agrupar el paso del fan-out por `task_id` para separar `seams`.
- **T10.** `findings_capped` (`[antes, tope]`) en `LlmReviewer` y en `PersonaStep`;
  el log de `_cap` nombra a la persona.
- **T11.** `merge_dropped` en `merge` y en su salida.
- **T15.** `notified` en `notify` y `notify_fix`.
- **T16.** `quota_left_out` en `publish` y en su salida.
- **T2.** Ramas de `depth`, `intent`, `learnings_match`, `select`, `seams`, `notify`
  y `notify_fix` en `_output_of()`, y los textos de nodo sin trabajo.
- **T3.** Test de contrato: todo nodo de los dos grafos tiene rama en `_output_of`.
- **T4.** `writes` poblado.
- **T5.** `output_truncated` en `TraceNode`.
- **T17.** `policy` con `matched_rule` y `severity_reason`; `verify` con lo que hizo
  la política y `verification_omitted`.
- **T18.** `PersonaStep.notes` desde `persona_notes`.

**Checkpoint B.** La ficha de una review del gold set muestra la decisión de los
nodos del prólogo, el recorte de `policy`, el tope de hallazgos y el cupo de
`publish`. `make ci` verde.

**Bloque C — la vista.**

- **T7.** El escritorio pinta los campos nuevos: truncado, `waited`, duración,
  tope, notas y `declined` de la persona.
- **T19.** El escritorio deja de leer `started_at` del nodo.
- **T12.** Documentos vivos (tabla de abajo).

**Checkpoint C.** `make ci` y `make docs-check` en verde.

## Qué se toca fuera del código

| Fichero | Cambio |
|---|---|
| `docs/arquitectura.md` §3–4 | Canales `persona_clock`, `findings_capped`, `merge_dropped`, `notified`, `quota_left_out`; cómo se calcula la ventana de un nodo |
| `docs/arquitectura.md` §7 | Quitar la fila D39 al cerrar |
| `docs/desarrollo.md` §4 | Invariante: todo nodo tiene rama en `_output_of` |
| `CONTEXT.md` | «Recorrido» y «log de nodo», si el vocabulario cambia |

## Riesgos

- **T6 cambia todas las duraciones del histórico.** Es lo que se busca, pero un
  operador que compare con capturas viejas verá otros números. Se dice en el commit.
- **T10 toca `LlmReviewer`**, que tiene grabaciones. El canal nuevo no cambia el
  prompt, así que no cambia la huella del *replay*.
- **T14 depende de T8** en los hilos nuevos. En un hilo viejo, sin
  `persona_clock`, `seams` queda como hoy.
