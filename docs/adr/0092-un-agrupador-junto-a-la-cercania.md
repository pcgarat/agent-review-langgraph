# ADR-0092 — Un modelo propone los repetidos que la cercanía no ve

- **Estado:** Aceptado
- **Fecha:** 2026-12-31

Amplía el [ADR-0089](0089-el-tope-cuenta-sitios.md) y el
[ADR-0090](0090-un-veredicto-por-defecto.md). Sale de la enmienda de la
[096](../iniciativas/archivo/096-un-veredicto-por-sitio/spec.md).

## Contexto

El verificador solo puede fundir lo que recibe junto, y recibía los hallazgos a cinco líneas
o menos. Un defecto contado en su causa y en el sitio donde se nota salía dos veces. En el
PR 107, la cercanía junta 2 de las 5 parejas repetidas.

Un modelo que lee solo los hallazgos junta las 5 en tres de las cuatro uniones medidas, y 3
en la otra, sin mezclar ninguna. Pero no puede sustituir a la cercanía: el tope cuenta
grupos, y en el PR 107 dejaría 26, con 6 fuera. Con `hold`, esos no se publican.

## Decisión

- **Se suman.** Un sitio son los hallazgos unidos por cercanía o por el agrupador. En el
  PR 107 son 14.
- **El agrupador propone; el verificador decide.** Solo se funde lo que él pone en un mismo
  defecto. `verify_site` admite varios ficheros y recibe el *hunk* de cada uno.
- **Dos pasadas iguales, a la vez, y se unen.** El modelo no junta siempre lo mismo. Con
  menos de dos candidatos no se llama.
- **Nunca para la review.** Un error, una respuesta que no se entiende o falta de
  presupuesto dejan la cercanía. También un error transitorio, que en otras llamadas
  repite el nodo.
- **Quince hallazgos por grupo como mucho.** Si al sumar se pasa, esos van por cercanía.
- **Dial propio, `llm_model_grouper`**, con `deepseek-v4-flash-revisor` de fábrica, que es
  con el que se midió. `off` vuelve a la cercanía. Gasta del contador del verificador.
- **La migración `0038`** pone el dial, en `off` si el registro publicado no declara ese
  modelo, y cambia la primera frase del contrato del verificador, que daba por hecho un solo
  sitio.

## Consecuencias

- Cuesta entre 0,1 y 0,3 créditos por review y añade lo que tarde la pasada más lenta: de 2
  a 67 segundos.
- Un defecto fundido entre dos ficheros se comenta en uno. El otro queda en
  `merge_dropped`.
- Sus llamadas entran en las grabaciones: cambiar su instrucción obliga a regrabar. El
  barrido y el examen no lo llaman; repiten los grupos grabados, porque otra variante tiene
  otros candidatos. Por eso una grabación completa con una pasada fallida no vale.

## Alternativas descartadas

- **Solo el agrupador.** Deja más grupos que el tope admite.
- **Un nodo aparte.** El tope, las llamadas y la fusión viven en `verify`, y el reparto no
  le sirve a nadie más.
- **Fundir lo que diga el agrupador.** No lee el código, y en el PR 151 mezcló una pareja en
  dos de las cuatro uniones.
- **Otros modelos** (`deepseek-v4-flash` sin razonar, `glm5.3-flash`, `glm5.4`,
  `qwen4-max`). Mezclan más, juntan menos o cuestan más sin mejorar.
