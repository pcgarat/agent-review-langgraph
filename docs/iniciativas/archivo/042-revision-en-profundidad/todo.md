Última modificación: 2026-12-07 | Creado: 2026-12-07

# Todo: revisión en profundidad

El diseño está en [`spec.md`](spec.md); el orden, en [`plan.md`](plan.md).
Las tres preguntas abiertas de la spec no tienen tarea.

## Bloque 1 — Cuaderno (checkpoint C1)

- [x] **RP1** Dial `review_tools_notebook_chars` (4 000, sección «Bucle de lectura») en `settings.py`, en los dos catálogos (escritorio y SPA, misma ayuda) y en la tabla de `docs/operacion.md` §2
- [x] **RP2** `render_notebook` en `agent_review/notebook.py`: orden por severidad, recorte, lista de ficheros que cede antes, `""` si el dial es 0 o ni la cabecera cabe
- [x] **RP3** El `LlmReviewer` añade el bloque al final del mensaje, en los dos caminos, solo desde el segundo lote y solo con lo ya anclado que no sigue en `missing`
- [x] **RP4** Tests: el segundo lote lleva el hallazgo y no el diff del primero; el primero no lleva cuaderno; el dial a 0 lo apaga; una persona sin herramientas lo recibe. Ajustar los tests de prompt que el bloque nuevo rompa

Checkpoint C1: `pytest` de `test_llm_reviewer` en verde.

## Bloque 2 — Página de diff (checkpoint C2)

- [x] **RP5** Diales `review_tools_diff_page_chars` (8 000), `review_tools_diff_pages_per_batch` (1) y `review_tools_diff_pages_per_review` (4), en los mismos tres sitios que RP1
- [x] **RP6** `agent_review/diff_page.py`: páginas por hunks, `number_diff`, anuncio si un hunk se corta, tramos de línea nueva que sí entraron enteros
- [x] **RP7** `run_tool_loop` acepta el callable. `_BASE_SYSTEM` no cambia. Con callable, el sistema anuncia `read_diff`. La petición gasta un hueco de `calls_per_turn` y no suma `tool_calls` ni `bytes_served`
- [x] **RP8** El `LlmReviewer` cierra el cupo, registra el `Reading` `range` y resuelve la ruta con `file_key`. El worker solo pasa el callable si el rol tiene herramientas y el cupo por lote es mayor que 0. Los contadores se reinician por review, y el del lote al empezar cada uno
- [x] **RP9** Tests: página numerada y «queda más»; ruta fuera del diff sin lectura; la repetición en el mismo lote no reenvía el cuerpo; el cupo agotado nombra cuál; la página no decrementa llamadas ni bytes y no marca el fichero revisado; una evidencia de la página se conserva y un `file` que solo está en la página se tira; el sistema del verificador no menciona `read_diff`
- [x] **RP15** Un intento fallido del lote devuelve el cupo de `read_diff` y sus `ya servida` (`DiffPages.checkpoint`/`restore` en `_call_with_retries`), sin deshacer las lecturas registradas. Tests: el reintento recibe el cuerpo de la misma página, el cupo de la review no queda quemado y la pista del reintento va tras el diff y antes del cuaderno (enmienda 2026-12-07)

Checkpoint C2: `pytest` de `test_tool_loop`, `test_llm_reviewer` y `test_llm_verifier` en verde.

## Bloque 3 — Fábrica y migración (checkpoint C3)

- [x] **RP10** `REVIEWER_INSTRUCTIONS` pierde `Como maximo {max_findings} hallazgos.` y gana las tres líneas del plan. `{max_findings}` sale de `_PERSONA_MARKERS`. `fill_max_findings` se queda. El verificador sigue exigiendo `"verdict"`
- [x] **RP11** Migración `0018` `instrucciones_sin_tope`: sustituye `instructions` solo si son la fábrica anterior congelada en la migración, y hace `setdefault` de los cuatro diales con el valor escrito ahí. No edita una migración publicada. Mismo commit que RP10
- [x] **RP12** Tests de `node_prompts` y de la migración: publicar sin el marcador y con `"findings"` responde 200; un texto editado no se pisa; un texto que aún trae el marcador sale con el número. Los dos replays del PR #3 (`recorded.json` y `recorded_tools.json`) esperan el fallo de medida ya existente y no se regraban

Checkpoint C3: `pytest` de `test_node_prompts`, `test_migrations` y `test_eval_pr_3` en verde.

## Bloque 4 — Lo que se lee (checkpoint C4)

- [x] **RP13** `NodeHelp.tsx`: el lote sigue; el cuaderno se explica; `read_diff` solo en el apartado del bucle; el tope ya no se describe como frase de la fábrica
- [x] **RP14** `CONTEXT.md` define cuaderno y página de diff. `docs/arquitectura.md` §3 describe el bucle con los dos. `docs/desarrollo.md` §2 gana la fila de `test_diff_page` si el fichero existe. `docs/operacion.md` §2 ya trae los diales desde RP1 y RP5; aquí se comprueba que la prosa del bucle dice lo mismo

Checkpoint C4: `make ci` y `make docs-check` en verde.
