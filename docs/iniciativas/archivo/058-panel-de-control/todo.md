Última modificación: 2026-12-07 | Creado: 2026-12-07

# Todo: panel de control en el escritorio

Spec implementada el 2026-12-07.

## Bloque 1 — el puesto

- [x] **PC1** Cambiar de modo guarda y restaura dos disposiciones (`schemaVersion` 5). Panel de control muestra Lanzar, Reviews y Bandeja y oculta Revisión, Grafo y Despliegue. Al volver, al revés. El hueco `desk` deja de maximizarse.

Checkpoint: `npm test` de `layout` y `make escritorio-check`.

## Bloque 2 — el grafo

- [x] **PC2** Proyección pura: nodos, aristas y fase a partir del motor y de la traza. Un mapa de posiciones por motor. El de `claude` no incluye los nodos que ese grafo no tiene. El revisor nombra personas y no se parte en cajas.
- [x] **PC3** Lienzo con `@xyflow/react`. Nodos quietos, botones de zoom y encajar, colores por tokens. Sirve tanto para un grafo pendiente como para uno con fases.

Checkpoint: `npm test` de la proyección.

## Bloque 3 — la foto

- [x] **PC4** `GET /api/reviews/{key}` incluye `launch` con el documento del primer tramo, leído por número de revisión. Sin tramo, o sin esa fila, `launch` es nulo.

Checkpoint: `pytest tests/test_web_review_detail.py`.

## Bloque 4 — lanzar y listar

- [x] **PC5** La ficha de Lanzar pide la URL encima del grafo y encola con `POST /api/launch`. El grafo es el del motor publicado y se queda con el alto restante. El lector no tiene el botón.
- [x] **PC6** La pestaña Reviews lista en «En curso y últimas» y filtra por en cola, en marcha, pausa humana, pausa de fix, aparcadas, descartes y terminadas. Un descarte se cuenta aunque el filtro no esté elegido.

Checkpoint: `npm test` del listado.

## Bloque 5 — la ficha

- [x] **PC7** Elegir una review abre, en la ficha principal, el estado, el grafo con fases, la foto (diales de fábrica cerrados) y el diario. Elegir otra sustituye esa ficha. Sin `launch`, el texto dice que saldrá con lo publicado ahora.
- [x] **PC8** El botón derecho y el teclado ofrecen **Abrir en pestaña nueva**. La pestaña es esa review entera y la ficha principal sigue al listado.

Checkpoint: `make escritorio-check`.

## Bloque 6 — nodo y bandeja

- [x] **PC9** Pinchar un nodo hecho enseña cifras, lecturas y gasto. Pinchar uno pendiente enseña las herramientas y los topes de lectura publicados para ese nodo. Un control vuelve a la foto.
- [x] **PC10** La Bandeja lista las pausas humanas, decide con el `POST` que ya existe y muestra el número en la pestaña. Una pausa de fix no entra. Desde una review en pausa humana se llega a su decisión.

Checkpoint: `npm test` de la Bandeja y del detalle de nodo.

## Bloque 7 — comandos y canales

- [x] **PC11** Cancelar, reintentar y olvidar en el estado de la review, solo para el operador. El lector ve la ficha sin esos botones.
- [x] **PC12** El panel del log abre por el diario. Consola, razonamiento y transcripción de Claude son segmentos del mismo panel, solo cuando el detalle dice que existen.

Checkpoint: `npm test` de los segmentos y de los comandos.

## Bloque 8 — una sola interfaz

- [x] **PC13** Quitar `frontend/`. `web` deja de servir ese build y `make ci` deja de pasar por `frontend-ci`. Arquitectura, operación y desarrollo dicen que el escritorio es la interfaz.

Checkpoint: `make ci` y `make docs-check`.
