# ADR-0090 — El verificador da un veredicto por defecto y ahí se funden los repetidos

- **Estado:** Aceptado
- **Fecha:** 2026-12-31

Amplía el [ADR-0014](0014-criterio-de-merge-entre-personas.md), que sigue rigiendo en
`merge`. Sale del corte B de la
[096](../iniciativas/archivo/096-un-veredicto-por-sitio/spec.md).

## Contexto

`merge` solo une títulos idénticos, y cada persona redacta el suyo. En las siete
grabaciones completas, los 125 hallazgos que se verifican están en 42 sitios del código.
Cada uno gastaba su llamada, y dos copias del mismo defecto podían salir una `confirmed` y
otra `refuted`.

Unir por cercanía no vale: hay sitios con dos defectos reales distintos. Unir por parecido
de texto ya se descartó. Quien puede decir si dos hallazgos son el mismo es quien lee el
código.

## Decisión

- **Una llamada por sitio.** El verificador recibe todos los hallazgos del sitio y
  responde `defects`: cada defecto lleva los `ids` que lo describen y un veredicto. Un
  hallazgo solo usa el mismo contrato.
- **`verify` funde.** Los hallazgos de un defecto quedan en uno en `merged`, con las reglas
  del ADR-0014 para elegirlo (`_representative`). Los demás pasan a `merge_dropped`, y
  `verifications` conserva el veredicto de todos.
- **Ante la duda, separados.** Si la respuesta no nombra un hallazgo, o lo nombra en dos
  defectos, se le pide corregir una vez. Si insiste, ese hallazgo queda solo y `unproven`.
- **Sin veredicto no se esconde.** Un hallazgo que la respuesta no resuelve, o cuyo bucle
  cierra sin objeto final, se publica un escalón abajo también con `hold`. Si el cierre se
  devolvió para corregir y no llega otro, vale el devuelto.
- **Al fundir va delante el que ancla en una línea añadida**, y después el de más evidencia:
  los de un defecto pueden estar en sitios distintos y solo ese sale en línea. Lleva la
  confianza más alta del grupo. En `merge`, el ADR-0014 no cambia.
- **La señal de cuántas personas lo vieron no se pierde.** El orden del cupo suma las de
  los hallazgos fundidos (`seen_by`).
- **El puerto lo declara.** `SiteVerifierPort` añade `verify_site`. Con un puerto que solo
  tiene `verify`, el nodo va uno a uno y no funde nada.
- **La migración `0036` cambia el contrato publicado.** Sustituye el bloque de respuesta y
  conserva el resto del texto. Si una persona reescribió ese bloque, añade el nuevo al
  final.

## Consecuencias

- Un repetido ya no gasta llamada ni sale dos veces en la ficha.
- Un veredicto equivocado pesa más: no hay otra copia que lo compense.
- Los topes de lectura del verificador son por sitio. El mayor de las grabaciones tiene 15
  hallazgos (`l-despensa`), y ese es el máximo: uno mayor se parte en tramos seguidos, y
  cada tramo cuenta para el tope.
- El *prompt* cambia en todas las verificaciones. Las catorce grabaciones `grafo` y
  `completa` dejan de valer, y sin ellas no hay barrido.
- Un texto del verificador guardado antes de la `0036` no se puede volver a publicar tal
  cual: la validación pide `defects` e `ids`.

## Alternativas descartadas

- **Fundir en `merge` por cercanía.** Taparía defectos reales.
- **Un nodo aparte que agrupe.** Otra llamada, y agruparía sin haber leído.
- **Verificar solo la cabeza del sitio.** El segundo defecto no lo miraría nadie.
- **Contrato nuevo solo para sitios con varios hallazgos.** Invalidaría menos grabaciones
  a cambio de mantener dos contratos.
