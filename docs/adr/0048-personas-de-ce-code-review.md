# ADR-0048 — Las personas de ce-code-review entran en el fan-out

- **Estado:** Aceptado
- **Fecha:** 2026-12-05

## Contexto

El nodo `persona` ya reparte un `Send` por revisor con modelo. Solo había tres
personas LLM, y las tres compartían el mismo texto
([ADR-0047](0047-instrucciones-por-nodo.md)). La skill `ce-code-review` trae
más lentes (criterios, tests, rendimiento, contrato, migración, fiabilidad,
adversarial, comentarios previos, carreras de interfaz, Swift, superficie de
agente, conocimiento del repo y verificación de despliegue). Hacen falta en el
mismo grafo, con instrucciones editables, y un botón que las devuelva al texto
sembrado.

## Decisión

1. Cada persona de esa skill es un rol de `LlmReviewer` en el mismo fan-out.
   `arch` se queda: no está en la skill. El contrato de salida sigue siendo el
   JSON que el grafo ancla; la lente va delante, en el texto de fábrica.
2. Una persona entra en el reparto solo si tiene modelo (dial o binding). La
   migración `0009` no les asigna uno. El registro de fábrica tampoco.
3. `0009` añade los roles que faltan en `node_prompts` y sustituye el sistema
   compartido anterior. Un texto ya editado en el panel se conserva.
4. En el escritorio, «Restaurar valores» de la ficha copia el texto de fábrica
   de ese rol. Ese texto es el default del dial, el mismo que siembra la
   migración. Publicar sigue siendo un paso aparte. «Restaurar» del selector
   de modelo sigue volviendo a lo publicado, no al texto.

## Consecuencias

- Una review con las personas nuevas encendidas gasta el presupuesto compartido
  entre más ramas. El tope blando por persona baja al crecer N.
- `agent_native`, `learnings` y `deployment_verification` dejan de devolver
  prosa: el grafo solo incorpora hallazgos del contrato.
- El verificador no puede compartir modelo con ninguna persona encendida. Con
  más personas, esa comprobación alcanza a más roles.
- Una grabación de replay hecha con el texto compartido deja de casar en cuanto
  el texto publicado deja de ser el de entonces.

## Alternativas descartadas

- **Un nodo de grafo por persona.** El fan-out ya aísla el estado de cada rama.
  Otro nodo repetiría el mismo cierre.
- **Encenderlas todas con el modelo de `correctness`.** Cada review pagaría
  diecisiete pasadas sin que nadie lo hubiera pedido. El selector ya existe.
- **Dejar el markdown de las tres personas de prosa.** El merge no tiene dónde
  ponerlo. La lente cabe en el sistema; la salida tiene que ser el contrato.
