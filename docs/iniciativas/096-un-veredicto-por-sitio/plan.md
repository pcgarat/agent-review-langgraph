Última modificación: 2026-12-31 | Creado: 2026-12-31

# Plan: un sitio del código, un veredicto

## Overview

Dos cortes. El A no cambia lo que se pregunta al modelo: cambia qué hallazgos se verifican
y qué se hace con un confirmado mal escrito. El B cambia el contrato del verificador y
funde los repetidos. Se regraba una vez, al final. Las tareas están en el [todo](todo.md);
el porqué, en la [spec](spec.md).

## Decisiones de implementación

- **El sitio sale de `ranking.blocks` sobre los candidatos**, no sobre `merged`: un
  hallazgo que no se verifica no junta dos sitios.
- **La marca del confirmado es un campo de `VerificationResult`** con valor por defecto, así
  que un checkpoint o una grabación de antes se leen igual.
- **En el B, un grupo de uno usa el mismo contrato.** No hay dos formas de preguntar.
- **`verifications` sigue indexado por hallazgo** y lleva `defect_ids`, de modo que el
  barrido y el examen reproducen también la fusión.
- **El contrato publicado se cambia con la migración `0036`**, que conserva lo editado.
- **Las grabaciones de hoy no sirven con el contrato nuevo.** La fusión se mide antes de
  regrabar con los veredictos grabados y las etiquetas del gold set.

- **El agrupador se llama dentro de `verify`, una vez.** De sus grupos salen el tope y las
  llamadas. En el banco sus dos pasadas van en serie, para que la grabación se reproduzca.
- **El barrido y el examen no reproducen su llamada, sino sus grupos.** Otra variante tiene
  otros candidatos y su *prompt* no casaría.

## Orden y dependencias

1. Corte A.
2. Corte B.
3. Traer a la rama los modelos baratos (migración `0034`), para no regrabar con los caros.
4. El agrupador (enmienda, D8–D12): cambia lo que recibe el verificador, así que va antes.
5. Regrabar los siete casos en `grafo` y `completa`, con la confirmación del gasto por una persona.

## Checkpoints

- **A.** 24 defectos de 24 en el barrido, con el P0 publicado.
- **B.** Un hallazgo por defecto en los casos medidos y ninguno perdido.
- **Cierre.** `make ci` en verde con las grabaciones nuevas.

## Riesgos

- **El A publica más falsos que el ADR-0088 solo** (10 frente a 4). Es el precio de no
  esconder defectos sin mirarlos. El B y las guías son los que tienen que bajarlo.
- **El gasto del verificador sube en el A** hasta que el B junte las llamadas.
