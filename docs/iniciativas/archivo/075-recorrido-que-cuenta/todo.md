Última modificación: 2026-12-23 | Creado: 2026-12-12

# Tareas — El recorrido cuenta lo que pasó (075)

> Lista de la [spec](spec.md) y el [plan](plan.md). Marcar `[x]` en el commit que
> cierra cada tarea. Rehecha el 2026-12-23 con la spec aprobada: T1, T7, T8 y T10
> cambian de contenido y entran T13–T19.

## Bloque A — lo que miente

- [x] **T6** Ventana de tiempo de la tarea en `_build_trace`, una sola visita por
      arista `branch:to:` repetida, `closed_at` y `waited`.
- [x] **T13** «Reintentos» no cuenta las ramas del fan-out.
- [x] **T9** `_personas_of`: la evidencia manda sobre `declined_personas`.
- [x] **T1** El razonamiento vacío dice por qué.

**Checkpoint A.** `merge` en milisegundos y una vez; `verify` con su duración;
«Reintentos» a cero sin reintentos. `make ci` verde.

## Bloque B — lo que falta

- [x] **T8** `persona_clock` y `duration_s` por persona.
- [x] **T14** La visita de `seams` lleva solo lo suyo.
- [x] **T10** `findings_capped` por persona (`[antes, tope]`).
- [x] **T11** `merge_dropped` con los duplicados quitados.
- [x] **T15** `notified`: `notify` y `notify_fix` dicen qué hicieron.
- [x] **T16** `quota_left_out`: `publish` dice cuántos no entraron en el cupo.
- [x] **T2** Ramas de `depth`, `intent`, `learnings_match`, `select`, `seams`,
      `notify` y `notify_fix` en `_output_of()`, y textos de nodo sin trabajo.
- [x] **T3** Test de contrato: todo nodo de los dos grafos tiene rama en
      `_output_of`.
- [x] **T4** `TraceNode.writes` poblado con los canales del paso.
- [x] **T5** `output_truncated` en `TraceNode`.
- [x] **T17** `policy` y `verify` exponen su decisión.
- [x] **T18** La persona enseña sus notas.

**Checkpoint B.** Los nodos del prólogo enseñan su decisión; `policy` avisa del
recorte; la persona dice cuántos hallazgos dejó fuera el tope; `publish` cuenta el
cupo.

## Bloque C — la vista

- [x] **T7** `nodeActivity.ts` y `NodeActivityLog.tsx` pintan los campos nuevos.
- [x] **T19** El escritorio deja de leer `started_at` del nodo (con T6).
- [x] **T12** Documentos vivos al día (tabla del plan).

**Checkpoint C.** `make ci` y `make docs-check` en verde.

## Comprobación en real

Los checkpoints A–C se comprobaron con tests sobre hilos sintéticos y grafos de
prueba, no con una review de verdad.

- [x] **CU1** Abrir la ficha de una review del gold set con el motor `llm` y
      fan-out (skill `goldset`): `merge` sale una vez y en milisegundos; `verify`,
      con su duración; «Reintentos», a cero; los nodos del prólogo enseñan su
      decisión; cada persona, su duración; `notify`, lo que hizo. Si sale bien, la
      spec pasa a `implementada`.
      Cerrada el 2026-12-23 por decisión del responsable, sin abrir la review
      real: los checkpoints A–C quedan probados solo con tests.

## Fuera de la iniciativa, anotado

- Quién decide el roster, la puerta o `select` →
  [077](../../077-puerta-y-orquestador/spec.md).
- Registro escrito por el nodo y descriptor por nodo → era la 078, retirada el
  2026-12-22.
- Un Relanzar borra el recorrido → deuda en `arquitectura §7` si duele.
