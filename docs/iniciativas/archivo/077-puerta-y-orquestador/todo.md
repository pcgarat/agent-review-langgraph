Última modificación: 2026-12-24 | Creado: 2026-12-24

# Tareas — La puerta y el orquestador dicen lo mismo (077)

> Lista de la [spec](spec.md) y el [plan](plan.md). Marcar `[x]` en el commit que
> cierra cada tarea.

## Bloque 0 — la medida de antes

- [x] **PO1** Corrida en vivo del gold set con `main`, orquestador publicado y
      motor `llm`. Anotar `eval_run_id`, recall y roster por caso. Hecha:
      `ev-a3947425`, en el plan.

**Checkpoint 0.** Hay corrida de referencia con orquestador.

## Bloque A — la puerta acota el roster

- [x] **PO2** `GateResult.declined_reasons`: la puerta dice por qué declina.
- [x] **PO3** `scope` escribe el canal `declined_reasons` y lo dice en el log.
- [x] **PO4** `roster()` devuelve `Roster`: intersección con la puerta, exentos
      `previous_comments` y `learnings`, `adversarial` en `focused` solo si
      entró.
- [x] **PO5** `depth` y `select` usan `Roster`; `select` escribe
      `roster_rejected`; los dos recalculan `llm_peers`.

**Checkpoint A.** Test de grafo del PR 107: `project_standards` no sale y
`roster_rejected` lleva su motivo; `llm_peers` vale lo que corre. `make ci` y
`make eval` verdes.

## Bloque B — `select` lo sabe y la ficha lo cuenta

- [x] **PO6** `_select_note` con «Declinadas por la puerta» y «Presupuesto».
- [x] **PO7** La traza enseña las rechazadas en `select` y el motivo en
      «No entran» de `scope`.
- [x] **PO8** Corregir el comentario de `gate.py` sobre `previous_comments`.

**Checkpoint B.** Una review real con orquestador enseña las rechazadas en la
ficha y los dos bloques nuevos en el prompt de `select`.

## Bloque C — documentación y medida de después

- [x] **PO9** ADR-0079, matiz con fecha en ADR-0068 y fila en el índice de ADR.
- [x] **PO10** `CONTEXT.md`: «Persona admitida», «Tope blando por persona» y la
      persona rechazada por la puerta.
- [x] **PO11** `docs/arquitectura.md`: fila de `scope`, canales nuevos en la
      tabla de estado y fuera la D41 de §7.
- [x] **PO12** Corrida en vivo del gold set con el código nuevo y la
      configuración de PO1; comparar y anotar el resultado en el plan. Hecha:
      `ev-ea06c173`, en el plan.

**Checkpoint C.** El recall de PO12 no baja respecto a PO1 (o cada bajada tiene
su patrón de perfil). Docs al día y `make ci` verde.
