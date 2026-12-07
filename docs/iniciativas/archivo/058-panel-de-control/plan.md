Última modificación: 2026-12-07 | Creado: 2026-12-07

# Plan: panel de control en el escritorio

## Overview

El modo Panel de control deja de ser el hueco `desk` y pasa a ser el puesto de
operación: Lanzar, Reviews y Bandeja a la izquierda, y a la derecha el grafo o
la review. El grafo se dibuja con React Flow, con un mapa fijo por motor. La
foto de parámetros es el documento del primer tramo, leído del historial. La
SPA se retira cuando el escritorio cubre lo que ella hace. La spec quedó
aprobada el 2026-12-07.

## Decisiones de implementación

- **Cada modo guarda su disposición.** Dockview no oculta pestañas. Al cambiar
  de modo se vuelca el dock actual en su hueco y se restaura el otro.
  `StoredLayout` pasa a guardar `area` y los dos docks (`config` y `desk`) con
  `schemaVersion` 5. Una disposición de la versión 4, o una a medias, cae a la
  de por defecto de ese modo. El borrador de Configuración sigue en el
  contexto del espacio de trabajo: cambiar de modo no lo tira. La review
  abierta y las pestañas de reviews viven en el dock de `desk`, así que
  sobreviven una ida a Configuración y una recarga.
- **El formulario va encima del grafo.** La pestaña Lanzar abre la ficha. En
  esa ficha, la URL y el botón **Lanzar review** son la primera fila, y el
  grafo ocupa el alto que queda (`min-height: 0` en el lienzo). La fila no
  crece: un campo y un botón. La pestaña izquierda no repite el formulario;
  dice el motor publicado, para que la columna no quede en blanco cuando no
  hay listado.
- **Reviews y Bandeja listan a la izquierda y abren a la derecha.** Elegir una
  fila activa la ficha principal (`review` o `decision`). **Abrir en pestaña
  nueva** añade otro panel `review` en el mismo grupo, con la clave en los
  `params`, y no cambia la ficha que sigue al listado. El rótulo del menú es el
  de las secciones: `Abrir en pestaña nueva`. El teclado llega igual que en
  `SectionNav`.
- **Dentro de la review, un `Splitter`.** Grafo a un lado, foto o detalle del
  nodo al otro, y el log debajo. No se monta un `DockviewReact` dentro del
  panel. El log hace scroll en su zona.
- **El grafo es dato antes que lienzo.** Una función pura, dado el motor y la
  traza (o nada, en Lanzar), devuelve nodos, aristas y fase. Las posiciones
  están en un mapa por motor, el de `llm` y el de `claude`, sacados de
  arquitectura §3. El de `claude` no tiene `verify`, `policy` ni los nodos de
  fix. Las personas no son cajas: el nodo revisor lleva sus nombres. React Flow
  (`@xyflow/react`, compatible con React 19) solo pinta. `nodesDraggable` y
  `nodesConnectable` van apagados. Acercar, alejar y encajar son botones. Los
  colores salen de los tokens de Ant Design.
- **La foto viaja en la ficha, no en otro GET.** `GET /api/reviews/{key}` gana
  `launch`: revisión, fecha, actor y documento del primer `dial_segments`,
  leídos con una consulta por número de revisión. `None` si el worker aún no
  tomó el job o si esa revisión ya no está en el historial. El cliente, en ese
  caso, dice que saldrá con lo publicado ahora y usa el documento que el
  escritorio ya tiene. No se llama a `history()` entero. No se copia el
  documento al checkpoint. Los diales iguales a fábrica se agrupan cerrados,
  con el mismo criterio que el panel de control usa hoy para contar apartados.
- **Los canales extra son segmentos del log.** El diario (notas y journal) es
  el segmento inicial. Consola, razonamiento y transcripción de Claude se
  añaden solo si el detalle dice que existen, reusando los SSE que ya sirve
  `web`. Un segmento ausente no se pinta.
- **La Bandeja no reimplementa el contrato.** `GET /api/bandeja` y
  `POST /api/bandeja/{key}/decision`. El número de la pestaña sale de esa
  misma respuesta. Una pausa de fix no se lista ahí.
- **El lector no ve los botones.** Lanzar, cancelar, reintentar, olvidar y
  decidir comprueban el rol que la sesión ya trae. Los `POST` siguen exigiendo
  operador en el servidor; la interfaz no es la única barrera.
- **La SPA se quita al final.** `frontend/` sale cuando PC1–PC12 están hechas.
  `web` deja de servir ese build. `make ci` deja de llamar a `frontend-ci`.
  Arquitectura, operación y desarrollo se corrigen en ese mismo corte, no
  antes: hasta entonces siguen diciendo que el escritorio no sustituye a la SPA.

## Orden y dependencias

1. El cambio de modo y la disposición versionada, con la ficha de la derecha
   todavía vacía. Sin esto, cada pantalla no tiene dónde vivir.
2. La proyección del grafo, pura, y después el lienzo. Lanzar y la ficha lo
   comparten.
3. `launch` en el detalle de la review. La foto de la ficha lo necesita; Lanzar
   no.
4. Lanzar, luego el listado, luego la ficha (estado, grafo con fases, foto y
   diario) y la pestaña nueva.
5. El detalle del nodo, la Bandeja, los comandos y los segmentos del log.
6. Retirar la SPA y poner al día los documentos vivos.

```mermaid
flowchart TD
  modo[PC1 modos]
  proyeccion[PC2 proyeccion]
  lienzo[PC3 lienzo]
  foto[PC4 launch en la ficha]
  lanzar[PC5 Lanzar]
  lista[PC6 listado]
  ficha[PC7 ficha]
  pestana[PC8 pestaña nueva]
  nodo[PC9 detalle de nodo]
  bandeja[PC10 Bandeja]
  comandos[PC11 comandos]
  canales[PC12 segmentos del log]
  spa[PC13 retirada de la SPA]
  modo --> lanzar
  modo --> lista
  modo --> bandeja
  proyeccion --> lienzo
  lienzo --> lanzar
  lienzo --> ficha
  foto --> ficha
  lista --> ficha
  ficha --> pestana
  ficha --> nodo
  ficha --> comandos
  ficha --> canales
  bandeja --> spa
  pestana --> spa
  nodo --> spa
  comandos --> spa
  canales --> spa
  lanzar --> spa
```

PC4 puede ir en paralelo con PC2 y PC3. PC10 puede ir en paralelo con PC7 en
cuanto PC1 está hecho: no comparte componentes con la ficha.

## Checkpoints

- Tras PC1: `npm test` de `layout` y `make escritorio-check`. Cambiar de modo
  oculta las pestañas del otro. Recargar conserva el modo.
- Tras PC3: `npm test` de la proyección. Los dos motores no comparten mapa. Un
  nodo no se puede arrastrar.
- Tras PC4: `pytest tests/test_web_review_detail.py`. Una review con dos tramos
  devuelve el documento del primero.
- Tras PC6: `npm test` del listado. «En curso y últimas» es la vista inicial y
  un descarte se cuenta aunque el filtro no esté elegido.
- Tras PC8: `make escritorio-check`. Abrir en pestaña nueva deja la ficha
  principal siguiendo al listado.
- Tras PC12: el diario, la consola, el razonamiento y Claude se prueban con el
  contrato que ya tiene la ficha (presente o ausente). El lector no ve botones
  de comando.
- Tras PC13: `make ci` y `make docs-check`. No queda `frontend/`.

## Riesgos

| Riesgo | Qué se hace |
|---|---|
| Restaurar un modo desmonta el otro y se pierde una review abierta | Cada modo tiene su dock en el mismo objeto guardado. El borrador de configuración no vive en el panel |
| `fromJSON` al cambiar de modo parpadea | Se acepta. No se mantienen dos docks montados: Dockview no esconde un grupo |
| El historial completo viaja al abrir una review | Una consulta por revisión. Si la fila no está, `launch` es `None` y el texto lo dice |
| React Flow captura el arrastre del panel | Nodos fijos. El arrastre del lienzo ocurre dentro del `Splitter` |
| El formulario le come el alto al grafo | Es una sola fila. El lienzo se queda con el resto y puede encogerse sin empujar la fila fuera de la ficha |
| Se retira la SPA con un canal a medias | PC13 es la última tarea y el criterio de la spec enumera consola, razonamiento, Claude, comandos y el rol lector |
