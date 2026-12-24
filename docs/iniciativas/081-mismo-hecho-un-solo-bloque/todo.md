Última modificación: 2026-12-24 | Creado: 2026-12-24

# Tareas — El mismo hecho ocupa un solo sitio del cupo (081)

> Lista de la [spec](spec.md) y el [plan](plan.md). Marcar `[x]` en el commit que
> cierra cada tarea.

## Bloque A — el cupo une el mismo título

- [x] **MH1** Clave del título en `ranking.py`: minúsculas, sin tildes, lista
      cerrada de la spec, y mismo título solo si las tuplas coinciden y tienen
      al menos tres palabras.
- [x] **MH2** `quota()` une, después de `blocks()`, los bloques del mismo
      fichero que comparten un título. Reordena el bloque unido con la clave de
      `blocks()` y une las personas. `blocks()` y `sorted_by_rank` no cambian.
- [x] **MH3** Tests de `quota()`: los títulos del menú de `medida-080-1`
      (`ReviewCard.tsx:251` y `:355`) son un bloque; los del encaje de
      `medida-080-3` y `medida-080-4` siguen separados; dos ficheros con el
      mismo título no se juntan; un título de menos de tres palabras no une
      anclas lejanas; la cercanía de cinco líneas sigue juntando títulos
      distintos; la cabeza del bloque unido es la de severidad efectiva; dos
      corridas dan el mismo orden. Los tests viejos de `test_ranking` siguen
      en verde.

**Checkpoint A.** Tests de `ranking` en verde.

## Bloque B — la cabecera dice retenidos

- [x] **MH4** `_summary_count` escribe «1 retenido» o «N retenidos» para las
      decisiones `gate:hold`. El cero sigue sin escribirse. `_budget_lines` no
      cambia.
- [x] **MH5** `test_drop_dropped_y_hold_no_ocupan_sitio` espera «1 retenido».
      El test del aviso de presupuesto sigue esperando «sin verificar por
      presupuesto».

**Checkpoint B.** Esos dos tests del resumen en verde.

## Bloque C — ADR, documentos y CU14

- [x] **MH6** Matiz fechado en ADR-0077 (el cupo también une el mismo título
      del mismo fichero) y en ADR-0074 (el recuento dice «retenidos»).
- [x] **MH7** `docs/arquitectura.md` (fila de `publish` y §6), `CONTEXT.md`
      («bloque de anclas» y «cupo del comentario») y `docs/desarrollo.md` §2
      (tests de la 081) y §4 (el invariante del cupo nombra también el mismo
      título).
- [x] **MH8** Volver a pintar, sin publicar, el cupo de las cinco reviews
      `llm` del PR 107. Si el checkpointer de CU14 está, manda ese estado; si
      no, se usan los títulos publicados y se dice. El menú de `medida-080-1`
      ocupa un sitio; el encaje de `medida-080-3` y `medida-080-4` sigue en
      varios.
      *(2026-12-24: el checkpointer de CU14 no está en esta máquina. Se
      usan los títulos publicados de las cuatro reviews `llm` del 22-12 en
      el PR 107. En `medida-080-1`, los dos títulos del menú
      (`ReviewCard.tsx:251` y `:355`) ocupan un bloque, junto con el de
      «queda fuera de la ventana» que la cercanía ya juntaba en la 251. En
      `medida-080-3`, el encaje de `:309` y `:333` sigue en bloques
      distintos. En `medida-080-4`, el de `:309`, `:320` y `:333` también.)*
- [x] **MH9** Spec `implementada`, índice al día y `make docs-check` en verde.

**Checkpoint C.** Documentos al día y `make ci` en verde.
