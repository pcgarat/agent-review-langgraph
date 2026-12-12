Última modificación: 2026-12-12 | Creado: 2026-12-12

# Plan — El recorrido cuenta lo que pasó (075)

> Plan de la [spec](spec.md). Ocho tareas en tres bloques. Las cinco primeras son de
> una tarde; la sexta toca el *seam* del grafo.

## Overview

El problema es de datos, no de pintura: el log de un nodo no cuenta lo que pasó
porque el `ReviewTrace` no lleva la información. Primero se arregla el origen
(`llm_reviewer.py`, `_output_of`, `writes`, duraciones) y después la vista. Al revés,
el frontend tendría que seguir adivinando.

Orden pensado para que cada checkpoint deje algo verificable y no rompa lo siguiente.

## Decisiones de implementación

1. **`meta.node` pasa a ser quien emite.** `body.setdefault("node", self.name)` en
   `llm_reviewer.py:717`. El campo `role` no cambia. Es una línea y desbloquea diez
   paneles.
2. **`output_truncated` en el dominio, no una tupla.** `_clip` es llamada desde tres
   sitios (`trace.py:488`, `:714`, y el output de `policy`). Devolver una tupla
   obliga a tocar los tres y a cambiar firmas internas. Un campo `int | None` en
   `TraceNode` es más limpio y solo lo rellena `_annotate_batch`, que ya tiene el
   texto sin recortar.
3. **`node_clock` en el estado.** Sobrevive al reinicio del worker, que es donde el
   puerto de progreso pierde la marca. Coste: dos timestamps por visita.
4. **`writes` solo nombres, en la visita que ya carga las cifras.** `_annotate_batch`
   filtra `branch:*`, `__pregel_tasks`, `__start__`, `__end__` y los canales internos
   de LangGraph. Se pone en `host` (la última visita del paso), igual que `tokens`.
5. **`fan_in` se calcula en `_build_trace`**, comparando si el paso despachó varios
   `Send` al mismo nodo. No se hardcodea `merge`.

## Orden y dependencias

**Bloque A — el origen (una tarde).**

- **T1.** `meta.node = self.name` en `llm_reviewer.py`. Test: el razonamiento de una
  persona lleva `node = <persona>`.
- **T2.** Ramas que faltan en `_output_of()`: `depth` (`review_depth` + razón),
  `intent` (`review_intent`), `learnings_match` (cuántas entradas se miraron y
  cuántas casaron), `select` (`skill_roster` con su motivo por rol), `seams`,
  `notify` y `notify_fix` (una línea de estado: «Canal de Teams desactivado» si el
  puerto es `None`).
- **T3.** Test de contrato: recorre los nombres de `graph.build` y falla si alguno no
  tiene rama en `_output_of`.
- **T4.** `writes` poblado en `_annotate_batch`. Test: una persona del fan-out trae
  `findings` en `writes`.

**Checkpoint A.** Una review del gold set muestra, en la ficha, el razonamiento de
cada persona y la decisión de `depth`/`intent`/`select`. `make ci` verde.

**Bloque B — lo que miente (medio día).**

- **T5.** `output_truncated` en `TraceNode` y en `_annotate_batch`. `_clip` no cambia
  de firma: `_annotate_batch` compara `len(texto)` con `_OUTPUT_LIMIT`.
- **T6.** `fan_in` y `duration_unknown` en `TraceNode`, calculados en `_build_trace`.
  La ficha deja de pintar duración en `merge` y en `verify`. Test: `merge` de un
  fan-out no tiene duración de ejecución.

**Checkpoint B.** El log de `merge` dice «espera del fan-out: 593 s» y no «Duración
593 s». El de `policy` avisa de cuánto se recortó.

**Bloque C — la vista (medio día).**

- **T7.** `nodeActivity.ts` y `NodeActivityLog.tsx` pintan los tres campos nuevos y
  las secciones de `policy` (con `matched_rule`) y `verify` (veredicto + qué pasó).
- **T8.** `node_clock` en `node_wrapper` y en `trace.py`, con caída al cálculo actual
  si no está.

**Checkpoint C.** `make ci` y `make docs-check` en verde. Los documentos vivos
actualizados (ver la tabla de abajo).

## Qué se toca fuera del código

| Fichero | Cambio |
|---|---|
| `docs/arquitectura.md` §3–4 | `node_clock` en el estado y en el recorrido |
| `docs/arquitectura.md` §7 | quitar la deuda de `writes` si estaba anotada |
| `docs/desarrollo.md` §4 | invariante: todo nodo tiene rama en `_output_of` |
| `docs/operacion.md` §2 | `node_clock` si acaba siendo configurable (no debería) |
| `CONTEXT.md` | «recorrido» y «log de nodo» si el vocabulario cambia |

## Riesgos

- **T6 y T8 tocan el mismo cálculo.** Hacerlas juntas o en el orden 6 → 8, nunca en
  paralelo: `node_clock` cambia de dónde sale la duración y T6 cambia cómo se pinta.
- **T1 rompe tests existentes de `reasoningNode`.** Se cambian, no se duplican.
- **T4 puede meter ruido.** Si un paso escribe 129 canales, `writes` es una lista de
  129 nombres. Se filtra y se corta; si aun así molesta, se limita a la visita que ya
  carga cifras y a un máximo de 20 nombres con un contador de recortados.
- **La review relanzada pierde el hilo** (ADR-0034). Fuera de alcance, pero conviene
  anotarlo en `arquitectura §7` si el informe deja claro que duele.
