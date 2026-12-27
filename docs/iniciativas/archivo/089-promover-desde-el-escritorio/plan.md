Última modificación: 2026-12-27 | Creado: 2026-12-27

# Plan: las candidatas se hacen oficiales desde el escritorio

## Overview

Tres bloques. El primero deja que `web` escriba el gold set y que
`stack-status` haga el commit de un solo `recorded*.json`. El segundo añade
la vista previa y el push de la rama, con el agente SSH. El tercero pinta
los dos botones y pone al día la ayuda y los documentos vivos. El orden
está en el [todo](todo.md); el qué y el porqué, en la [spec](spec.md).

## Decisiones de implementación

- **`web` escribe; `stack-status` commitea.** `promote()` ya vive en
  `eval_jobs` y `web` ya tiene Postgres. Meter el commit en `web` pediría
  montarle `.git`. `stack-status` ya monta el repo; se le abre escritura
  solo en `.git` y en `tests/eval/gold`.
- **Comprobar el commit antes de escribir.** Si no hay identidad de git o
  hay un merge a medias, no se toca el caso.
- **`git commit -- <path>`** para que un índice con otras cosas preparadas
  no entre en este commit.
- **El agente SSH no entra en `web`.** Compose lo monta solo en
  `stack-status`. Sin `SSH_AUTH_SOCK`, el preview dice que no se puede
  subir; el commit sigue.
- **`make eval-promover` no cambia.** Sigue siendo el camino de la consola.

## Orden y dependencias

1. Spec, ADR e índice (hecho al aprobar).
2. Montajes de Compose y `promote` por API, con el commit acotado.
3. Preview y push.
4. Escritorio: botón en la candidata y botón de push en Casos de referencia.
5. Tests, ayuda y documentos vivos.

El push depende de que `stack-status` pueda hablar con git. El escritorio
depende de las dos APIs.

## Checkpoints

- **A.** Un `POST` de promote con confirmación deja el fichero, marca la
  candidata y crea un commit de ese solo path.
- **B.** El preview lista los commits por delante; el push se niega sin
  confirmación, sin agente o si la rama va por detrás.
- **C.** El operador hace oficial y puede pedir el push desde el
  escritorio; `make docs-check` y los tests de compose, API y escritorio
  están en verde.

## Riesgos

- Un bind de `.git` falla si el checkout es un worktree (`.git` es un
  fichero). En ese caso hay que montar también el directorio común.
- Los hooks del repo corren dentro de `stack-status`. Si fallan, el
  fichero ya está escrito: la respuesta lo dice.
- El socket del agente de GNOME (`/run/user/<uid>/keyring/ssh`) tiene que
  existir al levantar Compose. Si el agente se recrea, hay que recrear
  `stack-status` ([operación §7](../../../operacion.md#7-diagnóstico)).
