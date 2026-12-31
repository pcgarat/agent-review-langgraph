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
- **El barrido adjunta veredictos por hallazgo.** `verifications` sigue indexado así, de
  modo que las grabaciones completas de hoy sirven hasta regrabar.

## Orden y dependencias

1. Corte A.
2. Traer a la rama los modelos baratos (migración `0034`), para no regrabar con los caros.
3. Corte B.
4. Regrabar `grafo` y `completa`, con la confirmación del gasto por una persona.

## Checkpoints

- **A.** 24 defectos de 24 en el barrido, con el P0 publicado.
- **B.** Un hallazgo por defecto en los casos medidos y ninguno perdido.
- **Cierre.** `make ci` en verde con las grabaciones nuevas.

## Riesgos

- **El A publica más falsos que el ADR-0088 solo** (10 frente a 4). Es el precio de no
  esconder defectos sin mirarlos. El B y las guías son los que tienen que bajarlo.
- **El gasto del verificador sube en el A** hasta que el B junte las llamadas.
