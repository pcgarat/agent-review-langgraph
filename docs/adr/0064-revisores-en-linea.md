# ADR-0064 — Cada persona del revisor es un cuadrado

- **Estado:** Aceptado
- **Fecha:** 2026-12-08

Enmienda el dibujo del nodo `reviewer` de
[ADR-0062](0062-ficha-de-la-review.md). El grafo que `scope` guarda sigue siendo
uno: la ficha abre esa caja al pintarla. No cambia el fan-out.

## Contexto

El lienzo dibujaba un solo nodo `reviewer` y metía dentro los nombres de las
personas con modelo. Elegirlo enseñaba la suma del fan-out y, en razonamiento,
todas las personas a la vez. No había forma de ver lo que hizo una sola.

La puerta de entrada decide después, con el diff, quién entra. En el
lanzamiento esa decisión aún no existe.

## Decisión

1. **Un cuadrado por persona, en fila.** Sustituye al nodo `reviewer` cuando
   hay personas con modelo. La fila se centra sobre la columna del grafo. Las
   aristas de `scope` y de `merge` se abren hacia cada cuadrado. El motor
   `claude` sigue con un solo revisor.
2. **Elegir un cuadrado aísla a esa persona.** El panel derecho enseña sus
   cifras, lecturas, gasto, salida, herramientas y sandbox. El razonamiento
   enseña solo los lotes de ese rol. El tiempo del cuadrado es el del paso
   `reviewer`: las ramas comparten ese reloj. Los tokens salen de
   `tokens_spent`. La caché y los cortes de stream se escriben con la clave de
   la persona; un hilo anterior los sumó en `reviewer` y el cuadrado no inventa
   la parte.
3. **Quien no corrió se ve más transparente.** `executed: false` (la puerta no
   la dejó entrar, o el revisor ya cerró y no hay rastro) usa la fase apagada
   y una opacidad menor. Sin traza, los cuadrados quedan pendientes, igual que
   el resto del grafo. Una persona que corrió y no estaba en la lista de
   modelos (la estática) se añade al final de la fila.

## Consecuencias

- `graph_shape` no gana un nodo por persona. Un despliegue posterior sigue
  pintando la forma guardada y la abre al dibujarla.
- `node_tokens` sigue sumando el fan-out en la clave `reviewer`. El diario
  sigue contando un solo paso `reviewer`.
- La caché nueva ya no cabe en una sola clave. Quien sume el canal obtiene el
  mismo total.

## Alternativas descartadas

- **Dejar los nombres dentro de una caja.** No se puede elegir una persona ni
  ver solo su razonamiento.
- **Una columna de cajas bajo el revisor.** Alarga el grafo con cada persona.
  La fila cabe en el hueco que ya separaba al revisor del merge.
- **Dibujar el cuadrado solo cuando la review ya corrió.** El lanzamiento y la
  ficha enseñarían dos grafos. En el lanzamiento los cuadrados están
  pendientes; la transparencia llega cuando se sabe que no entraron.
