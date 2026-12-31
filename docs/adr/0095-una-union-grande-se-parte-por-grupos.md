# ADR-0095 — Una unión de más de quince se parte por los grupos del agrupador

- **Estado:** Aceptado
- **Fecha:** 2026-12-31

Precisa el [ADR-0092](0092-un-agrupador-junto-a-la-cercania.md). Sale de la
[098](../iniciativas/archivo/098-anclar-unir-y-despues-descartar/spec.md).

## Contexto

Un sitio lleva quince hallazgos como mucho. El ADR-0092 decía que, si al sumar cercanía y
agrupador se pasaba, esos hallazgos volvían a la cercanía. Pero un grupo une sitios enteros,
y varios grupos pequeños se encadenan: en el PR 137, seis grupos de dos a cinco hallazgos
sumaban 27. Se deshicieron los seis, y el agrupador no sirvió de nada justo en la review con
más repetidos.

## Decisión

- **Se parte, no se deshace.** Cada grupo del agrupador que cruza sitios forma el suyo. Lo que
  no está en ninguno se queda con su cercanía.
- **Un grupo que por sí solo pasa de quince** se parte en tramos seguidos por fichero y línea,
  como ya se hacía con la cercanía.
- **Se conserva el tope de quince** y todo lo demás del ADR-0092.

## Consecuencias

- Al partir, dos hallazgos cercanos pueden acabar en sitios distintos, porque el agrupador
  pesa más. El reparto puede dejar más sitios que la cercanía sola; el log lo dice.
- En el PR 137, con el anclaje del
  [ADR-0094](0094-l0-ancla-y-no-descarta.md), los candidatos pasan de 13 sitios a 7 sin que
  ninguno llegue a quince. La partición queda para reviews con más hallazgos.

## Alternativas descartadas

- **Subir el tope.** Un sitio enorme es una sola llamada con demasiado que juzgar.
- **Quitar grupos hasta que quepa.** Hay que elegir cuál se pierde, y no hay con qué.
