Última modificación: 2026-12-24 | Creado: 2026-12-24

# Plan: el mismo hecho ocupa un solo sitio del cupo

## Overview

Tres bloques. El primero junta en el cupo los bloques del mismo fichero que
comparten título. El segundo cambia el rótulo de la cabecera. El tercero pone
al día los ADR y los documentos vivos, y vuelve a medir los estados de CU14.
No hay código hasta que se pida: este plan y el [todo](todo.md) solo ordenan
el trabajo.

## Decisiones de implementación

- **La clave del título vive en `ranking.py`.** Una función pura pasa el
  título a minúsculas, quita tildes, cambia por espacio lo que no es letra ni
  dígito y tira la lista cerrada de la decisión 1 de la [spec](spec.md).
  Devuelve la tupla de palabras que quedan. Dos títulos son el mismo cuando
  las tuplas coinciden y tienen al menos tres palabras. `no`, `sin` y `nunca`
  no están en la lista.
- **La unión no toca `blocks()`.** `quota()` llama a `blocks()` como hoy y
  después une, con union-find, los bloques del mismo fichero en los que algún
  miembro de uno y algún miembro de otro tienen el mismo título. La unión es
  transitiva. El orden de entrada no cambia el resultado: los bloques se
  recorren por fichero, línea menor e id de la cabeza.
- **El bloque unido se reconstruye.** Sus hallazgos se reordenan con la misma
  clave que usa `blocks()` (mudos, severidad efectiva, línea, título, id),
  para que la cabeza siga siendo el más grave de los que pueden publicarse
  enteros. Las personas son la unión de las de los bloques unidos. El
  veredicto del bloque sigue siendo «algún miembro confirmado leyendo».
- **`sorted_by_rank` no cambia.** La 073 sigue ordenando candidatos con los
  bloques de cercanía. El título igual solo entra en `quota()`.
- **El pintado no cambia.** `_rest_line` ya nombra las líneas de los demás
  miembros, aunque disten más de cinco. `_publish_review` sigue recorriendo
  solo las cabezas.
- **El rótulo es de la cabecera.** `_summary_count` escribe «1 retenido» o
  «N retenidos». `_budget_lines` sigue diciendo «sin verificar».
  `test_drop_dropped_y_hold_no_ocupan_sitio` pasa a esperar «1 retenido».
  `test_graph` sigue exigiendo «sin verificar por presupuesto».
- **Los tests actuales de `quota` no se juntan solos.** `_finding` titula
  `titulo {id}`, y esas tuplas no coinciden entre ids distintos. Los tests
  nuevos fijan el título a mano.

## Orden y dependencias

```mermaid
flowchart LR
  A[A · el cupo une el mismo título] --> C[C · ADR, documentos y CU14]
  B[B · la cabecera dice retenidos] --> C
```

A y B no dependen entre sí. C va al final: los documentos describen el código
ya cambiado, y la remedición de CU14 necesita el cupo nuevo.

## Checkpoints

- **A.** Los tests de `quota()` juntan el par del menú de `medida-080-1`,
  dejan separados los títulos del encaje, no cruzan ficheros, conservan la
  cercanía de cinco líneas y dan el mismo orden en dos corridas. Los tests
  viejos de `blocks()` y de `quota()` siguen en verde.
- **B.** La cabecera de un `gate:hold` dice «1 retenido». El aviso de
  presupuesto sigue diciendo «sin verificar por presupuesto».
- **C.** ADR-0077 y ADR-0074 llevan el matiz, `arquitectura.md`, `CONTEXT.md`
  y `desarrollo.md` dicen lo mismo que el código, la remedición de CU14 está
  anotada y `make docs-check` está en verde.

## Riesgos

- **La cabeza de un bloque unido.** Si al unir no se reordena con la clave de
  `blocks()`, un P2 lejano puede encabezar a un P1 y quedarse el inline. El
  test del bloque unido fija la cabeza por severidad efectiva.
- **Un bloque de cercanía ya mixto.** En `medida-080-1` la línea 251 junta
  «no se cierra» y «queda fuera de la ventana». Al unir la 355, las dos tesis
  siguen en un sitio. El plan no parte ese bloque: la spec lo acepta.
- **El checkpointer de CU14 puede no estar.** La spec manda el estado cuando
  exista. Si no está, la remedición se hace sobre los títulos publicados del
  PR 107 y se dice cuál de las dos fuentes se usó.
- **El gold set no lo nota.** El matcher lee `merged`, no el comentario. Esta
  iniciativa no cambia el recall.
