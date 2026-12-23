Última modificación: 2026-12-23 | Creado: 2026-12-12

# Plan — El recorrido cuenta lo que pasó (075)

> Plan de la [spec](spec.md). Doce tareas en tres bloques. Rehecho el 2026-12-12
> con la enmienda de la spec: T1, T6 y T8 cambian de contenido, y entran T9–T12.
> La spec sigue en borrador, así que este plan no se ejecuta hasta que se apruebe.
>
> **2026-12-23.** La spec se enmendó otra vez: las decisiones 1, 6, 9 y 10 cambian
> y entran la 11 a la 14. Las preguntas 3 a 5 quedaron decididas ese mismo día
> (`closed_at`, log de `security` reproducido, `persona_clock` se queda). Este plan
> no lo recoge todavía. Se rehace cuando se apruebe la spec.

## Overview

El problema es de datos, no de pintura: el log de un nodo no cuenta lo que pasó
porque el `ReviewTrace` no lleva la información, y la que lleva sobre tiempos es la
del nodo anterior. Primero se arregla el origen (`trace.py`, los canales nuevos) y
después la vista. Al revés, el frontend tendría que seguir adivinando.

## Decisiones de implementación

1. **La ventana se corrige en `_build_trace`, sin marcas nuevas.** Los sellos de
   los checkpoints bastan para los nodos: el error es de índice, no de falta de
   datos. Sirve también para los hilos ya guardados.
2. **`output_truncated` en el dominio, no una tupla.** `_clip` no cambia de firma:
   `_annotate_batch` y `_personas_of` comparan la longitud con `_OUTPUT_LIMIT`.
3. **`writes` solo nombres, en la visita que ya carga las cifras.** Se filtran
   `branch:*`, `__pregel_tasks`, `__start__`, `__end__` y los internos de LangGraph.
4. **Los canales nuevos los escribe quien tiene el dato.** `persona_clock` y
   `findings_capped` los escribe la rama de `reviewer`; `merge_dropped`, `merge`.
   Ninguno pasa por `node_wrapper`: no se toca el *seam* de la `RetryPolicy` y la
   cancelación.
5. **El texto del razonamiento vacío lo decide el escritorio** con los eventos `end`
   que ya recibe. El backend no cambia para eso.

## Orden y dependencias

**Bloque A — lo que miente (una tarde).**

- **T6.** Ventana de tiempo en `_build_trace` y una visita por arista repetida.
  Docstring corregido. Test con tres checkpoints de sello conocido y otro con doce
  `Send` y doce `branch:to:merge`.
- **T9.** `_personas_of`: la evidencia antes que `declined_set`. Test con una
  persona declinada que tiene tokens.
- **T1.** Estado vacío del razonamiento en `nodeActivity.ts`: «no emite», «ya no se
  conserva» o «todavía». Test con `reasoning_tokens: 0`.

**Checkpoint A.** El hilo de una review del gold set con fan-out pinta `merge` en
milisegundos y una sola vez, y `verify` con su duración. `make ci` verde.

**Bloque B — lo que falta (una tarde).**

- **T2.** Ramas de `depth` (`review_depth` + razón), `intent`, `learnings_match`
  (entradas miradas y casadas), `select` (roster con motivo), `seams`, `notify` y
  `notify_fix` en `_output_of()`. Más los textos de la decisión 10 para `hitl` y la
  cadena de fix.
- **T3.** Test de contrato: todo nodo de `graph.build` tiene rama en `_output_of`.
- **T4.** `writes` poblado en `_annotate_batch`.
- **T5.** `output_truncated` en `TraceNode`.
- **T10.** `findings_capped` en `LlmReviewer` y en `PersonaStep`.
- **T11.** `merge_dropped` en `merge` y en su salida.

**Checkpoint B.** La ficha de una review del gold set muestra la decisión de los
nodos del prólogo, el recorte de `policy` y el tope de hallazgos.

**Bloque C — la vista y el tiempo por persona (medio día).**

- **T7.** `nodeActivity.ts` y `NodeActivityLog.tsx` pintan los campos nuevos y las
  secciones de `policy` (con `matched_rule`) y `verify` (veredicto y qué pasó).
- **T8.** `persona_clock` en la rama de `reviewer`, `duration_s` en `PersonaStep` y
  duración por persona en la ficha.
- **T12.** Documentos vivos (tabla de abajo).

**Checkpoint C.** `make ci` y `make docs-check` en verde.

## Qué se toca fuera del código

| Fichero | Cambio |
|---|---|
| `docs/arquitectura.md` §3–4 | Canales `persona_clock`, `findings_capped`, `merge_dropped`; cómo se calcula la ventana de un nodo |
| `docs/arquitectura.md` §7 | Quitar las filas de esta iniciativa al cerrarla |
| `docs/desarrollo.md` §4 | Invariante: todo nodo tiene rama en `_output_of` |
| `CONTEXT.md` | «Recorrido» y «log de nodo», si el vocabulario cambia |

## Riesgos

- **T6 cambia todas las duraciones del histórico.** Es lo que se busca, pero un
  operador que compare con capturas viejas verá otros números. Se dice en el commit.
- **T6 y T8 son independientes.** T6 corrige los nodos; T8 añade un dato que el
  checkpoint no tiene. Se pueden hacer en cualquier orden.
- **T4 puede meter ruido.** Si molesta, se limita a 20 nombres con un contador de
  recortados.
- **T10 toca `LlmReviewer`**, que tiene grabaciones. El canal nuevo no cambia el
  prompt, así que no cambia la huella del *replay*.
