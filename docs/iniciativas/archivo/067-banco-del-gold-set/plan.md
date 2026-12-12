Última modificación: 2026-12-12 | Creado: 2026-12-12

# Plan: banco del gold set

## Overview

El harness gana un documento de configuración y se lo pasa a `build_graph`.
La guardia es `make eval`: imprime compuertas y, con `STRICT=1`, sale 1. El
banco no reutiliza `recorded.json`. La búsqueda no llama al proveedor.

## Decisiones de implementación

- **La configuración vive en `tests/eval/banco.py`.** No es un dial. La
  fábrica es `entero`, 20 000 caracteres, sin herramientas, solo
  `correctness`. Otra configuración graba en `recorded-<nombre>.json`.
- **`run_case` recibe `diff_strategy` y `batch_max_chars`.** Los valores por
  defecto son los de hoy, así que el replay de la fábrica no cambia de
  prompt. El número de grupos sale del estado del grafo; si la corrida aborta
  antes, se cuenta con `prepare_auto`, que es lo que hace `scope`.
- **`make eval` sale 0 con las grabaciones actuales.** La compuerta del P0 se
  escribe en la salida de error. `STRICT=1` es el código de salida. `make ci`
  no activa ni `STRICT` ni el banco ni la búsqueda.
- **La búsqueda no tiene bucle.** Sin un número de repeticiones no hay
  ganador que guardar, así que el comando sale 2 y no abre el registro de
  modelos.
- **El veredicto no compara la fábrica consigo misma.** `compare()` de un
  informe contra el mismo informe sale «no concluyente». La celda de la
  fábrica dice `base`. Otra configuración solo recibe `mejora`, `empeora` o
  `no concluyente` cuando las dos tienen informe.

## Orden y dependencias

```mermaid
flowchart LR
  cfg["documento"] --> runner["run_case"]
  runner --> guardia["make eval"]
  runner --> banco["make eval-banco"]
  buscar["make eval-buscar"]
```

La búsqueda no depende del runner: no llega a llamar.

## Checkpoints

- Tras el runner: un `run_case` con `auto` llega a `build_graph` con esa
  estrategia, y `s-reembolso` sigue midiendo 1 porque el texto no cambia.
- Tras las compuertas: un informe sin `token-en-bitacora` falla la de P0, y
  `make eval` sin `STRICT` sale 0.
- Tras el banco: los cinco casos con el lote de fábrica escriben `grupos=0` y
  «mismo camino». `l-inventario` con la grabación de la fábrica y estrategia
  `auto` es medida inválida.
- Final: `make ci` no gana una llamada al proveedor. `make docs-check` en
  verde.

## Riesgos

- **Pasar el lote al revisor cambia el prompt de la fábrica.** Se pasa 20 000,
  que ya era el defecto de `LlmReviewer` y de `build_graph`. El replay de los
  cinco casos sigue casando.
- **`prepare_auto` y el grafo cuentan grupos distintos.** El caso pequeño con
  `auto` compara el estado del grafo con el cálculo previo. Si se separan, el
  test del runner lo ve.
