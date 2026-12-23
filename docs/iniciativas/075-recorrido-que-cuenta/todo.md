Última modificación: 2026-12-23 | Creado: 2026-12-12

# Tareas — El recorrido cuenta lo que pasó (075)

> Lista de la [spec](spec.md) y el [plan](plan.md). Marcar `[x]` en el commit que
> cierra cada tarea. Rehecha el 2026-12-12 con la enmienda de la spec: T1, T6 y T8
> cambian de contenido y entran T9–T12. Ninguna estaba empezada.
>
> **2026-12-23.** La spec ganó las decisiones 11 a 14 (`seams` en el fan-out,
> «Reintentos», cupo de `publish`, notas de la persona), el canal `notified` y el
> cambio de `started_at` a `closed_at`. Las tareas nuevas entran cuando se
> apruebe la spec y se rehaga el plan.

## Bloque A — lo que miente

- [ ] **T6** Ventana de tiempo de la tarea en `_build_trace` y una sola visita por
      arista `branch:to:` repetida.
- [ ] **T9** `_personas_of`: la evidencia manda sobre `declined_personas`.
- [ ] **T1** El razonamiento vacío dice por qué («no emite», «ya no se conserva»,
      «todavía»).

**Checkpoint A.** `merge` en milisegundos y una vez; `verify` con su duración.
`make ci` verde.

## Bloque B — lo que falta

- [ ] **T2** Ramas de `depth`, `intent`, `learnings_match`, `select`, `seams`,
      `notify` y `notify_fix` en `_output_of()`, y textos de `hitl` y de la cadena de
      fix sin trabajo.
- [ ] **T3** Test de contrato: todo nodo del grafo tiene rama en `_output_of`.
- [ ] **T4** `TraceNode.writes` poblado con los canales del paso.
- [ ] **T5** `output_truncated` en `TraceNode`.
- [ ] **T10** `findings_capped` por persona.
- [ ] **T11** `merge_dropped` con los duplicados quitados.

**Checkpoint B.** Los nodos del prólogo enseñan su decisión; `policy` avisa del
recorte; la persona dice cuántos hallazgos dejó fuera el tope.

## Bloque C — la vista y el tiempo por persona

- [ ] **T7** `nodeActivity.ts` y `NodeActivityLog.tsx` pintan los campos nuevos y las
      secciones de `policy` y `verify`.
- [ ] **T8** `persona_clock` y duración por persona en la ficha.
- [ ] **T12** Documentos vivos al día (tabla del plan).

**Checkpoint C.** `make ci` y `make docs-check` en verde.

## Fuera de la iniciativa, anotado

- Quién decide el roster, la puerta o `select` →
  [077](../077-puerta-y-orquestador/spec.md).
- El verificador sin presupuesto → [073](../archivo/073-verificador-que-lee/spec.md).
- El `commit_id` que falta en los inline → [076](../archivo/076-inline-con-commit/spec.md).
- Registro escrito por el nodo y descriptor por nodo → era la 078, retirada el
  2026-12-22.
- Un Relanzar borra el recorrido → deuda en `arquitectura §7` si duele.
