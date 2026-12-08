Última modificación: 2026-12-08 | Creado: 2026-12-08

# Plan: gold set en el escritorio

## Overview

El caso se encola como review. El worker monta el VCS del directorio. El
escritorio reutiliza la ficha.

## Decisiones de implementación

- El cargador vive en `agent_review.goldset`, no en el harness: el worker no
  importa `tests/`.
- La imagen copia `tests/eval` para que el contenedor tenga los casos.
- El listado del escritorio se refresca con un evento al encolar. No hace falta
  un sondeo nuevo.

## Orden y dependencias

1. Cargar el caso y el adaptador.
2. El endpoint y el enlace del worker.
3. El botón y la apertura de fichas.

## Checkpoints

- **C1.** Un caso se carga y su VCS no escribe.
- **C2.** El POST encola y el worker no usa el VCS del despliegue.
- **C3.** Lanzar abre la ficha y el listado se entera.

## Riesgos

El mismo de la spec: el gasto de tokens y un worker que no se haya actualizado.
