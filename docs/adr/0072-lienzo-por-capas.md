# ADR-0072 — El lienzo coloca el grafo por capas

- **Estado:** Aceptado
- **Fecha:** 2026-12-12

Sustituye el mapa de píxeles de
[058 D4](../iniciativas/archivo/058-panel-de-control/spec.md). La fila de
personas sigue centrada en la columna
([ADR-0067](0067-revisores-en-linea.md)). La forma pintada sigue siendo la que
guardó `scope` ([ADR-0062](0062-ficha-de-la-review.md)).

## Contexto

El lienzo tenía una coordenada por nodo del grafo lineal. `depth`, `intent`,
`learnings_match`, `select` y `seams` no estaban: caían en el mismo punto y
encima de la fila de personas. Al dejar solo lo ejecutado, una fila con dos
pasos se trataba como cuadrados de persona y las cajas de 200 px se montaban.
Con las cajas unas encima de otras, las aristas no decían quién llama a quién.

## Decisión

1. **La capa es el camino más largo por las aristas.** Arriba llama a abajo.
   Las personas de una capa se centran en la columna. Un paso que comparte esa
   capa (`seams`) queda a su derecha. El retorno `fix_wait` → `fix_dispatch`
   no entra en la capa: es el bucle, y sigue saliendo por el lateral.
2. **Un atajo no cruza las cajas.** Si entre origen y destino hay otra capa,
   el trazo baja por un canal a la izquierda y va a trazos. La arista al paso
   siguiente sigue recta y continua. «Solo ejecutados» vuelve a colocar lo que
   queda.
3. **El mapa del motor nombra los nodos de hoy**, en el orden de `add_node`,
   sin coordenadas. Una forma guardada sigue ganando. Cada caja reserva su
   tamaño (paso 200×104, persona 120×120) para que medirla después no la
   estire sobre la de abajo.

## Consecuencias

- Una review con orquestador se lee en columna: alcance, profundidad,
  intención, soluciones, selección, la fila y fusión. El salto de `depth` a
  los revisores es el trazo discontinuo de la izquierda.
- Una review anterior, sin esos nodos, sigue siendo una columna. No se mueve
  al refrescar: la función no tiene estado.
- Hace falta el mismo ancho en la caja y en el cálculo. Si el texto no cabe,
  se recorta; no empuja a la caja de al lado.

## Alternativas descartadas

- **Seguir anotando coordenadas.** El siguiente nodo que el mapa no nombre
  vuelve a caer encima. Una forma guardada puede traer un id que el mapa de
  hoy no tiene.
- **Un layout de librería (`elk`, `dagre`).** Otra dependencia, y el dibujo
  dependía del motor de la librería. La 058 lo descartó por eso. Aquí la
  función es pura y el orden no cambia entre refrescos.
- **Pintar solo el camino que esta ejecución tomó.** Ya se descartó en
  [ADR-0062](0062-ficha-de-la-review.md): se pierde el arco que el grafo tenía
  y no usó. El trazo discontinuo separa el atajo del paso que sigue.
