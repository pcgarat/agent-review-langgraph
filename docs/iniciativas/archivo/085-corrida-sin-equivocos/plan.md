Última modificación: 2026-12-24 | Creado: 2026-12-24

# Plan: la corrida no se equivoca al contar lo que pasó

## Overview

Cuatro arreglos pequeños e independientes (R1–R4 de la [spec](spec.md)), dos en
el escritorio y dos en la medida, más la ayuda y la deuda que los describen. Cada
uno cabe en un commit con su test y su texto de ayuda.

## Decisiones de implementación

- **R1, una sola regla.** `isUnrecorded(cell)` vive en `EvalCard.tsx`, junto a
  `strictVerdict()`, y esta la usa en vez de repetir el `startsWith`. La regla es
  la de `eval_runs.conclude()`: el motivo empieza por `sin grabación`. No se toca
  la API ni la base: las corridas viejas traen ese mismo texto.
- **R1, término nuevo.** `sin-grabacion` en el glosario de Evaluaciones y en
  `evalTerms.ts`; la etiqueta gris y la celda de Recall usan `HelpTip` con ese id.
- **R2.** `setStrict(false)` en el `onChange` del selector de modo, al lado de
  `setCandidate('')`, y `strict: mode === 'report' && strict` en `measure()`. La API
  y `EvalRequest` no cambian.
- **R3.** En `run_eval`, la rama `except measure_errors()` en modo `report` añade
  la celda inválida, marca `code = 2`, emite el paso `termina` y sigue. `_persist`
  queda una sola vez, después del bucle. `record` y `live` siguen relanzando.
- **R4, de dónde sale el motivo.** El informe no trae los ids de las trampas: solo
  `counts.fp_labeled`, y `counts.fp_p0_p1` cuenta los P0/P1 falsos **con y sin**
  etiqueta. Se añade a `counts` del harness `fp_p0_p1_unknown` (los P0/P1 de
  `result.unmatched`). `gate_hits()` emite una compuerta `trampa` con «se publicaron
  N trampas etiquetadas (ver Causas)» si `fp_labeled > 0`, y otra con «se publicaron
  N P0/P1 falsos sin etiqueta» si `fp_p0_p1_unknown > 0`. Un P0/P1 que además es
  trampa etiquetada solo cuenta en la primera. Los ids ya salen en la columna
  Causas. `compare()` no lee la clave nueva.
- **Informes viejos (R4).** Un informe guardado sin `fp_p0_p1_unknown` se lee con
  `0` y cae en la regla de hoy: si `fp_p0_p1 > 0` y no hay clave nueva, el detalle
  es el antiguo. No se reescriben corridas.

## Orden y dependencias

```mermaid
graph LR
  A[Bloque A: escritorio R1 y R2] --> D[Bloque D: ayuda y deuda]
  B[Bloque B: medida R3] --> D
  C[Bloque C: compuerta R4] --> D
```

A, B y C son independientes. D va al final porque reescribe los textos que
describen el comportamiento nuevo.

## Checkpoints

- **Tras A.** `EvalCard.test` y `GoldsetCard.test` en verde con los casos nuevos.
- **Tras B.** `test_eval_jobs` mide todos los casos con uno roto en medio y el
  test de paridad sigue en verde.
- **Tras C.** `test_eval_banco` (o el de la compuerta) distingue los dos motivos,
  y el *replay* del gold set da los mismos números.
- **Tras D.** `test_help_content` en verde, D43–D45 fuera de `arquitectura.md` §7 y
  `make ci` en verde.

## Riesgos

- **R3 y el CI.** El código de salida no cambia; la salida tiene una línea de
  «medida invalida» por caso roto en vez de una. Se dice en `docs/desarrollo.md`.
- **R4 y los informes.** Una clave nueva en `counts` cambia el JSON del informe.
  No hay `expected_report.json` que comparar, pero se revisa que ningún test fije
  el diccionario entero de `counts`.
- **La ayuda.** Varias páginas explican hoy las excepciones; si se olvida una,
  la ayuda contará algo que ya no pasa. La lista de páginas está en la spec
  (Diseño) y en la tarea CS9.
