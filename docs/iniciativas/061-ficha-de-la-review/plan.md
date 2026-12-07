Última modificación: 2026-12-07 | Creado: 2026-12-07

# Plan — Ficha de la review

## Overview

El gasto por nodo y la forma del grafo se escriben en el estado al correr.
El recorrido los lee. El escritorio deja de pintar la foto de diales en la
review y enseña esas cifras.

## Decisiones de implementación

- `node_tokens` usa el mismo reducer de suma que `tokens_spent`. Una clave por
  nodo, no por persona: el fan-out no se pisa.
- La salida se arma al leer el checkpointer, no se guarda otra vez en el
  estado. Así un hilo ya escrito también tiene texto si sus escrituras se
  entienden.
- El color apagado usa tokens de Ant Design, el mismo fondo del lienzo y texto
  cuaternario.

## Orden y dependencias

1. Estado y escritura de tokens, URL y forma.
2. Recorrido.
3. Escritorio.
4. Documentos vivos.

## Checkpoints

- **C1.** Un hilo de prueba deja `node_tokens` y `graph_shape`, y `read_trace`
  los devuelve.
- **C2.** El panel derecho y el lienzo pintan eso, y `tsc` pasa.

## Riesgos

Los de la spec. El más fácil de romper es restar el fix del presupuesto de la
review: por eso no entra en `tokens_spent`.
