Última modificación: 2026-12-12 | Creado: 2026-12-12

# Tareas — El recorrido cuenta lo que pasó (075)

> Lista de la [spec](spec.md) y el [plan](plan.md). Añadir en este mismo documento el
> ID al empezar una tarea y marcarla `[x]` en el commit que la cierra.

## Bloque A — el origen

- [ ] **T1** El razonamiento se etiqueta con la persona (`llm_reviewer.py:717`).
- [ ] **T2** Ramas de `depth`, `intent`, `learnings_match`, `select`, `seams`,
      `notify` y `notify_fix` en `_output_of()`.
- [ ] **T3** Test de contrato: todo nodo del grafo tiene rama en `_output_of`.
- [ ] **T4** `TraceNode.writes` poblado con los canales del paso.

**Checkpoint A.** Una review muestra el razonamiento de cada persona y la decisión de
los nodos del prólogo. `make ci` verde.

## Bloque B — lo que miente

- [ ] **T5** `output_truncated` en `TraceNode` y en `_annotate_batch`.
- [ ] **T6** `fan_in` y `duration_unknown` en `_build_trace`; la ficha no pinta
      duración de barrera.

**Checkpoint B.** `merge` dice «espera del fan-out»; `policy` avisa del recorte.

## Bloque C — la vista

- [ ] **T7** `nodeActivity.ts` y `NodeActivityLog.tsx` pintan los campos nuevos y las
      secciones de `policy` y `verify`.
- [ ] **T8** `node_clock` en `node_wrapper` y en `trace.py`, con caída al cálculo
      actual.

**Checkpoint C.** `make ci` y `make docs-check` en verde. Documentos vivos al día.

## Documentación (mismo commit que el código que la cambia)

- [ ] **D1** `docs/arquitectura.md` §3–4: `node_clock` y el recorrido.
- [ ] **D2** `docs/desarrollo.md` §4: invariante «todo nodo tiene rama en
      `_output_of`».
- [ ] **D3** `CONTEXT.md`: vocabulario de «recorrido» y «log de nodo» si cambia.

## Fuera de la iniciativa, anotado

- La puerta de admisión (`roster()` deja pasar lo que `select` propone) → 070 o
  propia.
- El verificador sin herramientas → [073](../073-verificador-que-lee/spec.md).
- El `commit_id` que falta en los inline → 071 o propia.
- Un Relanzar borra el recorrido → deuda en `arquitectura §7` si duele.
