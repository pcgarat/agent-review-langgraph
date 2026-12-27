Última modificación: 2026-12-27 | Creado: 2026-12-27

# Tareas — Las candidatas se hacen oficiales desde el escritorio (089)

> Lista de la [spec](spec.md) y el [plan](plan.md). Marcar `[x]` en el commit que
> cierra cada tarea.

## Bloque A — escribir y commitear

- [x] **P1** Compose: `web` escribe `tests/eval/gold`; `stack-status` escribe
      `.git` y el gold; `worker` y `eval-worker` siguen en solo lectura.
- [x] **P2** `stack-status` comprueba que puede commitear y hace el commit de
      un solo `recorded*.json`, con el mensaje fijo.
- [x] **P3** `POST /api/eval/candidates/{id}/promote` exige `confirm`, llama
      a `promote()`, cede el fichero al dueño de la carpeta y pide el commit.

**Checkpoint A.** Un promote con confirmación deja el fichero, marca la
candidata y crea un commit de ese solo path.

## Bloque B — push de la rama

- [x] **P4** Vista previa y push en `stack-status`: commits por delante,
      sin force, se niega si va por detrás o no hay agente.
- [x] **P5** `GET` y `POST /api/eval/push` en `web`, con `confirm` en el
      POST.

**Checkpoint B.** El preview lista los commits; el push se niega sin
confirmación, sin agente o si la rama va por detrás.

## Bloque C — escritorio y cierre

- [x] **P6** Botón **Hacerla oficial** en la pantalla de la candidata, con
      diálogo y resultado (sha o aviso si el commit falló).
- [x] **P7** Botón de push en Casos de referencia, con resumen y
      confirmación.
- [x] **P8** Tests de API, git, compose y escritorio.
- [x] **P9** Ayuda, `CONTEXT.md`, documentos vivos, ADR aceptado y skills.

**Checkpoint C.** El operador hace oficial y puede pedir el push desde el
escritorio; `make docs-check` está en verde.
