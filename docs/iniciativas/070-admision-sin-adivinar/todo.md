Última modificación: 2026-12-12 | Creado: 2026-12-12

# Tareas

## C1 — La etiqueta la calcula el merge

- [ ] **AD1** Función pura en `verification/l0.py`: línea añadida del diff de la review → `in_diff`; si no, o si la ruta no está → `outside_diff`. Tests: fichero de otro lote, línea de contexto, línea borrada y ruta ausente
- [ ] **AD2** `LlmReviewer._to_finding` deja `context_scope` en `None`, diga lo que diga el modelo. Comprobar que nada lee el campo antes del merge
- [ ] **AD3** El `merge` del grafo `llm` y el del motor `claude` lo estampan en los hallazgos no `grounded`; los `grounded` conservan el suyo. Tests de los dos criterios de hecho de la etiqueta y del hallazgo de tooling recolocado
- [ ] **AD4** `make eval` sin `RECORD` sigue pasando. `arquitectura.md` §3–4 y `CONTEXT.md` («Alcance de contexto») dicen quién calcula la etiqueta

## C2 — El caso de precisión

- [ ] **AD5** El harness lee `pr:` (`title`, `description`) de `labels.yaml` y `CaseVcs.get_pull_request` los devuelve; sin el bloque, nombre del caso y cuerpo vacío. Tope de lote por caso si aún no se puede fijar
- [ ] **AD6** Caso sintético con la forma del 107: diff partido en varios lotes, llamador y llamado en lotes distintos, un cuerpo de PR que declara una decisión de diseño, defectos reales etiquetados y trampas que solo caen leyendo al llamador
- [ ] **AD7** Grabación de referencia del caso con la cola de hoy (`make eval RECORD=1`, necesita `LLM_API_KEY`). Anotar aquí recall, trampas publicadas y número de lotes
- [ ] **AD8** `desarrollo.md` (gold set y §2) cuenta el caso, el bloque `pr:` y para qué sirve la referencia

## C3 — El cuerpo del PR y la cola

- [ ] **AD9** ADR nuevo que extiende [ADR-0070](../../adr/0070-el-defecto-anclado-es-hallazgo.md): el resultado ya visible se emite; el que depende de código ausente se queda en la nota. Índice de ADR
- [ ] **AD10** `scope` guarda `pr_title` y `pr_description` en `ReviewContext`, sacados de `_launch_facts`. Test: una sola llamada a `get_pull_request`; un estado sin esas claves se lee como PR sin cuerpo
- [ ] **AD11** `PromptCall` y `_pr_metadata` llevan título y cuerpo (recortado a 8 000 caracteres), o «Este PR no trae cuerpo.». Llegan a `intent` y a las personas; la vista de la ficha enseña marcadores
- [ ] **AD12** `_cola` y `_budget`, con y sin herramientas: las dos ramas, la regla de la decisión 4, sin la frase del llamador aún no leído y sin describir `context_scope`. Tests del ensamblado
- [ ] **AD13** El *replay* viejo aborta. Si cambió la huella desde AD7, regrabar antes la referencia. `make eval RECORD=1` de todos los casos: `token-en-bitacora` en hallazgos, la transferencia publicada anclada, el caso de precisión comparado con su referencia y lo publicado sin etiqueta, etiquetado

## Cierre

- [ ] **AD14** `arquitectura.md` §3–4 y §6, `desarrollo.md`, `CONTEXT.md` («Contrato de salida»), spec `implementada` e índice de iniciativas. `make ci` en verde
