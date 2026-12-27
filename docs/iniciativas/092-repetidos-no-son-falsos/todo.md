Última modificación: 2026-12-28 | Creado: 2026-12-27

# Tareas — Un hallazgo repetido no es una falsa alarma (092)

> Lista de la [spec](spec.md) y el [plan](plan.md). Marcar `[x]` en el commit que
> cierra cada tarea, con los documentos vivos que toque.

Antes de empezar, la [088](../archivo/088-evaluador-que-afina-el-grafo/todo.md) tiene que estar
cerrada.

## Bloque A — recuento

- [x] **HR1** `match()` separa repetidos, trampas repetidas y tolerables de lo que no casa
      nada (D1, D2). Un test por fila de la tabla de «Diseño» y otro con el orden de entrada
      cambiado.
- [x] **HR2** `measure()`, `_fps()` y `_moment()`: contadores `repeated` y
      `fp_labeled_repeated`, y precisión sin repetidos (D3). El control `trampa` deja de
      saltar por un repetido; test con cinco hallazgos del mismo P1.
- [x] **HR3** Reparto por persona, su suma en `aggregate_by_role` y `fp` del examen por nodo
      con la misma regla (D4). Test de que la causa `ancla` no cambia.
- [x] **HR4** Versión del criterio en `Report`, `_load_report` y `compare()`: entre versiones
      distintas, `no concluyente` con su motivo en la consola y en la API (D6).
- [x] **HR5** Comprobar las grabaciones de los siete casos contra «Lo medido».

**Checkpoint A.** Los números salen y el recall no se mueve. Comprobado el 2026-12-27: 67
falsos y 17 P0/P1 sin anotar en `grafo`, 62 y 19 en `completa`; 33 y 45 repetidos, leídos
uno a uno, y todos repiten el defecto de su etiqueta.

## Bloque B — etiquetas

- [x] **HR6** Revisar los siete casos y proponer los fragmentos en una tabla: etiqueta,
      fragmento, línea del `head` o frase del `why` de la que sale, y qué hallazgos cambia
      (D5). Incluye el ancla de `descuento-ignorado`.
- [x] **HR7** *(humana)* Aprobar o corregir la tabla de HR6.
- [x] **HR8** Aplicarla en `labels.yaml`, con una redacción que casa y otra que no por cada
      etiqueta tocada.
- [x] **HR9** *(humana)* Juzgar contra el `head` los P0/P1 que sigan sin etiqueta y decir
      cuáles se anotan y como qué.

**Checkpoint B.** `l-nomina` 7 de 7 y `s-reintento` sin errores graves, en `completa`. Comprobado
el 2026-12-27; `l-despensa`, `l-inventario`, `l-nomina`, `m-pedido` y `m-sesion` siguen
suspendiendo por sus trampas.

## Bloque C — escritorio y documentación

- [x] **HR10** «Repetidos» en la medición y en «Por revisor», con «—» en las corridas viejas.
      Tests de los dos casos.
- [x] **HR11** Motivo «se midieron con criterios distintos» al comparar en el escritorio.
- [x] **HR12** ADR que complementa al 0025, «Repetido» en `CONTEXT.md` y
      `docs/desarrollo.md`.
- [x] **HR13** Ayuda de Evaluaciones: glosario, pantalla de la medición y las cifras de los
      capítulos que cambian.

**Checkpoint C.** `make ci` en verde.

## Bloque E — review de la rama

- [x] **HR15** Corregir lo que encontró la review: fragmentos sueltos o estrechos en cinco
      casos (enmienda de la spec), la causa `ancla` en otro fichero, el fragmento en el
      error de una candidata, el motivo del veredicto en una review en vivo (D6, migración
      30) y los repetidos en el examen y en el barrido (D7).

**Checkpoint E.** La medida de las grabaciones no se mueve y `make ci` en verde.

## Bloque D — casos apartados

- [ ] **HR14** *(humana)* Revisar las etiquetas de los apartados con el criterio de D5 y
      volver a cargarlos (D8). Bloquea el `juez` de la
      [090](../090-analista-desde-el-escritorio/todo.md), no el cierre del bloque C.
