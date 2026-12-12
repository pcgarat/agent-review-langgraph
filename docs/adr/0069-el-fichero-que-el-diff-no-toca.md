# ADR-0069 — El gold set distingue el fichero que el diff no toca

- **Estado:** Aceptado
- **Fecha:** 2026-12-12

## Contexto

[ADR-0066](0066-gold-set-sintetico.md) parte la dificultad en cuatro: `obvio`,
`local`, `cruce` y `sutil`. `cruce` exige que el otro dato esté en un fichero
que también entra en el diff. Un fallo cuyo contrato vive en un módulo que la
PR no modifica no cabe en esa lista: el diff no lo trae, y el lote que revisa
el fichero cambiado tampoco.

Eso es justo lo que una review por lotes o por grupos deja fuera. El revisor
tiene que abrir un fichero que no está en el parche. Sin una etiqueta que lo
nombre, el oráculo no puede exigir que ese fichero exista ni que el diff lo
haya dejado quieto.

## Decisión

1. Hay una quinta dificultad, `ajeno`. El otro dato está en `evidence_file`,
   ese fichero no aparece en el diff, y sus bytes son los mismos en
   `fixtures/base` y en `fixtures/head`. La frase de `evidence` aparece una
   sola vez. El ancla sigue siendo una línea añadida de un fichero que sí
   cambia.
2. `cruce` no se estira para cubrirlo. Si el otro fichero entra en el diff,
   la dificultad sigue siendo `cruce`.
3. `l-nomina` es el caso que la usa. También supera `llm_batch_max_chars`, así
   que con `entero` el revisor lo parte en lotes y con `auto` entran los
   grupos. No lleva `recorded.json`: no hay una medida contra un modelo.

## Consecuencias

- El test del oráculo rechaza un `ajeno` cuyo fichero sí cambió, o que no está
  en los dos árboles con el mismo texto.
- Sin herramientas de lectura, un `ajeno` no se puede ver. La corrida que
  pretenda medirlo lleva herramientas, igual que `local` y `cruce`.
- Abrir el fichero ajeno es el paso. Meter todos los contratos en un solo
  módulo haría que una lectura resolviera el caso entero; cada contrato va en
  el módulo que el código nuevo ya importa.

## Alternativas descartadas

- **Llamarlo `cruce` y relajar el test.** `cruce` dejaría de significar «el
  otro fichero también está en el diff». El número mezclaría dos pasos
  distintos.
- **Dejarlo en `sutil`.** `sutil` no dice dónde está la prueba. El fichero
  podría borrarse y la etiqueta seguiría cargando.
- **Poner el contrato en un comentario del diff.** Entonces el fallo se ve sin
  salir del lote, y no mide lo que se quería medir.
