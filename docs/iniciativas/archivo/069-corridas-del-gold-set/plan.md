Última modificación: 2026-12-12 | Creado: 2026-12-12

# Plan: corridas del gold set

## Overview

Un puerto `EvalRunStore` guarda la corrida. La memoria lo prueba. Postgres es
el de `web` y el del worker, con la migración 23. El CLI escribe al terminar
si la base responde. El lanzamiento abre la corrida antes de encolar, y el
worker cierra cada celda al terminar el hilo o al mandarlo a la DLQ. El
escritorio lista y abre la ficha que ya existe.

## Decisiones de implementación

- **El dominio vive en `src/agent_review/eval_runs.py`.** Atribución, hash del
  código, conclusión y los dos almacenes. No importa el harness: el matcher
  sigue en `tests/eval`.
- **Quien puntúa es `src/agent_review/eval_score.py`.** Carga el harness por
  la carpeta que ya copia la imagen (`tests/eval`) y llama a `match` y
  `compare`. El worker y el CLI lo usan. Un fallo de esta capa no tumba la
  review ni cambia el código de salida de `make eval`.
- **La foto de una muestra se congela en la primera celda que cierra el
  worker**, con los diales con los que montó ese job. El clic solo abre la
  corrida: entre el clic y el arranque alguien puede publicar, y la foto tiene
  que ser la del grafo que corrió. Una segunda celda no la reescribe.
- **El CLI cierra la corrida de una vez**, al acabar el comando. `report` es
  `eval` y `banco` es `banco`. `record`, `live` y `buscar` no guardan.
- **`eval_run_id` va en `ReviewRequest`.** Vacío en una review que no es una
  corrida. Un job viejo sin el campo sigue validando.

## Orden y dependencias

```mermaid
flowchart LR
  dominio["T1 dominio"] --> cli["T2 CLI"]
  dominio --> score["T3 puntuación"]
  score --> worker["T4 worker y lanzamiento"]
  worker --> api["T5 API"]
  api --> desk["T6 escritorio"]
  desk --> docs["T7 documentos"]
```

## Checkpoints

- Tras T1: la atribución de un `ajeno` sin herramientas es `invisible`, una
  trampa es `trampa`, y cien corridas dejan fuera la más antigua. Sin base.
- Tras T3: un informe del harness se guarda y `compare()` contra la guardia
  no cambia la conclusión `muestra`.
- Tras T5: `POST /api/goldset/launch` devuelve `run_id` y un caso en la DLQ
  no tiene recall.
- Final: el escritorio abre la ficha desde una celda. `make ci` no llama al
  proveedor. `make docs-check` en verde.

## Riesgos

- **Importar `harness` desde el paquete colisiona con otro módulo.** Se mete
  `tests/eval` al principio de `sys.path` solo dentro de `eval_score`, y solo
  si el directorio existe.
- **Cerrar la corrida dos veces.** `close_cell` no reabre una celda cerrada, y
  el cierre de la corrida es una transacción sobre su fila.
- **`l-nomina` sin grabación marca toda la guardia como inválida.** La
  enmienda de la spec lo deja fuera de la conclusión si hay otra celda con
  informe.
