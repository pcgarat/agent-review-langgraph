Última modificación: 2026-12-08 | Creado: 2026-12-08

# Plan — Acceso del nodo

## Overview

Una función calcula las herramientas y el sandbox. El panel derecho de la
review y la sección Nodos la pintan. No hay cambio de servidor: el documento
de arranque y los modelos fijados ya viajan en la ficha.

## Decisiones de implementación

- La lista vive en `escritorio/src/config/nodeAccess.ts`. El panel y Nodos no
  la duplican.
- Si las personas del revisor comparten lista, se pinta una vez. Si no, una
  línea por persona.
- Un nodo que esta ejecución no llamó dice que no se ejecutó, y que no tuvo
  herramientas ni sandbox.
- El cupo de `read_diff` ausente no se supone 1: solo se anuncia si el
  documento trae un número mayor que 0.

## Orden y dependencias

1. La función y sus pruebas.
2. El panel derecho y la pantalla de lanzar, que ya usa el mismo detalle.
3. La sección Nodos.
4. Los documentos vivos.

## Checkpoints

- **C1.** `nodeAccess` y `nodeDetail` cubren revisor, verificador, corrector y
  Claude, con y sin documento de arranque.
- **C2.** El panel, el lanzamiento y Nodos pintan eso, y `tsc` pasa.

## Riesgos

Los de la spec. El más fácil de romper es rellenar una review vieja con lo
publicado ahora.
