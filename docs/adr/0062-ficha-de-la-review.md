# ADR-0062 — La ficha enseña la ejecución, no las instrucciones

- **Estado:** Aceptado (la lista de herramientas del nodo elegido, enmendada por [ADR-0063](0063-acceso-del-nodo.md))
- **Fecha:** 2026-12-07

Spec: [061](../iniciativas/archivo/061-ficha-de-la-review/spec.md).

## Contexto

Con un nodo elegido, el panel derecho de una review enseñaba el plan de
herramientas y, sin nodo, la foto de los diales. Esa foto incluye
`node_prompts`: las instrucciones de las personas, que no son el resultado de
la ejecución. El gasto de tokens vivía en `tokens_spent` por persona y solo lo
escribía `reviewer`; el recorrido no lo copiaba al nodo, así que la ficha
decía que no había gasto. El verificador y el corrector gastan y no dejaban
rastro en el estado. El lienzo pintaba el mapa del código de hoy, no el grafo
con el que arrancó aquella review.

## Decisión

1. **El panel derecho es la ejecución.** Sin nodo: gasto en tokens, inicio,
   URL, rama, duración, lecturas, hallazgos y reintentos. Con nodo: cifras,
   lecturas, gasto y el texto de la salida. Las instrucciones no se pintan ahí.
   El registro no tiene precio: el gasto es el de tokens, no una moneda.
2. **`node_tokens` es el gasto por nodo.** El fan-out suma en `reviewer`. El
   verificador entra también en `tokens_spent`, porque gasta del presupuesto de
   la review. El fix solo entra en `node_tokens`: su contador es otro
   ([ADR-0019](0019-presupuesto-de-tokens-por-review.md)). Cero no se escribe.
   El recorrido cuelga de cada paso lo que ese paso escribió; un hilo anterior
   suma `tokens_spent` del revisor.
3. **`scope` guarda la forma del grafo** (`graph_shape`), la URL y la rama. La
   ficha pinta esos nodos. Uno que esta ejecución no llamó se ve apagado, del
   color del fondo. Sin forma guardada, el escritorio usa el mapa del motor.

## Consecuencias

- Un despliegue posterior no redibuja una review vieja con nodos nuevos, si
  aquella guardó la forma. Las que no, siguen con el mapa de hoy.
- El tope que se enseña es el de la review. El gasto puede pasarlo cuando el
  fix sumó lo suyo: son contadores distintos y la ficha no los resta.
- La salida de un paso es un texto acotado (hallazgos, veredictos, decisiones).
  No es el diff ni el estado entero.

## Alternativas descartadas

- **Meter el fix en `tokens_spent`.** El saldo de la review restaría un gasto
  que no sale de ese contador, y una review con arreglo parecería haber
  rebasado el tope por un bug.
- **Pintar solo los nodos que corrieron.** Se pierde el camino que el grafo
  tenía y no tomó. Apagarlos lo enseña sin confundirlos con un nodo en curso.
- **Inventar un coste en dinero.** El registro no declara precio. Un número en
  euros sería falso.
