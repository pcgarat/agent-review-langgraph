# ADR-0096 — La profundidad tiene un suelo que se calcula en código

- **Estado:** Aceptado
- **Fecha:** 2026-12-31

Matiza el [ADR-0068](0068-orquestador-en-el-grafo-llm.md). Sale de la
[099](../iniciativas/099-profundidad-y-verificador/spec.md).

## Contexto

Con orquestador, `depth` pregunta a un modelo si la review es `lite`, `focused` o `full`. Por
debajo de `full` corren tres personas como mucho. El mismo diff de 743 líneas salió `full` en una
pasada y `focused` en otra, y la parcial perdió un defecto que la completa había encontrado.

La guía de `depth` es la de la skill `ce-code-review`. Da por hechos unos suelos que calcula
`review-scope.py`, un script que el motor `claude` ejecuta y el grafo `llm` no. El modelo leía una
regla sobre un dato que nadie le daba.

## Decisión

`gate.depth_floor` calcula el suelo sobre el diff ya filtrado, y el nodo `depth` lo mira antes de
preguntar. Si lo hay, la review es `full` y no se llama al modelo. Hay tres motivos:

- 200 líneas cambiadas o más en ficheros de clase `code`;
- una migración: los patrones de `data_migration`, con los que añada el perfil;
- un fichero cuyos cambios no se pueden contar: binario, o sin parche en la respuesta del VCS.

Los tests y la documentación no cuentan en ninguno de los tres. Un fichero que `scope` ignora
tampoco, aunque llegue sin parche.

Por debajo del suelo decide el modelo, con una excepción: si el cambio toca un fichero de CI,
`lite` pasa a `focused`. El motivo queda en `review_depth_reason` («suelo: 743 líneas de código»).

El modelo no recibe las líneas contadas. Hacerlo cambiaría el *prompt* de `depth` en todos los
cambios pequeños, y no hay medida que diga que decide mejor.

## Consecuencias

- El mismo cambio grande siempre lo miran todos los revisores que admite la puerta.
- Un cambio sobre el suelo ahorra la llamada de `depth`, y gasta más si antes salía parcial: una
  review `focused` del PR 137 gastó 1,5 M de tokens y una `full`, 3,2 M.
- `data_migration` solo corre en `full`. Antes, una migración pequeña podía salir `focused` y su
  revisor no entraba.
- El suelo mira el tamaño, no el riesgo: un cambio de diez líneas en dinero depende del modelo.
- Una grabación del grafo que salió parcial y ahora pasa el suelo hay que regrabarla.
- Sin modelo de orquestador no cambia nada: ya corre como `full`.

## Alternativas descartadas

- **Reforzar la guía de `depth`.** El modelo seguiría estimando un número que se puede contar.
- **Ejecutar `review-scope.py`.** Necesita un clon y `git`; el diff ya está en el estado.
- **Un dial para el 200.** Los demás umbrales de la puerta son constantes, y nadie lo ha pedido.
- **Contar los tests.** Un cambio con muchos tests no es por eso más arriesgado.
- **Que cualquier binario sea suelo, como en la skill.** Una captura en `docs/` obligaría a una
  review completa.
