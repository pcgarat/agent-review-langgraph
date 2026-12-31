Última modificación: 2026-12-31 | Creado: 2026-12-31

# Plan: el verificador dice si es verdad y si merece un comentario

## Overview

Un campo nuevo en la respuesta del verificador, una regla en la política y un paso que
completa citas. Va en la rama de la 096 y se graba con ella. Las tareas están en el
[todo](todo.md); el porqué, en la [spec](spec.md).

## Decisiones de implementación

- **`impact` viaja en `VerificationResult`** y vacío vale `failure`: lo guardado antes se lee
  igual.
- **La regla vive en la política**, no en `verify`: el verificador informa y el gate decide.
- **Lo grave se protege en dos sitios.** `_settle` borra el `impact` del defecto si alguno de
  los suyos es `P0` o de un tema protegido, y el gate lo vuelve a mirar.
- **Las citas se completan en el adaptador**, que tiene el lector. `_adjudicate` no cambia de
  regla: recibe citas mejores.
- **El diff al leer lo pone un lector que envuelve al del verificador**, así que las personas leen
  igual que antes.
- **`undecided` viaja en `VerificationResult`**, para distinguir «no lo sé» de un veredicto que
  cayó por la cita. La política lo reconoce por un motivo fijo, como con el escenario.

## Orden y dependencias

1. Contrato, política, citas, migración `0037` y documentos.
2. Prueba en el PR 107 con el modelo barato, antes de regrabar.
3. Regrabar y medir con la [096](../096-un-veredicto-por-sitio/todo.md) (VS9 y VS10).

4. La enmienda (D10 a D14) y otra regrabación. Primero se midió con un prototipo fuera del repo.

## Checkpoints

- **Código.** Tests en verde, salvo los que dependen de las grabaciones.
- **Prueba.** El defecto real del PR 107 se publica y los de criterio bajan.
- **Cierre.** Ninguno de los 24 defectos del gold set se queda fuera por su `impact`.

## Riesgos

- **Esconder un fallo real.** Es lo que mira el checkpoint de cierre.
