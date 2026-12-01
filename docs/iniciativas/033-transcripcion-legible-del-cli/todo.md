Última modificación: 2026-10-29 | Creado: 2026-10-29

# Todo: la transcripción del CLI se lee como en Claude Code

## Bloque A — reducer

- [x] **TX1** `claudeTranscript.ts`: estado, `applyLines` con copia por lote y deduplicado por `uuid`
- [x] **TX2** Herramientas: nacen con `tool_use`, se completan con `tool_result`; `Agent` en segundo plano con `task_notification`
- [x] **TX3** Anidado por `parent_tool_use_id`, con hijos a la espera de su padre
- [x] **TX4** Titulares, canal de `Read`, diff, recuentos, respuesta final y pie como funciones puras
- [x] **TX5** `claudeTranscript.test.ts` sobre los tres recortes, R7 y R8

Checkpoint: los recortes producen el árbol esperado y el servicio no copia el estado.

## Bloque B — vista

- [x] **TX6** `react-markdown` y `remark-gfm`; prosa sin HTML ni imágenes
- [x] **TX7** `ClaudeTranscript.tsx`: `<details>` por bloque, vistas de código y pie
- [x] **TX8** `ClaudePanel.tsx` aplica por frame; autoscroll por bloques de la raíz; `formatClaudeLine` desaparece
- [x] **TX9** Estilos en `review.scss`: titular, estados, canal y diff
- [x] **TX10** Tests de la ficha: titular cerrado, HTML como texto, sin `<img>`, sin `javascript:`

Checkpoint: `make frontend-check` en verde.

## Bloque C — docs y cierre

- [x] **TX11** Documentos vivos (`docs/desarrollo.md` §2 si cambia), spec `implementada` e índice

Checkpoint: `make docs-check` en verde.
