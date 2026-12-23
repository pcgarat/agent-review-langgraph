Última modificación: 2026-12-23 | Creado: 2026-12-22

# Tareas — El comentario publica un cupo (071)

> Lista de la [spec](spec.md) y el [plan](plan.md). Marcar `[x]` en el commit que
> cierra cada tarea.

## Bloque A — el corte

- [x] **CU1** `blocks()` acepta `severities` opcional y elige la cabeza por
      severidad efectiva. Sin el argumento, el orden de la 073 no cambia.
- [x] **CU2** `PUBLISH_QUOTA = 8` y `quota()` en `ranking.py`: P0 siempre
      dentro, los ocho primeros del resto por `rank_key(with_verdict=True)` y los
      que no entran aparte.
- [x] **CU3** Tests puros de `quota()`: un P0 undécimo entra, nueve P1 dejan uno
      fuera, un `verified_grounded` va por delante de un P2 sin verificar, cinco
      anclas a menos de cinco líneas son un bloque, dos ficheros no se juntan y
      dos corridas dan el mismo resultado.

**Checkpoint A.** Tests de `ranking` en verde.

## Bloque B — `publish` publica bloques

- [x] **CU4** `_publish_review` aplica `quota()` sobre la lista publicable y
      recorre solo las cabezas, en el orden del cupo, al repartir inline y resumen.
- [x] **CU5** `_render_inline` y la viñeta del resumen pintan «y N más en las
      líneas …» con los demás miembros del bloque.
- [x] **CU6** Recuento en la cabecera: hallazgos, bloques, en línea, no entran y
      sin verificar (`matched_rule == "gate:hold"`). Las partes a cero no salen.
- [x] **CU7** Tests del grafo: más de ocho bloques publican ocho más los P0; un
      `DROP`, un `dropped` y un `hold` no ocupan sitio; un miembro que no es
      cabeza no recibe inline.

**Checkpoint B.** El VCS de test recibe solo lo que entra en el cupo.

## Bloque C — el comentario deja de ser el cuaderno

- [x] **CU8** `_render_summary` deja de recibir notas, profundidad, intención y
      roster. `_orchestrator_lines` se parte: «No se leyó» y «El verificador no
      llegó» se quedan.
- [x] **CU9** El bloque «Personas» pasa a ser la línea «Entraron: …», sin motivos
      ni personas sin superficie. Sin personas no hay línea.
- [x] **CU10** `test_ancla_50_que_no_es_p0_va_al_resumen_y_el_p0_sigue_en_linea` y
      los demás tests del resumen se pasan al formato nuevo. `persona_notes`
      sigue en el estado.

**Checkpoint C.** `make ci` en verde.

## Bloque D — ADR, documentos y el tope de inline

- [x] **CU11** ADR-0077: el resumen deja de ser el cuaderno (extiende el 0006).
- [x] **CU12** `docs/arquitectura.md` (fila de `publish`), `CONTEXT.md` («cupo»,
      «bloque») y `docs/desarrollo.md` si cambia algún invariante.
- [x] **CU13** Revisar `max_inline_comments` (076 D5). El despliegue publica con
      3 desde la 076; se vuelve a mirar al cerrar esta iniciativa. *(2026-12-23:
      se queda en 3. Con 8, en las reviews del 107 irían en línea 4, 7 y 3, y
      los que se añaden no están confirmados por el verificador.)*
- [x] **CU14** *(Humana.)* Mirar el comentario de una review real de un PR grande
      con el cupo puesto: si se lee, y si un mismo hecho de sitios lejanos ocupa
      varios bloques (riesgo de la spec). Si es así, se abre otra iniciativa.
      *(2026-12-23: se volvió a pintar, sin publicar, el comentario de las cinco
      reviews `llm` del 107 del checkpointer. Se lee: como mucho 8 viñetas y
      unos 4000 caracteres. En 3 de 5, una tesis ocupa dos o tres sitios: se
      abre la [081](../../081-mismo-hecho-un-solo-bloque/spec.md).)*

**Checkpoint D.** Spec `implementada`, índice al día y `make docs-check` en verde.
