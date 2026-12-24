# ADR-0077 — El resumen publica un cupo, no el cuaderno de las personas

- **Estado:** Aceptado
- **Fecha:** 2026-12-22

## Contexto

[ADR-0006](0006-publicacion-inline-primero-resumen-al-final.md) fija que el
comentario se publica inline primero y con un resumen al final. No limita qué
entra en el resumen. Con once personas, ese resumen acabó siendo el cuaderno
entero: en el [PR 107](https://github.com/pcgarat/agent-review-langgraph/pull/107)
llevaba los 65 hallazgos, ocho riesgos y ocho huecos de test por persona, la
profundidad, la intención y el roster. Seis de los 65 hallazgos eran reales.

El verificador que lee ([073](../iniciativas/archivo/073-verificador-que-lee/spec.md),
[ADR-0074](0074-el-gate-deja-en-hold-lo-que-no-se-pudo-verificar.md)) filtra.
Lo que no hay es un tope de lo que se enseña.

## Decisión

Extiende el 0006, que no se reescribe:

- El resumen publica como máximo **ocho bloques** cuya cabeza no es P0. Los
  bloques con cabeza P0 entran siempre. El cupo es una constante del código, no
  un dial.
- Un **bloque** son los publicables del mismo fichero con anclas a cinco líneas
  o menos, sean de la persona que sean. Ocupa un solo sitio, se pinta con el más
  grave y nombra las líneas de los demás. Solo la cabeza puede ir en línea.
  *(Matiz del 2026-12-23: la cabeza es el más grave de los que pueden
  publicarse enteros, y el escalón del veredicto cuenta si cualquier miembro
  está confirmado.)*
  *(Matiz del 2026-12-24: el cupo también une los bloques del mismo fichero
  en los que algún miembro de uno y algún miembro de otro dicen el mismo
  título, tras normalizar. `ranking.blocks` no cambia: la 073 sigue
  ordenando candidatos con los bloques de cercanía.
  [081](../iniciativas/archivo/081-mismo-hecho-un-solo-bloque/spec.md).)*
- **Orden:** primero lo confirmado leyendo (`verified_grounded`), después
  severidad efectiva, personas distintas del bloque y confianza. Fichero y línea
  desempatan. Es la misma función con la que la 073 ordena sus candidatos.
- La cabecera dice cuántos hallazgos entran, cuántos no y cuántos dejó el gate
  en `hold`. Lo que no entra sigue en `merged`.
- Las notas de las personas, la profundidad, la intención y el roster salen del
  comentario y se quedan en el estado. Los avisos de lo que no se revisó
  (cobertura parcial, fuente sin cubrir, presupuesto) se quedan en el comentario.
- Es igual en los grafos `llm` y `claude`.

## Consecuencias

- El comentario de un PR grande cabe en una pantalla, y el lector ve cuánto se
  quedó fuera.
- El cupo no hace más fiable lo que se publica: eso depende del verificador.
  Sin veredictos, el orden cae en la severidad.
- Las notas de las personas solo se pueden leer en el estado hasta que la ficha
  las enseñe.
- El gold set no cambia: el matcher lee `merged`, no el comentario
  ([ADR-0025](0025-matcher-del-gold-set-mide-el-defecto.md)).

## Alternativas descartadas

- **Un dial para el cupo.** Nadie va a medirlo en el primer corte. Si ocho no
  vale, se cambia la constante.
- **Dejar fuera la confianza 50.** En el 107 se habría perdido la mitad de los
  aciertos (tres de seis) para pasar del 7 % al 14 % de precisión.
- **Fundir por parecido del título.** El merge sigue siendo el de
  [ADR-0014](0014-criterio-de-merge-entre-personas.md). El bloque es solo de
  pintado. Fundir por sentido lo proponía la 072, retirada el 2026-12-22.
- **Ordenar solo por severidad.** En el 107 habría publicado ocho P2 falsos y
  ninguno de los seis reales, todos P3.
