Última modificación: 2026-12-07 | Creado: 2026-12-07

# Plan: revisión en profundidad

El *qué y por qué* vive en [`spec.md`](spec.md); las tareas, en [`todo.md`](todo.md).

## Overview

Tres cortes sobre el `LlmReviewer` de hoy, en este orden: el cuaderno (D2), la
página de diff (D3 y D4) y el texto de fábrica (D5 y D6). El lote, el troceo, el
reintento y los diales que 049 nombra no se mueven. Las tres preguntas abiertas
de la spec no tienen tarea.

Cada corte deja sus tests y la fila de documentación que ese corte vuelve
verdadera. `docs/arquitectura.md` §3 y `CONTEXT.md` se actualizan cuando el
comportamiento ya está en el código, no antes.

## Decisiones de implementación

- **Cuaderno, función pura.** `render_notebook(findings, files, max_chars) -> str`
  en `agent_review/notebook.py`. No llama al modelo. El bloque, cuando sale, es:

  ```
  CUADERNO (lotes anteriores de esta persona):
  - [P1] src/a.py:40 título
  Ficheros ya revisados: src/a.py, src/b.py
  … N hallazgos no caben
  ```

  Orden de hallazgos: P0, P1, P2, P3 y, dentro de la misma severidad, el orden
  en que se anclaron. Lo que no cabe se cae por el final de esa lista. La lista
  de ficheros cede antes: si no entra entera, se corta y termina en `… y N más`.
  Con `max_chars == 0`, o si ni la cabecera cabe, devuelve `""` y el revisor no
  añade el bloque. El título es el ya recortado del `Finding`.

- **Qué entra.** Solo hallazgos que pasaron L0 en un lote que cerró con JSON, y
  ficheros de esos lotes que ya no están en `missing` (un fichero troceado no
  se lista hasta que cierran todos sus trozos). Un lote sin JSON no aporta ni
  hallazgos ni ficheros. El cuaderno se arma al empezar el lote siguiente, así
  que el primero no lo lleva. Va al final del mensaje de usuario, detrás de
  `DIFF` y de `CONTEXT` si lo hay. Lo reciben el camino con herramientas y el
  camino sin ellas.

  *Enmienda 2026-12-07:* la espera de un fichero troceado vale para la lista de
  ficheros, no para sus hallazgos. Un hallazgo anclado entra salvo que su
  fichero esté en `missing`, aunque otro trozo de ese fichero siga pendiente.
  La primera implementación los ataba a la lista y el cuaderno perdía el
  hallazgo del primer trozo hasta que cerraban todos.

- **Paginador, también puro.** `agent_review/diff_page.py` parte el diff de un
  fichero del diff de la review. No entra en `ContextReaderPort`. Reutiliza el
  corte por hunks que ya usa el lote: una página no parte un hunk salvo que el
  hunk solo supere `review_tools_diff_page_chars`. Ese corte se anuncia y la
  línea que no entró entera no entra en el `Reading`. La página se numera con
  `number_diff`. El `Reading` es `range` en `head`, con los tramos de línea
  nueva que la página trajo enteros. `page` es 1-based; si falta, es 1.

- **La ruta se resuelve como un hallazgo.** `file_key` contra las rutas del
  diff. Un basename único casa. Una ruta ambigua o ausente es un error que
  nombra el motivo y no registra lectura.

- **El cupo vive en el revisor, no en el bucle.** `run_tool_loop` gana un
  callable opcional. Si está, el sistema anuncia `read_diff` detrás del
  protocolo compartido; `_BASE_SYSTEM` no se toca, así que el verificador no ve
  la herramienta. `_serve_one` despacha `read_diff` a ese callable. La petición
  ocupa un hueco de `review_tools_calls_per_turn` y no suma
  `tool_calls` ni `bytes_served`. El callable, cerrado sobre el `LlmReviewer`,
  lleva el cupo del lote y el de la review, y los reinicia con la review (el
  del lote, al empezar cada lote). Una página ya pedida en este lote responde
  `ya servida` con el rango, sin cuerpo y sin gastar. La misma página en un
  lote posterior gasta y reenvía el cuerpo. Un error de cupo nombra cuál se
  agotó y no registra lectura. Con `review_tools_diff_pages_per_batch` a 0 el
  worker no pasa el callable.

  > **Enmienda 2026-12-07.** «Lote» es el intento vivo del lote.
  > `_call_with_retries` toma un `checkpoint()` de `DiffPages` al empezar cada
  > intento y lo restaura si el intento acaba en excepción. Así, el intento
  > fallido devuelve su cupo y sus `ya servida`, y el reintento vuelve a
  > recibir el cuerpo. `FingerprintMismatch` se relanza sin restaurar. Las
  > lecturas registradas se conservan, igual que con `read_file`.

- **El ancla no se abre.** `_to_finding` sigue parseando solo el diff del lote.
  Un `file` que solo está en la página se tira. La evidencia de una línea
  cubierta por el `Reading` se conserva, que es lo que `_filter_served_evidence`
  ya hace con un `range`. Pedir una página no toca `missing` ni la cobertura.

- **Fábrica.** Se borra la línea `Como maximo {max_findings} hallazgos.` de
  `REVIEWER_INSTRUCTIONS` y, en su sitio, estas tres, con la misma ortografía
  sin tildes del resto del contrato:

  ```
  La primera evidencia cita una linea anadida de este lote. Si has recibido una
  pagina de otro fichero del cambio o has leido un fichero, una evidencia
  adicional puede citar esa linea. Lo que no has visto no lo inventes: declara
  `context_scope: outside_diff`.
  ```

  `{max_findings}` sale de `_PERSONA_MARKERS`. `fill_max_findings` se queda: un
  texto publicado que aún traiga el marcador se sustituye. `"findings"` sigue
  siendo obligatorio. El verificador no se toca. `llm_max_findings` sigue en 10
  y `_cap` sigue aplicando el tope después de L0.

- **Migración `0018`.** El runner no exige versiones contiguas. La `0016` y la
  `0017` quedan libres para el borrador de 049. El nombre es
  `instrucciones_sin_tope`. La función pura compara `instructions` con la fábrica
  anterior congelada en la migración (los bytes de hoy, copiados, no el
  constante vivo). Solo si es idéntica la sustituye por la fábrica nueva. Un
  texto editado no se toca. Los cuatro diales entran con `setdefault` y el
  valor escrito en la migración, no leído de `Settings`. No se edita ninguna
  migración ya publicada. La fábrica y la migración van en el mismo commit: si
  no, el código nuevo revisaría con el texto viejo todavía publicado.

- **El gold set no se regraba.** `case_fingerprint` no incluye el prompt y sigue
  casando. El replay de `recorded.json` y de `recorded_tools.json` deja de
  reproducir el baseline en cuanto cambia el texto de fábrica (el primer lote
  ya no casa). Los tests que hoy exigen el informe byte a byte pasan a esperar
  el fallo que el harness ya tiene (`FingerprintMismatch` si sube, o
  `IncompleteMeasurement` si el lote queda `failed`). Los JSON congelados se
  quedan: son la grabación vieja, no un recall nuevo.

- **Diales.** Sección «Bucle de lectura» en `settings.py`. El de caracteres del
  cuaderno lo recibe toda persona. Los tres de la página solo arman el callable
  si el rol está en `review_tools_roles`. El catálogo del escritorio
  (`escritorio/src/config/catalog.ts`) y el de la SPA
  (`frontend/src/pages/config/catalog.ts`) dicen el mismo texto de ayuda. La
  ayuda de la ficha está en `escritorio/src/config/NodeHelp.tsx`: el lote sigue
  explicado, se añade el cuaderno, `read_diff` solo en el apartado del bucle, y
  el tope deja de describirse como una frase de la fábrica.

## Orden y dependencias

1. Cuaderno y su dial. No depende de la página ni del texto nuevo. Los tests de
   prompt que hoy miran el segundo lote tienen que aceptar el bloque o pasar
   el dial a 0.
2. Paginador, gancho del bucle y cupos. Depende de que el revisor ya distinga
   lotes cerrados, porque el `Reading` de una página convive con el registro
   que el cuaderno no modifica.
3. Fábrica, marcadores, migración `0018` y el cambio de los dos replays del
   PR #3. Va el último: hasta entonces los tests de prompt siguen pudiendo
   buscar la línea vieja del tope si les hace falta, y el corte del
   *fingerprint* ocurre una sola vez.

## Checkpoints

- **C1.** Un segundo lote lleva el cuaderno y no el diff del primero. El
  primero no lo lleva. Con el dial a 0, ninguno. Una persona sin herramientas
  también lo recibe y no ve `read_diff`.
- **C2.** Una página cabe en el cupo, prueba una cita y no marca el fichero
  como revisado. La segunda petición en el mismo lote no reenvía el cuerpo. El
  verificador sigue sin la herramienta en el sistema. (Enmienda 2026-12-07: el
  reintento de un lote fallido sí la reenvía y no hereda el cupo gastado.)
- **C3.** Publicar instrucciones de persona sin `{max_findings}` y con
  `"findings"` responde 200. La migración no pisa un texto editado. El replay
  del PR #3 sale por el fallo de medida, no por un informe de recall 0.
- **C4.** `make ci` y `make docs-check`. `CONTEXT.md` define cuaderno y página
  de diff. `docs/arquitectura.md` §3 y `docs/operacion.md` §2 describen el
  bucle con los cuatro diales. La ayuda de Nodos coincide.

## Riesgos

- **Un test de prompt del segundo lote se rompe en C1** aunque no hable de
  cuaderno. Hay que mirar `tests/test_llm_reviewer.py` antes de dar el bloque
  por verde, no después.
- **El replay del PR #3 es el único gold set.** Cambiarlo a «falla la medida»
  es lo que la spec pide. No aprovechar el corte para regrabar ni para tocar
  el matcher.
- **Contar `read_diff` como lectura de contexto** agotaría las 8 peticiones
  con la página. El callable no suma `tool_calls` ni `bytes_served`. El hueco
  de `calls_per_turn` sí se gasta: si no, un turno metería la página encima de
  las tres lecturas y el prompt se acercaría al corte del stream.
- **La `0018` con un hueco en `0016` y `0017`.** El runner aplica cualquier
  versión que no esté en `schema_migrations`. Cuando 049 añada las suyas, caen
  en el hueco sin reordenar esta.
