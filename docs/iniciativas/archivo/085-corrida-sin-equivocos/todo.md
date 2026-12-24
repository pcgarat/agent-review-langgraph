Última modificación: 2026-12-24 | Creado: 2026-12-24

# Todo: la corrida no se equivoca al contar lo que pasó

Spec: [spec.md](spec.md). Plan: [plan.md](plan.md).

## Bloque A — Escritorio (R1, R2)

- [x] **CS1** `isUnrecorded(cell)` en `EvalCard.tsx`, usada por `strictVerdict()`, la
  columna Recall («sin grabación» en gris) y la de Compuertas (etiqueta gris
  `sin grabación`), con `HelpTip` del término `sin-grabacion`.
- [x] **CS2** Test de la ficha: una celda «sin grabación» no pinta `inválida` ni
  `invalida`, también con una corrida guardada antes del cambio.
- [x] **CS3** «Estricta» se desmarca al cambiar de modo y solo viaja con Replay
  (`GoldsetCard.tsx`).
- [x] **CS4** Test del formulario: marcar Estricta en Replay, pasar a En vivo y medir
  manda `strict: false`.

Checkpoint A: `EvalCard.test` y `GoldsetCard.test` en verde.

## Bloque B — Medida (R3)

- [x] **CS5** `run_eval` sigue tras un caso inválido en Replay: celda inválida,
  `code = 2`, paso `termina` y una sola corrida al final.
- [x] **CS6** Tests: un Replay con un caso de huella rota en medio mide los demás,
  guarda todas las filas y sale con 2; la paridad consola–trabajo sigue igual.

Checkpoint B: `test_eval_jobs` en verde.

## Bloque C — Compuerta `trampa` (R4)

- [x] **CS7** `fp_p0_p1_unknown` en `counts` del harness y `gate_hits()` con un
  detalle por motivo; un informe sin la clave nueva conserva el detalle de hoy.
- [x] **CS8** Tests de `gate_hits`: trampa etiquetada, P0/P1 sin etiqueta, los dos,
  e informe viejo.

Checkpoint C: los tests del banco en verde y el *replay* del gold set con los
mismos números.

## Bloque D — Ayuda, glosario y deuda

- [x] **CS9** Ayuda de Evaluaciones: término `sin-grabacion` en el glosario
  (`evalTerms.ts` no lo necesita: traduce códigos, y «sin grabación» se pinta
  directamente con su `HelpTip`, que `test_help_content` ya vigila); reescribir la fila de `l-nomina` en `pantalla-corrida`, «La
  tabla tiene menos filas que casos» en `guia-leer-una-corrida`, y
  `medida-invalida`, `compuerta-invalida`, `compuerta-trampa` y `guardia-estricta`
  en el glosario.
- [x] **CS10** `CONTEXT.md` («Guardia del gold set», «Medida inválida») y
  `docs/desarrollo.md` §2 (tests nuevos) y §1 (la salida de `make eval` con
  varios casos rotos).
- [x] **CS11** Quitar D43, D44 y D45 de `arquitectura.md` §7; spec `implementada`,
  índice y §6 al día; `make ci` en verde.
