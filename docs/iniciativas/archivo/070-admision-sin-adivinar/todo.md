Última modificación: 2026-12-12 | Creado: 2026-12-12

# Tareas

## C1 — La etiqueta la calcula el merge

- [x] **AD1** Función pura en `verification/l0.py`: línea añadida del diff de la review → `in_diff`; si no, o si la ruta no está → `outside_diff`. Tests: fichero de otro lote, línea de contexto, línea borrada y ruta ausente
- [x] **AD2** `LlmReviewer._to_finding` deja `context_scope` en `None`, diga lo que diga el modelo. Comprobar que nada lee el campo antes del merge
- [x] **AD3** El `merge` del grafo `llm` y el del motor `claude` lo estampan en los hallazgos no `grounded`; los `grounded` conservan el suyo. Tests de los dos criterios de hecho de la etiqueta y del hallazgo de tooling recolocado
- [x] **AD4** `make eval` sin `RECORD` sigue pasando. `arquitectura.md` §3–4 y `CONTEXT.md` («Alcance de contexto») dicen quién calcula la etiqueta

## C2 — El caso de precisión

- [x] **AD5** El harness lee `pr:` (`title`, `description`) de `labels.yaml` y `CaseVcs.get_pull_request` los devuelve; sin el bloque, nombre del caso y cuerpo vacío. Tope de lote por caso si aún no se puede fijar
- [x] **AD6** Caso sintético con la forma del 107: diff partido en varios lotes, llamador y llamado en lotes distintos, un cuerpo de PR que declara una decisión de diseño, defectos reales etiquetados y trampas que solo caen leyendo al llamador
- [x] **AD7** Grabación de referencia del caso con la cola de hoy (`make eval RECORD=1`, necesita `LLM_API_KEY`). Anotar aquí recall, trampas publicadas y número de lotes
  - *Hecho 2026-12-12.* `recorded_referencia.json`, grabada en un árbol de trabajo sobre `9fa8053` (código de la cola vieja) con el harness nuevo. 4 llamadas, 3 lotes (`contrato+despensa`, `informe+mostrador`, `pedido`).
  - **Referencia (cola de antes):** recall 1.0 (3/3), 8 publicados, precisión 0.375. Los 5 falsos: `caducados` ignora la fecha, el total se calcula fuera del cerrojo, el estado final es `cerrada`, `nombre_mostrador` en mayúsculas y uno sin etiqueta. **Trampas que casan:** 2 de 3 (`despensa-sin-validar`, `rango-sin-guardia`).
  - **Con la cola nueva (`recorded.json`):** recall 1.0 (3/3), 6 publicados, precisión 0.50. Los 3 falsos: `caducados`, `nombre_mostrador` y uno sin etiqueta. **Trampas que casan:** 2 de 3 (las mismas).
  - **Veredicto:** la cola pierde 2 publicados y **no pierde ningún defecto real**. Las dos que desaparecen son condicionales sobre código del mismo lote que el modelo no leyó (el total fuera del cerrojo y el estado final). Las trampas no bajan, como avisaba el riesgo de la spec: `despensa-sin-validar` cae en los dos textos porque la despensa está en el lote del contrato y el modelo no lo lee. Esto se anota en la spec y no se abre un parser.
- [x] **AD8** `desarrollo.md` (gold set y §2) cuenta el caso, el bloque `pr:` y para qué sirve la referencia

## C3 — El cuerpo del PR y la cola

- [x] **AD9** ADR nuevo que extiende [ADR-0070](../../../adr/0070-el-defecto-anclado-es-hallazgo.md): el resultado ya visible se emite; el que depende de código ausente se queda en la nota. Índice de ADR
- [x] **AD10** `scope` guarda `pr_title` y `pr_description` en `ReviewContext`, sacados de `_launch_facts`. Test: una sola llamada a `get_pull_request`; un estado sin esas claves se lee como PR sin cuerpo
- [x] **AD11** `PromptCall` y `_pr_metadata` llevan título y cuerpo (recortado a 8 000 caracteres), o «Este PR no trae cuerpo.». Llegan a `intent` y a las personas; la vista de la ficha enseña marcadores
- [x] **AD12** `_cola` y `_budget`, con y sin herramientas: las dos ramas, la regla de la decisión 4, sin la frase del llamador aún no leído y sin describir `context_scope`. Tests del ensamblado
- [x] **AD13** El *replay* viejo aborta. Si cambió la huella desde AD7, regrabar antes la referencia. `make eval RECORD=1` de todos los casos: `token-en-bitacora` en hallazgos, la transferencia publicada anclada, el caso de precisión comparado con su referencia y lo publicado sin etiqueta, etiquetado

## Cierre

- [x] **AD14** `arquitectura.md` §3–4 y §6, `desarrollo.md`, `CONTEXT.md` («Contrato de salida»), spec `implementada` e índice de iniciativas. `make ci` en verde
