Última modificación: 2026-12-05 | Creado: 2026-12-05

# Plan: instrucciones de cada nodo con modelo

## Overview

Un dial documento guarda el sistema y el prefijo del prompt de cada rol. Los
adaptadores ensamblan con ese texto y siguen añadiendo el payload y el protocolo.
El escritorio los edita en la sección Nodos, con el selector de modelo que ya
existía y una página de ayuda por rol.

## Decisiones de implementación

- Los textos de fábrica salen de `agent_review.node_prompts`. El ensamblado de
  fábrica es byte a byte el de antes: `{max_findings}` se sustituye con
  `str.replace`, y la guarda del CLI se concatena detrás.
- El runner recibe el prompt de `cli` en `POST /run` (`instructions`). Vacío, usa
  la fábrica. No lee Postgres.
- La página de ayuda es un artículo en el panel de configuración, no un tooltip.
  El relato largo vive ahí; los documentos vivos solo nombran el dial.

## Orden y dependencias

1. Módulo, dial, migración `0008` y ensamblado en los adaptadores.
2. Cableado del worker y del runner.
3. Sección Nodos y páginas de ayuda.
4. ADR y documentos vivos.

## Checkpoints

- `pytest` de prompts, migraciones, panel y runner en verde.
- `npm test` y `tsc` del escritorio en verde.
- `make docs-check` en verde.

## Riesgos

El mismo de la spec: un prompt que conserva el marcador y cambia el esquema pasa
el `400` y el parser tira la salida. La página de ayuda dice qué claves espera
el contrato.
