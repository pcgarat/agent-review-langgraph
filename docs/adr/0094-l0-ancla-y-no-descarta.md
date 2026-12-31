# ADR-0094 — L0 ancla; el descarte va después de la unión

- **Estado:** Aceptado
- **Fecha:** 2026-12-31

Precisa el [ADR-0021](0021-cascada-de-verificacion-del-hallazgo.md) y amplía el
[ADR-0074](0074-el-gate-deja-en-hold-lo-que-no-se-pudo-verificar.md). Sale de la
[098](../iniciativas/archivo/098-anclar-unir-y-despues-descartar/spec.md).

## Contexto

L0 tiraba un hallazgo si su primera cita no estaba en el diff. Eso pasaba dentro de cada
persona, antes de saber si otra había visto lo mismo y lo había citado bien. En el PR 137, el
motor `claude` perdió así dos `P1` reales.

Además, bastaba con que la línea del diff estuviera contenida en la cita, y se tomaba la
primera. Un `)` suelto lo cumple casi siempre: 23 de los 37 hallazgos de una review acabaron
en una línea así.

## Decisión

- **L0 dice dónde está el hallazgo, no si vale.** Si ninguna cita está en el diff, sigue con
  la línea del modelo y un motivo en `unanchored`.
- **El ancla es la línea que más se parece y, a igualdad, la más cercana a la citada.** Una
  línea con menos de cuatro letras o cifras no ancla por estar contenida en la cita.
- **Solo se descarta lo que no se puede situar:** sin línea o, en el motor `llm`, con una ruta
  que no está en el diff.
- **Al unirse, manda el anclado.** Uno sin ancla no se une por cercanía, solo por el
  agrupador.
- **Solo, tiene que confirmarlo el verificador.** Si no, no se publica (`gate:unanchored`).
  Confirmado, va al resumen y nunca a una línea.
- **En el motor `claude` decide la persona,** con el aviso en la tarjeta: ahí no hay unión ni
  verificador.

## Consecuencias

- Un hallazgo grave que cita mal y que el verificador no llegó a mirar no se publica, a
  diferencia de uno anclado, que sale un escalón abajo. Antes tampoco salía; ahora se ve en
  la ficha con su motivo.
- Cambian las líneas que ven el cuaderno, el agrupador y el verificador: hay grabaciones del
  gold set que regrabar.

## Alternativas descartadas

- **Seguir descartando antes, probando todas las citas.** Recupera parte, pero sigue tirando
  hallazgos sin saber si otro los sostiene.
- **Publicarlo degradado si nadie lo confirma.** Nadie ha visto en el código lo que afirma.
- **Moverlo a la línea añadida más cercana.** Es lo que la 008 quitó: comenta donde no es.
