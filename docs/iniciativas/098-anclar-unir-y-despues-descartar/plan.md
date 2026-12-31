Última modificación: 2026-12-31 | Creado: 2026-12-31

# Plan: anclar, unir y después descartar

## Overview

Cinco bloques. A y B cambian qué llega al verificador y con qué línea; C, qué se admite de la
persona de comentarios anteriores; D, solo lo que se cuenta; E mide el resultado. Las tareas
están en el [todo](todo.md) y el porqué, en la [spec](spec.md).

## Decisiones de implementación

- **Lo que está sin ancla viaja fuera de `Finding`**, en un campo de estado por id, como
  `requires_verification`. El contrato de los hallazgos no cambia.
- **Los comentarios pasan de texto a `ReviewComment`.** Un checkpoint anterior, con textos
  sueltos, se sigue leyendo.
- **El número de comentario sale de la evidencia** («Comentario N»), que es como la persona ya
  los cita. Si no lo pone, vale la cita de cualquier fichero comentado.
- **La guía de `previous_comments` pasa a ser nuestra**, como la de `arch`. La de la skill se
  queda para el CLI, que sí tiene `gh`. Una migración cambia solo la sección que lo pide.
- **El recuento es una función pura del estado**, la misma para la ficha y para el historial.

## Orden y dependencias

1. A y B.
2. C. No cambia ninguna grabación: en el gold set no hay comentarios de review.
3. D. No depende de los anteriores.
4. Rehacer las grabaciones, con la confirmación del gasto por una persona, y mergear.
5. E, con el código ya desplegado.

## Checkpoints

- **A y B.** Ningún hallazgo guardado del PR 137 en una línea sin contenido.
- **C.** Los diez hallazgos de `previous_comments` de la review del 31 se rechazan.
- **D.** La ficha de esa review dice 7 publicados de 31.
- **Merge.** `make ci` en verde con las seis grabaciones nuevas.

## Riesgos

- C descarta un «sigue pendiente» cierto si no cita el fichero del comentario. Queda en
  `discarded` con su motivo.
- Las grabaciones se hacen después de C y D para no pagarlas dos veces.
