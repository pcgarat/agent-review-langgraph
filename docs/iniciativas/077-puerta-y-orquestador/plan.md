Última modificación: 2026-12-24 | Creado: 2026-12-24

# Plan — La puerta y el orquestador dicen lo mismo (077)

> Plan de la [spec](spec.md), aprobada el 2026-12-24. Doce tareas en cuatro
> bloques.

## Overview

El arreglo es pequeño y puro: `roster()` deja de despachar lo que la puerta
declinó. Lo que lo rodea es dar a cada sitio el dato que le falta. La puerta tiene
que decir por qué declina, `select` tiene que verlo antes de proponer, y la ficha
tiene que enseñar lo rechazado. Primero se mide la fábrica (bloque 0), porque la
medida de después no sirve sin una de antes. Después van el dato (la puerta), la
regla (`roster`) y lo que se ve (prompt de `select` y traza). La documentación
cierra.

## Decisiones de implementación

1. **El motivo de la declinada sale de los mismos datos que el de la admitida.**
   `_reason` no cambia. Cuando dice que no, `_decline_reason` explica por qué
   con el churn, las clases y los patrones. No vuelve a preguntar al VCS: si
   `project_standards` llega ahí, la sonda ya respondió «no está» en todos los
   candidatos, o no había sonda. Ningún rol cambia de lado: los tests de
   `test_gate.py` que ya existen siguen pasando sin tocar sus expectativas.
   *Enmienda 2026-12-24:* se pensó devolver `(admitido, motivo)` desde `_reason`;
   una función aparte deja intacta la regla de admisión.
2. **`declined` no cambia de tipo.** `GateResult.declined` y el canal
   `declined_personas` siguen siendo listas. El motivo viaja en un canal aparte,
   `declined_reasons` (rol → motivo, reducer «sustituye»). La traza, `eval_score`
   y los hilos viejos no se enteran.
3. **`roster()` devuelve un `Roster`.** Es una dataclass congelada con
   `dispatched` (el mapa de hoy) y `rejected` (rol → motivo). `depth` y `select`
   son sus dos llamadores y guardan `skill_roster = result.dispatched`. Así la
   regla y su rastro salen del mismo sitio, y no hay que recalcularla para saber
   qué se quitó.
4. **Exentos de la intersección por nombre.** Una constante
   `DATA_GATED = frozenset({"previous_comments", "learnings"})` en
   `orchestrator.py`. Su condición sigue siendo la de hoy (`comments`,
   `learnings`).
5. **El motivo del rechazo se arma en `select`.** `roster()` recibe
   `declined_reasons` y escribe «propuesta por select, declinada por la puerta:
   <motivo>». Sin motivo, como en un hilo de antes, pone «sin motivo».
   `roster_rejected` usa el reducer «sustituye».
6. **`llm_peers` lo escribe quien escribe `skill_roster`.** El valor es el número
   de roles de `dispatched` que están en `configured` (`correctness` entra
   siempre en el mapa, pero sin modelo no sale su `Send`). En `depth` y en
   `select` se copia el `review_context` con el valor nuevo. `scope` sigue
   escribiendo `len(gate.admitted)` para el camino sin orquestador.
7. **El presupuesto del prompt de `select` es el de antes de decidir.** Total,
   número de admitidas y tope `2 × total / admitidas`, con la misma aritmética
   que `LlmReviewer._limit_for`. Sin `budget_total`, la línea dice «sin tope».

## Orden y dependencias

**Bloque 0 — la medida de antes.**

- **PO1.** Corrida en vivo del gold set desde el escritorio, con `main` tal como
  está, el orquestador publicado y el motor `llm` (skill `goldset`). Se guarda su
  `eval_run_id`, el recall y el roster de cada caso. No depende de nada y no
  toca código.

**Checkpoint 0.** Hay una corrida de referencia con orquestador, y su roster
incluye al menos un caso con una persona declinada que `select` despachó, o se
anota que no la hay.

**Bloque A — la puerta acota el roster.**

- **PO2.** `GateResult.declined_reasons` en `gate.py` (decisión 1). Tests en
  `test_gate.py`: motivo de `project_standards` sin ficheros de criterios, de
  `adversarial` con poco churn y de un rol de patrones sin coincidencias.
- **PO3.** `scope` escribe `declined_reasons`; el log «Puerta: no entran» lleva el
  motivo. Canal en `ReviewState`. Depende de PO2.
- **PO4.** `roster()` devuelve `Roster`, con la intersección, los exentos y
  `adversarial` en `focused` (decisiones 3–5). Tests en `test_orchestrator.py`:
  el caso del PR 107, `correctness` sin admitir, `previous_comments` y
  `learnings` con y sin su dato, y `focused` con churn bajo. Depende de PO2 para
  el motivo.
- **PO5.** `depth` y `select` usan `Roster`. `select` escribe `roster_rejected` y
  los dos actualizan `llm_peers` (decisión 6). Test de grafo: `llm_peers` igual
  al número de `Send` a personas con modelo en `full`, `focused` y `lite`.
  Depende de PO3 y PO4.

**Checkpoint A.** Con el diff del PR 107 en un test de grafo, `project_standards`
no sale, `roster_rejected` lleva «sin ficheros de criterios en `head`» y
`llm_peers` vale lo que corre. `make ci` verde y `make eval` sin red sin
cambios de huella.

**Bloque B — `select` lo sabe y la ficha lo cuenta.**

- **PO6.** `_select_note` con «Declinadas por la puerta» y «Presupuesto»
  (decisión 7). Test del texto. Depende de PO3.
- **PO7.** Traza: el log de `select` enseña «Rechazadas por la puerta» debajo de
  «Despacha», y el de `scope` pone el motivo en «No entran» cuando lo hay. Tests
  en `test_trace.py`, también con un hilo sin `declined_reasons`. Depende de
  PO5.
- **PO8.** El comentario de `gate.py` sobre `previous_comments` dice que sin
  orquestador no hay lector de hilos y que con orquestador lo lee `select`.

**Checkpoint B.** Una review real con orquestador enseña en la ficha las
rechazadas con su motivo, y el prompt de `select` (en LangSmith) lleva los dos
bloques nuevos.

**Bloque C — documentación y medida de después.**

- **PO9.** ADR-0079 («La puerta acota el roster del orquestador»), el matiz con
  fecha en ADR-0068 y su fila en `docs/adr/README.md`.
- **PO10.** `CONTEXT.md`: «Persona admitida», «Tope blando por persona» y la
  persona rechazada por la puerta.
- **PO11.** `docs/arquitectura.md`: la fila de `scope` en §3, los canales
  `declined_reasons` y `roster_rejected` en la tabla de estado, y fuera la fila
  D41 de §7.

*Enmienda 2026-12-24:* PO9, PO10 y PO11 se cerraron en el commit del bloque A.
La regla de la documentación pide código y documentos juntos, y con el bloque A
ADR-0068, `CONTEXT.md` y la D41 ya no decían la verdad.
- **PO12.** Corrida en vivo del gold set con el código nuevo y la misma
  configuración que PO1. Se compara recall y roster con PO1 y el resultado se
  anota en este plan. Depende de que el bloque A y el B estén desplegados.

**Checkpoint C.** El recall de PO12 no baja respecto a PO1, o cada caso que
baja tiene un patrón de perfil que lo arregla. Los documentos vivos dicen lo
mismo que el código. `make ci` verde.

## Checkpoints

| Checkpoint | Qué demuestra | Cómo se ve |
|---|---|---|
| 0 | Hay referencia | `eval_run_id` de PO1 anotado en el todo |
| A | La regla funciona | Test de grafo del PR 107; `make ci` y `make eval` verdes |
| B | Se ve y se explica | Ficha y prompt de `select` en una review real |
| C | No se pierde nada | PO12 frente a PO1; docs al día |

## Riesgos

- **Hilos guardados sin `declined_reasons`.** Un hilo que se reanuda tras el
  despliegue llega a `select` sin el canal. El motivo sale «sin motivo» y la
  regla se aplica igual, porque solo necesita `admitted_personas`.
- **Cambiar la firma de `roster()`.** Tiene dos llamadores en `build.py` y los
  tests de `test_orchestrator.py`. Si aparece otro al hacer PO4, se adapta en el
  mismo commit.
- **El ruido de las corridas en vivo.** PO1 y PO12 son en vivo y el recall
  oscila entre corridas. Una bajada de un caso se repite antes de darla por
  buena.
- **Gasto.** PO1 y PO12 son dos corridas en vivo del gold set entero con
  orquestador. Es el coste de la medida que pide la spec.
